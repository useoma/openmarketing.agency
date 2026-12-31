# The Mac app as one DMG

This folder puts OMA for the Mac together: the app from `oma-desktop`, and beside it everything that OMA needs on a Mac that never
had developer tools. No Docker, Homebrew, Node, Python, Git or Command Line Tools. For Apple silicon, macOS 13.5 or later.

## Build it

On a Mac with Apple silicon, with Node 22 or later, Bun, Python 3.12 or later, Git and about 20 GB of free space:

```sh
cd oma-desktop/packaging && npm ci
npm run build -- --source <branch, tag or commit>
```

`--source` is the one setting: the revision that the whole app is made from, the agent, the Console and the app itself. Without it, it is
`HEAD`. The result is `build/dist/Open-Marketing-Agency-<version>-arm64.dmg`, and the command prints its size and checksum. The version comes from
`oma/versions.yaml` of that revision.

The build works in its own copy of the source (`build/source`), so nothing in your folder changes, and only what is committed gets
into the app. This folder itself decides what is in the app, so the build stops when it isn't the same as in `--source`, or has changes that
aren't committed. A second build skips what didn't change. `--until <step>` stops after one: `source`, `agent`, `console`, `app`,
`payload` or `dmg`.

**A test build.** The installed app gets its keys from OMA's server only. Until that server exists, a build for your own Mac can read them
from a file instead:

```sh
npm run build -- --source <...> --test-keys ~/.config/<folder>/<file>.json
```

The file is in your home folder and nobody else can read it (`chmod 600`). What must be in it is in `oma-desktop/README.md`. The result ends
with `-test.dmg`. It has the file's place in it and no keys, so on another Mac it only shows its error page.

Then prove it:

```sh
npm run check            # every part starts on a Mac without developer tools, and all of OMA without a network
npm run check:render     # a real short video with OMA's film kit, in a real session of an agent
npm run check:dmg        # opens the DMG of the last build, checks every signature, starts OMA from it, renders in it too
npm test                 # the scripts themselves
```

`check:dmg` shows nothing on the screen. Two more ways to run it, after `npm run check:dmg --`: with `--downloaded` the app is like one from a
browser that a person allowed, and with `--window` the app itself starts, so its window opens.

| File | What it decides |
| --- | --- |
| `product.json` | The app's name as macOS shows it, its id, the lowest macOS |
| `pins.json` | What the build downloads into the app, with checksums |
| `first-start.json` | What the app downloads at its first start, with checksums |
| `src/payload.mjs` | What is in the app |
| `src/first-start.mjs` | What the app does with it at each start |

## What is in the app, and what is not

**In the app** (2.3 GB on the disk, about 745 MB as a DMG):

| What | Size | Why it is in the app |
| --- | --- | --- |
| The agent with its own Python, Node, FFmpeg, ripgrep, uv and GitHub CLI | 1,520 MB | OMA does nothing without them, and a clean Mac has none of them |
| The app's window (Electron) | 252 MB | It is the app |
| The server of the agents' browser | 95 MB | Its npm packages have parts for this Mac, which the build picks and checks |
| The Console | 90 MB | It is what the person sees |
| The helper that starts and stops everything | 86 MB | It is the app's own code, with Bun in it |
| FFprobe | 64 MB | Every video kit measures with it, and the agent's FFmpeg comes without it |
| Git | 20 MB | A clean Mac has only a stand-in, which asks to install Apple's developer tools |
| The command sandbox, certificates, session files, licenses | 12 MB | No command may run without the sandbox |

**Downloaded at the first start:**

| What | Size | Why it isn't in the app |
| --- | --- | --- |
| Chromium without a window, for renders and for the agents' browser code | 105 MB | It is Google's Chrome for Testing, under Google's terms, so it comes from Google |
| Camoufox, the agents' own browser | 313 MB | It has fonts of Microsoft and Apple in it, which we may not pass on. It would also make the DMG much larger |
| uBlock Origin, Camoufox's ad blocker | 5 MB | The browser part gets it, with a checksum of its own. OMA works without it |
| The agent's five standard plugins, its browser tools among them | 3 MB | The agent gets them from GitHub with Git, in the background, as on a server |

Each browser is checked before it is used, a lost download goes on where it stopped, and later starts don't download them again. The first campaign that
makes a video also gets that kit's own packages from npm (for the film kit: 151 packages, 262 MB, 10 seconds here), as on a server. That
needs no developer tools.

**Git:** agents' commands get the app's own. The agent never starts Apple's stand-in, which would ask to install the developer tools: it first
asks macOS if they are there. `npm run check` proves that with macOS's own log.

**Left out on purpose:** the full Chromium (its window can't run in the command sandbox, and nothing else uses it), computer use (off with the
sandbox on), local models, Node's header files, Git's large-file add-on and sign-in window, other systems' programs, and OMA's own CAPTCHA
solver: 350 MB, and its libraries need macOS 14 and 15. When a CAPTCHA stops an agent, it asks the person to solve it.

