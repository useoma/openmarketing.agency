# Example: Hobblestow

A made-up business, to show the play producing real work. Don't copy its details into a real campaign.

## Business
Hobblestow makes one product: the Roll 18, a waxed canvas roll-top bag, 18 litres, in olive, navy, rust and sand. Two people run it. They sell at weekend markets. Online ordering is not open yet, so the site shows the range and the market dates. The brand record has 9 photos: the bag in 4 colours and from the back on a grey wall, the buckle, the seam, the bag on a bike and beside a desk. People at the market ask the same things: does it keep rain out, how do I clean it, does a laptop fit.

## Why this idea
Ideas 68 (Reels), 89 (Shorts), 84 (product close-ups), 67 (carousels), 83 (videos that answer comments) and 86 (search-first videos). Idea 79 (TikTok photo posts) starts when TikTok is on. The bag looks good up close, the questions are known, and 5 clean photos are enough for the standard tier.

## Campaign
```yaml
id: product-social
name: "Social Videos & Posts"
description: Reels, Shorts, carousels and images of the Hobblestow Roll 18, made from what is rising now with the brand's own photos and a few generated scenes, and approved a day ahead.
orchestrator: product-social__orchestrator
agents: [product-social__orchestrator, product-social__writer, product-social__video-maker, product-social__publisher]
integrations: [instagram, youtube, gemini, google-analytics, fal-ai, higgsfield-mcp, kling, byte-plus-ark, openrouter]
integration_groups:
  - {id: video-generation, name: Video and picture generation, needed: none, integrations: [fal-ai, higgsfield-mcp, kling, byte-plus-ark, openrouter]}
integration_categories: ["social media accounts", "video & audio", analytics]
goals:
  - People who cycle to work get to know the Roll 18 from its own pictures on Instagram and YouTube, and look up the next market date on the site; track views, watch time, saves and site visits, with targets after four weeks.
plans:
  - "Standard tier: 2 Reels, 2 Shorts, 1 carousel and 2 images a week. Every video is vertical."
  - "Every video goes script, go-ahead, video, check, post. The Short is its own cut of the Reel's idea."
  - "Carousels and images start from the posts on the scout's list."
  - "Story mix: some. At most 1 in 4 video ideas is a drawn story."
  - "Online ordering is not open: posts say \"See all four colours at hobblestow.example\", never buy or order."
  - "Orders, sizing and refunds go to the contact address."
  - "TikTok starts when Hobblestow adds its own TikTok app in Campaign → Tools: first a weekly photo post from the photos on hobblestow.example, and videos once the site's repository is connected."
```

## Team
| Agent | Per run | Toolsets | Skills |
|---|---|---|---|
| orchestrator | the next 3 days reserved and the due post's cards queued in order, or the weekly verdicts | file, web, skills, memory, session_search, kanban, integrations | content-calendar, analytics-and-reporting, voice-builder, media-shelf, product-video, story-video, ugc-video |
| scout | trends.md with 6 to 10 videos and 6 to 10 posts that fit, with links and numbers | file, web, vision, skills, memory, kanban, integrations | oma-video-research, oma-post-research, trend-jacking, hook-writer, product-video |
| writer | one script, one saved post, or the replies on the card | file, web, vision, skills, memory, kanban, integrations | product-video, story-video, ugc-video, short-form-video-script, reels-script, carousel-writer, caption-writer, reply-and-comment-writer, humanizer |
| video-maker | one checked video, carousel or image | file, terminal, vision, skills, memory, kanban, integrations | product-video, story-video, ugc-video, screen-tutorial, brand-look, cinetic, cinetic-studio, thumbnail-design, design-and-templates |
| publisher | each approved post live with its URL | file, web, skills, memory, kanban, integrations | scheduling-and-queue, platform-specs-and-validation |

Hobblestow sells one kind of thing, so the team uses one page of `product-video`, the physical one. It also has `story-video` for the stories and `ugc-video` for hands that show the bag.

One maker does the videos and the stills. Both come from the same few photos, need the same tools, and together fill less than one card a day. One person at the material list also sees when a picture was used before.

## First week
Every idea names its video type, from the physical page of `product-video`.

| Day | Post | Topic | Video type |
|---|---|---|---|
| Monday | Facts, material list, tools checked, first trend list, then the first posts reserved | | |
| Tuesday | Reel: "Black sky, long ride" | detail | `hero` |
| Wednesday | Short: "Does waxed canvas keep rain out?" | detail | `hero`, its own cut |
| Thursday | Carousel: "What fits in 18 litres?", 5 pages | guide | |
| Friday | Reel: "Four colours, one bag" | colours | `versions` |
| Saturday | Short: "Which colour would you carry?" | colours | `versions`, its own cut |
| Sunday | Image: the bag on the bike | in-use | |

Later weeks take other types: a `how-to` of 40 seconds, "How to clean a waxed canvas bag", `collage` for the market season, `inside` for what goes in 18 litres, a `tour` of the four colours, and once a month a `model-3d` of the roll-top closing, checked against the photos of the bag from the front and the back.

In week 3 one video idea is a story, 24 seconds: a paper map rides to work in an open basket and sees a cloud. Rain comes, and the map gets soft at the corners. It climbs into the olive Roll 18, the top rolls shut, and the drops run off. Then comes the brand's own photo of the bag on the bike. At the end the map lies dry on the desk and shows the way home. The shape is `rescue`, and the turn is line 5 of the product facts, "rain runs off". The next three ideas are not stories.

