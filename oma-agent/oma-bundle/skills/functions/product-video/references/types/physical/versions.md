# `versions`

**Point:** it comes in all of these, and one of them is yours. The frame stays and only the product changes. With one product in one colour, take `hero`.

## Material
- A clean photo of each version, from the same side and at the same size. Another angle in one of them breaks the effect: leave that version out and don't say "all".
- One photo of it in real use, in any version.
- Exactly 3 versions: use one `swap` and leave the second out.

## Beats
Made-up flask in five colours. Change the names, the words and the order.

```json
{
  "format": "reel",
  "brand": "/path/to/oma/brand",
  "music": "acoustic uplifting carefree",
  "scenes": [
    {"type": "swap", "photo": ["flask-red", "flask-sand", "flask-green"], "words": "One flask, *five* colours", "labels": ["Red", "Sand", "Green"], "seconds": 3.8},
    {"type": "photo", "photo": "flask-desk", "words": "On the desk by nine", "seconds": 2.4},
    {"type": "swap", "photo": ["flask-navy", "flask-black"], "words": "And two more", "labels": ["Navy", "Black"], "seconds": 2.6},
    {"type": "closeup", "photo": "flask-lid", "words": "The same steel lid", "seconds": 2.2},
    {"type": "bands", "photo": ["flask-red", "flask-sand", "flask-green", "flask-navy", "flask-black"], "words": "Which one is yours?", "labels": ["Red", "Sand", "Green", "Navy", "Black"], "seconds": 3.6},
    {"type": "end", "photo": "flask-red", "words": "See them side by side", "more": "flask.example", "seconds": 2.6}
  ]
}
```

- About one second for each version. Slower feels like a catalogue, faster can't be read.
- `bands` shows every version once more, so people can choose. It takes 5 at most: with 6, use `pile`. With more, say how many there are and show the best 5.
- The label is the brand's own name for the version.

## Variations
- **Open on the question:** start with `bands` and "Which one is yours?", then a `swap` for each group, and close on the favourite.
- **Open on one:** `drop` with the best seller, then "It also comes in" with a `swap`.

## Mistakes
- Only the background seems to change, because two versions are too alike. Put the strongest contrast next to each other.
- A version that is sold out. Read the stock again on the day.
- Three swaps in a row in one place. Go close or show it in use after the third change.