**Nothing writes into the app.** The agent and the Console write beside their programs, so the app copies those two into its data
folder first. On a Mac's disk such a copy takes no space of its own.

### The lowest macOS

macOS 13.5, because of Node 26. `build/programs.tsv` lists every program in the app with its processor, lowest macOS and signature, and the
build stops when one doesn't fit. These are the exceptions. All belong to voice input, which the app doesn't have:

| Python package | Needs |
| --- | --- |
| `av`, `onnxruntime` | macOS 14 |
| `pyopen_wakeword` | macOS 15.2 |
| `pvporcupine` | an Intel processor |

## What a person sees when they open it

The app has no signature of a company yet. It only has a signature that Apple silicon asks for (ad hoc), so macOS warns about it.

**On macOS 15 and later**

1. Open the downloaded file, and drag Open Marketing Agency onto the Applications folder. The copy takes about half a minute.
2. Open it from Applications. After "Verifying", macOS says: *"Open Marketing Agency" Not Opened. Apple could not verify "Open Marketing
   Agency" is free of malware that may harm your Mac or compromise your privacy.* Click **Done**. The large blue button is "Move to Trash",
   which deletes the app.
3. Open the Apple menu › **System Settings** › **Privacy & Security**, and scroll down to **Security**.
4. Beside the line about Open Marketing Agency, click **Open Anyway**. The button is there for about an hour after step 2.
5. Click **Open Anyway** once more, and type the Mac's password. The app opens, now and every time after.

**On macOS 13 and 14**

1. Open the downloaded file, and drag Open Marketing Agency onto the Applications folder.
2. In the Finder, open **Applications**. Hold the **Control** key and click Open Marketing Agency, and choose **Open** in the menu. (Not from Launchpad.)
3. Click **Open** in the window that asks if you are sure. The app opens, now and every time after.

If someone opened it with a double-click first, macOS only says that it can't check the app. Click **Cancel** or **Done**, and do step 2.

**Seen here**, on macOS 26.7, with a copy of the DMG that had the mark of a browser download:

- The DMG opens without a warning. The mark goes on to the app and to every program in it.
- The window of step 2, with these words, two buttons and the app's name of that day, OMA. OMA does nothing until it is allowed.
- With the mark that macOS sets after "Open Anyway" (set by hand, on the app of a test copy only), every program in the app starts, and none
  asks again.
- The app's own copies of the agent and the Console come without the mark, so they start too. That depends on how they are copied: Node's
  `cp` leaves the mark out, but `cpSync` keeps it, and then macOS ends every program in the copy. `npm run check:dmg -- --downloaded` checks it
  with the app's own code.

**From Apple's documentation, not tried**, because it changes the security settings of the Mac: steps 3 to 5
([macOS 15 and later](https://support.apple.com/guide/mac-help/open-a-mac-app-from-an-unknown-developer-mh40616/mac)), and all of
macOS 13 and 14 ([macOS 14](https://support.apple.com/guide/mac-help/open-a-mac-app-from-an-unidentified-developer-mh40616/14.0/mac/14.0)).
Since macOS 15, the Control key no longer helps ([Apple's news](https://developer.apple.com/news/?id=saqachfa)).

## Before the first public download

Git and FFmpeg have the GPL. Whoever gives the app to others also has to offer the source of exactly these versions. The links in
`NOTICES.md` lead to it; to be safe, put both source archives beside the DMG.

## For a signature later

The owner has to supply:

- the company's name, as it goes into `product.json`;
- a paid Apple Developer Program membership of that company;
- a "Developer ID Application" certificate from it, with its private key;
- for Apple's check of the finished app (notarization): an App Store Connect API key with its key id and issuer id;
- an app icon of 1024 × 1024 pixels. The largest one in this repository has 192, so the app has Electron's for now.

This folder is ready for it: the name is in one place, the programs are normal files in the app (nothing is packed inside another archive),
`build/programs.tsv` lists each one that needs a signature, and nothing writes into the app. Then the payload's programs have to be signed
too (now they keep the signatures of their makers; the build signs only those again that name a folder of its computer, and lists them),
with the hardened runtime and the rights that Node, Python and Bun need for code they make while they run.

## What this can't prove here

- A start on a real, clean Mac, and on macOS 13, 14 and 15: the checks hide this Mac's developer tools instead.
- How it feels on a slow connection or a full disk.
- The app with its window, unless you run `check:dmg` with `--window`. Without it, the check starts OMA through the app's helper.

On a Mac with an M5 and a fast connection, the first start took 74 and 82 seconds with its downloads, and 49 to 65 seconds with the browsers
there already. About 11 of those are for the copies. After it, the app has 2.3 GB on the disk and its data folder 2.9 GB. A large part of the
data folder is the copies, which share their space with the app.
