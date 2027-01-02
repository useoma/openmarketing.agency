# Making the video types of the social play

The `product-social` play makes each video with one of these functions: `product-video` for what the brand sells, with a page for each kind, and `story-video` for a drawn story with a character. Each has its video types. This file says how to choose a type and how to make it from each of the four sources. When a skill says something else, the play's rules win, then the function, then this file.

## The four sources

| Source | What it is | Made with | The rule that never bends |
|---|---|---|---|
| `assets` | The brand's own photos, logos, icons, templates, screenshots, and generated pictures | The scenes of `product-video` for photos of physical products; `cinetic` for files and screens | The brand's own are shown as they are. Never redrawn, recoloured or bent. |
| `clips` | The brand's own footage, whole films from the connected video tool, and generated clips. Licensed stock only for life around it. | The video tool, with voice and music; `cinetic` or the `clip` scene of `product-video` for single clips | Stock and generated clips never pass for the brand's work, place or customers. Generated footage shows the product only from its real photos. |
| `2d` | Drawn animation, made in code from vector shapes | `cinetic` | A stranger knows the product at once. Real logos and icons stay the real files. |
| `3d` | Models made in code with three.js | `cinetic` (`GLView`, `softStudio`) | The model is checked against the real photos or files. It shows nothing the facts do not say. |

A video can mix sources, but it keeps one look: one light, one palette, one font. Soft footage beside loud flat colours looks like two different ads.

## Worth watching
Nobody opens Instagram to see a product. A video that is true, sharp and well made still fails when a stranger has no reason to stay. So this comes before the type and the script.

**Write one sentence for the idea:** "<Who> watches to the end because <what they get>, and sends it to <whom>." What they get is one of these:

| They get | It works when | Example for an icon family |
|---|---|---|
| **Something useful** | They can do it today, also without buying | "Why your menu looks off": one icon has another line width. Fix it, and the row clicks into place |
| **A surprise** | They believed something else a second ago, or never thought about it | The save icon is a floppy disk. What would it be if somebody drew it today? |
| **A laugh, or "that is so me"** | It is a moment they lived through | Version 14 of a "final" icon, and the client picks the first |
| **A game** | They can win or lose in seconds | 24 icons, one doesn't belong, five seconds |
| **Something good to look at** | Something really changes, is made or fits, and they want to see it finish | 40 loose lines fall and become one fox |

**This is no reason, so it is no video:**
- The thing in version A, then in version B: thin and bold, blue and green, old and new. "Which one?" alone doesn't save it.
- The product turning, floating or changing colour to music.
- A list of features, sizes or styles.
- "Look how nice it is."

A difference between two versions is worth a video only when it **decides something people care about**: the thin one disappears on a phone in the sun, the bold one shouts in a long list. Then the video is about that moment, and the versions are only the answer.

**Three tests. Each needs a yes:**
1. **The stranger:** would somebody who will never buy it still watch to the end?
2. **The question:** does the first second open something that only the ending closes? If they can guess the rest after 2 seconds, they leave.
3. **The friend:** can you name the person they would send it to, and why?

**Compare three ideas for each video,** with three different things people get, and take the one that passes best. Write on the card why the others lost. When none passes, make no video: ask for material, or give the slot to a carousel or an image.

## About something, told by a voice
A beautiful film of a product that somebody picks up, turns and puts on is still about nothing. **Every video tells something: a small story, or a question and its answer. A voice tells it, and the product has its part in it.**

**1. The story, before the pictures.** One line on the script card, with the gaps filled: *"___ wants (or believes, or asks) ___, but ___. Then ___, and in the end ___."*

| | |
|---|---|
| About nothing | Hands show the sandal, the strap moves, a foot slips in, somebody walks |
| About something | You go out for five minutes, just to look at the plants. The strap goes back, because you might go further. An hour later you still sit there |

Take the product out of the line. When nothing is left, it is a product show: write another one. The product does one true thing in the story, from the facts file. The person, the thing or the moment is made up, and never a customer.

