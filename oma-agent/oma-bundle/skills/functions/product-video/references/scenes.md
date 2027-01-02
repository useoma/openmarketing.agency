# The scenes for physical products

Ready-made full-screen scenes for a film without a video tool. You choose the scenes and the words. The program does the rest: sets, light, motion, cut-outs, music, effects, cuts on
the beat, loudness, cover, credits and checks. You write no code and no coordinates.

An ad, Reel or Short is 10 to 60 seconds, as long as the story needs, in 9:16; a YouTube video is 30 to 180 seconds in 16:9. The product needs photos in the brand record.

## Steps

Commands run in `terminal`. `<skill>` is this skill's folder, `<brand>` the brand record's folder (the one with
`config.yaml`), `OUT` your output folder. The first run installs its tools once: give it a
`timeout` of 600.

1. **See the photos.** `python3 -I <skill>/scripts/social_video.py photos <brand> --out OUT/photos.jpg`, then open the
   picture with `vision_analyze`. The list says what each photo can do. Use only these names.
   When the script names generated pictures, add `--generated <folder>`: they are in the list too.
2. **Read the script** you were given. If there is none, write the message first: one idea, only facts from the brand
   record. Turn each beat into one scene. Keep the script's words and order; where they are too long for a scene,
   shorten them without changing what they claim.
3. **Write `OUT/storyboard.json`** (example below) and check it: `... social_video.py check OUT/storyboard.json`. Fix every
   line it prints and check again.
4. **Look before you render.** `... social_video.py draft OUT/storyboard.json OUT` writes `OUT/draft.jpg`: every scene at two
   moments. Open it with `vision_analyze`. Does each picture show what its words say? Is the right product in it?
