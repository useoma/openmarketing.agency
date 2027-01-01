# `hero`

**Point:** this one thing is well made, and here is why. The whole product lands, two or three close views show one detail each, then the whole again. With plain packaging and no detail to see, take `in-use`.

## Material
- 1 clean photo of the whole product, and 2 or more sharp photos of details. Each detail needs a fact from the record.
- One photo of real use.
- Only one sharp detail: two scenes that say one thing are worse than a shorter film. Ask for a second detail, or take another type.

## Beats
Made-up desk lamp.

```json
{
  "format": "reel",
  "brand": "/path/to/oma/brand",
  "music": "minimal confident warm",
  "scenes": [
    {"type": "drop", "photo": "lamp-front", "words": "A lamp that *bends*", "seconds": 2.4},
    {"type": "closeup", "photo": "lamp-joint", "words": "One brass joint", "seconds": 2.2},
    {"type": "photo", "photo": "lamp-desk", "words": "Light where you read", "seconds": 2.6},
    {"type": "closeup", "photo": "lamp-switch", "words": "Dims with a turn", "seconds": 2.2},
    {"type": "slide", "photo": "lamp-folded", "words": "Folds flat to pack", "seconds": 2.2},
    {"type": "end", "photo": "lamp-front", "words": "See it in brass and black", "more": "lamps.example", "seconds": 2.6}
  ]
}
```

- The first line says what is special, not the name of the product.
- Each close view answers "so what?": what it is made of, how it works, what it saves.
- The real-use photo comes in the middle, before people have seen enough details.

## Variations
- **Open on the detail:** a `closeup` nobody can place, with a question ("What is this for?"), then the whole product lands.
- **Open on the word:** `word` with the material, then `drop`.
- **16:9, 30 to 60 seconds:** five details in place of two, each with its fact in `more`, a `photo` of real use after every second one, a `word` in the middle, and a short recap in `bands` before `end`. At least 10 scenes of 6 types.

## Mistakes
- Close views of one area that look the same. Take another part or another side.
- A blurred detail made large. The photo has to be sharp at full size.
- Words such as "premium" or "crafted" in place of the fact.
