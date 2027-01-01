# Example: Fernrigg

A made-up business, to show the play producing real work. Don't copy its details into a real campaign.

## Business
Fernrigg sells one product: the Links, a chain-mail scrubber for cast iron pans, 18 × 18 cm, stainless steel, €24. It is run by Una Sorley from a workshop shop with online ordering open. The brand record has 11 photos of the scrubber (front, back, the ring at the corner, in a hand, over a pan), and 4 phone clips by Una: burnt egg coming off a pan, the scrubber under the tap, hanging on its hook, and Una rinsing a pan. Una said yes in writing to being shown in posts and in ads. People ask the same things: does it scratch, does it need soap, can cast iron get wet at all. The brand also runs `product-social` on the same Instagram and YouTube accounts.

## Why this idea
Ideas 68 (Reels), 89 (Shorts), 84 (product demos), 83 (videos that answer comments), 77 (search answers) and 85 (remakes of formats that work, by the scout). The product does something visible in two seconds, buyers have real questions, and Una wants to know which opening to use in her own ads in spring.

## Campaign
```yaml
id: ugc
name: Creator videos
description: Short vertical videos that show the Fernrigg Links to the camera, each with 2 or 3 openings tested against each other, made within a monthly budget and approved before they go out.
orchestrator: ugc__orchestrator
agents: [ugc__orchestrator, ugc__scout, ugc__writer, ugc__video-maker, ugc__publisher]
integrations: [instagram, youtube, getanyapi, google-analytics, fal-ai, higgsfield-mcp, kling, byte-plus-ark, openrouter]
integration_categories: ["social media accounts", "media generation", analytics]
integration_groups:
  - {id: video-generation, name: Video generation, needed: one, integrations: [fal-ai, higgsfield-mcp, kling, byte-plus-ark, openrouter]}
goals:
  - People who cook in cast iron see the Links by Fernrigg shown to the camera on Instagram and YouTube, and go on to order it on the site; track watch time, views and visits, with targets after four weeks.
plans:
  - "Trial: one script with hands and with a made-up presenter. The price and the monthly budget go to Una first; nothing is paid for before her yes."
  - "Light tier: one new idea a week with 2 openings. Reels on Monday and Wednesday, Shorts on Tuesday and Friday. Product social keeps its own days, and all days are booked on the shelf."
  - "Budget: at most $30 a month, which Una set, and $8 for one video. Stop at 90 %."
  - "Product social answers all comments on both accounts. Open questions under our videos go to its team lead in one message, twice a week at most."
  - "Each week, compare the openings of one idea at 7 days and start a coming idea from the winner."
  - "Keep the finished files in one folder for Una's own ads in spring. The campaign buys none."
```

## Team
| Agent | Per run | Toolsets | Skills |
|---|---|---|---|
| orchestrator | the next 3 days reserved, booked and queued, one question to the owner, or the weekly verdicts | file, web, skills, memory, session_search, kanban, integrations | ugc-video, media-shelf, voice-builder, content-calendar, analytics-and-reporting |
| scout | trends.md with up to 5 openings or formats that fit, with links and numbers | file, web, vision, skills, memory, kanban, integrations | oma-video-research, ugc-video, trend-jacking, hook-writer |
| writer | one complete script with its price, the verdict on a film, or one saved post | file, web, vision, skills, memory, kanban, integrations | ugc-video, hook-writer, short-form-video-script, caption-writer, reply-and-comment-writer, humanizer |
| video-maker | the film of one idea from its script, the cuts on the card, each passed by the check, or the updated ad files | file, terminal, vision, skills, memory, kanban, integrations | ugc-video, product-video, screen-tutorial, brand-look, cinetic, cinetic-studio, thumbnail-design |
| publisher | each approved video live with its URL | file, web, skills, memory, kanban, integrations | scheduling-and-queue, platform-specs-and-validation |

## The trial (made-up output)
Una connected OpenRouter with her own key and nothing else, so the team uses that. The other four tools on the Tools page never held back the start.

**The question on the card:**
> We'd like to make one 17-second video in two ways, so you can choose: only hands with the Links, and a made-up presenter with an "AI presenter" label.
> Price with OpenRouter today: hands $1.84, presenter $2.76, together $4.60.
> After that, one new video idea a week, each at most $8, so a month costs at most $32.
> The tool needs 4 photos of the Links. All of them are on your site already.
> Shall we make both, and how much may we spend in a month?

Una answers: "Yes, both. Not more than 30 a month." The plan gets $30, because the owner's number is lower than the play's $40. The team stops at $27.

