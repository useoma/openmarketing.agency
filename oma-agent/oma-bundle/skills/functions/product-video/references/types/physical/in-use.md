# `in-use`

**Point:** this is how it feels to have it. A small story: before, picking it up, using it, the good moment. Without clips of its own, the brand gets `hero` or `inside` with a photo of real use.

## Material
- 3 or more clips of the product in use, 5 seconds or longer, in the same light. Look at them first (`clips` command) and write the story from what they show.
- **The brand's own clips are at least half of the film.** Generated and stock clips show only the life around it, never the product and never somebody who seems to own it. A [whole film](../../../../../oma/oma-campaigns/plays/product-social/rules.md#whole-films) from the video tool needs no clips: it shows the product itself, from its photos.
- Everybody who can be recognised has said yes.
- Two clips only: use both, and a `photo` for the third moment.

## Beats
Made-up bike light. All three clips are the brand's own.

```json
{
  "format": "reel",
  "brand": "/path/to/oma/brand",
  "music": "acoustic uplifting calm",
  "scenes": [
    {"type": "clip", "clip": "bike-wall-dusk", "start": 2, "words": "Dark at *five*", "seconds": 2.4},
    {"type": "slide", "photo": "light-front", "words": "One light, one click", "seconds": 2.2},
    {"type": "clip", "clip": "hands-on-bar", "start": 1, "focus": 0.6, "words": "Clips on to the bar", "seconds": 2.4},
    {"type": "closeup", "photo": "light-strap", "words": "A rubber strap, no tools", "seconds": 2.2},
    {"type": "clip", "clip": "ride-home", "start": 4, "focus": 0.4, "words": "And off you go", "seconds": 3.6},
    {"type": "end", "photo": "light-front", "words": "Where do you ride?", "more": "lights.example", "seconds": 2.6}
  ]
}
```

- A product scene stands between two clips. It says what people just saw.
- The good moment gets the longest scene. Let it breathe, with few words.
- Start each clip on movement. Read `start` off the picture of the clips.

## Variations
- **Open on the hands:** the `click` first, then why.
- **One day:** the same product at three times or places, one clip each, with the time as the words.

## Mistakes
- Soft stock footage beside loud product scenes: two ads in one. This failed in our trials. Choose sets near the colours of the clips, or leave the stock out.
- Words that name what everybody can see. Say what they can't: the time, the reason, the feeling.
- The face or the product cut off in a tall frame. Set `focus`.
