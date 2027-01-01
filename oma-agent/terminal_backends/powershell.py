"""Commands in PowerShell 7, for a backend that has no Bash (OMA Desktop on Windows).

``PowerShellTransport`` is ``TransportShell`` with everything that is Bash text put into PowerShell. What a command changes in the
environment, and the folder it ends in, are there for the next one, as with Bash. Functions and variables of the shell aren't.
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import IO, Protocol

from agent.terminal_env_provider import ProcessHandle, ShellScript
from terminal_backends.environment import FileFetchError
from terminal_backends.plugin import TransportShell
from terminal_backends.sandbox_files import SandboxFiles

# Each command gets its own of these, and one that stayed would make a later command somebody else's.
_NOT_KEPT = ("HERMES_SESSION_.*|HERMES_UI_SESSION_ID|HERMES_CRON_.*|HERMES_DELEGATED_CHILD_CONTEXT|HERMES_RPC_.*|HERMES_KERNEL_DIR|"
             "AI_AGENT|HERMES_AGENT")

_BEGIN = """\
$ProgressPreference = 'SilentlyContinue'
$PSStyle.OutputRendering = 'PlainText'
$OutputEncoding = [Text.UTF8Encoding]::new($false)
try { [Console]::OutputEncoding = [Console]::InputEncoding = $OutputEncoding } catch {}
try { $Host.UI.RawUI.BufferSize = [Management.Automation.Host.Size]::new(400, 3000) } catch {}
$env:PAGER = $env:GIT_PAGER = ''
$__hermes = @{ ok = $false; before = @{}; now = @{}; skip = @SKIP@; state = @STATE@; folder = @FOLDER@ }
foreach ($__item in [Environment]::GetEnvironmentVariables().GetEnumerator()) { $__hermes.before[$__item.Key] = $__item.Value }
foreach ($__item in @(@STATES@)) {
  if (-not [IO.File]::Exists($__item)) { continue }
  foreach ($__item in [IO.File]::ReadAllText($__item).Split([char]0, [StringSplitOptions]::RemoveEmptyEntries)) {
    $__name, $__value = $__item.Split([char]'=', 2)
    if ($null -eq $__value) { $__value = [NullString]::Value }
    if ($__name -notmatch $__hermes.skip) { [Environment]::SetEnvironmentVariable($__name, $__value) }
  }
  break
}
"""
_FOLDER = """\
if (-not [IO.Directory]::Exists($__hermes.folder)) {
  [Console]::Error.WriteLine("pwsh: cd: $($__hermes.folder): this folder does not exist")
  exit 126
}
"""
_NEAREST = """\
if (-not [IO.Directory]::Exists($__hermes.folder)) {
  $__item = $__hermes.folder
  while ($__item -and -not [IO.Directory]::Exists($__item)) { $__item = [IO.Path]::GetDirectoryName($__item) }
  if (-not $__item) { $__item = $HOME }
  $__hermes.folder = $__item
  [Console]::Out.Write("`n@MOVED@$__item@MOVED@`n")
}
"""
# The command goes to Out-Default itself, so that the last lines of a table come before what is printed after it. A native
# program in it still writes straight to the output.
_RUN = """\
Set-Location -LiteralPath $__hermes.folder
[Environment]::CurrentDirectory = $__hermes.folder
Remove-Variable __item, __name, __value -ErrorAction Ignore
$global:LASTEXITCODE = 0
try {
  . ([ScriptBlock]::Create(@COMMAND@ + "`n`$__hermes.ok = `$?")) | Out-Default
} catch [Management.Automation.ParseException] {
  [Console]::Error.WriteLine($_.Exception.Message)
} catch {
  $__error = if ($_.Exception.InnerException -is [Management.Automation.ParseException]) { $_.Exception.InnerException.Message } else { $_ | Out-String }
  [Console]::Error.WriteLine($__error.TrimEnd())
} finally {
@END@
}
exit $(if ($__hermes.ok) { 0 } elseif ($LASTEXITCODE) { $LASTEXITCODE } else { 1 })
"""
_KEEP = """\
  try {
    foreach ($__item in [Environment]::GetEnvironmentVariables().GetEnumerator()) { $__hermes.now[$__item.Key] = $__item.Value }
    $__kept = @(
      foreach ($__item in $__hermes.now.Keys) {
        if ($__item -notmatch $__hermes.skip -and $__hermes.now[$__item] -cne $__hermes.before[$__item]) { "$__item=$($__hermes.now[$__item])" }
      }
      foreach ($__item in $__hermes.before.Keys) { if (-not $__hermes.now.ContainsKey($__item) -and $__item -notmatch $__hermes.skip) { $__item } }
    )
    [IO.File]::WriteAllText("$($__hermes.state).$PID", [string]::Join([char]0, [string[]]$__kept))
    [IO.File]::Move("$($__hermes.state).$PID", $__hermes.state, $true)
  } catch { [Console]::Error.WriteLine("The environment of this command was not kept: $($_.Exception.Message)") }
"""
_SAY_FOLDER = """\
  [Console]::Out.Write("`n@MARK@$((Get-Location -PSProvider FileSystem).ProviderPath)@MARK@`n")
