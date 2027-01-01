# Pictures with the product

New pictures for a still post, made by a connected tool from the brand's real photos. The play's rules and limits win over this file. Prices, models and tool names were read on 1 January 2027 in public documentation. No picture was made or paid for with them: try a new model on one picture first.

**Gemini, two ways.** `GEMINI_GENERATE_IMAGE` takes only words. Use it only when the owner picked Gemini for pictures, for pictures without the product, and never for the product itself. Otherwise the tool they picked makes those too. Google's own picture models, called Nano Banana, do take photos when a connected tool runs them, and are a good first choice there.

## Before the go-ahead
1. **The connection:** the tool the owner picked for pictures at the setup, which may be another than the one for videos. With more than one, the same order as for [videos](generated-video.md#which-connection).
2. **The model:** read the tool's own list and price, because models change every few weeks. Keep those that take the photos as references and make a picture at least 1080 px wide. Take the highest in the ranking below that fits the limit, the balance and the plan.
3. **The price** of all the post's pictures, with one remake, goes on the go-ahead card.

The ranking, from the votes on picture editing ([Artificial Analysis](https://artificialanalysis.ai/image/leaderboard/editing)): GPT Image 2.6 Sunburst, Nano Banana 3, Kling Image 4.0, Seedream 5.5, Seedream 5.0 Pro, Nano Banana 2, Nano Banana Pro, Seedream 5.0 Lite, Seedream 4.5. The votes don't say which model keeps a product the same: [the check](#check-each-picture) does. **GPT Image 2.6 Sunburst comes first** wherever the tool has it and the pictures' part of the limit holds it. Nano Banana 3 is next: second in the votes, up to 14 photos, 4:5, and about $0.06 for a 2K picture (our estimate from its token price).

## The tools
| Connection | How | Models with references, and dollars for one picture |
|---|---|---|
| `higgsfield-mcp` | `HIGGSFIELD_MCP_MODELS_EXPLORE` (`type: image`, `input: image`), `HIGGSFIELD_MCP_MEDIA_IMPORT_URL` for each photo, then `HIGGSFIELD_MCP_GENERATE_IMAGE`, first with `get_cost: true` | `gpt_image_2_6`, `nano_banana_3`, `nano_banana_pro`, `seedream_v5_pro` (up to 10 photos). In credits: `get_cost` says. On 1 January 2027, for 4:5 at `resolution: 2k`: `gpt_image_2_6` 2 at `quality: high` (charged, a reference photo included) and 1.75 at `medium`, `nano_banana_3` 0.75 |
| `kling` | `who_am_i` for the models and their inputs, then `image_to_image` | Kling Image 4.0 when it is listed. Price not checked: make one picture, read `creditsConsumed`, and count that for the rest |
| `fal-ai` with the owner's key | `FAL_AI_GET_PRICING`, then `FAL_AI_SUBMIT_ASYNC_JOB` with the photos in `image_urls` | [`google/nano-banana-3/edit`](https://fal.ai/models/google/nano-banana-3/edit/llms.txt) by tokens, about 0.06 for `resolution: 2K`. [`fal-ai/nano-banana-pro/edit`](https://fal.ai/models/fal-ai/nano-banana-pro/edit/llms.txt) 0.15 (up to 14). [`bytedance/seedream/v5/pro/edit`](https://fal.ai/models/bytedance/seedream/v5/pro/edit/llms.txt) 0.07 up to 1536 × 1536, 0.14 above, and 0.0045 for each photo after the first (up to 10). [`fal-ai/bytedance/seedream/v4.5/edit`](https://fal.ai/models/fal-ai/bytedance/seedream/v4.5/edit/llms.txt) 0.04 (up to 10) |
| `byte-plus-ark` | `BYTE_PLUS_ARK_GENERATE_IMAGE` with the photos in `images`, `watermark: false` | `dola-seedream-5-5-261028` 0.02 to 0.035, and 0.008 for each photo. `dola-seedream-5-0-pro-260628` 0.023 to 0.045, and 0.003 for each photo after the first. `seedream-4-5-251128` 0.04 ([prices](https://ai.byteplus.com/ark/region:ap-southeast-1/docs/model-pricing)) |
| `openrouter` with the owner's key | `OPENROUTER_LIST_IMAGE_MODELS`, then `OPENROUTER_GENERATE_IMAGE` with the photos in `input_references` | `google/gemini-nano-banana-3` by tokens (up to 14 photos). `bytedance-seed/seedream-5-5` 0.02 to 0.035, and 0.008 for each photo. `bytedance-seed/seedream-5-0-pro` 0.045 to 0.09, and 0.003 for each. `openai/gpt-image-2.6-sunburst` charges by tokens: about 0.034 at `quality: medium` and 0.041 at `high` for 1024 × 1536, up to about 0.10 for larger ones, and the photos on top. Count 0.10 until a charge is known. `google/gemini-3-pro-image` charges by tokens too: read the charge after one picture ([models](https://openrouter.ai/api/v1/images/models)) |
| `fal-ai` without a key (Instant) | Only when the tool's own example for a model takes a picture link. Not checked | Else make the post from the brand's photos |

The photos need a public link: [References need a public link](generated-video.md#references-need-a-public-link). Composio's pages: [higgsfield_mcp](https://docs.composio.dev/toolkits/higgsfield_mcp.md), [fal_ai](https://docs.composio.dev/toolkits/fal_ai.md), [byte_plus_ark](https://docs.composio.dev/toolkits/byte_plus_ark.md), [openrouter](https://docs.composio.dev/toolkits/openrouter.md).

## Make it
- **References:** the real photos of exactly this product: the whole of it, the side that will be seen, a close detail.
- **Prompt:** "the <product> from the reference photos, unchanged", with its shape, length, colour, print and parts. Then the place, light, angle and how it lies or is held, as the post's entry says its pictures are made, in our colours. "No words, no logos added." The words of the post are set on it afterwards.
- **Shape:** 4:5 where the model has it, else crop. Ask for 2K or the nearest size. Nothing under 1080 px wide is posted.
- **Never a pose, a side, a length or a detail that no photo shows.**
- One job for each picture. Save its ID and link on the card, and download it at once.

## Check each picture
Put it beside the reference photos and look at both with `vision_analyze`: shape, length, colour, print, details, text and hands. One difference in the product, or a broken hand or letter: remake it once with the fault named. Still wrong: drop it and use a real photo. Never blur, crop or cover a wrong product to keep the picture.

## Money
- Price first, then the ledger line (`take-ledger.md`), then the job, then `spend-record <tool> <dollars> --key <post and try>` (credits: record 0 and write them in the note).
- Pictures and films share one monthly limit, and neither may use up the other's part. **Pictures get up to 36 %** (`max_pictures_percent_of_video_tool_limit`), such as $9 of $25: at the start of the month, set aside what the planned posts' pictures cost with one remake each, and no more than that. **Films get the rest,** at least $16 of $25. In the month's last week, what the planned posts don't need goes to films. Each part stops at 90 %.
- **The account has no credits for pictures the limit holds:** [ask the owner](generated-video.md#not-enough-credits), on the go-ahead card, with the same three answers: "I added credits", "Make this one with free tools" and "Only free posts from now on". One question covers the videos and the pictures of that service. A limit that is used up is no blocker: make the post from the brand's photos.
- A job with no answer may be paid for: look at the balance or the job list before any second one.
