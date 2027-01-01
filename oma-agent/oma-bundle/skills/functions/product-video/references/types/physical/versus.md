# `versus`

**Point:** two of the brand's own things, and which one fits you. Two or three rounds, one fact each. Never another brand, and never a loser: each side wins for somebody.

## Material
- A clean photo of both, from the same side.
- The same fact for both in every round, from the record: weight and weight, size and size.
- A photo of each in use, or of one in use and one close up.
- A fact that is there for only one side: leave the round out.

## Beats
Made-up pans.

```json
{
  "format": "reel",
  "brand": "/path/to/oma/brand",
  "music": "minimal confident groove",
  "scenes": [
    {"type": "duo", "photo": ["pan-iron", "pan-steel"], "words": "Iron or *steel*?", "seconds": 2.4},
    {"type": "split", "photo": ["pan-iron", "pan-steel"], "words": "On the scale", "labels": ["2.4 kg", "1.1 kg"], "seconds": 3.0},
    {"type": "closeup", "photo": "pan-iron-surface", "words": "Iron: oil it after use", "seconds": 2.4},
    {"type": "photo", "photo": "pan-steel-sink", "words": "Steel: into the dishwasher", "seconds": 2.4},
    {"type": "split", "photo": ["pan-iron", "pan-steel"], "words": "On the hob", "labels": ["Holds heat", "Heats fast"], "seconds": 3.0},
    {"type": "photo", "photo": "pan-iron-hob", "words": "Iron for a Sunday steak", "seconds": 2.4},
    {"type": "end", "photo": "pan-steel", "words": "So, which pan is yours?", "more": "pans.example", "seconds": 2.6}
  ]
}
```

- The left one stays left in every round.
- A label is 14 characters at most, and is the fact itself.
- End on the question or on how to choose, never on a winner.

## Variations
- **Three rounds:** weight, care, size. Take out the photo between the last two rounds.
- **Open on the person:** `photo` of real use with "Which pan for this?", then both come in.
- **16:9, 30 to 90 seconds:** four rounds, each a `split` or a `duo` with a close view or a photo after it, then "Take the iron one if" and "Take the steel one if", a recap in `bands`, and `end`. A type may come back 3 times at most, so spread the rounds over `split` and `duo`.

## Mistakes
- Both sides get praise and nobody can choose. Each round needs a difference people can see or count.
- One photo is much larger or lighter than the other, so the film looks rigged.
- "Better quality". Say what is different.