"""


def quote(text: str) -> str:
    """*text* as PowerShell reads it unchanged. It takes typographic quotes for plain ones."""
    return "'" + re.sub("(['\u2018\u2019\u201a\u201b])", r"\1\1", text) + "'"


def _lines(text: str) -> str:
    """What programs print on Windows ends its lines with two characters."""
    return text.replace("\r\n", "\n")


class ProgramHandle(Protocol):
    """A program with open pipes, which its caller closes at the end."""

    stdin: IO[bytes]
    stdout: IO[bytes]
    stderr: IO[bytes] | None

    def poll(self) -> int | None: ...
    def wait(self, timeout: float | None = None) -> int: ...
    def kill(self) -> None: ...
    def close(self) -> None: ...


class PowerShellBackend(Protocol):
    """What ``PowerShellTransport`` needs besides a ``ScriptBackend``."""

    own_variables: Sequence[str]  # of each single command, so none is kept

    @property
    def files(self) -> SandboxFiles: ...
    def start(self, request: ShellScript) -> ProcessHandle: ...
    def inside(self, path: str) -> str: ...  # the name of a folder or file in the sandbox
    def outside(self, path: str) -> str: ...
    def which(self, name: str) -> str | None: ...
    def open_stream(self, argv: Sequence[str], *, stderr: int = ..., folder: str | None = ...) -> ProgramHandle: ...


class PowerShellTransport(TransportShell):
    shell_name = "powershell"
    uses_windows_native_paths = True
    _backend: PowerShellBackend  # ty: ignore[invalid-attribute-override]

    @property
    def files(self) -> SandboxFiles:
        """The file tools use this instead of a command."""
        return self._backend.files

    # --- the script of one command
    def init_session(self) -> None:
        """Nothing to find out first: there is no profile, and a command that fails says why itself."""
        self._snapshot_ready = True
        self._pipe_marker = ""  # a PowerShell pipeline has one result

    def _script(self, command: str, cwd: str, *, nearest: bool, keep: bool) -> str:
        states = self._shell_state_paths()
        own = "|".join(map(re.escape, self._backend.own_variables))
        parts = {
            "SKIP": quote(f"^(?:{_NOT_KEPT}{f'|{own}' if own else ''})$"), "STATE": self._there(states[0]),
            "FOLDER": self._there(cwd), "STATES": ", ".join(map(self._there, states)),
            "COMMAND": quote(command),
            "MOVED": self._cwd_fallback_marker, "MARK": self._cwd_marker,
        }
        end = (_KEEP if self._persist_env else "") + _SAY_FOLDER if keep else ""
        script = _BEGIN + (_NEAREST if nearest else _FOLDER) + _RUN.replace("@END@\n", end)
        return re.sub("@([A-Z]+)@", lambda found: parts[found[1]], script)

    def _there(self, path: str) -> str:
        return quote(self._backend.inside(path))

    def _wrap_command(self, command: str, cwd: str, *, cwd_fallback: bool = False) -> str:
        return self._script(command, cwd, nearest=cwd_fallback, keep=True)

    def _prepare_command(self, command: str) -> tuple[str, str | None]:
        return command, None  # what it does elsewhere is about sudo and macOS

    def execute(self, command: str, cwd: str = "", *, rewrite_compound_background: bool = True, **options) -> dict:
        result = super().execute(command, cwd, rewrite_compound_background=False, **options)  # that is for Bash
        result["output"] = _lines(result["output"])
        if moved := result.get("cwd_fallback"):
            result["cwd_fallback"] = {**moved, "used": self._backend.outside(moved["used"])}
        return result

    def _parse_cwd_marker(self, result: dict) -> None:
        super()._parse_cwd_marker(result)
        if result.get("cwd_observed"):
            result["cwd"] = self._backend.outside(result["cwd"])

    # --- the other ways in
    def inside(self, path: str) -> str:
        """*path* as the programs of the sandbox should write it."""
        return self._backend.inside(path)

    def outside(self, path: str) -> str:
        """The same path outside of it."""
        return self._backend.outside(path)

    def which(self, name: str) -> str | None:
        """The program that a command would start by this *name*."""
        return self._backend.which(name)

    def start_program(self, argv: Sequence[str], cwd: str, *, errors: bool) -> ProgramHandle:
        """A program without a shell, with open pipes. Without *errors*, what it prints as errors is dropped."""
        return self._backend.open_stream(argv, stderr=subprocess.PIPE if errors else subprocess.DEVNULL, folder=cwd)

    def start_background(self, command: str, cwd: str) -> ProcessHandle:
        """A command that goes on after this call. It sees what earlier ones changed, and changes nothing for later ones."""
        script = self._script(self._backend.prepare(command, cwd or self.cwd), cwd or self.cwd, nearest=False, keep=False)  # ty: ignore[unresolved-attribute]
        return self._backend.start(ShellScript(script, False, 0, None))

    def fetch_file(self, remote_path: str, local_dest: Path, *, max_bytes: int) -> None:
        try:
            if self.files.look(remote_path).kind != "file":
                raise FileFetchError(f"could not read {remote_path!r} in the sandbox (missing, not a regular file, or unreadable)")
            data = self.files.read(remote_path, most=max_bytes + 1)
        except OSError as error:
            raise FileFetchError(f"could not read {remote_path!r} in the sandbox: {error.strerror or error}") from error
        if len(data) > max_bytes:
            raise FileFetchError(f"{remote_path!r} exceeds the {max_bytes // (1024 * 1024)} MB delivery limit")
        Path(local_dest).write_bytes(data)

    def fetch_realpath(self, remote_path: str) -> str | None:
        try:
            return self.files.real(remote_path)
        except OSError:
            return None
