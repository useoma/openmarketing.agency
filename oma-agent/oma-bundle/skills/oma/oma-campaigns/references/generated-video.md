# Generated video

How to make a clip with Seedance or Kling, through the tool the owner connected. The play's rules and limits win over this file. Checked on 29 December 2026 in public documentation. Kling 4.0 was paid for on 30 December 2026: two films of 15 seconds and five shots without sound, from photos of a shoe (150 credits, 2 to 4 minutes each), and two with everything in one job: an English storyteller, words on screen, music and effects, 5 seconds with one shoe (50 credits) and 15 seconds with five shots (150 credits, 2 to 3 minutes each). In both every spoken word was right. The music had gaps in both, and in the long one two shots had a small part in the wrong place or twice. Later that day it made two more: a presenter with three shoes, 15 seconds with 46 spoken words, every one of them right (150 credits), and a story of 14 seconds (140). Kling 4.5 Preview made one draft of 15 seconds at 480p from a few plain sentences and one photo of the shoe (60 credits, 9 minutes), with every spoken word right. No other tool was paid for. "Not confirmed" means: don't build on it, test it first with the cheapest job.

- **When the budget holds it, the tool makes the whole film,** from the first second to the last, with its voice, music and effects: [The whole film in one job](#the-whole-film-in-one-job). One exception: a trend that is mostly screens, cards or a drawing ([what makes it](../plays/product-social/rules.md#what-makes-it)). Short takes with photos between them are the fallback. The logo, the words on screen and the last card [go on after filming](#logo-words-and-card-go-on-in-the-finish).
- **One take is one paid job,** whether it is a whole film or one shot. Open the tool's schema before the first call, and use only the names it shows.
- What the tool may show in `product-social`: [its rules](../plays/product-social/rules.md#whole-films).

## Which connection
Use only what is connected in this campaign, and not a tool that the owner picked for pictures only. With more than one, take the first line that fits:
1. The one the owner named as preferred.
2. One that holds the owner's own credits. Several do: the one that gives the best model of [the ranking](#the-best-model-first), and for the same model `higgsfield-mcp` first.
3. The Composio wallet (`fal-ai` without a key).

| Connection | Who pays | Seedance | Kling | Product photos as references | Same voice in every take |
|---|---|---|---|---|---|
| `higgsfield-mcp` | Higgsfield credits | 2.6, 2.5, 2.0 | 4.5 Preview, 4.0, 4.0 Flash, 3.0, 3.0 Turbo, 2.6. Also Muse Video 2 and Happy Wan | Seedance, Kling 4.5 and 4.0, Muse, Happy Wan: yes. Kling 3.0 and older: only a first and last picture | Seedance: yes |
| `kling` | Kling credits | No | 4.5 Preview, 4.0, 4.0 Flash | 4.0 and 4.0 Flash: yes. 4.5 Preview: on [one sheet](#a-story-in-plain-sentences) | 4.0: yes, when `who_am_i` shows it |
| `fal-ai` with the owner's key | fal account | 2.6, 2.5, 2.0 | 4.5 Preview, 4.0, 3.0 and older. Also Muse Video 2 (`meta/muse-video-2/reference-to-video`, the photos in `reference_image_urls`) | Yes | Seedance 2.5 and 2.6: yes |
| `fal-ai` without a key (Instant) | Composio wallet | 2.0, only 16:9, 4 seconds, from text | 3 Pro from a first picture; 2.5 Turbo Pro | **No** | **No** |
| `byte-plus-ark` | BytePlus account | 2.6, 2.5, 2.0 | No | Yes | Yes |
| `openrouter` with the owner's key | OpenRouter credits | 2.6, 2.5, 2.0 | **No.** Also Muse Video 2 (`meta/muse-video-2`) | Yes | Yes |

- **Find out which `fal-ai` you have:** call `FAL_AI_GET_PRICING` for the model. It starts no job and works only with the owner's key. When it answers that it needs an own account, you have Instant.
- **Instant makes no presenter.** Use it for a `hands` shot that starts from a real upright photo.
- **Higgsfield:** the Starter plan has only Seedance 2.0 Fast and Mini. Plus and higher have all Seedance models. The Free plan gets no credits each month, but an account on it can still hold some: read `HIGGSFIELD_MCP_BALANCE`. **A price is no proof that the plan has the model:** on a Starter account (`basic` in the balance) Seedance 2.5 was quoted at 105 credits for 15 seconds and then refused with "Requires plus plan or higher", with nothing charged. On the same account Kling 4.0 (`kling4_0`, `reference-to-video`) took three pictures as references and made 15 seconds in 1080p for 56.25 credits (31 December 2026).
- **BytePlus:** the connection must be in the Johor region. Seedance has to be activated, which takes a balance, savings plan or model pack of about $30.
- **Kling:** an account on `kling.ai` and one on `klingai.com` (China) are separate. This connection is for `kling.ai`.

## The whole film in one job
A film that one model makes from start to end has one look, one product and real movement. Three seconds of footage and then photo cards look cheap, even when every word is true. **An unused budget is no success:** spend what the film needs, inside the limits.

**The story and the spoken lines come first,** then the shots, then this job: [About something, told by a voice](video-types.md#about-something-told-by-a-voice). A film without a story is not worth a paid job.

**Price the whole film first:** its seconds times the price of one second ([Money](#money)). Then take the first line that fits the limits of the video and the month:

1. **The whole length in one job,** with the [best model](#the-best-model-first) that the plan can run, in 1080p or 720p.
2. The same length in one job with a cheaper model that also takes the product photos.
3. A shorter film in one job, 15 seconds or longer.
4. The film is longer than the model allows: two jobs, each as long as it can be, with the same references and the same sentences for place and light.
5. **Only then** single takes beside the brand's own clips and photos. Write on the card what the whole film would have cost.

### The best model first
Models change every few weeks, so don't take the one the last film used. Before the go-ahead:
1. **Read the connection's list of video models** (on Higgsfield `HIGGSFIELD_MCP_MODELS_EXPLORE`, `action: list`, `type: video`, every page). A model that is newer than this table can be the best one.
2. **Go down the ranking** and keep those that take the product photos as references, make 9:16 with sound and hold the length, in 1080p or 720p. A model that the plan gives only as 480p drafts, free ones too, counts as refused.
3. **Price each of the first four,** then take the highest that fits the limits of the video and the month, the balance and the plan. Money is no reason to go lower while it fits.
4. **The plan refuses it:** nothing is charged, so try the next one down in the same run. Write the refused ones in your saves with the plan's name, and try them again only when the plan changed.
5. On the card: the model taken, and each better one with why not (the plan, the price, no photos).

| Rank | Model | Most | Know |
|---|---|---|---|
| 1 | Muse Video 2 | 720p, 30 s | Best with several references, acting and speech |
| 2 | Seedance 2.6, then 2.5 | 4K, 30 s | On Higgsfield only from Plus |
| 3 | Kling 4.5 Preview, then 4.0 | 1080p, 45 s; 4.0: 4K, 30 s | 4.5 is the best from one photo |
| 4 | Happy Wan | 1080p, 45 s | |

The order is OMA's choice. Muse Video 2 leads the blind votes on video made from several pictures, which is how we work; Kling 4.5 leads those on video from one picture ([Artificial Analysis](https://artificialanalysis.ai/video/leaderboard/image-to-video), [several pictures](https://intelligence.ai/leaderboard/video/multi-to-video)), read on 31 December 2026. Muse Video 2 makes 720p at most, which is fine for a post: don't pass it over for a 1080p model. The scout or the writer reads both again once a month. We have checked films from Kling 4.0 and 4.5 only.

**The limits are the owner's, the credits are the service's.** Lines 2 to 5 of [the order](#the-whole-film-in-one-job) are for a price over a limit. When the limits hold a film and the service has no credits for it, the owner decides: [Not enough credits](#not-enough-credits).

**Films for posts are made in 1080p or 720p.** Both are fine for a post. Take 1080p when the model has it and the limits hold its price, else 720p: a better model in 720p comes before a weaker one in 1080p, and the whole story in 720p before a shorter one in 1080p. **480p is only for a test that the owner asked for:** it is soft, small parts of the product can't be checked in it, and it is never posted. This holds for every play, every tool and each single clip in a film.

| Model | Seconds in one job | Product photos |
|---|---|---|
| Muse Video 2 (720p only) | 4 to 30 | Yes, up to 20 on fal |
| Seedance 2.5 and 2.6 | 4 to 30 | Yes |
| Seedance 2.0 | 4 to 15 | Yes |
| Kling 4.0 | 3 to 30 | Yes |
| Kling 4.0 Flash (720p only) | 3 to 20 | Yes |
| Kling 4.5 Preview | 3 to 45 | On fal: yes. On `kling`: on [one sheet](#a-story-in-plain-sentences) |
| `fal-ai` without a key (Instant) | Too short for a whole film | No |

The tool's own schema wins over this table.

### How long
**The story decides, from about 15 to 60 seconds. There is no fixed length,** so the films of a month differ. One small joke is told in 15 to 20, a mishap and its turn in 20 to 30. A story with a second mishap, an answer with its proof, or three things compared can take 30 to 60. Don't stretch a thin idea, and don't squeeze a rich one into 15 seconds. About every 4 to 5 seconds something new happens, and the first second still opens a question that only the end closes.

| In 1080p with Kling | 15 seconds | 30 | 45 | 60 |
|---|---|---|---|---|
| Count until a charge is known | 240 credits | 480 | 720 | 960 |
| Jobs with Kling 4.5 Preview | 1 | 1 | 1 | 2 |
| Jobs with Kling 4.0 | 1 | 1 | 2 | 2 |

- **When the story needs more than the limit holds:** ask the owner once, with the length, the reason and the price of the longer and the shorter film. **Their yes to that price raises the limit of one video for this one,** up to the sum on the card, and the month's limit when they say so. The play's numbers are the start, not a ban. Until they answer, make the shorter one.
- **Muse Video 2 makes up to 30 seconds in one job,** for $2.40 on fal or OpenRouter, so most stories fit in one. A story that needs more takes two jobs, or a model that holds its whole length when the limit holds that price.
- **Plan the month in seconds, not in films:** what is left for films, divided by the price of one second. $16 up to its 90 % is 180 seconds with Muse Video 2: nine films of 20 seconds, or six of 15 and three of 30. Give a planned story the seconds it needs, and keep enough for the films still to come.
- **Two jobs:** split where the place or the time changes, never inside a talk. Both get the same product sheet or photos, and the same sentences for the people, the light and the sound, word for word. Compare the faces and clothes of both before the finish joins them: `film-1.mp4 film-2.mp4`.
- Nobody has made one longer than 15 seconds with this guide yet. For the first, look twice at the faces, the clothes and the small parts in the second half.

### Who does what
1. **The writer writes the complete script,** so that nobody has to invent anything after it: story, spoken lines, every shot with its seconds, the words on screen and the free area they stand on, who speaks and how, music and effects, the last line ([About something, told by a voice](video-types.md#about-something-told-by-a-voice)).
2. **The team lead gives it to the video maker.** On the card: the script, the photos, the tool, and the most this film may cost, after a look at what is left of the month. A script with a gap, or one that doesn't fit the money, goes back to the writer.
3. **The video maker makes the whole film from it in one job,** checks it and finishes it.

The video maker has a `terminal`. So it uses connected apps **for the video and picture tool only**: price, balance, upload, job, status, result. It opens no comments, messages, mail or posts there, and publishes nothing.

### Two ways to ask for it
Both made films that an owner liked, on 30 December 2026. Pick one on the script card. The script stays complete in both: only what goes into the prompt differs.

| | A story in plain sentences | The whole script |
|---|---|---|
| Take it for | A small everyday story: somebody wants something, the product is why it happens, and it ends on a joke or a look | A presenter who explains, two or three things compared, a trend whose shots are fixed |
| Model | Kling 4.5 Preview | Kling 4.0, Seedance |
| Spoken | 5 to 15 words in 15 seconds, only what people would really say | At the pace of the [build](video-builds.md#how-fast-people-talk) |
| Count for 15 seconds in 1080p | 240 credits, until a charge is known ([Money](#money)) | 240 credits, until a charge is known. 150 were charged at 720p |
| How | The next section | [The prompt is the whole script](#the-prompt-is-the-whole-script) |

A story comes first when the idea allows it: people act more naturally, and it feels less like an advert.

### A story in plain sentences
Write it as you would tell it to a friend, in 80 to 150 words for 15 seconds, and more for a longer one. The model finds the shots, the angles and the pauses by itself.
1. **One sentence for the place and the mood,** as a camera sees it: "a real family home on a sunny Saturday morning". Not "premium" or "cinematic".
2. **Each person once:** age, hair, clothes from top to socks. What isn't said changes between shots.
3. **What happens, in order,** one action after another, with the spoken lines in quotes where they are said, and how: "He doesn't look at her, and says, completely innocent: ...".
4. **The product is why it happens.** It is taken, looked for, needed to leave the house. Ask for one close view of it in use. With another product in its place the story must fall apart.
5. **Last, one line for light, camera and sound:** "Natural morning sunlight, real skin, relaxed handheld camera. Sound: birds, a garden hose, a light acoustic guitar. No subtitles, no added words or logos."

- **Say what is there, not what isn't.** Kling's guide warns that a list of don'ts makes mistakes more likely. "No subtitles, no added words or logos" and "no background music" are the two it needs.
- **Room to speak:** a line starts 2 to 3 seconds after its shot does. At most one short sentence a shot.
- **No view that looks up or across past the product.** "From her clog up to his face" gave a huge, blurred clog that floated before the man for 3 seconds. The product fills a close shot of its own, then comes a cut to the people.
- **What a line names is large in the picture at that moment,** and nothing else there can be meant by it. In a test a voice asked "Is that a lightning bolt?" about a tiny charm on a shoe, while the woman pointed at a red zigzag chart: it seemed to be about the chart. Give that line a close view, and take the other thing out of the story.
- **The model decides the details.** In the test an empty doormat that the prompt named was never shown. When one picture carries the joke, give that beat its own sentence, or its seconds (`3-6 s: ...`).

Example, with a made-up brand's bag:
> A warm, funny moment in a small flat on a rainy Monday morning. Ana, about thirty, short black curls, yellow raincoat, jeans, hangs THE BAG on the hook by the door and goes back for her keys. When she returns, the hook is empty. "Where's my bag?" She looks out of the window. Down in the street her flatmate Tom, tall, red beard, green jumper, cycles off through the rain with THE BAG on his back, singing. We see THE BAG up close, the drops running off it. "Tom! That's my bag!" He waves without turning round: "What bag?" Grey daylight, real skin, relaxed handheld camera. Sound: rain, a bicycle bell, a light piano. No subtitles, no added words or logos.

**The product's photos with Kling 4.5 on `kling`:** it takes one first picture, so the photos go on one sheet. Kling's own recipe is in `skill_catalog` under the id `kling-45-preview-multi-image-ref-video-m-kling`.
1. The role with `terminal` makes the sheet ([how](#logo-words-and-card-go-on-in-the-finish)): 1 to 8 photos on one black picture in the shape of the film (1080 × 1920), without the logo, numbers or labels. One photo of the whole product was enough in the tests.
2. The prompt starts with this, then one sentence that says what each panel shows and names it, such as THE BAG, with its colour and parts: `REFERENCE SHEET. The first frame is not part of the film: it is a reference sheet. The sheet is silent and is not shown: the film begins on the very next frame with a hard cut to shot 1, full frame, and never shows the sheet or its panels again. The panels are design reference only. All timings count from the cut.`
3. **Upload the sheet to Kling itself,** never as a public link: Kling refused a link that opened in a browser ("Unable to obtain media information"). `file_upload` with `filename`, `contentType` `image/png` and `size` in bytes returns an `uploadUrl` and a `ticket`. Then in `terminal`: `curl -sS -X POST "<uploadUrl>" -F "ticket=<ticket>" -F "file=@sheet.png;type=image/png"`. The answer has the link in `data.url`.
4. `image_to_video` with `kling-video-v4_5_preview`, the sheet's link as `first_image`, no `tail_image`, `resolution` `1080p`, `aspect_ratio` `9:16`, and **always a `duration`:** without one it makes and charges 30 seconds. Pass the recipe's id as `workflowSource`. A job that was refused before it started, with nothing charged, is no paid job: mend what the answer names and send it once more.
5. Wait: three films of 15 seconds in 480p took 7 to 17 minutes. 1080p can take longer.
6. Look at the frames of the first 1.5 seconds one by one, and cut off all that show the sheet, also while it fades out: it stayed for 2, 8 and 20 frames in three films. At 24 frames a second, `film.mp4@0.84-` starts after frame 20.
7. A film that fails the check is mended in the prompt, never sent again as it was.

**A test in 480p, only when the owner asks for one:** the same job with `resolution` `480p` (60 credits for 15 seconds). `finish_film.py` refuses so small a film without `--test`. When they like it, `draft_to_final_video` with its `workRef` makes that same film in 1080p, with its faults: mend those in a new job instead.

### Logo, words and card go on in the finish
**Ask for the film without a logo, without words on screen and without a last card.** A model draws them again: the logo changes its colour or nearly disappears, and words land on the product. The finish lays on the real ones ([how](#checking-and-finishing-it)). The voice, the music and the effects still come from the tool, and a logo or label on the product itself stays as in its photos.
1. **In the prompt,** as its last sentence: `No words on screen, no subtitles, no logos other than the one on the product.`
2. **A free area for the words:** a plain area above or beside the product, never on the product, a face or working hands. The script names it for each shot with words, and the shot's own sentence keeps it empty: `The plain wall above her stays empty.` It is about half of the frame's width, or a third of its height, for as long as the line is read: in less, each word gets a row of its own. No free area: another view, or no words in that shot.
3. **For a tool that takes one first picture** (Kling 4.5 on `kling`), put the photos on one sheet: `python3 -I <product-video>/scripts/brand_refs.py refs --brand <brand> --photo <photo> --photo <photo>`. `<brand>` is the brand record's folder, the one with `config.yaml`. It prints which photo is where. The lowest row of `sheet.png` is the logo, so paint it black: `ffmpeg -v error -y -i refs/sheet.png -vf "drawbox=y=1590:h=330:color=black:t=fill" -frames:v 1 sheet.png`. The tool never gets `logo.png` or `card.png`.

- **The first words are there by second 1,** also when the trend opens without any: many people watch without sound. Each line stays for about 1 second and a quarter of a second more for each word.
- The card of the finish adds 1.8 seconds and costs nothing: leave it out of `duration` and price.
- Its line is the plan's next step in the brand's words, such as "Join the club". Never a status note, and "order" or "buy" only when the record says it is open.
- A price, and a number from the facts go on in the finish too: one wrong letter there costs a customer.

### The prompt is the whole script
Turn the script into one prompt, in this order, and leave nothing of it out:
1. **The style, place, light and product,** once, for all shots. The camera, light, places and pace are those of the script's `Filmed` line, for a trend above all: "filmed on a phone in the hand, daylight from a window, a cut every 2 seconds". The product comes "from the reference photos, unchanged" ([how](#the-product-in-the-picture)).
2. **Shot by shot,** in the order of the script: `Shot 1 (0 to 3 s), wide: ...`. Each shot has one action and its own view: close, wide, from above, in use. Where the tool has a field for each shot (`multi_prompt` for Kling 4.0 on fal), use it. On `kling`, leave `prefer_multi_shots` on.
3. **The free area** of each shot that gets words, as the script names it ([why](#logo-words-and-card-go-on-in-the-finish)). The words themselves stay out of the prompt.
4. **The voice:** who speaks, the tone and the language, then each line in quotes with its shot, and "No other speech": `One off-screen storyteller, a warm, dry British man, close to the microphone, says in English exactly: "This lamp had a problem." in shot 1.` The same description, or the same voice ID, in every film of the campaign.
5. **Sound:** "No music" when somebody speaks, and the one or two effects that matter. Only when the film [needs music](../../../functions/product-video/references/sound.md#does-it-need-music): its tempo, energy and instruments, as in the script, and "quiet under the voice". Name no artist and no song. **Kling 4.0 let the music stop between the lines in both tests,** also when the prompt asked for "no pause". So have a licensed track that matches ready for the finish (`--under`), when the film needs music.
6. **The last shot:** the last line, and the joke, the look or the product that people remember. The card follows it in the finish.
7. **What must not be there:** "No words on screen, no subtitles, no logos other than the one on the product, no other people", whatever fits.

Switch the sound on (`enable_audio` on `kling`, `generate_audio` elsewhere).

- **Something happens in every shot.** The product is picked up, turned, put on, opened, carried, used. A finger that points at a thing on a table is not a film.
- **Say how many, and say what is not there:** "exactly two shoes in the whole picture, one pair, nothing else on the floor". The model likes to add one more of whatever the photo shows.
- **A change is large and happens in the picture.** It is put on, poured, opened or swapped before the camera. It never just appears after a cut, unless the cut is the trend itself. When what changes is small, such as an earring, it gets a close view of its own: people watch on a phone. Give a photo of each end, the plain product and the finished one, with "image 1 is the end, image 2 is the start", and what comes in which order.
- **Small parts that come one by one go wrong most.** In the test the film was right for three shots, then one part landed in the wrong place and the last shot had one twice. Name the place of each part in every shot that shows it, let at most three things arrive, and count them in the last shot first: it is the one people remember.
- **A new tool or model:** first one job of 4 to 5 seconds with one spoken line, when the limit holds the test and the film. What it can't do goes the way of the table below.

### Checking and finishing it
Keep the file as it came. Then, in this order:
1. **The picture,** shot by shot, beside the real photos ([Checking a take](#checking-a-take)).
2. **Nothing written by the tool:** no word, logo or card. A card at the end is cut off (`film.mp4@0-13.2`); a word or a logo in a shot is a fault of that shot.
3. **The voice,** with the free transcriber of the [voice kit](video-types.md#making-the-voice): `.venv/bin/python -I words.py film.mp4 words.json`, with the language code when it is not English. Every line is there, word for word.
4. **The words, the logo and the ending,** with one command, from the brand record and the campaign's look:
   `python3 -I <product-video>/scripts/finish_film.py out/video.mp4 film.mp4 --brand <brand> --look <campaign>/look --words words.json --line "..." --cover <second>`
   It gives the film the size of a post, brings the sound to -14 LUFS, and keeps the tool's voice and music. **No film goes out without it,** and no word is laid on by hand: never with your own HTML, `drawtext` or `overlay`. Give it a `timeout` of 600. In `words.json`, with the seconds of the finished film:
   `[{"text": "Dry *all* night", "from": 1, "to": 3.5, "look": "title"}, {"text": "Rs. 4,000", "from": 9, "to": 11, "look": "tag"}]`
   - **`look`:** `title` is large, for the opening and for names. `line` is the default. `tag` stands on a plate in the brand's colour, for a price or a fact. `caption` is for spoken words, 2 to 4 at a time. Stars put one word in the brand's colour.
   - **The place is found for you.** The script finds the person and the product in the frames of each line, and sets the line as large as it can where it stays clear of them, of the logo and of the channels' buttons. `"place": "left"` (or `right`, `top`, `bottom`) keeps it to the area that the script names.
   - **A line without a free place is refused,** and nothing is written. So is one that is too short to read. Take the seconds it prints, cut words, or leave the line out. Never work round it.
   - **Letters that the font doesn't have,** such as नमस्ते: draw that line as a see-through picture from HTML with OMA's own Chromium (`$CHROME_PATH --headless --hide-scrollbars --default-background-color=00000000 --window-size=1080,1920 --screenshot=w1.png file://<folder>/w1.html`), and add `"picture": "w1.png"` beside its `text`. It gets its place and its check like the others.
   - **Look at `words-1.jpg`, `words-2.jpg` and so on,** beside the film: each line in full size. Every letter is as in the script, easy to read, and nothing of it is on the product, a face or a hand. A `WARN` line names a moment to look at.
   - **The ending** comes up over the lower half of the film's last picture, for 1.8 seconds: the logo, the web address and `--line`. So the last shot ends with the face or the product in the upper half. When it can't, `--card 1` is a card of its own.
   - **The same film on another account** needs another ending and another cover, or both files are the same and OMA refuses the second post: `--card 2` or `--card 3`, with the same line.
   - The small logo stands at the top right after the first second, on a plate, so that it can be read on any picture. `--watermark low` puts it lower, and `--watermark off` leaves it out when the owner doesn't want it. The ending stays. The logo comes from the record, else from the look. Without one as PNG, WebP or JPG in either, the name stands in letters: put the real logo there first, when there is one.
5. **The cover** is `cover.jpg` beside the film, from the second in `--cover`. Give each post a folder of its own.
6. **Another ending of your own,** only when the trend needs it: `--end end.png@<second>` in place of `--brand`, see-through, with the real logo and the address. It takes no words.
7. **[The first two seconds](#the-first-two-seconds).**
8. **`CREDITS.md`** has this line: `Music: made for this film, with its voice and effects, by <tool and model>.` Then run the play's check.

| What is wrong | Do this |
|---|---|
| One shot | Cut the shot out (`film.mp4@0-6 film.mp4@9-`) when the story still makes sense. Else make only that shot again, as one short job without sound, and lay it over the film: `--patch shot.mp4=6`. It covers the shot from its first frame to its last (`check_video.py film.mp4 --looks <folder>` prints the times of the cuts); look at both joins frame by frame, because one frame of the wrong shot shows as a flash. The film's voice and music go on |
| Letters, numbers, words on screen, the small logo or the ending | Free, so always fix it and finish the film again: [Words and logo are always fixed](video-types.md#words-and-logo-are-always-fixed) |
| The opening shot, twice | Another good shot of the film becomes the opening, or the idea gets another opening. **A still photo never opens a film** |
| The film needs music, it is thin or stops, and the voice is right | Lay a licensed track under the film's own sound: `--under track.mp3`. `CREDITS.md` names it too |
| A person who is seen speaking says something else, or words are missing | No other voice over a mouth that moves: [A paid take that fails](#a-paid-take-that-fails) |
| The voice says something else, and nobody is seen speaking | Take a licensed track in place of the sound (`--track`), then the voice kit and `lay_voice.py` ([Making the voice](video-types.md#making-the-voice)). The picture is paid for and stays |
| The tool can't speak, or not this language | Ask for the film without speech, then the same way |

- **Nothing else is added:** no photo cards between the shots, no still that zooms, no rings, arrows or dashed lines drawn on a photo, and no take slowed down to fill time.
- **What stays the brand's own,** full frame, between two shots: a real clip that proves something, a real screen, small print.
- **Never pay for the whole film again** because of one shot that can be cut out, covered or made again alone. What can't: [A paid take that fails](#a-paid-take-that-fails).

### The first two seconds
Most people leave here, so look and measure on the finished `video.mp4`:
1. **The picture:** `ffmpeg -v error -y -t 2 -i video.mp4 -vf "fps=6,scale=270:-2,tile=6x2" -frames:v 1 opening.jpg`. The subject is large and clear in the very first frame, and something moves from there on.
2. **The level:** `ffmpeg -hide_banner -nostats -t 2 -i video.mp4 -vn -af volumedetect -f null -`, then the same with `-ss 2` in place of `-t 2`. The first `mean_volume` is at most 6 dB under the second.
3. **The rest:** `ffmpeg -hide_banner -nostats -i video.mp4 -vn -af silencedetect=noise=-35dB:d=0.4 -f null -`. It names each stretch in which the voice pauses and no music is heard. There should be none after the opening. In a film without music, the voice may pause between sentences.

- **The film needs music, and it fades or stops:** lay a licensed track under the film with `--under track.mp3`, and finish again.
- **Only the opening is too quiet:** lift it before the finish by the dB that are missing, such as `ffmpeg -v error -y -i film.mp4 -af "volume=8dB:enable='lt(t,2)'" -c:v copy -c:a aac -b:a 192k film-2.mp4`.
- 6 dB and 0.4 seconds are our starting limits, not a study.

## Which model for which shot
| Shot | First choice | Else |
|---|---|---|
| A presenter speaks, same face and voice | Seedance 2.5 with character still, product photos and voice sample | Kling 4.0 with the same references |
| Hands use the product | Seedance 2.5 with product photos | Kling 4.5 Preview on fal, or Kling 4.0 |
| It must start on the real photo | Kling from a first picture | Seedance from a first picture |
| Life around the product | Seedance from text, 9:16 | Kling |
| Close detail, label, small print | **No model.** The real photo | The real clip |

- This order is our starting point, not a test result. Follow the campaign's own take ledger once it has one.
- **Ask for `9:16` in the setting,** not only in the prompt. Crop a first picture to 9:16 before you use it: Seedance 2.5 copies its shape, and Kling 3 Pro on fal has no setting for the shape.
- **Set the length yourself:** the length of the film, or the beat plus 1 second for a single shot. Never leave it on `auto` or `-1`: length is price.
- **Sound:** on for a whole film, and for another opening that has its own spoken line (with "no music" in its prompt). Off only for a shot that is laid over a film with `--patch`, because the film's sound goes on there. On Seedance and Kling 4.0 it costs the same either way; on Kling 3 Pro sound costs more.
- On BytePlus and fal, a Seedance job takes a first picture or reference photos, never both.

## Making a take
1. **Before:** write the prompt, collect the references, get the price ([Money](#money)), write the ledger line. Then submit **once** and save the job ID on the card at once. Ask for the status every 30 seconds or slower, unless the tool names a time.
2. **After:** download the file at once, and save the result link on the card with the day and hour.

### References need a public link
Most tools fetch each photo or voice sample from a public `https` link. They can't read a file on this machine.
1. Take the link the brand's own site already has, when it opens the picture itself without a sign-in.
2. Otherwise the role with `terminal` puts the files in one folder and runs `hermes --run-module hermes_cli.oma_workspace.public_files publish <folder>`. It prints a link for each file.
3. Read `expires_at` in the answer. Without a public Console address a link works for about an hour, so start the jobs right away.
4. After the last take, run the same command with `delete <id>`. Links that expire by themselves need no `delete`.
5. Never paste a picture as base64 text into a call. Never publish a photo the brand has not shown in public yet, unless the owner said yes.

### `higgsfield-mcp`
1. `HIGGSFIELD_MCP_MODELS_EXPLORE` with `action: get` and `model_id: seedance_2_5` shows the settings.
2. `HIGGSFIELD_MCP_MEDIA_IMPORT_URL` for each reference (50 MB at most). Keep the `media_id`; generation takes no links.
3. `HIGGSFIELD_MCP_GENERATE_VIDEO` with `get_cost: true` gives the price and starts nothing.
4. The same call without `get_cost`: `mode: omni_reference`, `aspect_ratio: 9:16`, `duration`, `resolution`, `generate_audio`. Each `media_id` goes in `medias` as `value`, with the role step 1 shows: `image_references` for photos, `audio_references` for the voice.
5. `HIGGSFIELD_MCP_JOB_STATUS` with `jobId`. Wait `poll_after_seconds` between calls. The result has the link.

- Leave `use_unlim` off, unless the owner asked to use free generations.
- Never call `HIGGSFIELD_MCP_REVEAL_GENERATION`: it confirms rights in the owner's name.

### `kling`
1. `who_am_i` lists the models, settings and inputs of this account. Use only what it returns.
2. Pick the tool: `omni_ref_video` with `kling-video-v4_0` for product photos and a voice; `image_to_video` for a first picture (`first_image`); `text_to_video` for neither.
3. Give photos and the voice in `inputs`, as public links with the slot names `who_am_i` shows. Give PNG or JPEG: it refused a WebP photo. A role with `terminal` uploads them with `file_upload` instead ([how](#a-story-in-plain-sentences), step 3): Kling can refuse a link that works in a browser.
4. `query_membership_and_credits` directly before the job. Stop when the balance is zero or unknown.
5. Submit with `model`, and with `prompt`, `duration`, `aspect_ratio` and `resolution` as `{name, value}` pairs in `arguments`. Save `generationId` and `creditsConsumed`.
6. `query_tasks` with that `generationId`, until `works` has the video. When a link has expired, call it again for a new one.

- `kling-video-v4_5_preview` makes 1080p directly; `480p` is for a test the owner asked for. Here that model takes a first and last picture; product photos go on [one sheet](#a-story-in-plain-sentences). 1080p with Kling 4.0 needs a paid Kling membership.
- Voices are still being rolled out by account. When `who_am_i` shows none, make no presenter with Kling.

### `fal-ai`
1. `FAL_AI_SUBMIT_ASYNC_JOB` with `model_id` and `input`. Save the whole `request_id`.
2. `FAL_AI_GET_QUEUE_REQUEST_RESULT` with the same `model_id` and `request_id`. It is free and also tells the status.

- **With the owner's key:** `bytedance/seedance-2.5/reference-to-video` (`image_urls`, `audio_urls`, named `@Image1`, `@Audio1` in the prompt), `kling/v4.5-preview/reference-to-video` (1 to 9 `image_urls`, no voice sample) or `kling/v4/reference-to-video`. Set `aspect_ratio`, `duration` and `resolution`.
- **Drafts,** only for a test the owner asked for: Seedance 2.5 with `draft: true`, then `bytedance/seedance-2.5/draft/complete`. Kling 4.5 with `resolution: 480p`, then `kling/v4.5-preview/draft-to-video`. Both take the `draft_id`, for 14 days.
- **Instant:** copy the full example for the model from the tool's schema, and change only the prompt and the picture link. Any other field is refused. For Kling 3 Pro, `fal-ai/kling-video/v3/pro/image-to-video`, give `start_image_url` cropped to 9:16 and set `generate_audio: false`.
- Don't use `FAL_AI_RUN_MODEL_SYNC` or `FAL_AI_SUBSCRIBE_ASYNC_JOB`. When they time out, the paid job goes on.

### `byte-plus-ark`
1. `BYTE_PLUS_ARK_CREATE_VIDEO_TASK` with `model` (`dreamina-seedance-2-5-260628`), `ratio: 9:16`, `duration`, `resolution`, `generate_audio` and `watermark: false`.
2. In `content`: one `text` item, each photo as `image_url` with `role: reference_image`, the voice as `audio_url` with `role: reference_audio`.
3. `BYTE_PLUS_ARK_GET_VIDEO_TASK` with `task_id`, until `succeeded`. The link is in `content.video_url`. **It works for 24 hours.**

- Draft: Seedance 2.5 with `draft: true`. Finishing a draft through this tool is not confirmed.

### `openrouter`
1. `OPENROUTER_LIST_VIDEO_MODELS` shows what each model can do and costs. Kling was not in the list on 29 December 2026.
2. `OPENROUTER_CREATE_VIDEO_GENERATION` with `model: bytedance/seedance-2.5`, `aspect_ratio: 9:16`, `duration`, `resolution`, `generate_audio`, and photos and voice in `input_references`.
3. `OPENROUTER_GET_VIDEO_GENERATION` with `job_id`, until `completed`. Then `OPENROUTER_GET_VIDEO_CONTENT` fetches the file. Do it at once: the stored copy ends at `expires_at`.

## The product in the picture
1. **Look at the photos before the product is chosen.** One confirmed photo shows all that the format needs: the whole front, standing, down to the hem or the base, and each side that will be seen. No photo does: take another product for this format, or another format for this product. A dress that was only photographed on a seated woman is not filmed standing.
2. **Give the real photos you have, up to 4:** the whole product, the side people will see, the label, the size in a hand. Only the brand's own. One clear photo of the whole product is enough for a film that keeps to about that view.
3. **Say it in the prompt:** "the <product> from the reference photos, unchanged", then its shape, colour, number of parts and where each part sits.
4. **It moves as things move in use.** Tilted in a hand, worn, carried, seen a little from the front: fine, when every part you can see is as in the photo. **Never a pose, a length, a side or a shape that no photo shows:** the sole, the inside, the back, a standing skirt. Never turn that into "keep it still".
5. **Hands come in from the side of the camera,** as when somebody shows a thing, never round from behind it. A presenter holds it in front or stands beside it. In a close view they move along a part that the photo shows, or point at it. They don't pinch, lift or pull it into folds that the real one doesn't have.
6. **Start with the shot where the product is largest.** When the model can't hold it there, make no other product shots with it.
7. **Compare every shot with the originals,** side by side: outline, length, folds, parts, colour, label, logo, size. One difference is a fail.
8. **After a fail, cut the shot out or make that shot again.** When the second try fails too, use the real clip there, or a photo, but [never a photo as the opening](#checking-and-finishing-it). Never blur, crop or cover a wrong product to save the take.
9. Never show a result, a test, a screen or a before-and-after with a generated take.

## A presenter
1. **Make one still of a made-up grown-up.** Plain clothes, no logo, no uniform, no likeness to a known person. Never start from a photo of a real person.
2. **Make one voice sample of 5 to 10 seconds** (`mp3` or `wav`) that says the brand's name right. In Higgsfield: `HIGGSFIELD_MCP_GENERATE_AUDIO` with a voice from `HIGGSFIELD_MCP_LIST_VOICES`. In Kling: a voice from `voice_list`. Elsewhere: the speech of the first good take, cut out by the role with `terminal`. Never a real person's voice.
3. **Use the same two files in every take of the campaign,** and the same words for the person in every prompt.
4. **Give the line word for word** at the end of the prompt: `Says, quickly and lively, as to a friend: "..."`. 3 to 3.5 words a second ([How fast people talk](video-builds.md#how-fast-people-talk)).
5. **No label in the picture,** also not on the cover. The channel labels the post: its AI setting is on, or, for Instagram, Facebook and Threads, the file carries the mark of `mark_ai.py` and the caption says nothing about it ([where](social-publishing.md#ai-made-images-and-video)).

- The presenter shows and explains. They are **never a customer**, a member of the team or an expert.
- They never say "I bought", "I use it" or "it changed my life", in any words, and never give a result the brand record does not hold.
- **BytePlus refuses reference pictures with a real-looking face.** It accepts one of its own ready-made characters (`asset://<ID>`), or a still made from text with Seedream 5.0 (`BYTE_PLUS_ARK_GENERATE_IMAGE`) in the same account, unchanged, for 30 days. Whether fal.ai and OpenRouter refuse such faces is not confirmed: test one cheap draft first.

## Money
1. **Get a price before each paid call,** and write it in the ledger.
2. **The limits come from the play** and the owner's budget; the lower one wins. Add the price to what the video and the month have cost. Over 90 % of a limit: don't make the call, and say so on the card.
3. **Cheap draft first:** the lowest resolution, the real length. Check it, then finish that draft by its ID. A new job at a higher resolution makes a different video.
4. **A retake only for a hard fault,** and only of the shot that has it: wrong product, broken hand or face, wrong or missing words, wrong voice. "Could be nicer" is not one. What to do then: [A paid take that fails](#a-paid-take-that-fails).
5. **Record each paid call right after it,** also a failed one that was charged: `hermes --run-module hermes_cli.oma_campaigns spend-record <tool> <cost in dollars> --key <take name and try> --note "<video, shot>"`. For credits without a dollar price, record 0 and write the credits in the note. A role without `terminal` writes the cost on the card, and the role with `terminal` records it.
6. **Own credits before the Composio wallet,** unless the owner prefers otherwise.
7. **Credits of one service never pay for another.** Kling credits do nothing on fal.ai or Higgsfield.

| Connection | How to get the price |
|---|---|
| `higgsfield-mcp` | `get_cost: true`, in credits |
| `kling` | It gives no price before the job. Count 10 credits a second for Kling 4.0 at 720p, with or without sound (charged on 29 and 30 December 2026: 40 for 4 seconds, 50 for 5 with sound, 150 for 15), so 180 for a film of 18 seconds. A 480p test with Kling 4.5 Preview was charged 4 a second. **No 1080p film was charged yet: count 16 a second** for Kling 4.5 and 4.0, from what fal takes for the same models. For another model, ask the owner for a credit limit. The last `creditsConsumed` per second is your next quote. |
| `fal-ai` with a key | `FAL_AI_GET_PRICING`, times the seconds |
| `fal-ai` Instant | From $0.04 a second or $0.19 a clip, **$2 at most for one job**. The price of each model is not listed: count $2 until a charge is known. |
| `byte-plus-ark`, `openrouter` | The table below, or the model's token price |

Dollars for one second of 9:16 video, without a video as reference:

| Model | 480p | 720p | 1080p |
|---|---|---|---|
| Muse Video 2 on fal (own key) or OpenRouter, with sound | - | 0.08 | - |
| Seedance 2.5 on BytePlus or OpenRouter | 0.10 | 0.23 | 0.57 |
| Seedance 2.5 on fal, own key | 0.22 | 0.47 | 1.16 |
| Kling 4.5 Preview on fal, own key | 0.07 | - | 0.25 |
| Kling 4.0 on fal, own key | - | 0.16 | 0.24 |

Finishing a fal draft costs the full 1080p price on top of the draft. Higgsfield quoted 3, 7 and 16 credits a second for Seedance 2.5 on 15 December 2026, and its guides give 2.75 for Muse Video 2 (read on 1 January 2027, not charged yet). Prices change: this table is for planning, the tool's own price decides.

## Checking a take
`vision_analyze` opens pictures, not videos. Use `video_analyze` when you have it. Otherwise the role with `terminal` downloads the take and makes a picture sheet with the `clips` command of `product-video` ([clips](video-types.md#clips)), and you look at the sheet beside the real photos.

| Look at | It fails when |
|---|---|
| Hands | Not five fingers, a grip that could not hold it, something passes through something, or they reach round from behind the product |
| Face | It changes, the eyes or teeth are wrong, or it looks like a known person |
| Letters and logos | Any that isn't on the real product, or one on the product that is wrong |
| Product | Shape, length, folds, parts, colour, label or size differ from the photos in any used frame |
| How many | There is one more or one less than there should be: a third shoe, a second bag. Count in every frame, also at the edges and behind |
| Words | A transcript does not match the line word for word, brand name included |
| Honesty | Somebody seems to be a customer, or a result is shown |

- **Nobody on the team can hear, so a transcript does.** The voice kit has a free one: [Making the voice](video-types.md#making-the-voice). A spoken line in a take that the transcript doesn't match is not used.
- **In a whole film, judge each shot** and write its seconds with its verdict.
- Use the good seconds of a bad take before you pay for another, at their normal speed. Write the verdict and those seconds in the ledger.

## A paid take that fails
A take was paid for, and the check finds a [hard fault](#money) in it. The owner expects the video they paid for. **Never swap it for another kind of video unasked:** no voice over cards in place of a person who speaks, no drawn or photo film in place of a filmed one. This also holds when the script, the go-ahead or an older plan names a fallback or says "no retake". Words and a logo that OMA laid on are not such a fault: [they are always fixed, for free](video-types.md#words-and-logo-are-always-fixed). For the rest, go down this list:

1. **Mend it for free** when the fault is then gone and it stays the same video: [What is wrong](#checking-and-finishing-it). A wrong line may be cut out with its picture, or from the sound alone where a screen or a card covers the mouth, when the story still makes sense and the rest keeps in step.
2. **Make it again** when the limits of the video and the month, its paid jobs and the account's balance hold the price. Don't ask: the limit is the owner's yes. Only the shot with the fault; the whole take only when the fault can't be mended or patched, such as the wrong words of a person who is seen speaking. Change what caused it first, such as a shorter line or a slower one.
3. **Ask the owner** when a limit or the number of paid jobs doesn't hold it, or when the second try fails too. When only the account's balance is too low: [Not enough credits](#not-enough-credits).

**How to ask:** the video maker publishes the best take as a preview, finished as far as it can be, and blocks the video card with `kanban_block`, kind `needs_input`:
- **Title:** what to decide, such as "Choose what to do with Saturday's Reel".
- **Reason:** the link of the preview, what is wrong and at which second, what was spent, what another try costs, and which limit it goes over.
- **`options`:** "Make it again", "Use this take" and "Make it without the video tool".
- Leave out "Use this take" when the product is wrong, or when what is said or shown is not true.

Until they answer, save no other video in its place. A post whose time passes moves to the next free day. "Make it again" is a yes to the price on the card, and raises the limit of this one video to it. "Use this take" still goes through Approvals like every post.

## Not enough credits
The owner connected a video tool and gave it a budget, so they expect its films. When its account can't pay for one, that is a blocker for this video, and the owner decides. **Never make it without the tool unasked,** also when an older plan says that nothing waits for the tool.

**It is this blocker when all three are true:**
1. A video tool is connected, and the limits of the video and the month hold the film.
2. Its account can't pay: the balance is below the price, the plan has none of the models that fit, or the tool refused the job for credits. Read the balance and get the price of **each** model in the order above first. "Free plan" or "few credits" alone is no reason.
3. No other connected tool can make the film inside the limits.

When the balance holds a whole film from line 2 or 3 of [the order](#the-whole-film-in-one-job), make that one and don't ask. A limit that is reached is not this blocker: the owner set it, so the play's fallback goes on. One exception: a take of this video was already paid for and failed ([A paid take that fails](#a-paid-take-that-fails)).

**Who asks:** the orchestrator, on the go-ahead card, before the video card starts. When the job is refused later, the video maker, on the video card. Block that card with `kanban_block`, kind `needs_input`:
- **Title:** what to do, such as "Add Higgsfield credits for Tuesday's Reel".
- **Reason:** which service is short, what it holds, what this film costs with which model, the monthly limit they set, what waits, and where to add credits (the service's own billing page). Say that the limit is only a cap and buys no credits.
- **`options`:** "I added credits", "Make this one with free tools" and "Only free posts from now on". When the balance holds a film from a model that takes no product photos, offer it too, with its price: "Use Kling 3.0 for 24 credits". Say in the reason that the product may look less exact.

**One question for one service.** While it is open, queue no other paid job for that tool and make no second card. Replies, research, and images and carousels from the brand's photos go on, and one of those can take the slot.

**After the answer:**
- **Credits added:** read the balance again, then go on with the same script. Still too low: ask again with the new numbers.
- **Free tools, this one:** make this post the play's free way, without any paid call. The next one that the account can't pay for is a new question.
- **Only free posts:** make this one and all later ones, videos and pictures, the free way, and don't ask again, also in a new month or when the balance is full. Write the answer with its date at the top of the campaign's notes, and say in each weekly review that the paid tool is off. Only the owner turns it on again.

**Free** means the brand's own photos, clips and screens, drawn pages, and films made with the play's own scenes, voice and music. Gemini costs money too, from the Composio balance, so a free post has none of it.

Never buy credits, start a trial or change a plan: that is the owner's money.

## When it does not work
| What happens | Do this |
|---|---|
| **No connection** | Make the video from the brand's own clips and photos. Tell the owner once where to connect a tool: Campaign → Tools. |
| **Out of credits** | Stop, and ask the owner: [Not enough credits](#not-enough-credits). |
| **Refused prompt** | Read the reason. When a harmless word was misread, say it more plainly and try once. Otherwise, or when it is refused again, use the real photo. Never try to get round a safety check. |
| **Refused reference** | Check that the link still opens without a sign-in. For a face, see [A presenter](#a-presenter). |
| **Slow job** | Wait, and ask for the status of the same ID. After 30 minutes leave the ID on the card and look again later. |
| **No answer, or no job ID** | It may be running and paid for. Write it in the ledger and look at the balance or the service's job list. Still unclear: count it as paid and use the real photo. |
| **Two failed tries of one shot** | Stop. Leave the shot out, use the real clip or photo, or change the beat. The opening is never a photo. When the video is another kind without that shot, ask the owner: [A paid take that fails](#a-paid-take-that-fails). |

**Never start a second paid job for the same take** while the first may still be running, in this tool or another.

## Sources
- **Composio tools:** [fal_ai](https://docs.composio.dev/toolkits/fal_ai.md), [higgsfield_mcp](https://docs.composio.dev/toolkits/higgsfield_mcp.md), [byte_plus_ark](https://docs.composio.dev/toolkits/byte_plus_ark.md), [openrouter](https://docs.composio.dev/toolkits/openrouter.md), [Instant](https://docs.composio.dev/docs/instant-tools.md)
- **fal.ai:** [Seedance 2.5](https://fal.ai/models/bytedance/seedance-2.5/reference-to-video/llms.txt), [Kling 4.5 Preview](https://fal.ai/models/kling/v4.5-preview/reference-to-video/llms.txt), [Kling 4.0](https://fal.ai/models/kling/v4/reference-to-video/llms.txt), [Kling 3 Pro](https://fal.ai/models/fal-ai/kling-video/v3/pro/image-to-video/llms.txt)
- **BytePlus:** [create a task](https://docs.byteplus.com/en/docs/ModelArk/1520757), [get a task](https://docs.byteplus.com/en/docs/ModelArk/1521309), [prices](https://ai.byteplus.com/ark/region:ap-southeast-1/docs/model-pricing), [faces](https://ai.byteplus.com/ark/region:ap-southeast-1/docs/seedance-portrait-asset-guide), [activation](https://ai.byteplus.com/ark/region:ap-southeast-1/docs/seedance-model-activation-usage-and-refund)
- **Kling:** [guide](https://kling.ai/app/mcp/guide) (its text needs a browser and was not read), [tools](https://github.com/klingai-developer/claude-plugin/blob/HEAD/skills/kling-ai/references/mcp-contract.md), [models](https://github.com/klingai-developer/claude-plugin/blob/HEAD/skills/kling-ai-generate-video/references/model-routing.md)
- **Higgsfield:** [plans](https://higgsfield.ai/pricing.md), [models](https://github.com/higgsfield-ai/skills/blob/HEAD/higgsfield-generate/references/model-catalog.md), [our quotes](../../../functions/screen-tutorial/references/host-tier.md)
- **OpenRouter:** [video guide](https://openrouter.ai/docs/guides/overview/multimodal/video-generation.md), [video API](https://openrouter.ai/docs/api_reference/videos.md), [model list with prices](https://openrouter.ai/api/v1/videos/models)