- **Takes:** two for hands, three for the presenter. On the sheet of one, the presenter's scrubber had round holes instead of rings. The second try, with the close photo added, passed. Charged $5.52 for 6 takes, each with its line in the ledger.
- **The choice:** both previews, with what each cost, and "We suggest hands. Without an answer in 3 days we take hands." Una picks hands: "Her smile is odd."

### The script (made up)
```md
# Script: how-to, `ugc-video`, `mistake`, Reel, about 17 s
Built like: `hands-on-details`, after https://www.tiktok.com/@skims/video/7657238454173994253
Point: Cast iron needs no night in water. Hot water and the Links are enough.
Facts: steel rings; hot water, no soap needed; dry at once and oil lightly; 18 x 18 cm (product facts, lines 3, 6, 7, 2)
Material: clip-egg, take-soak, take-spread, clip-tap, take-dry, clip-hook
Mood: warm acoustic relaxed
Version: hands, voice-over
| # | Words on screen | What happens | Picture |
|---|---|---|---|
| 1 | Hot water. *No soap* | burnt egg comes off a pan in one stroke | clip-egg |
| 2 | Steel rings, no sponge | two hands spread the chain mail | take-spread |
| 3 | Rub under hot water | the rings move over the pan | clip-tap |
| 4 | Dry it at once | a cloth goes round the pan | take-dry |
| 5 | Then a drop of oil | it hangs on its hook, the pan beside it | clip-hook |
Spoken:
1 (3 s): You can clean cast iron with hot water, no soap.
2 (3 s): This isn't a sponge, it's a sheet of steel rings.
3 (3 s): So you just rub the pan under hot water.
4 (3 s): Then dry it at once, don't leave it standing wet.
5 (3 s): One small drop of oil, and it goes back up.
Use: beat 3, clip-tap
Closing: See the Links + fernrigg.example
Openings: beat 1, 3 s each. From beat 2 everything is the same.
| Opening | Words on screen | What happens | Picture | Spoken |
|---|---|---|---|---|
| a, `proof-first` | Hot water. *No soap* | burnt egg comes off a pan in one stroke | clip-egg | You can clean cast iron with hot water, no soap. |
| b, `mistake` | Please don't *soak* it | a pan stands under water in the sink | take-soak | Please don't leave your cast iron in water all night. |
Price: 2 takes for the trial, $1.84. Opening b is a third take, $0.92, made after the choice.
```

The egg coming off is Una's own clip, because it proves something. The soaking pan and the cloth only show how, so they are generated. Una's own clips carry half of this film. A brand without clips gets [one whole film](../../references/generated-video.md#the-whole-film-in-one-job) from the tool instead, with every beat as a shot of the same job.

## First two weeks (made-up output)
| Day | Post | Opening |
|---|---|---|
| Monday | Reel: "Hot water. No soap." | a, `proof-first` |
| Tuesday | Short: "How to clean cast iron without soap", its own track and last picture | a |
| Thursday, planned for Wednesday | Reel: "Please don't soak it." | b, `mistake` |
| Friday | Short: "Should you soak a cast iron pan?" | b |
| Next Monday | Reel: "Does chain mail scratch?", type `answer` | a, `question` from the scout's list |

- **Booking:** Una approved Wednesday's Reel a day late, so the orchestrator tried Friday. The shelf refused it, "product-social at 2027-02-05T12:00:00+01:00", and the Reel went out on Thursday, three days after the first.
- **The scout** read product social's list first and took over one format. On its next two scans it spent $0.08 on searches of its own, watched 14 videos and added an opening it saw in four cookware accounts and in two ads that had run for weeks: the question is written on a sticky note on the product. In our words: "A note on the thing asks what everybody asks." Type `answer`, version `hands`, material `photo-links-front`, use by 19 February. It dropped "I threw out all my sponges", because only a customer could say it.
- **The caption** of Monday's Reel ends with "Made with AI.", because one take is generated and looks real.
- **A comment** asks: "Does it work on enamel?" Product social answers on this account. The team lead sends it one share with the link and the fact from line 9.

**The review of the first idea,** 7 days after its last Reel:

| Reel | Views | Average view duration | Against the next best | Against the median |
|---|---|---|---|---|
| a, `proof-first` | 1,240 | 61 % | 1.27 times | no median yet |
| b, `mistake` | 890 | 48 % | - | no median yet |

Verdict: `winner`, `proof-first`. The third idea starts with it, because the second one already had its script. On YouTube one Short had 210 views, so the verdict there is `too early`. The file with opening a goes into the ad files, without music, because the licence of the track doesn't name ads.

**Not made:** "I've used it for a year", which the scout found under three rising videos. Nobody has said it to Fernrigg, so nobody says it here.
