# `how-to`

**Point:** a question people ask, the steps in the right order, the right result. Something nobody asked is not a how-to: take `hero` with that fact.

## Material
- The steps in the record, in order. A step that is missing there is asked for, never filled in from what is usual.
- For each step, a clip or photo of it, or one of the `action`s: `wash`, `brush`, `wipe`, `dry`, `avoid`, `measure`, `squeeze`. **An `action` is drawn on the product, so it has to be right for this product:** no `wash` for something that must not get wet.
- A photo of the start and one of the result in use.
- A step that nothing can show: leave it out only when the job still works without it. Else write it into the `more` line of the step before.

## Beats
Made-up leather boots. A Reel or Short has 3 steps at most:

```json
{
  "format": "short",
  "brand": "/path/to/oma/brand",
  "music": "warm acoustic relaxed",
  "scenes": [
    {"type": "photo", "photo": "boots-muddy", "words": "Muddy *boots*?", "seconds": 2.2},
    {"type": "step", "photo": "boots-side", "words": "Brush off the dry mud", "action": "brush", "number": 1, "seconds": 3.0},
    {"type": "closeup", "photo": "boots-seam", "words": "Get into the seam", "seconds": 2.2},
    {"type": "step", "photo": "boots-side", "words": "Wipe with a damp cloth", "action": "wipe", "number": 2, "seconds": 3.0},
    {"type": "closeup", "photo": "boots-paper", "words": "Paper inside keeps the shape", "seconds": 2.4},
    {"type": "step", "photo": "boots-pair", "words": "Dry them in the shade", "action": "dry", "number": 3, "seconds": 3.0},
    {"type": "photo", "photo": "boots-walk", "words": "Ready for the next hill", "seconds": 2.4},
    {"type": "end", "photo": "boots-pair", "words": "Keep this for Sunday", "more": "boots.example", "seconds": 2.6}
  ]
}
```

- The question is on the first picture, and that picture is the problem.
- `number` counts the steps. A close view or a photo stands between two steps and says something useful.
- The result is a real photo in use, not the last step again.

16:9, 30 to 180 seconds. Say what people get, then the steps, then a recap:

```json
{
  "format": "youtube",
  "brand": "/path/to/oma/brand",
  "music": "warm acoustic relaxed",
  "scenes": [
    {"type": "drop", "photo": "boots-pair", "words": "Clean boots in four steps", "seconds": 3.0},
    {"type": "photo", "photo": "boots-muddy", "words": "Let the mud dry first", "seconds": 3.2},
    {"type": "step", "photo": "boots-side", "words": "Brush off the dry mud", "more": "Soft brush, along the seam", "action": "brush", "number": 1, "seconds": 5.0},
    {"type": "closeup", "photo": "boots-seam", "words": "Most of it sits in the seam", "seconds": 3.4},
    {"type": "step", "photo": "boots-side", "words": "Wipe with a damp cloth", "more": "Clean water, no soap", "action": "wipe", "number": 2, "seconds": 5.0},
    {"type": "photo", "photo": "boots-paper", "words": "Paper inside keeps the shape", "seconds": 3.4},
    {"type": "step", "photo": "boots-pair", "words": "Dry them in the shade", "more": "Overnight is best", "action": "dry", "number": 3, "seconds": 5.0},
    {"type": "closeup", "photo": "boots-toe", "words": "Is the toe still dark? Wait", "seconds": 3.4},
    {"type": "step", "photo": "boots-pair", "words": "Keep them out of hot sun", "more": "Heat makes leather crack", "action": "avoid", "number": 4, "seconds": 4.6},
    {"type": "photo", "photo": "boots-walk", "words": "Ready for the next hill", "seconds": 3.2},
    {"type": "bands", "photo": ["boots-side", "boots-top", "boots-pair"], "words": "The whole job", "labels": ["Brush", "Wipe", "Dry"], "seconds": 3.4},
    {"type": "end", "photo": "boots-pair", "words": "Which boots are next?", "more": "boots.example", "seconds": 3.2}
  ]
}
```

## Variations
- **Open on the result:** the clean pair first, "Ten minutes ago: mud", then the steps.
- **Open on the mistake:** a `step` with `avoid`, then how it is done right.
- **With clips:** a `clip` of the hands for every step the brand has filmed. Real hands beat a drawn action.

## Mistakes
- Five steps in 15 seconds. Take the three that matter, and make a 16:9 video of the whole job.
- A tip that is not in the record, such as a soap or a time.
- "Easy" and "simple" on the screen. Show that it is.
