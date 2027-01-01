# Public Directory Listings: rules

## What good looks like
The product is listed on every free public directory and GitHub list that fits it, the highest Domain Rating first: each listing
accurate, in its own words, with the brand's real logo and screens, and linking to the product's site. The owner's
only part is approving listings in Approvals. Everything else (finding directories, checking existing listings,
accounts, confirmation mail, codes, CAPTCHAs, forms, corrections, the weekly check) is OMA's. Directory rules and the
workflow every listing follows are in [directory listings](../../references/directory-listings.md) and
[the directories channel](../../channels/directories.md); read them first.

## How the play earns links and visitors

| What decides it | What the play does |
|---|---|
| A listing counts when it goes live and links to the product | `linkcheck.py` reads every listing each week; `report.py` counts only links it found |
| Higher-rated directories pass more authority and send more buyers | `shortlist.py` orders free directories by Domain Rating, highest first; a CAPTCHA, sign-in or email step never changes the order |
| Moderators approve plain, specific copy | `listing-copy`'s gates refuse hype, ranks, exclamation marks and facts no item holds |
| The same product everywhere, a different text on each directory | One deck, one name and URL; each fit is checked against the listings already sent |
| A steady pace looks like a real team and keeps every listing approved and followed | Five on the first day, then three a day; a parked listing gives its place to the next |
| Directories outside the catalog | Each refill adds up to 15, rated and added with `directory-add`; the searches never end and take turns between nine ways |

## Rhythm
1. **Day 1 (kickoff):** where the product is already listed (a web search for its domain and name, never a search of
   every candidate) and product facts (researcher), captures (designer), the copy deck (writer), `shortlist.py`'s
   first picks (orchestrator), the listing kit (designer).
2. **Each listing:** just before drafting, the researcher searches the picked directory for the product in the agent
   browser and records the answer (`directory-existing record`; a listing found goes to the existing-listing review,
   never a second submission), then reads its submit form (fields, limits, required, every list's options, badge and
   link rules). Only the publisher signs in to directories, so when the form sits behind a sign-in the researcher
   hands the read to the publisher: it signs in or signs up with `directory-account` on the listing inbox, reads the
   live form the same way and stops before submit. A CAPTCHA on that sign-up goes through the CAPTCHA steps in
   `channels/README.md`, ending with `publications browser-step` when OMA can't clear it: the owner only ever does
   the check, from its card in Approvals, never the sign-up form or the email confirmation. A form read from help
   pages alone, or from a public copy that the
   site's own submit links don't lead to (signed-out visitors to the real form are sent to a sign-in), is never
   drafted from: the form behind the sign-in can ask for more. When
   the read rules the directory out (paid only; sign-in only with an outside account such as Google, GitHub,
   Microsoft or Discord, which OMA's inbox account can't use; entry rules the product doesn't meet; the same site as
   another directory), it records `directory-existing skip <id> --reason paid|sign_in|not_a_fit|same_site` with a
   one-line detail. When the free listing needs the directory's badge on the product's site (whatever the
   catalog said), it records `directory-existing badge <id> --detail "<the rule>" --place any|footer|homepage` (where
   the directory accepts its badge: `any` when a "Featured on" page will do) and does what its `next` says,
   which follows the owner's badge choice: go on with the badge code for the draft, or end the read. A read that finds
   the product already listed, or rules the directory out, just ends: OMA closes the listing card that waits for it,
   so no writer run is spent and the next review refills the place. No agent can archive another one's card, so never
   ask for it. OMA finds that card by its title, so each listing card waits for its own form read only and names the
   directory in its title exactly as the catalog does. A free tier where no free slot can be booked at all (every week it offers is full) counts as
   ruled out (`not_a_fit`, "no free slot through <date>"), badge or not: parking it for the badge batch only moves
   the wait. A long queue that still books a date is fine; the draft says the date. Otherwise the
   writer runs `listing-copy` (job `fit`) and saves the
   `directory-listing` draft; the owner approves it; the publisher delivers it from its own card.
