# OMA Desktop

OMA as a normal app: download, open, use. It runs the Console and the agents on this computer, without Docker and
without the `oma` CLI. The Docker install is separate and unchanged; both can run on one computer.

Status: runs from this repository on Linux. Installers, macOS, Windows, the tray and the publishing browser follow.

## Run it from the repository

You need Node 22.18 or newer and an agent archive for this computer. Building the archive takes a few minutes and
about 10 GB of disk space.

```bash
oma/build-native-agent.sh --local-candidate 0.3.1 /tmp/oma-agent
cd oma-desktop
npm ci
npm run collect -- /tmp/oma-agent/oma-agent-v0.3.1-linux-amd64-local.tar.gz
npm start
```

`--local-candidate` also takes uncommitted changes in `oma-agent/`. Without it the build needs them committed, and the
file name has no `-local`.

`npm run collect` without an archive rebuilds only the Console. `OMA_DESKTOP_DATA=<folder>` uses another data folder,
for example for a clean first launch.

## How it works

`app/main.ts` starts everything in this order: the agent's setup, then its three services and the Console together,
then the owner's sign-in, then the window.

| File | What it does |
|---|---|
| `app/runtime/agent.ts` | Sets up and starts the agent the way `oma-cli/src/native-agent.ts` does, without the sandbox and the app manager. Keep the two alike. |
| `app/runtime/console.ts` | Runs the Console's server on the Node inside Electron, with the settings of `oma-cli/src/native-compose.ts`. |
| `app/runtime/ports.ts` | Picks the local ports once and keeps them: connected tools remember the Console's address. |
| `app/runtime/processes.ts` | Restarts a service that stops, up to three times, and ends everything on quit. |
| `app/session.ts` | Creates the account from an email and signs in with a password kept in the system's keychain. |
| `app/links.ts` | OMA's pages open in the app, other sites in the owner's browser. |

- **Data** is in the app's own folder (`~/.config/OMA` on Linux), never inside the app: `agent/`, `console/`,
  `static/`, `keys/`, `logs/`.
- **Agents run with the owner's permissions.** There is no container around them, and the welcome screen says so.
- **Quitting ends everything.** The agent starts campaign workers in sessions of their own, so the app finds them by the
  data folder in their environment, also after a crash.
- **The Console keeps its sign-in.** Other programs and websites on the computer can reach its port. Web registration is
  off; the app creates the account with the Console's host-only command.

## Check a change

```bash
npm run typecheck && npm test
```
