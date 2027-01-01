# OMA for Windows

The same app as on a Mac, for Windows 10 (version 2004) and later with an x64 processor. It comes from the Microsoft Store, which signs it, so
nobody has to buy a certificate and Windows shows no warning. [packaging/README.md](packaging/README.md#the-windows-app-for-the-microsoft-store)
says how to build and submit it.

## What is missing

| What | What happens without it | What it needs |
| --- | --- | --- |
| The agents' browser | Agents have no browser. They read the web with their other tools and with commands | `oma-desktop/browser` for Windows |
| The kits for clips and screen tutorials | Agents can't make those videos. Other videos and pictures work | Their setup in PowerShell or Python, and the browser |
| Limits on heavy work | Heavy work runs without a queue, and Settings doesn’t ask how much of the computer OMA may use | `hermes_cli.oma_desktop` for Windows |
| Checks of the built app | `npm run check` is for the Mac | The same for the installed package |

## The sandbox of agents' commands

Every command of an agent runs in an AppContainer, which Windows has for apps of the Store. It needs no administrator, and
[the Store accepts no app that needs one for any part of it](https://learn.microsoft.com/en-us/windows/msix/desktop/desktop-to-uwp-prepare). That rules out
`@anthropic-ai/sandbox-runtime`, which the Mac uses: its program for Windows needs one once. The code is in
`oma-agent/plugins/oma_session_sandbox/desktop/windows`, and the rules are those of the Mac's:

- **Files.** A session reads Windows, `Program Files` and OMA's own programs, and the folders of its agent that the broker lists. It writes only in those that the list
  says, and in a home and a temp folder that go with it. The person's other files are refused.
- **Network.** None, not even this computer's own. Two pipes lead to the session's gate, and so to the broker and its web proxy. A server in a session can be reached
  from that session only.
- **Programs.** All that a command starts is in its job object and ends with it. A session can't see or end programs outside.

**Commands are PowerShell 7**, which is in the app (`payload.json`: `shell`). Git's own Bash can't run in an AppContainer, and Windows' PowerShell 5.1 has no `&&`
and writes files in another encoding. The agent's prompt says so, and the error of a command that only Bash has names the one of PowerShell.

Good to know:

- **The drive `O:`** is OMA's folder, or another letter where `O:` is taken. PowerShell and Node look at every folder above the one they work in, and a session is refused
  `C:\Users`. The person sees the drive in Explorer while OMA runs.
- **Variables that the person set in Windows can be read** by agents' commands, as Windows lets every program of an AppContainer read `HKEY_CURRENT_USER`. So a key that
  was put there with `setx` is not safe from them. What OMA itself knows is not there.
- **Git and uv don't run on most versions of Windows.** Windows closes the device `NUL` to containers there, and both need it to start. Windows 11 build 26300
  (a preview) allows it, and there they work. The agent's prompt says which it is (`appcontainer.nul_is_open`). Python and Node get a `NUL` of the session's own
  (`session/nothing.py`). Other programs that write to `NUL` fail.
- **PowerShell and the session's files go with the agent** (`agent/desktop` in the payload), so they are in OMA's folder and not in the Store's package. Windows
  lets only the package's own programs run what is in there. The agent's programs run from OMA's folder, so they don't count as those
  (`inAgentCopy` in `src/main/payload.ts`).
- **Named pipes** of a container have to be below `\\.\pipe\LOCAL\`. Python gets that from `session/preload`, and OMA's package manager changes the name in `node.exe`
  (`rename_node_pipes` in `oma-agent/pm/packages.py`), which takes away the signature of that program.
- **Git**, where it runs, keeps the branches of new repositories in its newer way (`reftable`). To change one in the older way it looks at `C:\` itself. In a repository from elsewhere
  `git refs migrate --ref-format=reftable` is needed once. Hooks don't run, as they need Bash.
- **A skill's `.sh` script doesn't run.** That concerns the kits of `clip-make` and `screen-tutorial`, which also need the agents' browser.
- **The first session** after a new version takes 10 to 30 seconds more: Windows notes the rights to some 50,000 files.

To try it from the source: `tests/plugins/test_oma_desktop_windows.py` in `oma-agent`, with PowerShell 7 and Node on the computer.

## What is different from a Mac

| Part | On a Mac | On Windows |
| --- | --- | --- |
| Files | `~/Library/Application Support/OMA` | `%USERPROFILE%\.oma-desktop`. Not in `AppData`: Windows moves that folder for an app from the Store to a place with a long name, and a path may have only 260 letters |
| Private files | Mode `0600` | The access list of OMA's folder: only this person, the system and administrators (`helper/windows.ts`) |
| Stopping leftovers | `ps`, and a signal to what is proven to be OMA's | A job object around the helper: Windows ends all of it when the app is gone. Each part has a job of its own too |
| Asking a part to stop | A signal | An event (`OMA_STOP_EVENT`) for Python, and the end of its input for Node |
| The broker's address | A Unix socket, and the user behind it | A port of this computer with a random key, in a file that only this person can read |
| Locks | `flock` | `LockFileEx`, through `hermes_cli/oma_files.py` |
| Start at login | A login item | The Store's package has it in its manifest, off at first. The person turns it on in Windows' settings, and OMA's menu opens them |
| Menu bar | A template icon | The icon beside the clock |
| Version | As in `oma/versions.yaml` | The Store takes no version that starts with 0, so the package has one more in the first number: 0.3.1 is 1.3.1.0. OMA itself shows 0.3.1 |

When the person removes the app, their data stays in `%USERPROFILE%\.oma-desktop`. They can delete that folder.

## In the code

Everything here is behind a check for Windows, and Linux and macOS do what they did before.

| Where | What |
| --- | --- |
| `src/platform/windows.ts`, `helper/windows.ts` | The app's side, and what only a program with access to Windows' own functions can do |
| `oma-cli/src/{windows,file-access}.ts` | Jobs, stop events and the access list for the parts |
| `oma-agent/hermes_cli/{oma_files,oma_files_windows}.py` | Files relative to an open folder, locks and private files, under the names that `os` and `fcntl` have |
| `oma-agent/hermes_cli/oma_broker/local_socket.py` | The broker's port and key |
| `oma-agent/hermes_cli/oma_desktop/stop.py` | The stop event |
| `oma-agent/plugins/oma_session_sandbox/desktop/windows` | The sandbox of agents' commands |
| `oma-agent/terminal_backends/{powershell,sandbox_files}.py`, `oma-agent/tools/builtin/files/sandbox.py` | Commands in PowerShell, and the file tools without a shell |

Some of the agent's tests are for Unix only, such as those with file modes, signals or shell scripts, and fail on Windows.