3. **Each review:** save the three commands' output, run `shortlist.py`, and do what it says: queue the picks,
   redraft refused listings, settle stuck and cleared cards, refill, the badge batch, the existing-listing review.
4. **Each week:** `linkcheck.py`, then `directory-existing live --links LINKS.json`, then `report.py`; post the note;
   queue a correction for every lost link. The second command is what makes a listing show as live: until then a
   listing sent through a directory's own form shows as sent, waiting for the directory's review.

These jobs are the campaign's schedule: `campaign-review` (twice a day) and `link-check` (weekly). Card completions
wake the orchestrator between reviews. Do not add faster model checks, and never slow them down
because few directories are left. The campaign has no end: when the catalog is used up, the searches go on.

## Running the desk
From the orchestrator's work folder, with `hermes --run-module hermes_cli.oma_campaigns` as `<oma>`:

```bash
<oma> directories --niche "<niche>" --limit 1000 > DIRS-1.json   # one file per niche that fits, the whole niche each
<oma> directories --niche "Added by a campaign" --limit 1000 > DIRS-added.json   # the ones refills added from the web
<oma> directory-existing list > EXISTING.json
<oma> directory-list > LISTINGS.json
python3 -I <listing-desk>/scripts/shortlist.py --directories DIRS-1.json [--directories DIRS-2.json ...] \
  --directories DIRS-added.json --existing EXISTING.json \
  --listings LISTINGS.json --today <today> --started <first day> --utc-offset <offset> --niche "<niche>" \
  [--queued <id> ...] [--first <n> --daily <n>] > SHORTLIST.json
<oma> directory-desk searched --way <refill.way> --query "<search>" ... --added <n>   # the researcher, after each search
```

`--first` and `--daily` only when the campaign's plan sets another pace than five, then three a day (the owner may
ask for one, such as a faster pace for a test): pass the plan's numbers on every run, never your own.
`shortlist.py` reads the owner's badge choice and badge limit from `LISTINGS.json`; never pass `--badges` or
`--badge-limit`. `--queued` names directories whose listing card is
open but not saved yet. When `refill` is `needed`, queue one researcher card with its `ask`, unless
a search card is still open. The researcher saves the search when it is done, also when it added nothing, so the next one
goes another way. Follow `SHORTLIST.json`; never pick, reorder or batch
directories by hand.

## Calling a function
Pinned versions are in `functions.lock.yaml`. Always call the pinned version.

| Output | Function | Who |
|---|---|---|
| Copy deck | `listing-copy` (job `deck`) | writer |
| One directory's fields | `listing-copy` (job `fit`) | writer |
| Captures | `product-capture` | designer |
| Logos, icon, cover, screenshots | `listing-kit` | designer |
| Today's directories, refill, badge batch | `listing-desk` (`shortlist.py`) | orchestrator |
| Live and linking, the weekly report | `listing-desk` (`linkcheck.py`, `report.py`) | orchestrator |

