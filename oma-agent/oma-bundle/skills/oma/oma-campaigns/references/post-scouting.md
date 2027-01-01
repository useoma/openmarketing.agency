# Trend scouting for posts

For a play that takes its carousels, single images and TikTok photo posts from trends, such as `product-social`. The scans, the research levels, the month's sum and `trends.md` are those of [Trend scouting](trend-scouting.md); this says what is different for still posts.

## How it looks
With the `oma-post-research` skill, and only with it: load it with `skill_view` and follow its steps. `find` judges a post by its likes and comments (Instagram) or its views (TikTok photo posts) against the **same account's other still posts**. `look FOLDER ID...` downloads every page: never put a post on the list that you haven't looked at page by page.

- **With `getanyapi` among the campaign's `integrations`:** `cell`, then `find --reads`. `--search` searches TikTok photo posts by words, `--tag` an Instagram hashtag. One paid read costs about $0.001 to $0.002.
- **Without it:** the free way. Instagram can't be read, and of a TikTok photo post only its first picture and its views, and only from known creators and competitors. Say so under "Searched".
- **The folder:** `<your saves folder>/posts/<date>`. `creators.txt` is the same file as for videos.

## How much
Videos and posts share the limit of the first research and of each scan. In such a play these sums replace those of the video searches:

| | The first research | Each scan after it |
|---|---|---|
| Videos | `--budget 0.35` | `--budget 0.06 --accounts 35` |
| Posts | `--budget 0.15`, 8 to 10 searches and 3 to 5 tags | `--budget 0.04 --accounts 12`, 3 searches and 2 tags |
| Posts to look at | 15 to 20, up to 30 while [the list is short](trend-scouting.md#a-short-list) | Free: up to 5. Light: up to 6. Standard and Deep: up to 8 |

- A scan that does the two extra reads of [creator-style videos](trend-scouting.md#for-creator-style-videos) gives its videos `--budget 0.05`.
- **Write the cost down** like a video search, with its own key: `spend-record getanyapi <usd> --key <YYYY-MM-DD>-<HHMM>-posts`.
- **Competitors' posts once a week,** and in the first research, with `--competitors <file>` in `cell` and in `find`. The file is `competitors-posts.txt` beside [`competitors.txt`](trend-scouting.md#competitors): the 5 closest of them, so that the searches still get their part. Each is judged against its own usual.

## What counts as rising
All of these:
1. **It beats its own account:** at least 3 times the usual of that account's other still posts.
2. **More than one did it, and you looked at every page:** 2 accounts that don't belong together. One is enough when it is a competitor's post with at least 5 times its usual.
3. **It is not over:** the newest good one is less than 60 days old (a competitor's: 90).

A paid ad proves nothing. One example goes under "Watching", as a video does.

## The gates
One "no" is enough:
- **Fit and safe,** as for [videos](trend-scouting.md#the-gates): one true thing of this brand fills it, and it needs no fake customer, test, result or claim.
- **Can be made:** page by page, from the brand's photos, screens and drawn pages, or with a connected image tool from its real photos ([which ways there are](../plays/product-social/rules.md#posts-from-trends)).
- **The photos and the payoff:** open the photos you would name. They show every side, pose and detail the pages need, and what people swipe or save it for can be shown with them. If not: another product, or drop it.

## The posts' part of the list
Posts have their own part in `trends.md`, after the videos' "Use", so neither pushes the other out. At least 6 (`min_post_trends_ready`) and at most 10 (`max_trends_ready_per_list`). **At least 2 of them are for a single image and 2 for a carousel,** because the week has slots for both and one can't fill the other's. With fewer, go on: [A short list](trend-scouting.md#a-short-list). **Without `getanyapi` there is no least number for posts:** the free way can't read Instagram and sees only the first picture of a photo post. Keep what it finds, and finish the scan.

```md
## Posts: use
### <short name in our own words>
Found: <date>
Seen: <2 or more links that were looked at, each with its numbers, how many times the account's usual, the date, and "competitor" when it is one>
Page 1: <what is on it, picture and words, in our own words>
What makes people swipe/save: <one line>
Pages: <one line for each page; "one" for a single image>
How its pictures are made: <camera or drawing, light, ground, angle, how the product lies or is held, where words stand>
Frames: <the folder with the saved pages of each post under "Seen">
For us: <our true thing>, material <photo names>, made with <existing photos | the image tool>
Use by: <date, at most 21 days after it was found; it never moves>
```

- Under "Saved", "Watching" and "Dropped" a post entry starts `- (post) <name>`. Posts have their own room there: 10 saved and 5 watching, beside the videos'.
- Copy no words, pictures or faces, and write no layout so exact that somebody would copy it.
