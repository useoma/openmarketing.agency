# OMA for the desktop

OMA as an app on a person's own computer: the same agents and Console as the server version, without Docker, a server or a
terminal. For Macs with Apple silicon, and for Windows, where some parts are still missing: [WINDOWS.md](WINDOWS.md).

```
OMA.app (Electron)            window, menu bar, power, keys, one copy at a time
   │  stdin/stdout, one JSON object for each line
oma-helper (Bun, compiled)    oma-cli's own modules: prepares, starts, watches and stops the parts below
   ├─ broker                  decides what an agent's command may touch
   ├─ gateway                 the agents
   ├─ dashboard, workspace    their boards and files
   ├─ browser                 the agents' own browser, without Docker (`browser/`)
   ├─ limits                  heavy work, such as renders, one at a time (`hermes_cli.oma_desktop`)
   ├─ Console                 what the window shows, http://127.0.0.1:<port>
   └─ host service            answers "no apps, no domains" where a server would manage them
```

The app and the helper run the code of `oma-agent`, `oma-console` and `oma-cli` as a server does, and give it the settings a server gives it. One
option in `oma-cli/src/native-agent.ts` is only for this app: `environment`, more settings for every command of the agent.

| Folder | What |
| --- | --- |
| `src/main` | The app: `engine.ts` keeps the helper running, `owner.ts` makes the account and signs in, `window.ts`, `power.ts`, `tasks.ts` |
| `src/platform` | Everything that differs between a Mac and Windows |
| `src/shared` | Used by the app and the helper: folders, files, ports, the Console's settings |
| `src/pages` | The app's own two pages: starting, and "OMA couldn't start" |
| `helper` | The helper. It imports `oma-cli/src/{native-agent,foreground-supervisor,sandbox-runtime,host-app-manager,product-analytics}.ts` |

## Start it from the source

You need Node 22, Bun, an unpacked agent bundle (`oma/build-native-agent.sh`) and a built Console. The Console is built with
`OMA_DESKTOP=1`, so its loading screens fit too:

```sh
(cd oma-cli && bun install --frozen-lockfile)
(cd oma-console && npm ci && OMA_DESKTOP=1 npm run build && npx tsc --project tsconfig.owner-bootstrap.json --outDir .owner-bootstrap)
cd oma-desktop && npm ci && node node_modules/electron/install.js
npm run build && npm run helper
npm run stage -- --agent <unpacked bundle> --console ../oma-console
OMA_DESKTOP_DIR=/private/tmp/oma-dev OMA_DESKTOP_DEV_SETTINGS=<private JSON file> npm start
```

OMA copies the agent and the Console once for each build of them. After a change of something else in them, such as only
`.owner-bootstrap`, start with a new `OMA_DESKTOP_DIR`, or the old copy runs.

`npm test` runs the unit tests. `npm run test:app` starts the real app with made-up keys in its own folder, ends a part, the helper and
the app as a crash does, and checks that no process is left.

These variables work only from the source. The installed app takes nothing from its environment; a test of it starts it with
`--oma-data-dir=<folder>`:

| Variable | |
| --- | --- |
| `OMA_DESKTOP_DIR` | Where OMA keeps its files. By default `~/Library/Application Support/OMA`, and on Windows `%USERPROFILE%\.oma-desktop` |
| `OMA_DESKTOP_PAYLOAD` | A payload in place of `resources/` |
| `OMA_DESKTOP_KEY_SERVER` | A key server in place of `keyServer` in `package.json` |
| `OMA_DESKTOP_DEV_SETTINGS` | A file with keys, which nobody else on the computer may read (`chmod 600`) |

## What the app looks for beside it

`Contents/Resources/payload` in the installed app, `resources/` from the source. `payload.json` says where things are, relative to itself:
`agent`, `console` and `node`, and when the build added them:

| In `payload.json` | |
| --- | --- |
| `path` | A folder of tools, first in every part's `PATH` |
| `sandboxRuntime`, `ca` | The sandbox of agents' commands, and its certificates |
| `shell` | On Windows, in place of `sandboxRuntime`: PowerShell 7, which agents' commands run in |
| `sessionFiles`, `tools` | What a session of an agent finds, and folders with more programs for it |
| `browser`, `camofox` | The starter of the agents' browser, and its server |

The helper is `helper/oma-helper`. With `start/first-start.mjs`, the app runs its `prepare()` before each start, shows its progress, and gives
the settings it returns to every part; they win over those from `payload.json`.

The browser and the limits are optional: without their files OMA starts without them, and `oma-app.log` has one line about each. The
agents get the browser's address and key before they start, and again only when one of them or the version has changed.