1. Build the input from the contract: `brand`, `listing` (job, product URL), `brief` (material ids), `material` (the
   product facts, `competitor` items, the form's `option` values), and for a fit the approved `deck`, the
   `directory` form and `earlier` (the descriptions already sent: `directory-list` gives the publications, and
   `publications show <id>` their text).
2. Gates, then the claim check (a fresh agent with `references/claim-check.md` on the pack `claimcheck.py pack`
   prints). An output that fails goes back to the function once, with its FAIL lines. If it fails again, the missing
   facts become research tasks, and the listing waits on a blocked card that names them; the next directory takes its
   place.
3. Do not edit a function's words before approval, and do not run another skill on them. The owner's edit in
   Approvals goes through the gates again before the next revision.

## The listing draft
- `platform`: the directory's id, or for a directory with a direct route the route's own ID (`automation.platform` in
  its catalog row). A direct route works only with Gmail connected through Composio: with an IMAP inbox OMA refuses the
  draft when you save it and names the ID that sends the same directory through the browser; save it with that one.
  `account`: the listing inbox; `target`: the product's host and URL; `content`: the
  fit's `title` and `text` (the form's fields only); `rationale` and `checks`: how the publisher delivers it (which
  free form, where to stop); `scheduled_at`: now, so it goes as soon as it is approved, or the moment a directory's
  free slots reopen when the form read says they are full
  ([save and deliver](../../references/directory-listings.md#save-and-deliver-a-directory-draft)).
- One draft per directory, ever. A refused draft is fixed with a new draft, which `shortlist.py` lists under
  `redraft`; a parked one keeps its own card.

## What the publisher does without anyone
- **Accounts:** one per directory, on the listing inbox, from `directory-account`. `browser_vault` fills the password by
  the `handle` it returns, with `new_password: true` on a sign-up or reset form; the publisher types a password only
  when the result has `vault_fill: false`. Never a second account, and never a password reset without the owner's yes
  ([existing account](../../references/directory-listings.md#any-other-catalog-directory)).
- **Mail:** confirmation links and codes from `directory-inbox`, every folder, Spam included; a code in an image is
  read with vision. A directory that mails from another domain is normal: the publisher reads that mail and decides
  whether it is the directory's, and never asks the owner.
- **CAPTCHAs:** cleared by OMA in the agent browser, in the order
  [CAPTCHAs and bot checks](../../channels/README.md#captchas-and-bot-checks) gives, both rounds. Keep the campaign's
  CAPTCHA setting at `ask`, so only a CAPTCHA every round failed on reaches the owner, as a card that asks for one tick.
- **Form facts:** worked out from the deck, the brand record and `publications facts`; only a fact that would be false
  if guessed (legal name, street address, phone, team size, revenue) becomes a question, answered in Approvals.
- **Images:** uploaded from the listing kit; image links from the site's own `og:image`, logo and screenshots.
- **Activity a free tier asks for:** only what the approved draft names. The listing text ends with a section
  `Done on <directory> before submitting, in <brand>'s name:` listing each act (votes by count; each review,
  comment or answer as "one or two sentences of the team's own about a related product, no links"), so the owner
  sees and approves it with the listing; the publisher fills the form from the fields above it, never from this
  section. Done on related products, never on the brand's own listing. A free tier that asks for more than three
  written posts (reviews, comments, answers) is ruled out at the form read (`not_a_fit`, "asks for <n> posts in
  the brand's name"): that is the brand posting, not a listing. So is one whose review form makes a star rating
  required (`not_a_fit`, "asks for rated reviews"): a rating says the team used that product, and the team has not,
  so any rating OMA gave would be a fake review.
- **A broken form:** two tries, a day's hold, then `site_broken`; the next directory takes its place.

## What the owner does, and only in Approvals
| What | When |
|---|---|
| Approve (or edit and approve) each listing, GitHub lists included | Five on day 1, then about three a day |
| Approve each badge pull request, and merge it | One for every five badges, after the free listings without a badge |
| Answer a fact OMA can't find and must not guess | Only when a form asks for one |
| Tick a check OMA can't clear, from its card | Only after every round OMA tries has failed |
| Let OMA reset a directory password, or enter it | Only when an account exists that OMA can't open |
| Approve a message to a directory | Only when a listing is wrong and has no edit page |

Nothing else reaches the owner: no blocked card asking to connect, confirm, choose or write. A missing connection is
never a blocker: the campaign runs on what is connected and the Overview shows the rest
([missing connections](../../channels/README.md#a-missing-connection-is-never-a-blocker)). The one exception is a
tool another campaign connects, such as GitHub for badges and GitHub lists: one card asks to add it
([connected elsewhere](../../channels/README.md#a-tool-connected-in-another-campaign)). Paid directories are never
a question: `report.py` lists them with their price each week, and OMA never pays.

## Badges and images
- The owner chooses how badge directories go before the first start (the campaign's `badge_directories`, set in the
  Console); `shortlist.py`'s `badges` says it. Never ask the owner again.
- **Only badges worth their place.** A badge is a link on the owner's site for good. `shortlist.py` leaves out a badge
  directory with a Domain Rating under 50 or unknown, a free queue longer than 30 days, a nofollow link, or sign-in only
  with an outside account, and keeps the best ones up to the owner's badge limit (ten unless they set another).
  `directory-existing badge` refuses the same ones at the form read. Never add a badge either of them left out.
- **Where badges go.** On a "Featured on" page of the site (`/featured-on`, or the page the site already has for it), in
  the site's own layout, as an even grid: one height, lazy images, each linking as the directory's code does. The footer
  gets one text link to that page, never the badges. A directory that accepts a plain link gets a text link on the same
  page. One that checks only the homepage or the footer (`--place homepage` or `footer`) goes in one small strip in the
  footer, three at most, and OMA skips the others. Keep each directory's own code and link as it gives them; make a badge
  grey or smaller only when its rules allow it. Never hide one with CSS, tiny text or a page nothing links to: search
  engines treat that as spam, and directories take the listing down.
- `github`: badge directories go after the catalog's free listings without a badge, up to five at a time: once `shortlist.py`'s
  `badge_batch` is ready, queue its directories (pass them with `--queued` until each listing is saved). The publisher
  signs up on each, records the badge rule and its place, confirms the free tier and copies its badge code, stopping
  before submit; the writer saves one pull request titled "Add directory badges" with the badges that are left; once it
  is merged and live, the listings are saved as drafts, at most `badge_drafts_today` of them a day, then submitted and
  verified. The next batch comes once these listings are saved. A badge stays on the site after its listing is approved:
  most directories check again and take the listing down without it. A directory
  whose listing then fails for good gets its badge removed in a later pull request. `wait` is the same choice before
  GitHub is connected: badge directories wait and the report says so.
- `owner`: the owner adds each badge themselves. Badge directories come in `picks` after the others. The form read
  brings back the exact badge code and the page it goes on; the writer puts it in the draft's `content.code`
  (`{"label": "<where it goes, such as presenton.ai footer>", "code": "<the exact code>"}`), never in
  `content.text`, so the approval card shows it in a code block with a Copy button. The publisher checks the badge
  is on the page before it submits.
- `skip`: badge directories are left out (`set_aside`).
- A directory that verifies the company through the site itself (a meta tag on the homepage or a file such as
  `/.well-known/<directory>-verify.txt`, because it refuses a Gmail inbox) joins the badge batch: its token goes in
  the same pull request, never as a DNS change, which OMA can't make. The form read records it with
  `directory-existing skip <id> --reason not_a_fit --detail "site verification: <how>"` only when the site has no
  repository OMA can reach.
- Without GitHub, check `workspace-tools --tool github`: when another campaign connects it, the badge batch's card
  asks the owner to add GitHub to this campaign ([connected elsewhere](../../channels/README.md#a-tool-connected-in-another-campaign)),
  never to edit the site by hand. Otherwise badge directories wait and the report says so; nothing else waits for them.
- The brand-images pull request only when the site serves no logo or screenshots at public links.

## GitHub lists
Many topics have public lists on GitHub ("awesome" lists and other curated ones) that take new entries as pull
requests. Each is a directory of its own: `directory-add https://github.com/<owner>/<repo>` gives it an id, and the
shortlist sends it like the others, one a day at most, only while GitHub is connected.
- **Which ones.** Public, not archived, clearly open to entries from outside, one merged in the last 90 days, and about
  the product's topic. Its rules decide: a list that turns down commercial products, products this young or small, or
  pull requests prepared with AI is out (`directory-existing skip <id> --reason not_a_fit --detail "<the rule>"`).
- **The read.** In place of a form, the researcher searches the list and its open and closed pull requests for the
  product, then brings back the contributing guide's rules, the pull request template, the exact file (some lists build
  the README from a data file), the section, the order of entries, and two neighbouring entries as the format.
- **The draft.** A `directory-listing` like any other. Its fields are the file, the section, the entry, and the pull
  request's title and description: in the list's own format, plain, with no hype.
- **Sending.** The publisher forks the list into the connected GitHub account and opens one pull request from a new
  branch. Never a second one, never an issue to push it, never a request for stars. A list that closes it has said no.
- **After.** It counts as live once the list merged it and `linkcheck.py` reads the entry there. A maintainer's question
  gets an answer the owner approves first. GitHub's links are nofollow: these lists bring readers and mentions in AI
  answers, not link authority, and the report says so.

## Approvals
- Each listing one by one, in the campaign's OMA approval mode, with the directory's terms where it has them. Approvals
  shows the fields as the directory will show them, and the owner can edit any field.
- The deck and the kit are not publications: the gates and the claim check pass them, and every listing made from
  them is approved.
- Corrections of the brand's own facts on listings it already has are authorized by this plan when the publisher makes
  them through the directory's edit page with OMA's account, matching the deck.
- A correction that needs a message, by mail or through a contact form, is not: each one is a publication the owner
  reads and approves first ([one message to one person](../../channels/email.md#one-message-to-one-person)).
- A new password on an account that exists needs the owner's yes, every time.

## Definition of done
- The campaign itself is never done. A review is done when `shortlist.py`'s picks, redrafts, stuck cards, badge batch and
  search are queued, and every directory is live, in review, parked with its reason, or skipped with its reason.
- Every live listing was read by `linkcheck.py` in the last week; lost links were corrected or reported.
- Existing listings match the deck, or the report names the ones OMA could not edit.
- The weekly report names listings by stage, links by Domain Rating tier, and referral visits and signups when an
  analytics tool is connected.

## Non-negotiables
- One account and one listing per directory; never a second account, never a resubmission of a listing the directory
  holds.
- Free tiers only: never pay, never take a paid upgrade, boost or skip-the-queue offer.
- Every fact is the deck's, and every deck fact is an item's; no invented customers, numbers, awards or ranks.
- Real screens and the brand's own logo only; nothing on the roadmap shown as shipped.
- Clean links: the product's own URL, HTTPS, no tracking parameters.
- No vote or review asks, no fake reviews, no activity on the brand's own listing.
- GitHub lists: one pull request per list and one a day, by the list's own rules, never in bulk.
- The pace and the order come from `shortlist.py`; the live count only from `linkcheck.py`.
- Channel rules: [the directories channel](../../channels/directories.md) and
  [directory listings](../../references/directory-listings.md).

## Measuring
- Leading: listings submitted against the pace, listings live and linking, the share whose link passes authority.
- Lagging: referring domains from directories, referral visits and signups by directory (`report.py`).
- Too early to judge before four weeks: most directories review listings by hand, and links show in search tools
  weeks after they go live.
- A site with no analytics can use OMA's own app `umami`. How its tag gets on the site, and how the analyst reads visits and signups by link or referring site: [Counting visits with Umami](../../references/umami.md).

## If it does not work
- Most listings sit in review after three weeks: look each up on the directory, and favour directories with a route
  or quick review in the next refill.
- Many `no_link` results: the directory links through a redirect or not at all; prefer directories whose live listings
  link directly in later refills.
- Referral visits stay near zero after eight weeks: list on the niche directories buyers actually browse (the
  competitors' listings show which) before more general ones.

## Fallbacks
- Badge choice `github` and no GitHub yet: badge directories wait; everything else goes.
- No analytics: the report counts listings and links only, and says visits and signups are not measured.
- No demo account: the kit uses captures of the public pages and the onboarding the site shows.
- A directory refuses a free hosting subdomain: it waits until the brand has its own domain, named in the report.

## Failure modes
- Sending listings in a burst, or one at a time, instead of `shortlist.py`'s pace.
- Skipping a high-rated directory because of a CAPTCHA, a sign-in or an email step.
- The same description on every directory.
- Calling a listing live because the form said thanks.
- A blocked card asking the owner for something OMA can find, do or clear itself.
