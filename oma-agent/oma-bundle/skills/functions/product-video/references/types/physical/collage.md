# `collage`

**Point:** there is a lot of this, and it is fun. Products fall in, pile up and burst out around one big word. When people need proof first, take `hero` or `how-to`.

## Material
- 3 or more clean photos of different products or patterns. Best 5 or 6.
- One photo of real use.
- Fewer than 3: take `hero`.

## Beats
Made-up sock brand.

```json
{
  "format": "reel",
  "brand": "/path/to/oma/brand",
  "music": "cheerful playful funk",
  "scenes": [
    {"type": "pile", "photo": ["sock-stripe", "sock-dots", "sock-plain", "sock-check", "sock-wave"], "words": "Sock drawer, *sorted*", "seconds": 3.0},
    {"type": "word", "photo": "sock-stripe", "words": "SOFT", "more": "Combed cotton", "seconds": 2.4},
    {"type": "photo", "photo": "sock-sofa", "words": "Under boots, on the sofa", "seconds": 2.4},
    {"type": "drop", "photo": "sock-dots", "words": "Meet the *dots*", "seconds": 2.2},
    {"type": "closeup", "photo": "sock-heel", "words": "A heel that stays put", "seconds": 2.4},
    {"type": "pile", "photo": ["sock-check", "sock-dots", "sock-wave", "sock-plain"], "words": "Mix them up", "seconds": 2.6},
    {"type": "end", "photo": "sock-stripe", "words": "Which pair first?", "more": "socks.example", "seconds": 2.6}
  ]
}
```

- The big word is one fact people can feel, up to 11 letters: SOFT, STURDY, HANDMADE. Never "QUALITY" or "WOW".
- Between two busy scenes comes a calm one: one product, or a photo.

## Variations
- **Open on the word:** `word` first, then the pile lands.
- **One by one:** `drop`, `slide` and `duo` bring in the products, and the full `pile` is the last picture before `end`.

## Mistakes
- Everything is always moving and nothing can be looked at. Keep the calm scenes.
- The second `pile` is the first one again. Change the products and their order.
- Products of very different real sizes in one pile look equally big. Don't mix them.
