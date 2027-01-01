---
name: listing-desk
version: 5
description: >-
  Runs a directory listings campaign by its numbers with three programs: shortlist.py picks today's directories
  (free with no badge first, then by Domain Rating; five on the first day, then three a day; parked ones give
  their place) and says how to find more and when the badge batch is ready; linkcheck.py checks each listing is
  on its directory and links to the product; report.py turns the week into counts, links, referrals and actions.
  The model gathers the commands' output; the programs decide.
humanize: false
---

# Listing desk (v5)

Three decisions run a listings campaign: which directories go today, whether each listing is really live with a
link, and what the week brought. They are rules, so programs make them; the team lead saves the commands' output
to files and acts on the answer. Nobody sends ten listings in a burst, drops a high-rated directory for a CAPTCHA,
or reports a listing as live because a form said "thanks".

## shortlist.py: today's directories

Save the inputs exactly as the commands print them (`hermes --run-module hermes_cli.oma_campaigns <command>`):

| File | Command |
|---|---|
| `DIRS.json` (one or more) | `directories --niche "<niche>" --limit 1000` for each niche that fits (the whole niche), and `directories --niche "Added by a campaign" --limit 1000` for the ones refills added; give each file with `--directories` |
| `EXISTING.json` | `directory-existing list` |
| `LISTINGS.json` | `directory-list` |

Run `python3 -I scripts/shortlist.py --directories DIRS.json --existing EXISTING.json --listings LISTINGS.json
--today <today> --started <first day> --utc-offset <the campaign's offset> --niche "<niche>" ... [--queued <id> ...]
`. A directory with a direct route has two names, such as `curlship-com` in the catalog and `curlship`
on its listing; the program counts them as one, so give either. It reads the owner's badge choice from
`LISTINGS.json` (`badges`, and the most badges in `badge_limit`), so never pass `--badges` or `--badge-limit` yourself. A directory whose form read found a badge rule
(`directory-existing badge`) counts as a badge directory, whatever the catalog said. It answers:
- **`picks`**: today's directories, in order: free with no badge, then free tier not confirmed; within each, the
  ones whose free tier asks nothing more first (a pick's `free_terms` names what it asks: `activity` in the brand's
  name, entry rules it `requires`, a `nofollow` link, a queue of `wait_days`), then by Domain Rating, highest
  first. The form read checks those terms and rules the directory out when the product can't meet them; any
  `activity` goes into the draft as its own lines, so the owner approves it with the listing. Five on the first
  day, three on each later day (`--first`, `--daily` only when the plan
  sets another pace). A listing saved today counts; a parked, skipped or refused one does not, so the next
  directory takes its place. Pass `--queued` for each directory whose listing card is open but not saved yet.
- **`redraft`**: refused listings that need a new draft with the directory's fix (not counted in the pace).
- **`stuck`**: listings with no change for longer than their stage allows: read `directory-status` and the
  directory's own page, then unblock or finish the card.
- **`badges`**: how badge directories go, as the owner chose. Only the ones worth a badge count (Domain Rating 50 or
  more, a queue of 30 days at most, a followed link, a sign-in OMA can use), the best first, up to the owner's limit; the
  rest are in `set_aside`. `github`: once the catalog's free listings without a badge are done, they go five at a time in
  **`badge_batch`**, each batch behind one pull request, and the next one only when the listings of the one before are
  saved. Save at most **`badge_drafts_today`** of a batch's listings a day. `wait`: GitHub isn't connected yet, so
  they wait (`badge_batch.waiting_for` says so for the report). `owner`: they come in `picks` after the others, and
  each draft carries its badge code for the owner (`badge_rule` says what the directory asks). `skip`: they are in
  `set_aside`.
- **`refill`**: fewer than two days of directories left: queue one researcher card with `ask` as its task, unless a search
  card is still open. Searches take turns between nine ways (`way`: the web, GitHub lists, competitors, buyers,
  registries, integrations, regions, roundups, places like the best ones), and `ask` names the words used before. The
  researcher saves each one with `directory-desk searched --way <way> --query "<search>" ... --added <n>`, also when it
  added none: the next review then goes another way. The campaign never ends, and no review skips a search that is asked for.
- **GitHub lists** (`route: github` on a pick): a repository that takes new entries as pull requests. One a day at most,
  inside the day's three, and only while GitHub is connected (`github_lists.waiting_for`).
- **`review_existing`**: once the catalog's free listings are done, every existing listing nobody has compared with the approved
  deck yet, whatever its niche. Each one leaves the list with `directory-existing reviewed <id> --outcome ...`.

## linkcheck.py: is it live, and does it link?

`python3 -I scripts/linkcheck.py --product <product URL> --listings LISTINGS.json --previous <last week's
LINKS.json> > LINKS.json`. For each listing with a link it reads the page and answers `linked` (with `dofollow`
when the link passes authority), `linked_redirect`, `no_link`, `not_found`, `blocked` or `unreachable`, and marks
`lost` when last week's link is gone. A `blocked` page is read in the agent browser: save its HTML as
`pages/<directory>.html` and run again with `--html pages`.

A listing on a GitHub list is a pull request: the program reads the list itself, so it counts as live once the list merged it.

Then save the answers, or every listing sent through a directory's own form keeps showing as sent and waiting for
review: `hermes --run-module hermes_cli.oma_campaigns directory-existing live --links LINKS.json`. From then on the
Console and `directory-list` show each listing the check found as live, and one whose page or link is gone as sent
again; a page it couldn't read changes nothing.

A form often answers with a review or thank-you page, and the check would read that one every week. When you find the
listing on another page of its directory, open that page, see the product's link on it, and save it with
`directory-existing live <directory> --url <page>`; the next check reads that page.

## report.py: the week

`python3 -I scripts/report.py --listings LISTINGS.json --links LINKS.json --existing EXISTING.json
[--referrals REFERRALS.json] --previous <last week's REPORT.json> > REPORT.json`. It counts the stages, the links
by Domain Rating tier and the week's new and lost links, adds visits and signups by directory when the analyst
saved referral rows, lists the paid directories OMA left out with their price, and writes `note`: the lines the
team lead posts as the weekly review. Paid directories are a line in the report, never a question.
