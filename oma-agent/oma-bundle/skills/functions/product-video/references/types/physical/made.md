# `made`

**Point:** real people make this with their hands. The work step by step, then the finished piece. Without pictures of the real work there is no such film: ask for them, and take `hero` until they come.

## Material
- Clips or photos of the real steps, by the people who really do it, in the real place. 3 steps or more.
- What happens in each step, from the maker. Never guess a step or a time.
- Nothing generated, drawn or from stock in this type, also not "just the hands".
- Everybody who can be recognised has said yes.

## Beats
Made-up candle workshop.

```json
{
  "format": "reel",
  "brand": "/path/to/oma/brand",
  "music": "warm acoustic handmade",
  "scenes": [
    {"type": "clip", "clip": "pouring", "start": 3, "words": "Poured by *hand*", "seconds": 2.6},
    {"type": "closeup", "photo": "candle-wick", "words": "A cotton wick, set straight", "seconds": 2.4},
    {"type": "clip", "clip": "trimming", "start": 1, "words": "Trimmed one by one", "seconds": 2.4},
    {"type": "photo", "photo": "candle-shelf", "words": "Two days to set", "seconds": 2.4},
    {"type": "clip", "clip": "labelling", "start": 2, "words": "Labelled at the bench", "seconds": 2.4},
    {"type": "drop", "photo": "candle-front", "words": "Then it goes to you", "seconds": 2.2},
    {"type": "photo", "photo": "candle-table", "words": "And the evening is yours", "seconds": 2.4},
    {"type": "end", "photo": "candle-front", "words": "Which scent is yours?", "more": "candles.example", "seconds": 2.6}
  ]
}
```

- Open on the most satisfying movement, not on the first step.
- Wide, hands, tool, result: use each view once.
- The number people don't expect gets its own scene ("Two days to set").

## Variations
- **Open on the finished piece:** "This took two days", then back to the start.
- **One maker:** their first name and their part of the work, with their yes.
- **16:9, 30 to 120 seconds:** every step in order with one line on why it is done, a close view after every second step, a `photo` of the place, then the piece in use. Take `clip`, `closeup`, `photo`, `slide`, `drop`, `word` and `end` to reach 6 types.

## Mistakes
- "Handmade" over a machine. Say what the hands do and what the machine does.
- Three clips from one angle, which look like one long clip.
- The finished piece comes too late to be seen well. Give it two scenes and `end`.
