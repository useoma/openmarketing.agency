# Services

Work done for people: a barber, a cleaner, a clinic, a studio, an agency. People see the place, the hands and the work, and learn one true thing before they come, in 10 to 20 seconds. The business's own footage leads, and generated pictures and clips fill in what it doesn't have. No real person is shown who did not say yes.

## Video types
All are made with `cinetic`. Never the same type twice in a row on a channel. Take a type from `clips` or `assets` at least three times out of four.

| Type | Source | What happens | Needs | Not for |
|---|---|---|---|---|
| `job` | clips | The problem, the work close up, faster where it is dull, the result | One recording of a real job | Private or invisible work |
| `before-after` | assets or clips | Before, two moments of the work, after, from the same spot | A true pair of the same job, the customer's yes, no retouching | Advice, or a result that differs a lot |
| `steps` | clips | "Your first visit, in 4 steps": big numbers open as windows onto the footage, cut on the beat | A clip for **each** step, all different views, at most 2 of them generated | Steps without a clip |
| `team` | assets or clips | One person at work, three true facts, an invitation | A good portrait or clip, their yes | Teams that change often |
| `proof` | assets, 2d | One real review or case in three short lines over a real picture | The exact words, the source, the customer's yes | Anything not word for word |
| `place` | clips or assets | From the street through the door to the best corner, then the address | 4 clips or photos of the place as it is now | Work done at the customer's |
| `offer` | any | The offer over the work, what it holds, the terms and the date | Current terms in the record | "Only today" when it is not true |
| `question` | 2d or clips | One question people ask, two or three answers side by side, one line on how to choose | Checked facts | Advice for one person's case |
| `guide-2d` | 2d | The services as drawn actions, one a scene, then how to book | The list of services | Proving quality |
| `inside-3d` | 3d | A look inside what the customer cannot see: a pipe, a tooth, a boiler, an engine | Steps checked by the owner, marked as an illustration | Work on people, such as hair or skin, and any step that needs a person |

**Each type has a recipe:** `references/types/service/<type>.md`, with a finished script to start from, other openings, and the usual mistakes. Open the one for the type the script names, and only that one. Change its subject, words and order: a recipe is a start, not a template.

- A person goes in a clip or a whole photo, never on a coloured set with product shadows.
- `guide-2d` and `inside-3d` explain. They are the choice when no picture can show it, not the first choice. `inside-3d` at most once a month.
- 16:9 videos use `question`, `job` or `steps`.

## The material
| Clip or photo | How many | What it is for |
|---|---|---|
| Hands and tools at work, close | 3 or more | `steps`, `job` |
| The place: outside, the door, the best corner | 2 or more | `place`, openings |
| Somebody greeting, talking or showing the result, with their yes | 2 or more | `team`, `steps` |
| The result, and the same thing before the work, from the same spot in the same light | 2 pairs or more | `before-after` |

- **Every real person who can be recognised has said yes to being shown in ads.** For a child, a parent has. For health, money, legal matters or somebody's home, the yes is in writing. No yes, no picture: crop to the hands or leave it out.
- **Stock footage is mood, never proof.** It never seems to be the business's place, staff, customers or work. With no own clips, stock is at most a third of a video, and never under words such as "our" or "we".
- **Generated pictures and clips show the kind of work, never this business's own:** hands and tools, a room, a street, somebody with the problem. The place, the team, a before-and-after and any result are the business's own pictures. The words over a generated one say what happens, never "our" or "we". [How they are made](../../../../oma/oma-campaigns/plays/product-social/rules.md#generated-pictures-and-clips).
- The **material list** has the name, what happens and at which seconds, the view (wide, hands, tool, result, place, person), who said yes, and the types it is good for.

| Own clips | Do this |
|---|---|
| None, and no photos | `question`, `guide-2d` and `offer`, with generated pictures and clips |
| Photos only | `proof`, `team`, `before-after`, `offer`, `question` and `guide-2d`, with generated clips beside the photos |
| Some | Every type whose needs are met |

**Before you make the film:** look at the clips and photos with `social_video.py clips <brand> --out OUT/clips.jpg` and `photos <brand> --out OUT/photos.jpg`, and open both pictures. A step of the script that no picture shows goes back to the writer.

## Never
- Somebody who can be recognised and has not said yes.
- A promise of a result, or advice for one person's health, legal or money case.
- Stock footage, a generated picture, a drawing or a model shown as the business's own work.
- The [scenes](../scenes.md) for physical products with people in them: their sets and shadows look wrong on them. The `clip` scene is fine.
- A made-up certificate or before-and-after.

## Failure modes
- The steps are written first, and the same photo stands for three of them.
- Words such as "The mirror" over a picture without one.
- Stock hands shown as the business's own.
- An empty 3D shop where the story needed people.
- "Book now" while booking is by phone only.
- A before-and-after with better light in the second picture.

[A worked example](../example-service.md): the first week and one script of a barber's shop.
