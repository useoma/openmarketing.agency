# Example: Flushhook

A made-up brand, to show one whole job of this function. Don't copy its details into a real campaign. Every number in the ledger is an example, not a price.

## The card
Flushhook sells a coat hook that folds flat into an oak plate. The record says: the plate is 1 cm thick when the hook is in; press the lower edge and the hook comes out; it holds 8 kg; oak and steel; two screws in the box. Ordering is not open yet. There are 6 real photos and 2 phone clips from the owner (a bag on a luggage scale, a hand that presses the hook flat).

- **Type and version:** `show-it`, `hands`, with a voice-over. The trend shows only hands.
- **To learn,** because the owner asked for a test: what makes people stay: `proof-first`, a `question` or the `mistake`.
- **Budget:** 150 credits for this film, 25 of them kept for second tries (example numbers).

## The script
The writer starts from what is real: the scale and the flat hook are filmed, the material and the box are photos. Takes are needed for the openings and for the hand that presses the edge.

```md
# Script: what-it-does, `ugc-video`, `show-it`, Reel, about 19 s
Point: The hook is there when you need it and flat when you don't.
Facts: folds flat, 1 cm; press the lower edge; holds 8 kg; oak and steel; two screws included
Material: take-hook-away, take-hook-coat, take-coat-handle, take-hook-press, clip-hook-scale, photo-hook-side, photo-hook-box, clip-hook-flat
Mood: warm dry percussion
Version: hands, voice-over
Filmed: a phone in the hand, daylight, one hallway, a cut every 3 seconds
| # | Words on screen | What happens | Picture |
|---|---|---|---|
| 1 | Watch it *disappear* | a finger pushes the hook up and it is gone in the plate | take-hook-away |
| 2 | Press the edge: it comes out | a thumb presses low on the plate and the hook drops | take-hook-press |
| 3 | It holds 8 kg | a full bag hangs from it on a luggage scale, 8.0 | clip-hook-scale |
| 4 | Oak in front, steel behind | the plate from the side, very close | photo-hook-side |
| 5 | Two screws in the box | the open box, plate and screws | photo-hook-box |
| 6 | And flat again: 1 cm | a hand presses it shut and strokes over the plate | clip-hook-flat |
Words at: every beat the white wall above the plate; 3 the wall beside the scale; 5 the table above the box
Spoken:
1 (3 s): Watch. The hook just disappears.
2 (3 s): Press the edge, and it comes out.
3 (3 s): It holds eight kilos, weighed right here.
4 (3 s): Oak in front, steel behind.
5 (2 s): Two screws come with it.
6 (3 s): Press again, and the wall is flat.
Use: beat 3, clip-hook-scale
Closing: Where would you put one? + flushhook.example
Openings: beat 1, 3 s each. From beat 2 everything is the same.
| Opening | Words on screen | What happens | Picture | Spoken |
|---|---|---|---|---|
| a, `proof-first` | Watch it *disappear* | a finger pushes the hook up and it is gone in the plate | take-hook-away | Watch. The hook just disappears. |
| b, `question` | Where is the *hook*? | a hand holds a coat up to a plate with no hook to see | take-hook-coat | Where is the hook on this wall? |
| c, `mistake` | Not on the door *handle* | a coat is hung on a door handle and slides to the floor | take-coat-handle | The door handle is not a hook. |
Price: 4 takes, one still and one voice, 86 credits; 20 more for one second try (example numbers)
```

- Beat 2 answers all three: it comes back, here it is, this is where the coat goes.
- The 8 kg are filmed. A take of a heavy bag would look the same and prove nothing.
- The closing asks. It doesn't say "order now", because ordering is not open.

## The takes
The references for all of them: photo-hook-front, photo-hook-side, photo-hook-open, still-hands, and one sentence for the place ("a white hallway wall, daylight from the left"). The prompt of `take-hook-press`:

> Upright phone video, close, the camera held still, level with the plate. The right hand from the reference image, blue sleeve, no rings. On a white wall is the oak plate from the reference photos, unchanged: upright, rounded corners, as long as a hand, 1 cm thick, no mark. The hand comes in from the side of the camera, and the thumb presses once on the lower edge and a flat steel hook drops out of the bottom of the plate and stops. A white hallway wall, daylight from the left. The wall above the plate stays empty. No text, no captions, no logos, no screens, no other people.

### The ledger (example numbers)
| Take | Film, beat | Try | Connection, model | Seconds, size | Quote | Charged | References | Verdict | Link |
|---|---|---|---|---|---|---|---|---|---|
| `still-hands` | all | 1 | the owner's connection | one picture | 2 | 2 | - | pass | (link) |
| `take-hook-away` | opening a | 1 | the same | 4 s, 9:16 | 20 | 20 | 3 photos, still-hands | pass, use 0:00 to 0:03 | (link) |
| `take-hook-coat` | opening b | 1 | the same | 4 s, 9:16 | 20 | 20 | 3 photos, still-hands | pass, use 0:01 to 0:04 | (link) |
| `take-coat-handle` | opening c | 1 | the same | 4 s, 9:16 | 20 | 20 | still-hands | pass, use 0:00 to 0:03 | (link) |
| `take-hook-press` | beat 2 | 1 | the same | 4 s, 9:16 | 20 | 20 | 3 photos, still-hands | fail: the hook comes out at the top | - |
| `take-hook-press` | beat 2 | 2 | the same | 4 s, 9:16 | 20 | 20 | 4 photos (photo-hook-below added), still-hands | pass, use 0:01 to 0:04 | (link) |
| `voice-hook` | all lines | 1 | the same | 8 lines | 4 | 4 | voice sample | pass, the transcript matches | (link) |

Charged: 106 of 150 (example). The second try names the fault, "the hook drops out of the bottom", and adds one photo from below. A third try would not have been made: the real photo of the open hook would have taken the beat.

## The film
- **Tool:** `cinetic`, because there is a voice and clips follow each other. One project, with the opening in one constant, rendered three times.
- **Sound:** each spoken line sits on the first frame of its beat, the music about 10 dB under it. The same track and the same start in all three.
- **Captions:** the words on screen stand on the free wall above the plate, the spoken words in groups of 3 above the bottom fifth. In beat 4 both say the same, so they are shown once.
- **Label:** none. Nobody presents, only hands and a voice. The AI setting is on, or the file has its mark.

## The check
| Check | What came out (example) |
|---|---|
| `check_video.py`, on all three | PASS on every line, after one round: in `c` the first frame was soft, so it starts 0.2 s later in the take |
| Body the same | `All` 0.99 for a and b, 0.99 for a and c |
| Sheets beside the photos | The oak in take-hook-coat is a little redder than in the photo. Its colour is set to the photo, and the sheet is looked at again. |
| The first two seconds | The hook already moves in the first frame. The opening is 2 dB under the rest, and the music goes on after it. |
| Honesty | No "I", no "we". 8 kg is a real clip. The two people whose hands are in the owner's clips said yes. |

## The hand-over
- `hook-a`, `hook-b` and `hook-c`, each with `video.mp4`, `cover.jpg` from its own opening, the sheets, the joins and the closing.
- `CREDITS.md` with the track, the generated takes and voice, and "Hands and voice are made with AI".
- "Only the first 3 seconds differ: a shows it working, b asks, c shows the mistake. AI setting: on."
- The play decides the days, and its review names the opening that held people. The next film starts from that one.

## The same film with a presenter
Beat 2 and the openings show the made-up presenter beside the plate, with the same lines. That is 4 new takes, one still and a new quote. Beats 3 to 6 stay as they are: the scale is still the owner's clip.