5. **Make it.** `... social_video.py make OUT/storyboard.json OUT` takes 1 to 5 minutes (give it a
   `timeout` of 600). It writes `video.mp4`, `cover.jpg`, `CREDITS.md` and prints PASS or FAIL lines.
   For a FAIL, change the storyboard and make it again.
   Then lay the script's spoken lines over it: move the file to `OUT/film.mp4`, and write the new `OUT/video.mp4` with
   `scripts/lay_voice.py` ([Making the voice](../../../oma/oma-campaigns/references/video-types.md#making-the-voice)). Run `check_video.py` on that file.
6. **Look at the result**: the cover, then `python3 -I <skill>/scripts/check_video.py OUT/video.mp4 --looks OUT/looks`, which writes
   `joins-*.jpg` (each change of scene, frame by frame), `closing.jpg` (the last seconds) and `full-*.jpg` (each scene in
   full size, for the letters and the logo). Open each one.
   Then hand over the files. If `CREDITS.md` names a line for the caption, pass it on word for word.

## The storyboard

| Field | What to write |
|---|---|
| `format` | `reel`, `short` or `youtube` |
| `brand` | the brand record's folder; colours, font, mark and photos come from there |
| `look` | when the campaign has one: the folder with the brand's `look.json` (`brand-look`). Its type set replaces the font, so that all videos of the brand have the same letters |
| `generated` | only when there are any: the folder with the generated pictures and clips. Use them by their file names, like the brand's own |
| `music` | 2 or 3 mood words that [match this film](sound.md#does-it-need-music), a track id from `social_video.py music "<mood words>"`, or `"none"` when a voice will tell it |
| `scenes` | the scenes in order; the last one is `end` |

Every scene has `type`, `photo` (one name, or a list; a `clip` has `clip`), `words` and `seconds`. Optional: `more` (a second, smaller line) and `set`
(a brand colour name for the room; leave it out and a fitting one is picked). Put `*stars*` around one word to mark it.

| Type | What it shows | Good for | Takes |
|---|---|---|---|
| `drop` | the product falls, squashes, bounces, hops on the beat | an opening, a new product | 1 photo |
| `closeup` | the camera travels close over the product | material, texture, a detail | 1 photo, any kind |
| `slide` | the product slides in past the camera and brakes | speed, a new part of the story | 1 photo (a 2nd passes in front) |
| `swap` | product and set change colour together | colours or versions | 2 to 4 photos, `labels`, no `more` |
| `duo` | two products come in from opposite edges | a pair, two ranges | 2 photos |
| `pile` | products drop in until the frame is full | the whole range | 1 to 6 photos, no `more` |
| `photo` | a whole photo, its layers moving apart | people, places, product in use | 1 photo, any kind |
| `clip` | footage fills the frame | somebody using the product, life around it | `clip` instead of `photo`; `start`, `focus` |
| `snap` | the small parts on the product fly in and snap on | charms, buttons, add-ons | 1 photo listed with parts |
| `word` | one huge word, the product in front of it and behind it | the word to remember | `words` up to 11 letters |
| `split` | two halves, each growing in turn | this or that | 2 photos, 2 `labels`, no `more` |
| `step` | something is done to the product | how-to steps | 1 photo, `action`, `number` |
| `bands` | one band of colour per product | a list of three to five | 3 to 5 photos, `labels`, no `more` |
| `float` | the product floats between clouds | light, soft, comfortable | 1 photo |
| `end` | the product large, the brand's mark, one line | always last | 1 photo; `more` for the site's address |

`action` for a `step`: `wash` (water and foam), `brush`, `wipe` (a cloth), `dry` (air and shade), `avoid` (a hot sun crossed out),
`measure` (a ruler), `squeeze` (pressed, springs back).

```json
{
  "format": "short",
  "brand": "/path/to/oma/brand",
  "music": "warm acoustic relaxed",
  "scenes": [
    {"type": "drop", "photo": "mug-blue", "words": "Your *morning* mug.", "seconds": 2.4},
    {"type": "closeup", "photo": "mug-blue-detail", "words": "Glazed by hand", "seconds": 2.2},
    {"type": "swap", "photo": ["mug-blue", "mug-sand", "mug-moss"], "words": "Pick a glaze", "labels": ["Blue", "Sand", "Moss"], "seconds": 4.2},
    {"type": "photo", "photo": "kitchen-table", "words": "Big enough for soup", "seconds": 2.4},
    {"type": "word", "photo": "mug-sand", "words": "STURDY", "more": "Thick stoneware walls", "seconds": 2.6},
    {"type": "end", "photo": "mug-blue", "words": "Which one is yours?", "more": "yourshop.example", "seconds": 2.8}
  ]
}
```

## People in the video

An ad feels alive when somebody uses the product. `clip` puts footage in any format: ad, Reel, Short or YouTube video.

```json
{"type": "clip", "clip": "walking", "start": 3, "focus": 0.6, "words": "Out the door.", "seconds": 2.2}
```

`clip` is the name of one of the brand's own videos (its `videos` folder) or of a generated clip, or the path of a video file. `start` is the second where the
scene begins. `focus` is the part of a wide clip that stays in a tall frame: 0 left, 0.5 middle, 1 right. The clip's own sound is not used.

1. **See the clips:** `... social_video.py clips <brand> --out OUT/clips.jpg` (or give it files), then open the picture. Read what happens
   in it, not the file's name. Take the seconds where something happens and is easy to understand on a phone.
2. **Tell one small story:** before, putting it on or picking it up, using it, the feeling. Three or four words a scene. `Heels off.` `Clogs on.`
   `Out the door.` A product scene stands between two clips.

Where people come from, best first:

- **The brand's own clips and photos of somebody using the product.** Give this moment the longest scene.
- **Generated pictures and single clips** of life around the product: a place, hands, somebody at work or on the way. A tool that got no photo of the product has never seen it, so the product
  is in the scene before or after, not in these. How they are made: [Generated pictures and clips](../../../oma/oma-campaigns/plays/product-social/rules.md#generated-pictures-and-clips).
- **Free stock footage** for life around the product. Fetch it with Cinetic: `node kit/scripts/assets.mjs search "<words>" --kind video --people
  --out stock.json`, then `get "#1" --from stock.json --to OUT/clips`. This keeps the licence record; without one the clip is refused.
  - Nobody in it may seem to wear, use, own or recommend the product. When you sell shoes, do not show their shoes. No claim about the
    product on their picture.
  - The licence does not clear the people, brands or landmarks in a clip. Take clips where no face, logo or famous place can be recognised:
    hands, feet, somebody from behind.
- Nobody generated, and nobody in stock footage, is called a customer.

## What makes it good

- **Open on the product and the point.** The first scene names the idea in five words or fewer; `drop`, `slide`, `word` or
  `swap` start strongest.
- **Few words.** One thought per scene, spoken language, no slogans you could put on any product.
- **Show what the words say.** Words about colour go on `swap` or `bands`, about grip on a `closeup` of the sole.
- **Change the picture.** No type twice in a row; mix one product, several, a close view, a whole photo. What changes is large enough for a phone, and people see it happen.
- **YouTube**: 10 to 18 scenes. Say what the viewer gets, then the steps in order with something else between two `step`s
  (a `closeup` of what it is about, a `photo`), then a short recap in `bands` or `swap`, then `end`.
- **Only true words.** Every claim, name and number is in the brand record or the script you were given.

[Sound](sound.md) tells which music fits and what credits need. Two videos in a row never use the same track.