**2. The spoken lines, before the shots.** Write them as one short text and read it aloud: it has to work with closed eyes.
- The first line opens something in 3 seconds: a plan, a problem, a belief, a question. The last one closes it, best with a small surprise.
- **It tells what the picture doesn't show.** "Now the strap goes back" is a caption. "You went with back" is a story.
- **As fast as people really talk:** 3 to 3.5 words a second when one person explains or lists, 2 to 3 in a sketch, 1.5 to 2.4 in a quiet story ([How fast people talk](video-builds.md#how-fast-people-talk)). Whole sentences, in the brand's voice. "You", or the thing itself as the character. A list of features is no text, and neither is a name with a feature behind it.

**3. Then the shots,** in the order of a [build that people watched](video-builds.md#the-builds), and only then the prompt for the video tool or the scenes. The script names its build and the videos it comes from.

**4. The words on screen are the spoken words,** the whole line or its core. So the film also works without sound.

**5. The script is complete.** It also says who speaks and how, the words on screen of each shot, the music, the effects and the last shot. For a whole film, a video tool gets all of it at once, and makes nothing up. Only the words on screen, the logo and the last card [go on after filming](generated-video.md#logo-words-and-card-go-on-in-the-finish).

**When nobody speaks:** the sound or the look of real work is the whole point (`silent-work`), it is a riddle to look at, or no voice passes the check. Write the reason on the card. The story stays, and the words on screen tell it. Music alone never tells anything.

### Making the voice
**In a whole film the video tool speaks,** in the same job as the picture ([The prompt is the whole script](generated-video.md#the-prompt-is-the-whole-script)). The kit below then only checks the words (step 4). It makes the voice for every other film: scenes, `cinetic`, a tool that can't speak, or a tool's voice that failed the check.

The role with `terminal` makes it, free, on this machine. "Nobody can hear" is no reason to leave it out: a transcript checks it.
1. **Once for the campaign:** `bash <screen-tutorial>/scripts/setup.sh saves/tutorial-kit`, in the video maker's own folder, where it stays. It brings a voice engine and a transcriber. Of `screen-tutorial` use only this kit: the rest is about web apps. Then choose the brand's voice ([how](../../../functions/brand-look/references/voice.md)) and save it as `voice` in `look.json`. A connected voice service that the owner already uses comes first.
2. **The lines:** `voice/<id>/script.json` in the kit, with `at`, the second of the film where each line starts ([its shape](../../../functions/story-video/SKILL.md#the-voice)). From the kit folder: `node voice.mjs voice/<id>/script.json voice/<id>`.
3. **Fit it to the film.** Each line ends before the next starts, and before its shot is over. Too long: `speed` up to 1.1. Still too long: back to the writer for fewer words. Never cut a word, and never slow the film down.
4. **Check the words:** `.venv/bin/python -I words.py voice/<id>/narration.wav words.json`. They match the script, the brand's name included. A name that is read wrong gets its sound in `say`.
5. **Lay it over the finished film,** whatever made it (the scenes, `cinetic`, or the video tool's film after the edit). The film has its music already, or was made without any (then add `--no-music`):
   `python3 -I <product-video>/scripts/lay_voice.py film.mp4 <kit>/voice/<id>/script.json <kit>/voice/<id> video.mp4`
   It puts each line on its `at`, lowers the music under it and brings the film to -14 LUFS. When a line has no room it says which one, and writes nothing. (`narration.wav` is only for step 4: its lines follow each other without the film's times.) Only a film whose drawn mouths move takes [its own way](../../../functions/story-video/SKILL.md#the-voice).
6. **Check the finished film** with `words.py video.mp4 words.json` (and the language code of the lines, when it is not English): every line is still understood over the music. Then run the play's other checks on this file.
7. **A presenter who is seen speaking** has the voice of the video tool, made in the same job ([A presenter](generated-video.md#a-presenter)). Never lay another voice over a mouth that moves.

**The kit speaks English only.** For another language a connected voice service speaks: the writer makes one file for each line and puts the links on the card, and the video maker saves them as `voice/<id>/lines/<line id>.mp3`. Check each file with `words.py <file> words.json <language code>`, such as `de`. Without such a service, make the film with the words on screen, and tell the owner once what to connect.

A line that starts with `MISSING` in step 1: tell the owner once, and make the film with the words on screen until it is there.

## Choosing how it is made
**The trend says what the video looks like. This says only how we make it.** When the trend shows mostly people, hands or places, or there is no trend, and a video tool is connected and the limit holds the price, it makes the whole film ([What makes it](../plays/product-social/rules.md#what-makes-it)). When it shows mostly screens, files, cards or a drawing, we make it, also with a tool connected. Without a tool, make the same trend here as an upright explainer film, told by a [voice](#making-the-voice), with the function's scenes or `cinetic` (not `motion-explainer`: it makes only 16:9). In this order:
1. Say what has to be seen for the payoff, then take the first way that can show it: the brand's own `clips`, scenes from its photos (`assets`), a drawing (`2d`), a 3D model (`3d`). When a camera can't show it, such as the inside of a thing, or when the trend is itself drawn or 3D, the drawing or the model comes first.
2. Open the recipe of the function's type that is nearest to the trend. It says how the scenes are built and what they need. The opening, the order, the pace and the ending stay the trend's.
3. The type's "Needs" can't be met: take the next way. A [generated picture or clip](../plays/product-social/rules.md#generated-pictures-and-clips) can be a setting, a person, hands or an object, never a screen, a result or a customer. The product is only in [a film made from its real photos](../plays/product-social/rules.md#whole-films).
4. No way shows the payoff: take another trend. Never keep the trend's name and leave its payoff out.

A film made with `cinetic` takes one to three hours, a `3d` one the longest. Reserve it 2 days ahead, and keep the play's limits for `cinetic`, `2d` and `3d` videos.

## What every type keeps
- **Length:** as long as the story or the answer needs, from about 15 seconds up to 60 for a Reel, Short or TikTok ([how long](generated-video.md#how-long)). Every second shows something new: a thin idea stays short, and a rich one isn't squeezed.
- **First second:** the subject, large, and the point in 5 words or fewer. Not a logo, not half a sentence.
- **Size:** the subject fills at least half of the frame's width in every scene. No wall of tiny things for more than 2 seconds. No word smaller than 40 px on a 1080 px wide frame.
- **Words and picture change on the same frame.** A picture shows what its words say. When nothing shows a step, generate a picture of it or change the step, never the truth.
- **Words stay off busy ground:** never over a face, a painted pattern, a screen's text or another line. In footage they stand on a plain area above or beside the product, never on it.
- **A reason to care:** one beat shows the thing in real use ([below](#the-reason-to-care)).
- **Change:** the subject stays in one place for at most 3 changes in a row; then the view changes. Only a type whose table says that the frame or the drawing stays may go on longer. No arrangement twice in a row, and never the same move for every item in a list. Nothing stands still for more than 2 seconds, and a slow swell of a few pixels is standing still.
- **Never an empty frame between scenes:** the next picture is already coming in while the old one leaves. A wipe or a flood of colour carries something with it.
- **Moving edges keep off words.** An edge between two colours, a wipe or a wave never crosses a line while people read it, also when the letters change colour with it. Move the picture instead.
- **No status notes in the picture.** "Not launched yet", "AI preview", "Coming soon", "Sample", "Ordering isn't open yet": never as a label, a badge, a line or the closing, and never on the cover. They turn an advert into a warning. The caption says what a buyer has to know, in plain words, and the note for approval tells the owner. The film itself then never says buy, order or available. A made-up presenter has no label either: the post says it ([how](generated-video.md#a-presenter)).
- **Safe area:** no words in the top 12 % or the bottom 20 % of a vertical frame. The picture itself goes to the edges.
- **Ending:** the subject once more, large, one line, and the site or the next step big enough to read. Not a small card on an empty ground.

## The brand in the film
These are marketing videos. Somebody who sees three of them knows that they come from the same brand, by how they look and by how they talk.

### The look
The video maker runs `brand-look` once for the campaign, on the brand folder, and saves `look.json` with its files in `look/` in the campaign folder. When another campaign of the brand has a `look.json` that can be opened, copy that one, so that the whole channel matches. Make it again only when the brand record changed.

- **Every video, cover, carousel and image uses it:** its palette, its type set, its logo and its backgrounds. No other font and no invented brand colour.
- `cinetic` and `story-video`: put the palette and the type set into the film's own settings before the first scene.
- The scenes of `product-video`: set `"look"` in the storyboard to that folder.
- Videos with a creator's look: the takes stay plain, as a phone films them. The words on screen, the label, the closing and the cover have the brand's look.
- **The letters are the type set's,** at the weight it names, on every title, number and caption. `fonts` in `look.json` only records the brand's own: it is no choice, unless the set is `brand`. Then look at the font in full size first. Some change their shape at the heaviest weight and look stretched (Syne at 800): take a lighter one. In some the numbers stand at different heights: set `font-variant-numeric: lining-nums`.
- **The logo can be read in every scene.** `finish_film.py` puts the small one on a plate of its own. In a film drawn in code, use the version of the logo that is made for the ground under it, or a plate.
- The logo is small, while the film runs and in the closing, and never in the first second. The subject keeps its own colours.
- `voice` in `look.json` is the brand's speaking voice, the same in every video: [Making the voice](#making-the-voice).

### The voice
`brand-voice.md` in the campaign folder says how the brand talks. The team lead writes it from the brand's own words: its site, its own posts, the voice in the playbook and what the owner wrote. One page:

| Part | What it holds |
|---|---|
| We sound | 3 traits, each with a sentence of the brand that shows it, and where it was read |
| We never sound | 3 opposites, such as loud, cute or corporate |
| Our words | The names of products and features as the brand writes them, words it likes, words it never uses |
| Our habits | You or we, short or long, jokes or none, emoji or none, capitals and full stops on screen |
| Real lines | 5 sentences of the brand, word for word, with their links |
| From the owner | Each change the owner made to a draft, as it was and as it is now, newest first |

- **Everything people read or hear follows it:** the first line, the words on screen, the spoken lines, the last line, the caption, the replies.
- **The ideas follow it too.** A calm brand makes a quiet riddle, not a shouting meme. A trend that the brand would never say is dropped.
- **Read the script aloud next to the real lines.** Could the same person have written both? Else write it again.
- Too few real words: write plainly and friendly, say so in the file, and ask the owner once for three texts they like.
- Facts and honesty win over the voice: it never makes a claim bigger, and it never makes a made-up presenter say "we".

## The reason to care
A film that only shows how a thing looks gives nobody a reason to want it. So every script has one beat of 2 to 4 seconds, named in its `Use` line, before the closing:

| It shows | The beat |
|---|---|
| Something people can hold | In a hand, on a person, in its place at home; else the detail that solves a problem |
| An app or files | The file at the size people use it, or search, choose, copy on the real screen |
| Work done for people | The result, or the moment the customer gets something out of it |

- It takes the brand's own picture first. When there is none, take the nearest true thing (the real size, a detail that matters), or a generated scene of somebody who needs it with the product in the next one, and ask the owner once for the picture.
- Only a story (`story`, `story-2d`, `story-video`) may leave it out: its turn or its last line is the point. A `story-video` still shows the real thing once.

## Making a film with Cinetic
1. Load `cinetic` and `cinetic-studio`, and start a new film from the kit in your scratch folder. Copy an earlier film of this campaign when it has the same type: change the material, the words, the colours and the order, not the machinery.
2. Copy the real files into the project. Vector files go in as inline SVG, with both tones of a two-tone file. Photos of physical products may use the cut-outs that `product-video` makes. Never cut out, shade or tilt a file that is already flat, such as an icon, a page or a screen.
3. Look three times, not after every edit:
   - **Key stills:** one still for each scene, in one picture. Correct the design here.
   - **Preview:** the whole film at half size. Correct the timing here.
   - **Final:** the frame sheets, the joins and the closing of the finished file.
4. One render at a time, with `CINETIC_CONCURRENCY=2`, in the background with a log file. At most two final renders for one card.
5. Put a list of the original files the film shows on the card. Make a PNG of each vector file, so that the writer can open it.

## Clips
- Look at the clips before the script is written: `social_video.py clips <brand> --out OUT/clips.jpg` (in the scripts of `product-video`). **The scenes come from what the clips show.** A script with a step that no clip shows goes back to the writer, for a generated clip or another step.
- Real hands, tools and faces fill the frame. Crop a wide clip so that the action is in the middle.
- Use each view once: wide, hands, tool, result. Two clips that look alike count as one.
- Start on movement, never on a soft or half-seen picture. Give all clips one colour treatment.
- Cut on the beat: 1.5 to 3 seconds a clip. Big numbers for steps may open as windows onto the footage.
- A stock clip needs its licence record, and no watermark. Look at a full-size frame: a mark such as "coverr+" means that the clip is not free, whatever the tool says. Do not use it.
- Every real person who can be recognised has said yes to being shown in ads.
- When a video tool is connected, a whole film comes before single clips: [The whole film in one job](generated-video.md#the-whole-film-in-one-job). It brings its own voice and music. The logo, the words and the last card [go on after filming](generated-video.md#logo-words-and-card-go-on-in-the-finish).

## 2D
- Say in one line why this is drawn: it explains something a camera cannot show, or it tells a small story with the brand's own shapes.
- Write the style down first: shape language, line or no line, 5 or 6 colours from the brand's palette, one light side.
- Draw the main objects on one sheet and look at it before you animate. It has to look like the work of a good illustrator, not clip art.
- Prefer objects, diagrams, hands or one large head. Use a whole person only when the sheet passes, with arms and legs that bend and stay attached, and hands that touch what they hold.
- Things have weight: they start slowly, overshoot a little and settle. A figure that only slides or bobs is not animation.
- A drawing explains the work. It is never shown as a real customer, a real result or original footage.

## 3D
- Say in one line why this is a model: to look inside, take apart, turn round, or give flat things a body.
- **Model first, film later.** Put each model on a plain ground and look at it from the front, the side and three quarters, next to the real photo. Correct the outline, the proportions and the joints until a stranger names the object at once.
- Give it real form: rounded edges, wall thickness, parts that meet. A body of revolution (a pot, a bottle) is a lathe from the photo's outline; spouts, handles and cables are tubes along a curve. A flat vector file becomes a solid with `SVGLoader` and `ExtrudeGeometry`; holes stay open.
- **Smooth the bevels.** `ExtrudeGeometry` shades each small triangle flat, so round edges show facets. Give curves 12 segments and bevels 6, then run the shape through the kit's `smoothExtrude`: it smooths the bevel and the sides, and keeps the front and back faces flat. Make the bevel wide enough to catch the light: a thin one still looks like a flat icon.
- Keep the brand's colours true: `softStudio` with `toneMapping: 'neutral'`. Its default makes strong colours pale. Compare a still with the brand's hex. A dull ground makes a good model look cheap, so give the ground a brand colour too, and let one soft light come from the side.
- Few and large. Three big objects are better than forty small ones.
- No people. A scene that needs a person's hand or face is a clip, not a model.
- Steam, water and smoke are where models look worst: thin and soft, or left out.
- Motion comes from the frame number only, never from a clock or a random value.
- Time 10 frames early. More than 3 seconds a frame: fewer objects, baked shadows and no refraction first. Never save time with rough curves or flat shading: that is what people see.
- Never invent the inside of a product. A cut-away needs the brand's own drawing, part photos or a checked source, and the caption says that it is an illustration.

## The check by somebody else
The maker's own check cannot see a wrong picture: it passed films with a missing tint and with cut-off products. So the writer looks too, and compares.

The maker makes the sheets from the finished file, two frames a second:
`ffmpeg -v error -y -i video.mp4 -vf "fps=2,scale=270:-2,tile=8x3" frames-%d.jpg`
For 16:9: `-vf "fps=1/3,scale=480:-2,tile=4x5"`.

### Looking at the joins
Two frames a second miss what happens between two scenes: a blank frame, a word cut in half, an icon that lands on a line. So the maker also makes these from the finished file:
`check_video.py <video> --looks <folder>` (in the scripts of `product-video`)

- `joins-*.jpg`: one row for each change of scene, frame by frame. The command prints the time of each row.
- `closing.jpg`: the last 3 seconds.
- `full-*.jpg`: each scene in full size, once its words have come in. Open each one alone: letters and logos can't be judged on a small sheet.

The maker and the writer look at every row. Send it back when a frame is empty, when something covers or cuts a word that can be read, when a thing leaves before the next is there, or when the closing stands still or cannot be read in one go.

### The eight points
The writer opens every sheet, the joins, the closing, the cover and the original files, and writes one line for each point:

| Point | Passes when |
|---|---|
| True | What is shown matches the originals in shape, pattern, tint and colour. For `2d` and `3d`: a stranger knows it as the same thing. A generated picture has no wrong hands, letters or logos, and shows no product or screen that isn't the brand's. Every word matches the facts and the picture under it. |
| The brand's | The look is the one in `look.json`. The words could stand beside the real lines in `brand-voice.md` ([The brand in the film](#the-brand-in-the-film)). |
| Clear | Somebody who never heard of the brand gets the point without sound, in the first seconds. |
| Letters and logo | On every `full-*.jpg`: the letters are those of the type set, in their normal shape, not stretched or squeezed. All numbers stand on one line and have one height. The logo is the real one and can be read at once, also the small one. |
| Well made | Nothing is cut off, blurred, overlapping, tiny, empty or unreadable, also in the half second between two scenes. |
| Alive | Things really change, and no two scenes feel the same. |
| About something | Read only the spoken lines: they tell the story of the card, from its opening to its end. The transcript matches them, and every line can be heard over the music. |
| Worth it | The film gives what the card's sentence promises ([Worth watching](#worth-watching)), and the three tests still get a yes from the frames alone. Name the second at which a stranger would leave. If there is one before the ending, it fails. |

Send it back when one of the eight fails. "Correct, but dull" is a fail. Name the seconds and the change, most important first. After two rounds, give up the idea: take another type for the slot and note why in the post log. Words and logo have [three rounds of their own](#words-and-logo-are-always-fixed).

### Words and logo are always fixed
Wrong, ugly or misplaced letters, a typing mistake, uneven numbers, words that are hard to read or covered, and a logo that is wrong or can't be seen: OMA lays these on itself, so fixing them costs no credits. **Never save a video with one, never leave it as a note, and never ask the owner about it.**

1. Find the cause and change it there: the font or weight in the film's code, the line in `words.json`, the logo or its ground. Then look for the same fault in every other scene, on the closing and on the cover.
2. Make the film again from the takes that are there. No paid job.
3. Run the check and `--looks` again, and look at every `full-*.jpg`. Three rounds at most, each with another cause or another way. Is it still there? Block the card with the second, what is wrong and what was tried. The video still isn't saved.
4. The same fault in a video that waits for approval: make a new version of it and replace the one that waits.

Words or a logo that a video tool drew into its own picture can't be changed this way. Cover them or cut them out when that is clean, else it is [a paid take that fails](generated-video.md#a-paid-take-that-fails).
