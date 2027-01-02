---
name: story-video
version: 6
description: >-
  Makes a short story film (vertical, up to 60 s) with one to three characters, a problem, a turn and an
  ending, by a video tool or drawn in code, in which the brand's product or service helps. It does not post.
humanize: false
---

# Story video (v6)

A small film with somebody in it. They want something, it goes wrong, the product or service helps, and the ending makes people smile.

## Who draws it
**A connected video tool, when the budget holds the film.** It makes the whole story in one job ([The whole film in one job](../../oma/oma-campaigns/references/generated-video.md#the-whole-film-in-one-job)), so a character keeps its face and the movement is real animation. **Ask for high quality:** take the best model that the budget and the plan hold, in 1080p or 720p ([The best model first](../../oma/oma-campaigns/references/generated-video.md#the-best-model-first)). Otherwise the film is drawn in code from shapes.

| | The video tool | Drawn in code |
|---|---|---|
| Steps below | 1 and 2, the four here, then 8 and 9 | All |
| Length | As the story needs, up to 60 seconds ([how long](../../oma/oma-campaigns/references/generated-video.md#how-long)) | 12 to 60 seconds, as the story needs |
| Look | One style, said once in the prompt: soft 3D animation, stop motion, paper, or live action with made-up people | Flat shapes |

1. **One sheet for the characters:** the writer makes one picture of each character, from the front, whole, on a plain ground, and looks at it. These pictures and 1 to 4 real photos of the product are the references.
2. **One prompt for the whole story,** shot by shot, with the beats of the script: the style, the characters and the place once at the start, then what happens in each shot, and what the face shows. The turn gets the longest shot, large and in the picture: what helps is opened, put on or handed over, and doesn't just appear after a cut. The storyteller, the music and the last shot are in it too ([The prompt is the whole script](../../oma/oma-campaigns/references/generated-video.md#the-prompt-is-the-whole-script)). In an animated film the characters don't speak: only the storyteller does. In live action people say a few short lines themselves, and the prompt can be [a story in plain sentences](../../oma/oma-campaigns/references/generated-video.md#two-ways-to-ask-for-it). The video maker sends it.
3. **The check, shot by shot,** from the picture sheet: the same characters from start to end, hands and faces whole, the product as in the photos and in no pose, length or side that they don't show, and no letters or logos from the tool. The transcript matches the lines. A wrong shot is cut out or made once more.
4. **The finish** is one command, `finish_film.py` ([how](../../oma/oma-campaigns/references/generated-video.md#checking-and-finishing-it)): it lays on the small logo and the last card, and keeps the tool's own sound. Then come the words on screen, and the check of the [first two seconds](../../oma/oma-campaigns/references/generated-video.md#the-first-two-seconds). The tool draws [none of the three](../../oma/oma-campaigns/references/generated-video.md#logo-words-and-card-go-on-in-the-finish). The real photo or screen before the ending: ask for the product from its photos in that shot. Must a real screen or clip go in full frame, or did the tool's voice fail: make a small Cinetic film with step 3, without `rig.tsx`, with the tool's film as `<Footage>`, the words, `<Music>` and the last line. `lay_voice.py` then lays the lines over `out/main.mp4` and writes `video.mp4` ([Making the voice](../../oma/oma-campaigns/references/video-types.md#making-the-voice)). It takes the place of `voice.py`, which is for drawn mouths. Both ways end with the check and `CREDITS.md` of step 8, and step 9.

## When to use it
- The product solves a problem that everybody knows, and you can tell it in two sentences.
- The problem is easier to feel than to explain: waiting, forgetting, losing something, a mess.
- The brand has a mascot, or a thing that could have a face.

**Take something else when:**

| You want | Use |
|---|---|
| To show how something works, with facts and a voice | `motion-explainer` |
| One small joke or one drawn scene in 10 to 20 seconds | The types `story` (digital), `story-2d` (physical) and `guide-2d` (service) of `product-video` |
| To show how the product looks, or that it really works | A type made from photos or clips |
| Serious news, an apology, health, legal or money matters | No story film |

## The four story shapes
Never the same shape twice in a row on a channel.

| Shape | What happens | What the product does | Needs | Not for |
|---|---|---|---|---|
| `rescue` | Somebody has a problem, tries, fails, and help comes | It is the help, at the turn | A problem the product really solves, and one try that fails first | A problem that you have to explain |
| `helper` | A small or odd character does what the big ones can't | It is the character, or the tool in its hand | A mascot, or a product with a clear shape | A product that is only a screen |
| `bad-day` | Three things go wrong, each worse than the last, then one goes right | It turns the last one round | Three mishaps that people know, all from the same cause | A brand that would seem to laugh at its customers |
| `before` | How people did it before the product existed, then now | It ends the old way | An old way that is true, funny and long | Mocking another brand, or invented history |

How to write each: [references/story.md](references/story.md). A finished one: [references/example.md](references/example.md). A recipe is a start, not a template: change its characters, places, words and order.

## Limits
- **Size and length:** 1080 × 1920, 12 to 60 seconds, as long as the story needs. 12 to 20 hold one small joke, 20 to 30 a mishap and its turn, a minute also a second try or a second mishap. The check refuses a Reel or Short over 60.
- **Characters:** one to three. Two is best: one who wants something, one who reacts.
- **Scenes:** 5 to 8, and up to 14 in a film over 30 seconds. A scene is one place or one view. The place changes at least every 2 scenes. A scene has one beat of the script.
- **No real person**, and nobody who looks like one. A character is never called a customer, and the story is never shown as a real case or a real result.
- **The product is true.** It has the shape, colours and parts of the real photos, and does only what the facts say.
- **The real thing is in the film once, before the ending:** the real photo of the product, the real screen, or a real picture of the work. A drawn phone or computer shows only light. The real screen comes in the next scene, large.
- Drawn in code, it counts as a `2d` video and as a `cinetic` video in the play's limits.

## Steps
In the `product-social` play, the writer does steps 1 and 2 and the video maker does the rest. Without a finished script the video maker stops and says so.

1. **The story in two sentences.** Sentence one: who wants what, and what is in the way. Sentence two: what changes, and how it ends. Read them aloud. When nobody would smile, nod or worry, take another story.
2. **The script,** in the play's format ([the script](../../oma/oma-campaigns/plays/product-social/rules.md#1-the-script)), with the name of the shape where the video type goes. Beat 1 has 5 words or fewer, each line 34 characters or fewer, and each beat names its picture. The film must make sense without sound.
3. **The project.** Load `cinetic` and `cinetic-studio`. In your scratch folder run `node <cinetic>/kit/scripts/new-film.mjs film --name "<brand>"`. Copy `kit/rig.tsx` of this skill to `film/src/films/main/`. The film is vertical: add `width: 1080, height: 1920` to `main` in `src/films.ts`. Put the real photo or capture in `public/img/`. When this skill and `cinetic` say different things, follow [What to take from Cinetic](#what-to-take-from-cinetic).
4. **The character sheet.** Draw every character and prop once, as in [references/characters.md](references/characters.md), and look at the sheet with `vision_analyze` before anything moves. Two rounds at most. When the sheet still does not pass, make the characters simpler: a thing with a face instead of a person.
5. **The scenes.** Build all scenes without fine movement, then look at one still for each, together: `node scripts/frames.mjs sheet --grid 4 --frames <up to 16 frames>`. Correct places, sizes and words now. This is the cheapest moment.
6. **The voice:** [below](#the-voice).
7. **The animation.** Work scene by scene, by the [rules for movement](#movement). Then make a half-size preview (`node scripts/frames.mjs render`) and look at it in strips and at every join.
8. **The final and the checks.** `CINETIC_CONCURRENCY=2 node scripts/frames.mjs final` writes `out/main.mp4`. Two finals at most.
   - Copy it to `video.mp4`, and write `CREDITS.md` with `node scripts/sfx.mjs credits`. Take the cover from the film, at a second with a large face and short words: `ffmpeg -v error -y -ss <second> -i video.mp4 -frames:v 1 -q:v 2 cover.jpg`.
   - `check_video.py video.mp4 --format reel|short --credits CREDITS.md --cover cover.jpg`, in the scripts of `product-video`. For a FAIL, change the film.
   - With a voice in a film drawn in code: `python3 -I <this skill>/scripts/voice.py check video.mp4 <film folder>`. It fails a line that the music or an effect covers.
   - Make the frame sheets, and the joins and the closing with `check_video.py video.mp4 --looks <folder>`. Look at every row and every `full-*.jpg` ([looking at the joins](../../oma/oma-campaigns/references/video-types.md#looking-at-the-joins)). Wrong letters or a logo that is hard to see: [fix it, it is free](../../oma/oma-campaigns/references/video-types.md#words-and-logo-are-always-fixed).
   - Watch it as a stranger, on the frame sheets without the script: who is it about, what do they want, what helped? When one answer is missing, change the pictures, not the words.
9. **Hand over** `video.mp4`, `cover.jpg`, `CREDITS.md`, the character sheet, the frame sheets, `joins-*.jpg`, `full-*.jpg`, `closing.jpg` and the path of every original file the film shows. This function does not post.

## Movement
- **Eyes first.** The character looks, then moves, then the words come.
- **Before, during, after.** A small move the other way, the move, then it goes a little too far and settles. The body bends or squashes; it never only slides.
- **Something always lives.** Breath, sway and blinks have their own rhythms (`idle` and `blink` in the rig). Another `seed` for each character.
- **The camera has a reason.** Close for a feeling, wide for a problem, a move to follow somebody. A face is whole in the frame or out of it, never cut through an eye.
- **A character stays one object across a cut.** When it goes to the next place, it goes there on screen.
- **Each join has its own way in,** taken from the story: a thought grows into the dream, a light fills the frame. The next scene already stands still inside the opening when it starts to grow.
- **What stands together moves together.** Floor, table, feet and shadows are on one layer. Draw each place larger than the frame, so that no camera move shows its edge.
- **A change that people must see gets its own second** without new words.

## The voice
**Every story has a storyteller.** Leave the voice out only for a reason that stands on the card ([when nobody speaks](../../oma/oma-campaigns/references/video-types.md#about-something-told-by-a-voice)).

- **It says the words on screen, and nothing else.** One storyteller, and one voice for each character who speaks. Never the voice of a real person.
- It is made on this computer, free, with the kit of `screen-tutorial`: `bash <screen-tutorial>/scripts/setup.sh saves/tutorial-kit`, once, in the video maker's own folder. All voices of the campaign come from this one kit. No such skill, or a line that starts with `MISSING`: make the film without a voice and say so on the card.
- Write `voice/<id>/script.json` in that kit. A name that is read wrong gets its sound in `say`:
  ```json
  { "voice": "bf_emma", "speed": 0.95, "say": { "Sipling": "Sip-ling" }, "lines": [
    { "id": "okay", "text": "Basil is not okay.", "at": 0.35 },
    { "id": "fine", "text": "I'm fine.", "voice": "bm_lewis", "who": "gus", "at": 9.9 } ] }
  ```
  `at` is the second in the film where the line starts. `who` is the character whose mouth moves.
- From the kit folder: `node voice.mjs voice/<id>/script.json voice/<id>`. Then `python3 -I <this skill>/scripts/voice.py lay <kit>/voice/<id>/script.json <kit>/voice/<id> <film folder>`. It cuts the silence, makes all lines equally loud and writes the mouth shapes to `voice.json`. It prints where each line ends: a scene lasts at least half a second longer than its line. After a change of `at`, run only `lay` again.
- In the film: `<Voice>` plays the lines, `mouthOf(voice, 'gus', frame)` moves the mouth, `<Bed>` lowers the music while somebody talks.
- You can't hear it: check it with the transcript ([Making the voice](../../oma/oma-campaigns/references/video-types.md#making-the-voice)). Write on the card that the voice is made by a computer.

## Sound
- **Licensed music always,** never silence: `node scripts/sfx.mjs shortlist --mood "playful light"`, then `music <id> --as bed`. Not one of the last three tracks.
- Without a voice use the kit's `<Music>`. With a voice use `<Bed>` from the rig: start with `volume` 0.2 and `under` 0.05, then let `voice.py check` decide.
- 3 to 5 quiet effects, on things that people see happen. None on the ending.

## What to take from Cinetic
**Keep** its commands, its engine, `<Words>`, its curves and springs (`settle`, `follow`, `springAt`, `mix`), its sound rules, and "a frame is a function of its number".

**Leave out** what it says about launch films: a real interface in the first seconds, the brief and concept steps, the count of library pieces, the ban on green or purple, the 20 points, the logo ending, and `frames.mjs check`. The colours come from the brand. The last check is always `check_video.py`.

- `<Words>` never breaks a line. Put `\n` in the text when it is wider than the frame.
- `<Push>` is built for landscape films. Move the two scenes yourself.

## Never
- Separate generated clips of one character, each from words alone: the next one has another face. One job, or the same sheet as a reference in both.
- A real person, a famous character, or a mascot that looks like another brand's.
- A made-up screen, customer, review, number or result.
- A product that is prettier, larger or cleverer in the drawing than in the photo.
- A joke about people who do it wrong.

## Failure modes
- A list of features with a face on it. Nobody wants anything, so nobody watches.
- The product comes in the first scene, and there is no story left.
- Two characters who stand and talk while the background stays.
- Sad brows that point the wrong way: the character looks angry. Look at the sheet.
- The ending is the logo, and the last line could belong to any brand.
- The words tell the story, and the pictures only stand beside them.

## Source and licence
The method (storyboard, one sheet for each character, acted scenes, a mouth that follows the loudness, picture and sound checks) and parts of `kit/rig.tsx` and `scripts/voice.py` come from [lubomier/explainer-video-skill](https://github.com/lubomier/explainer-video-skill) (MIT, `LICENSE.txt`). OMA rewrote them for Cinetic's engine and draws the characters in code instead of generating them. The local voice is Kokoro-82M (Apache-2.0). Add it to `CREDITS.md` when the film has a voice.
