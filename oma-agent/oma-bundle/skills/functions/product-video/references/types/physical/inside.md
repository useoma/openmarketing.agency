# `inside`

**Point:** all of this fits, or all of this is in the box. One thing at a time, then everything together. For a single thing with nothing inside, take `hero`.

## Material
- A clean photo of each thing, one of the product open or packed, and one in real use.
- What fits, and its size, from the record. When nobody has tried it, ask. Never pack it with a guess.
- **One whole photo of the things beside the product.** The product scenes make every thing as large as the frame allows, so they can't show size. Only a real photo can.
- Without that photo: say the size in words, and make no picture that looks like proof.
- Four things or more and few photos: a carousel does it better.

## Beats
Made-up picnic basket.

```json
{
  "format": "reel",
  "brand": "/path/to/oma/brand",
  "music": "acoustic cheerful carefree",
  "scenes": [
    {"type": "drop", "photo": "basket-closed", "words": "Lunch for *two*, packed", "seconds": 2.4},
    {"type": "slide", "photo": "basket-plates", "words": "Two plates", "seconds": 2.0},
    {"type": "closeup", "photo": "basket-lid", "words": "Cutlery in the lid", "seconds": 2.2},
    {"type": "slide", "photo": "basket-bottle", "words": "A bottle, lying down", "seconds": 2.2},
    {"type": "photo", "photo": "basket-open", "words": "And room for the bread", "seconds": 2.6},
    {"type": "word", "photo": "basket-closed", "words": "11 LITRES", "more": "In one hand", "seconds": 2.4},
    {"type": "photo", "photo": "basket-park", "words": "Out by noon", "seconds": 2.4},
    {"type": "end", "photo": "basket-closed", "words": "What would you pack?", "more": "baskets.example", "seconds": 2.6}
  ]
}
```

- The order is the order of packing. The surprising thing comes last.
- `basket-open` is the proof: everything in it, in one real photo.

## Variations
- **Open on the question:** "Does a laptop fit?" over the closed product, then the photo with the laptop in it, then the rest.
- **What is in the box:** the closed box, one `slide` or `closeup` for each part, and a `pile` of all parts before `end`.

## Mistakes
- A small thing looks as large as the product. Put the whole photo early when size is the point.
- Things from a prop box that the product isn't sold with. Say "fits", not "comes with".
- A list of ten. Take the four that people ask about.