### Tuesday's script (made up)
```md
# Script: detail, `product-video` (physical), `hero`, Reel, about 17 s
Story: You believe the ride home is lost when the sky turns black, but the bag is waxed. Then the rain runs off it, and in the end only you are wet.
Built like: `hands-on-details`, after https://www.tiktok.com/@owala/video/7525578854929321229
Looks like: the thing itself, very close, fills the picture, and something is done to it in every beat; few words, a cut a second or two. Ours adds a voice and the rain, so it is longer.
Told like: nobody speaks in the trend. The order comes from its pictures: the thing lands, one close detail after another, all of it in use at the end. Beats 1 to 5 keep that order, and the lines are ours.
Point: Rain runs off the bag, and mud wipes off.
Facts: waxed cotton canvas; rain runs off; clean with a damp cloth (product facts, lines 4, 5, 9)
Material: roll-olive, roll-buckle, roll-navy, roll-bike, roll-rust, roll-sand
Mood: acoustic uplifting carefree
Voice: a dry, friendly storyteller, the same as always; the thud of the bag in beat 1
| # | Words on screen | What happens | Picture |
|---|---|---|---|
| 1 | Black sky. *Long ride* | falls, lands, bounces | roll-olive |
| 2 | Your bag doesn't mind | the camera passes close over the buckle | roll-buckle |
| 3 | Tomorrow, nobody will know | a cloth wipes the mud away | roll-navy |
| 4 | Rain runs off the bag | in use, on the bike | roll-bike |
| 5 | And off you? *Not so much* | changes from olive to rust to sand | roll-olive, roll-rust, roll-sand |
Spoken:
1 (3 s): You leave work, and the whole sky has gone black.
2 (3 s): Your bag doesn't mind, because the canvas is waxed.
3 (3 s): Mud wipes off with a damp cloth, so nobody will know.
4 (3 s): And the rain just runs off, all the way home.
5 (3 s): And off you? Not so much, I'm afraid.
Use: beat 4, roll-bike
Closing: Roll 18: which is yours? + hobblestow.example
```

- **Video card:** `drop`, `closeup`, `step` with `wipe`, `photo`, `swap`, `end`. Every line of the check says PASS. Opening `drop` with roll-olive; the track needs no credit line.
- **Look and voice:** the type set is `friendly`, the colours are the olive and sand of the shop. `brand-voice.md` says: short, dry, no exclamation marks, "bag" and never "backpack solution". So the last spoken line is "And off you? Not so much." and not "Say goodbye to wet stuff!"
- **Caption:** "Rain runs off it. Mud wipes off with a damp cloth. The Roll 18 is waxed cotton canvas, in four colours. Which one would you carry? See them all: link in bio."
- **The Short on Wednesday:** the same facts, a new cut. It opens on the word WAXED with roll-rust, uses another track and shows the seam. Title: "Does waxed canvas keep rain out? The Roll 18 bag". The description names hobblestow.example in words.
- **A comment on Tuesday:** "How much and do you ship to Leeds?" Public reply: "Thanks for asking! Send us a message and we'll help you there." One private reply gives what the product facts hold. The reply log has both.
- **TikTok, from week 5:** Hobblestow connects its app with hobblestow.example verified. The site shows 6 of the photos, so the first photo post is "What fits in 18 litres?" with 4 of them by their links. The site is not on GitHub, so no TikTok videos are made, and the review note says so once.
- **Generated:** Thursday's carousel opens on a street in the rain, made with Gemini's image tool, which the owner picked for pictures at the setup, in the grey light of the brand's photos. Every page that shows the bag has the brand's own photo of it. The caption ends with "Made with AI."
- **Video tools:** Hobblestow has connected none of the five, so the scenes make its videos. Nothing waits for one. With one connected, Tuesday's script would be one whole film of 15 seconds made from four of the photos: the olive bag goes on a back in the rain, drops run off the canvas, a hand rolls the top shut, the bike rides off, and the bag stands dry in a hallway. The team lead reads the script and passes it on with "1080p, at most 240 credits". The tool makes the voice and the music in the same job. The finish lays on the real logo, the words on the empty wall beside the bag, and the last card with hobblestow.example.
- **Thursday's carousel** takes a rising post from the list: what a rival shop's customers save, a bag laid open with its things around it, one page for each. Hobblestow has no image tool that takes photos, so its pages are the brand's own photos and drawn pages of the laptop, the lunch box and the jacket. With a tool connected, the bag would be photographed anew by the tool, from its real photos, and compared with them; the go-ahead would say "at most $0.50".
- **Not made:** "How the Roll 18 is made". The record says who sews it, but has no photos of the work. The card asks for three.

## The same play for other brands
- **An app or files:** the icon family in [`product-video`'s digital example](../../../../functions/product-video/references/example-digital.md) runs the same week, team and checks. Its videos show the real vector files and captures of the site.
- **Work done for people:** the barber's shop in [`product-video`'s service example](../../../../functions/product-video/references/example-service.md) shows its own phone clips, and only people who said yes.
- **Both kinds:** a barber's shop that also sells its own pomade runs one campaign with the service and the physical page. In a week with two video ideas, both are usually about the haircuts; the pomade gets every third idea.
