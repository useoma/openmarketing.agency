---
name: product-video
version: 2
description: >-
  Makes a finished Reel, Short, TikTok or 16:9 video of what a brand sells: a physical product, an app or files, or work
  done for people. Has the video types of each kind, what each needs and what is never shown, and the scripts every video
  uses: ready-made product scenes, licensed music, the voice, the finish with logo and words, and the check. It does not post.
humanize: false
---

# Product video (v2)

People see the real product, screen or work and learn one true thing about it. The steps, the scripts and the check are the same for everything a brand sells; what may be shown is not. So open the page of your kind first, and only that one.

| It shows | Open | What it protects |
|---|---|---|
| Something people can hold | [`references/kinds/physical.md`](references/kinds/physical.md) | The product looks exactly like its real photos |
| An app, files, templates, a course, a game | [`references/kinds/digital.md`](references/kinds/digital.md) | Every screen and file is the real one |
| Work done for people | [`references/kinds/service.md`](references/kinds/service.md) | No invented staff, customers or results |

Each page has the video types of its kind, the material they need, and what is never shown. One video never mixes two kinds.

**Take another function** for a whole task explained with a voice (`screen-tutorial`), a launch (`short-video` or `launch-film`), a long recording to cut into clips (`clip-make`), a drawn story with a character (`story-video`), or hands or a presenter that show a product (`ugc-video`).

## What makes the film
**A script that names a trend takes its idea and its look from the trend.** The types on a kind's page and their recipes only help to build it: none of them replaces the trend, its length or its main picture (`Looks like:` in the script).

1. **A trend of people, hands or places, or no trend at all, with a connected video tool and a budget that holds the film:** the tool makes the whole film, with the product in use ([Whole films](../../oma/oma-campaigns/plays/product-social/rules.md#whole-films)). **Ask for high quality:** take the best model that the budget and the plan hold, in 1080p or 720p ([The best model first](../../oma/oma-campaigns/references/generated-video.md#the-best-model-first)). Take the honesty rules, the music and the check from here. The logo, the words on screen and the last card [go on after filming](../../oma/oma-campaigns/references/generated-video.md#logo-words-and-card-go-on-in-the-finish).
2. **A trend of screens, files, cards or a drawing is made by us,** with `cinetic` or the scenes, also when a tool is connected ([What makes it](../../oma/oma-campaigns/plays/product-social/rules.md#what-makes-it)).
3. **Otherwise, a physical product has ready-made scenes:** [`references/scenes.md`](references/scenes.md). You choose scenes and write a few words; one command makes the film.
4. **Everything else, and a shot no scene can show,** is made with `cinetic`.

[Generated pictures and clips](../../oma/oma-campaigns/plays/product-social/rules.md#generated-pictures-and-clips) show the world around the product.

## Steps
Commands run in `terminal`, as `python3 -I <skill>/scripts/<script>`. `<skill>` is this skill's folder. The first run installs its tools once: give it a `timeout` of 600. For the scenes, follow the steps in `references/scenes.md` instead.

1. **Read the script** you were given: its type, its words and its pictures. No script: stop and say so. Keep its words, order and claims.
2. **Get the pictures,** as the page of your kind says.
3. **Make it** by "Making the video types" (`references/video-types.md` in `oma-campaigns`), in the part for the type's source: `assets`, `clips`, `2d` or `3d`. Load `cinetic` and `cinetic-studio`. Music only when the film [needs it](references/sound.md#does-it-need-music), and only a track that matches: fetch it with `social_video.py music "<mood words>"`, or from Cinetic's own list. Nothing is ever silent. Spoken lines go on with `lay_voice.py`, with `--no-music` when the film has none ([Making the voice](../../oma/oma-campaigns/references/video-types.md#making-the-voice)).
4. **Check it:** `check_video.py <video> --format reel|short|youtube --credits CREDITS.md --cover cover.jpg`. For a FAIL, change the film and make it again.
5. **Look at it** next to the original photos, files or clips: the frame sheets, the cover, and the `joins` and `closing` pictures, frame by frame ([looking at the joins](../../oma/oma-campaigns/references/video-types.md#looking-at-the-joins)).
6. **Hand over** `video.mp4`, `cover.jpg`, `CREDITS.md`, the frame sheets and the path of every original file the video shows. If `CREDITS.md` names a line for the caption, pass it on word for word.

## The scripts
Every video uses them, whichever function or tool made it.

| Script | What it does |
|---|---|
| `social_video.py` | `photos` and `clips` show all the brand's material in one picture; `music` finds a licensed track; `check`, `draft` and `make` turn a storyboard into a film |
| `brand_refs.py` | Puts the product photos on one sheet for a tool that takes a single first picture |
| `mark_ai.py` | The last step for a film with realistic AI-made pictures or an AI-made person: a mark in the file that Instagram reads |
| `lay_voice.py` | Lays the spoken lines over a film that has its music |
| `finish_film.py` | Puts the words, the logo and the last card on a film from a video tool |
| `check_video.py` | The final check. With `--looks <folder>` it also writes the joins and the closing, frame by frame, and each scene in full size |

[`references/sound.md`](references/sound.md) tells which music fits and what credits need.

## Never
- A made-up customer, review, comment, rating, number or result. A review is used word for word. It and a customer's work need their source and the customer's yes.
- The same type twice in a row on a channel, or the same track in two videos in a row.
- A Short or a TikTok that is the Reel again.
