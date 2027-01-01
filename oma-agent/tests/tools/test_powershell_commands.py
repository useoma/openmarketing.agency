"""What Hermes says about commands where the shell is PowerShell 7 (OMA Desktop on Windows). Text only, so it runs everywhere."""

import re

import pytest

from approval.detection.patterns import detect_dangerous_command
from hermes_cli.oma_broker import jobs
from tools.terminal_hints import annotate_failure
from tools.terminal_tool_guards import _foreground_background_guidance, trailing_amp_background_command

UNKNOWN = "{0}: The term '{0}' is not recognized as a name of a cmdlet, function, script file, or executable program.\nCheck the spelling"


@pytest.mark.parametrize(("name", "says"), [
    ("grep", "Select-String"), ("head", "Select-Object -First"), ("export", "$env:NAME = 'value'"), ("FOO=bar", "$env:FOO = 'value'; program"),
    ("./setup.sh", "no bash"), ("bash", "no bash"), ("nothing-such", "Get-Command nothing-such")])
def test_a_command_that_only_bash_has(name, says):
    assert says in annotate_failure(name, 1, UNKNOWN.format(name))


def test_a_long_error_may_be_broken_into_lines():
    assert "Select-String" in annotate_failure("grep", 1, "Line |\n   1 |  grep x\n     | The term 'grep' is not\n  recognized as a name of a cmdlet")


@pytest.mark.parametrize(("said", "says"), [
    ("Missing file specification after redirection operator.", "here-string"),
    ("error: cannot lock ref 'HEAD': unable to create directory for C:/Users/a/.oma-desktop/x/.git/HEAD", "git refs migrate --ref-format=reftable"),
    ("0 [main] sh (5912) O:\\git\\sh.exe: *** fatal error - NtCreateDirectoryObject(\\BaseNamedObjects\\msys-2.0S5-f): 0xC0000022", "hooks"),
    ("Set-Content: Access to the path 'C:\\Windows\\x' is denied.", "$env:TEMP"),
    ("PermissionError: [Errno 13] Permission denied: 'C:\\\\Windows\\\\x'", "$env:TEMP")])
def test_what_the_sandbox_on_windows_cannot_do(said, says):
    assert says in annotate_failure("x", 1, said)


def test_a_folder_that_is_gone_is_named():
    hint = annotate_failure("node -v", 126, "pwsh: cd: O:\\work\\old site: this folder does not exist\n")
    assert "could not enter its working directory O:\\work\\old site" in hint


@pytest.mark.parametrize("command", [
    "$x = & node -v", "& 'C:\\a b\\x.exe' 1", "if ($a) { & node x }", "1 | % { & node $_ }", "a; & node x", "(& node -v)", "dir |\n  & rg x"])
def test_starting_a_program_with_its_sign_is_no_background_job(command):
    assert _foreground_background_guidance(command) is None


@pytest.mark.parametrize("command", ["sleep 5 & echo hi", "python x.py & wait", "$x = & node a & node b"])
def test_background_jobs_are_still_refused(command):
    assert "backgrounding" in _foreground_background_guidance(command)
    assert trailing_amp_background_command("node a.js &") == "node a.js"


@pytest.mark.parametrize("command", ["ri -r -fo old", "rd old -Recurse", "Get-Date; del old -rec", "[IO.Directory]::Delete('old', $true)"])
def test_deleting_a_folder_asks_under_every_name(command):
    assert detect_dangerous_command(command)[0]


@pytest.mark.parametrize("command", ["del a.txt", "ri a.txt", "rmdir empty", "git log --grep 'rd -r'", "Get-ChildItem -Recurse", "echo del -r"])
def test_other_commands_do_not_ask(command):
    assert not detect_dangerous_command(command)[0]


def test_a_script_that_left_a_program_running_has_still_run():
    """That program holds the files with what the script said, and Windows deletes no file that is open."""
    said = {".out": b"done\r\n", ".err": b"", ".code": b"3"}

    class Files:
        def write(self, path, data):
            pass

        def read(self, path, most=None):
            return said[re.search(r"[.]\w+$", path)[0]]

        def delete(self, path, *, tree):
            raise PermissionError(13, "in use", path)

    class Environment:
        def get_temp_dir(self):
            return "C:\\temp"

        def execute(self, command, **_options):
            return {"output": ""}

    ran = jobs._run_file(Environment(), Files(), "python", "x.py", "", (), "", 5, 1000)
    assert (ran.stdout, ran.code, ran.late) == ("done\n", 3, False)