The agent and the Console are copied into OMA's own folder first, because they write beside their programs, and a signed app must
not change. On a Mac's disk such a copy takes no space of its own. After an update the old copies go once the new version runs. A copy
of the agent stays while the agent's data still names it, as on a server.

Without `sandboxRuntime`, or `shell` on Windows, agents can think and write, but none of their commands runs. They never run outside the sandbox.

## Keys

OMA needs a key for an AI model and one for Composio. Without a key server (`keyServer` in `package.json` is empty) the app works as on a
server: the Console opens at "Set up your agents", asks for both, and tries them. Onboarding opens only after they work. The person can
change them later in Settings.

With a key server people never see that question. At the first start the app asks it for the keys once:

```
POST <keyServer>/v1/desktop/installations
Authorization: Bearer <a random secret of this installation, 64 hexadecimal characters>
{"installationId": "<UUID>", "appVersion": "1.0.0", "platform": "darwin", "arch": "arm64"}
```

`200` has the JSON object that OMA Cloud sends to a new machine with `oma configure-agents` (`docs/hosting-controller.md`), up to 4 KB:

```json
{"provider": "…", "modelId": "…", "baseUrl": "https://…", "modelKey": "…", "composioUrl": "https://…", "composioKey": "…", "hostKeys": true}
```

**This server doesn't exist yet.** It has to keep the first secret it sees for an installation and refuse another one, give each installation
keys of its own with a spending limit, and answer the same request again with the same keys, because the first answer can get
lost. When an installation loses its secret, for example because the person didn't let a new version use the Keychain, it makes a new
secret and a new `installationId` together. The server then sees one more installation that it doesn't know, never the old one with
another secret, and can't tell it from a new computer. The app asks again only when its agents have no keys yet. The request proves only that it is the same installation as before, not who the person is. Who may get keys, for example
after a sign-in or a payment, is still to be decided.

The app hands those keys to the agents and keeps no copy. When the server can't be reached, for example because the Wi-Fi isn't up yet
after a login, or answers 408, 425, 429 or 5xx, the app asks three more times, after 1, 5 and 15 seconds. Then, and at once after any
other answer without keys, it shows "OMA couldn't start" with "Try again", never an empty OMA.

## Usage data

Settings -> Privacy decides whether OMA sends anonymous usage data. The choice is in `.oma/analytics.json`, as on a server, and the
Console and the agents follow it. On a server it is on from the start, and the terminal says so. The app has no such notice, so
here it is off until the person turns it on (`helper/analytics.ts`).

The OMA team's own starts don't count as somebody's use: usage data from a start of the source says `development`, and from a test build
`testing`. The app marks the data folder at each such start, and the mark stays there.

## The account

The computer's login says who the person is. So the app makes the Console's only account by itself, with a random
password that it doesn't keep, and signs the window in at each start. For that it reads the one owner in the Console's data and makes
the session as the Console's own sign-in does. So the owner may change the email and the password: the app never needs them, and never
sets them back. A new password ends every connection that the owner made to OMA, so that is only the owner's to do.

The installation's secret (see Keys) is in the system's key store (Electron `safeStorage`). The app needs it only until the agents have
their keys, so later starts don't ask the key store. When the key store doesn't give the secret back, the app makes a new installation and
asks the key store to keep that one. If it refuses that too, the secret is kept in `.oma/desktop/owner.json`, which only this user can
read, like the agents' own keys. So after "Deny" the app asks at most once more, and never again at a later start.

## Stopping

Quit stops every part and then looks for what is left, such as a render of an agent. `src/platform/processes.ts` has the rule for
that: a signal goes only to a process that is proven to be OMA's own at that moment, by the mark of exactly this folder in its environment, its
program in this folder, or the sandbox's note of a command with the same start time. The helper's own last look takes only its own run:
a note counts there only when its `run` is the mark of that run. Whatever is unclear keeps running.
When the mark or the folder also
matches another app, or most of the account's processes match, the proof must be wrong and none gets a signal. A note counts only when its
process started in the very second it says and isn't an app. Change it only together with its tests.

When the app itself is gone, the helper sees its input end and stops everything. If the helper is gone too, the next start of the app stops
what is left before it chooses its ports, so OMA keeps its address.

## Signature

The app also runs with an ad-hoc signature, without a company's certificate. The identity of such an app is its own hash, so macOS
takes each new version for another app. Expect two effects after an update: macOS may ask whether OMA may use what it
saved in the Keychain (OMA goes on after either answer), and "Start OMA when I log in" may have to be turned on again. Neither has been tried with an installed app yet.
