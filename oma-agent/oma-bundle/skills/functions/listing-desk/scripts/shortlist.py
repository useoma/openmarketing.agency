"""The listing shortlist: which directories get a listing today, which wait, and how to find more.

Usage:
  python3 -I shortlist.py --directories DIRS.json [--directories MORE.json] --existing EXISTING.json
                          --listings LISTINGS.json --today 2027-01-12 --started 2027-01-11 [--utc-offset +05:45]
                          [--niche "General startups/SaaS" ...] [--exclude ID ...] [--queued ID ...] [--min-dr 0]
                          [--badges github|owner|skip|wait] [--badge-limit 10] [--first 5] [--daily 3]

Inputs are the commands' own output, saved as they print:
  DIRS.json      `directories --niche "<niche>" --limit 1000` per niche that fits, and `--niche "Added by a campaign"`
                 for the directories refills added ({"directories": [...]}); give each file with --directories
  EXISTING.json  `directory-existing list` (a list of records)
  LISTINGS.json  `directory-list` ({"listings": [...], "badges": "<route>", "badge_limit": 10, "github": true,
                 "searches": [...]})
--today and --started are days in the campaign's time zone; --utc-offset is that zone's offset, used to read the
listings' UTC times. --queued names directories whose listing card is open but not saved yet (they count as today's
and are not picked again). The badge route comes from LISTINGS.json, as the owner chose it: github (badge pull
requests of up to five badges once the free listings without a badge are done), owner (the owner adds each badge from its approval card,
so badge directories are picked like the others, after them), skip (left out) or wait (until GitHub is connected).
--badges overrides it; a bare --badges means github. A form read that found a badge (`directory-existing badge`)
makes the directory a badge directory whatever the catalog said. A badge directory counts only when it is worth a
badge on the site (Domain Rating, queue, followed link, sign-in), and only the best ones up to the owner's badge limit,
both from LISTINGS.json.

The campaign never runs out: whenever few directories are left, `refill` asks for one more search. The searches take turns
between the WAYS below; each is saved with `directory-desk searched`, and LISTINGS.json carries them, so a way that
comes round again is asked for with other words. A list on GitHub (`submits_by: pull_request`) gets its entry as a pull
request: one a day at most, and only while GitHub is connected.

A directory with a direct route has two names: its catalog ID (curlship-com) and the route's own (curlship), which its
drafts and records carry. The catalog row names its route, so every name given here counts as that one directory.

Prints JSON: today's picks, the queue left, what is in flight, parked, stuck, set aside and why, the badge batch,
the next search for more directories, and the existing listings to review. The orchestrator follows it; the program
decides the order and the pace.
"""
import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone

GROUPS = {"free": 0, "unknown": 1, "free_with_badge": 2}
BADGE_ROUTES = ("github", "owner", "skip", "wait")
# A listing the publisher stopped because its badge could not go on the site yet: it comes back as a badge directory.
BADGE_ONLY = "badge_only"
IN_FLIGHT = {"drafting", "waiting_approval", "scheduled", "submitting", "confirming", "in_review"}
DONE_STAGES = {"live", "submitted", "already_listed"}
CLOSED = {"skipped", "failed"}
# How `directory-existing list` marks what OMA itself sent, from any campaign (its launch boards included).
SENT_BY_OMA = "OMA already submitted"
NOT_COUNTED = {"parked", "skipped", "already_listed", "refused", "failed"}
# Directories a refill added from the web (`directory-add`) carry this niche; they were picked for this product,
# so the plan's niches never set them aside.
ADDED = "Added by a campaign"
STUCK_DAYS = {"waiting_approval": 3, "submitting": 2, "confirming": 4, "in_review": 21, "drafting": 2}
# A badge stays on the owner's site for good, so its directory has to give something back (directory_catalog.py has the
# same rules for a badge a form read finds).
BADGE_MIN_RATING = 50
BADGE_MAX_WAIT_DAYS = 30
BADGE_LIMIT = 10
BADGES_PER_PULL_REQUEST = 5
SOCIAL_SIGN_IN = {"google", "github", "gitlab", "microsoft", "discord", "x", "twitter", "linkedin", "facebook", "apple",
                  "slack"}
PULL_REQUEST = "pull_request"
# New pull requests to other people's lists a day: GitHub bans bulk ones, and the owner's account sends them.
GITHUB_LISTS_A_DAY = 1
# With this many GitHub lists in the queue, more of them are not worth a search.
GITHUB_LISTS_ENOUGH = 5
# The ways to find more places, in turn: the one searched least often comes next (directory_desk.py has the same names).
WAYS = {
    "web": "a web search for the product's niche plus \"directory\", \"submit your tool\" or \"list your startup\", and "
           "OMA's catalog (`directories` with other words and niches; give the team lead a niche that fits after all)",
    "github-lists": "GitHub repositories that take new entries as pull requests: \"awesome\" lists and other curated lists "
                    "of the product's topic, its use cases and its kind (open source, self-hosted, API, free tier). Take "
                    "one only when it is public and not archived, its contributing guide or recent pull requests "
                    "show that outside entries are welcome, it merged one in the last 90 days, and its rules (on "
                    "commercial products, age, stars, AI help) let this product in",
    "competitors": "where the products buyers compare it with are listed: search each one's name and domain in quotes, and "
                   "take the directories that list them and not this product",
    "audience": "directories and resource sites for the people who buy it: their job, industry, company size and the "
                "task they have",
    "registries": "registries for what the product also is: an MCP server, a browser or editor extension, a plugin, a "
                  "package, an API, a template, a mobile app. Only kinds the product really has",
    "integrations": "app galleries, partner pages and directories of the tools the product works with, where a free "
                    "listing is open to it",
    "regions": "startup and software directories of the countries and languages the product serves",
    "roundups": "curated resource pages, tool roundups and newsletters with a free, open form to suggest a tool",
    "like-the-best": "more places like the ones that worked: read which listings went live, link to the product and brought "
                     "visits (the last REPORT.json and learnings.md), and look for their kind",
}
REFILL_ASK = ("Find 10 to 15 more free places that fit the product, this time through {what}. Add each new one with "
              "`directory-add --dr --cost` (a GitHub list by its repository's address), run the existing-listing check on "
              "them, then save the search with `directory-desk searched --way {way} --query \"<a search you made>\" ... "
              "--added <how many>`, also when it added none.")


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def offset(text):
    sign = -1 if text.startswith("-") else 1
    hours, _, minutes = text.lstrip("+-").partition(":")
    return timezone(sign * timedelta(hours=int(hours), minutes=int(minutes or 0)))


def local_day(stamp, tz):
    try:
        moment = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(tz).date()


def rating(entry):
    value = entry.get("domain_rating")
    return value if type(value) is int else None


# What a free listing asks before it is live, from the catalog's `free_terms`: work in the brand's name on the
# directory (`activity`), entry rules (`requires`), a nofollow link, or a long queue. Each one puts the directory
# after the plain free ones of its group, and the pick carries the terms so the form read checks them.
LONG_WAIT_DAYS = 30


def terms_weight(entry):
    terms = entry.get("free_terms") or {}
    weight = sum(1 for key in ("activity", "requires", "nofollow") if terms.get(key))
    wait = terms.get("wait_days")
    return weight + (1 if type(wait) is int and wait > LONG_WAIT_DAYS else 0)


def badge_not_worth(entry):
    """Why this directory's listing is not worth its badge on the product's site, or None when it is."""
    dr, terms = rating(entry), entry.get("free_terms") or {}
    if dr is None or dr < BADGE_MIN_RATING:
        return f"Domain Rating under {BADGE_MIN_RATING}" if dr is not None else "Domain Rating not known"
    if type(terms.get("wait_days")) is int and terms["wait_days"] > BADGE_MAX_WAIT_DAYS:
        return f"a free queue of {terms['wait_days']} days"
    if terms.get("nofollow"):
        return "a nofollow link"
    methods = {str(method).strip().casefold() for method in entry.get("sign_in") or []}
    if not entry.get("automation") and methods and methods <= SOCIAL_SIGN_IN:
        return "sign-in only with an outside account"
    return None


def order_key(entry):
    dr = rating(entry)
    return (GROUPS.get(entry.get("cost"), 1), terms_weight(entry), -(dr if dr is not None else -1),
            str(entry.get("name") or entry["id"]))


def brief(entry, reason=None):
    out = {"id": entry["id"], "name": entry.get("name") or entry["id"], "domain_rating": rating(entry),
           "dr_tier": entry.get("dr_tier"), "cost": entry.get("cost") or "unknown",
           "route": "api" if entry.get("automation") else "browser"}
    if entry.get("submission_url"):
        out["submission_url"] = entry["submission_url"]
    if entry.get("free_terms"):
        out["free_terms"] = {k: v for k, v in entry["free_terms"].items() if k != "checked_on"}
    if entry.get("submits_by"):
        out["submits_by"] = entry["submits_by"]
        out["route"] = "github"
    if entry.get("badge_rule"):
        out["badge_rule"] = entry["badge_rule"]
    if reason:
        out["reason"] = reason
    return out


def candidates_from(files):
    found = {}
    for path in files:
        data = load(path)
        for entry in data.get("directories", []) if isinstance(data, dict) else data:
            if isinstance(entry, dict) and entry.get("id"):
                found.setdefault(entry["id"], entry)
    return found


def route_names(directories):
    """The catalog ID behind each direct route's own ID, from the rows' `automation`."""
    return {entry["automation"]["platform"]: did for did, entry in directories.items()
            if (entry.get("automation") or {}).get("platform")}


def one_record_each(existing, names):
    """One record per directory. Of two saved under its two names, the listing that was found counts, not the "no"."""
    records = {}
    for entry in sorted((e for e in existing if isinstance(e, dict) and e.get("directory")),
                        key=lambda e: (bool(e.get("listed")), bool(e.get("skipped")))):
        records.setdefault(names.get(entry["directory"], entry["directory"]), {}).update(entry)
    return records


def to_review(records, latest, directories, queued):
    """Existing listings nobody has compared with the approved deck yet: every one found, whatever its niche, but not
    the listings this campaign made, nor what another campaign sent outside this campaign's directories."""
    return [{"id": record["directory"], "name": record.get("name") or did, "url": record.get("url")}
            for did, record in sorted(records.items())
            if record.get("listed") and not record.get("reviewed_at") and did not in queued
            and latest.get(did, {}).get("stage", "already_listed") == "already_listed"
            and (did in directories or record.get("how") != SENT_BY_OMA)]


def next_search(searches, *, skip=()):
    """The way to search next, and what to ask: the least searched one, with the words it used before to leave out."""
    done = [row for row in searches if isinstance(row, dict)]
    count = {way: sum(1 for row in done if row.get("way") == way) for way in WAYS if way not in skip}
    way = min(count, key=count.get)
    used = list(dict.fromkeys(query for row in done if row.get("way") == way for query in row.get("queries") or []))[-30:]
    ask = REFILL_ASK.format(way=way, what=WAYS[way])
    if used:
        ask += " These searches were made before, so use other words: " + "; ".join(used) + "."
    return {"way": way, "round": count[way] + 1, "ask": ask}


def plan(directories, existing, listings, *, today, started, tz, niches=(), exclude=(), queued=(), min_dr=None,
         badges="wait", badge_limit=BADGE_LIMIT, github=False, searches=(), first=5, daily=3):
    if badges is True or badges is False:
        badges = "github" if badges else "wait"
    if badges not in BADGE_ROUTES:
        raise ValueError(f"The badge route is one of {', '.join(BADGE_ROUTES)}.")
    names = route_names(directories)
    exclude, queued = ({names.get(did, did) for did in ids} for ids in (exclude, queued))
    existing = one_record_each(existing, names)
    latest = {names.get(item.get("directory"), item.get("directory")): item for item in listings}
    review = to_review(existing, latest, directories, queued)
    set_aside, queue = [], []
    # Badges that are on the site or on their way to it.
    badges_used = sum(1 for did in {*latest, *queued}
                      if ((directories.get(did) or {}).get("cost") == "free_with_badge" or (existing.get(did) or {}).get("badge"))
                      and (did in queued or latest.get(did, {}).get("stage", "failed") not in CLOSED | {"already_listed"}))
    for entry in directories.values():
        did = entry["id"]
        record = existing.get(did) or {}
        if record.get("badge"):
            entry = {**entry, "cost": "free_with_badge", "badge_rule": record.get("badge_rule")}
        back = did in latest and latest[did].get("next_step") == BADGE_ONLY and entry.get("cost") == "free_with_badge"
        if (did in latest and not back) or did in queued:
            continue
        if record.get("listed"):
            continue
        if record.get("skipped"):
            set_aside.append(brief(entry, f"skipped: {record['skipped']}" + (f" ({record['detail']})" if record.get("detail") else "")))
        elif did in exclude:
            set_aside.append(brief(entry, "left out by the plan"))
        elif niches and entry.get("niche") not in niches | {ADDED}:
            set_aside.append(brief(entry, f"niche {entry.get('niche')!r} does not fit"))
        elif min_dr is not None and entry.get("submits_by") != PULL_REQUEST and (rating(entry) or -1) < min_dr:
            set_aside.append(brief(entry, f"Domain Rating under {min_dr}"))
        elif badges == "skip" and entry.get("cost") == "free_with_badge":
            set_aside.append(brief(entry, "badge: the owner chose to leave badge directories out"))
        elif entry.get("cost") == "free_with_badge" and badge_not_worth(entry):
            set_aside.append(brief(entry, f"badge: not worth one on the site ({badge_not_worth(entry)})"))
        else:
            queue.append(entry)
    queue.sort(key=order_key)
    room_for_badges = max(0, badge_limit - badges_used)
    # The highest Domain Rating stays, after the directories that already hold one of the few footer places.
    best = sorted((e for e in queue if e.get("cost") == "free_with_badge"), key=lambda e: (
        (existing.get(e["id"]) or {}).get("badge_place") not in ("footer", "homepage"), -(rating(e) or 0)))
    over = best[room_for_badges:]
    set_aside += [brief(e, f"badge: over the limit of {badge_limit} badges on the site") for e in over]
    queue = [e for e in queue if e not in over]
    # The owner adds badges themselves: badge directories go one by one after the others, each badge on its card.
    plain = [e for e in queue if badges == "owner" or e.get("cost") != "free_with_badge"]
    badge = [e for e in queue if badges != "owner" and e.get("cost") == "free_with_badge"]
    lists = [e for e in plain if e.get("submits_by") == PULL_REQUEST]
    plain = [e for e in plain if e.get("submits_by") != PULL_REQUEST]
    # Searches never end, so what waits for "the free listings" waits for the catalog's, not for every one found since.
    catalog_left = any(e.get("niche") != ADDED for e in plain)

    new_today = [i for i in listings if local_day(i.get("created_at"), tz) == today and i.get("stage") not in NOT_COUNTED]
    first_day = today <= started or not (listings or queued)
    quota = first if first_day else daily
    # A badge directory's card is open again after the listing that only found its badge.
    open_cards = {did for did in queued if did not in latest or latest[did].get("next_step") == BADGE_ONLY}
    badge_cards = [did for did in open_cards if did in directories and (
        directories[did].get("cost") == "free_with_badge" or (existing.get(did) or {}).get("badge"))]
    # With GitHub, badge cards wait for the owner to merge their pull request; the other listings go on meanwhile.
    room = max(0, quota - len(new_today) - len(open_cards) + (len(badge_cards) if badges == "github" else 0))
    lists_today = sum(1 for did in open_cards | {names.get(i.get("directory"), i.get("directory")) for i in new_today}
                      if (directories.get(did) or {}).get("submits_by") == PULL_REQUEST)
    # While a badge batch is open, one place a day is kept for its listings, inside the same pace. At one listing a day
    # that is every other day, so neither waits for the other.
    badge_today = any((directories.get(did) or {}).get("cost") == "free_with_badge" or (existing.get(did) or {}).get("badge")
                      for did in (names.get(i.get("directory"), i.get("directory")) for i in new_today))
    reserved = 1 if (badges == "github" and badge_cards and not badge_today
                     and (quota > 1 or today.toordinal() % 2)) else 0
    pick_room = max(0, room - reserved)
    list_picks = lists[:min(pick_room, max(0, GITHUB_LISTS_A_DAY - lists_today))] if github else []
    site_picks = plain[:pick_room - len(list_picks)]
    picks = [brief(e) for e in [*site_picks, *list_picks]]
    left, lists_left = plain[len(site_picks):], lists[len(list_picks):]

    in_flight, parked, stuck, redraft = [], [], [], []
    for item in latest.values():
        did, stage = item.get("directory"), item.get("stage")
        row = {"id": did, "name": item.get("name") or did, "stage": stage, "publication_id": item.get("publication_id")}
        if stage in IN_FLIGHT:
            in_flight.append(row)
            changed = local_day(item.get("updated_at") or item.get("created_at"), tz)
            limit = STUCK_DAYS.get(stage)
            if changed and limit and (today - changed).days >= limit:
                stuck.append({**row, "days": (today - changed).days,
                              "do": "read directory-status and the directory's own page; unblock or finish the card"})
        elif stage == "parked":
            parked.append({**row, "waits_on": item.get("next_step") or item.get("wait_reason") or item.get("ledger_detail")})
        elif stage == "refused":
            redraft.append({**row, "why": item.get("error"), "do": "a new draft for this directory with the fix"})

    batch = {"ready": False, "directories": [], "waiting_for": None}
    if badge:
        if badges == "wait":
            batch["waiting_for"] = "GitHub and the site's repository (badge directories go once they are connected)"
        elif catalog_left:
            batch["waiting_for"] = "the catalog's free listings without a badge, which go first"
        elif badge_cards:
            batch["waiting_for"] = "the badges of the pull request before, whose listings are still open"
        else:
            batch = {"ready": True, "directories": [brief(e) for e in badge[:BADGES_PER_PULL_REQUEST]], "waiting_for": None}
    refill = len(left) < 2 * daily
    search = next_search(searches, skip=() if github and len(lists_left) < GITHUB_LISTS_ENOUGH else ("github-lists",))
    return {
        "today": today.isoformat(), "quota": quota, "new_today": len(new_today), "picks": picks,
        "queue_left": len(left), "next": [brief(e) for e in left[:daily]],
        "in_flight": in_flight, "parked": parked, "stuck": stuck, "redraft": redraft,
        "badges": badges, "badge_batch": batch, "badge_left": len(badge), "badge_limit": badge_limit,
        # Listings of a badge batch whose badges are live, saved as drafts today, inside the day's pace.
        "badge_drafts_today": room - len(picks),
        "github_lists": {"left": len(lists_left), "waiting_for": "GitHub" if lists and not github else None},
        "refill": {"needed": True, **search} if refill else {"needed": False, "ask": None},
        "review_existing": review if not catalog_left else [],
        "set_aside": set_aside,
        "counts": {"live_or_submitted": sum(1 for i in latest.values() if i.get("stage") in DONE_STAGES),
                   "in_flight": len(in_flight), "parked": len(parked),
                   "closed": sum(1 for i in latest.values() if i.get("stage") in CLOSED),
                   "queue": len(plain) + len(lists) + len(badge)},
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--directories", action="append", required=True)
    ap.add_argument("--existing", required=True)
    ap.add_argument("--listings", required=True)
    ap.add_argument("--today", required=True, type=date.fromisoformat)
    ap.add_argument("--started", required=True, type=date.fromisoformat)
    ap.add_argument("--utc-offset", default="+00:00")
    ap.add_argument("--niche", action="append", default=[])
    ap.add_argument("--exclude", action="append", default=[])
    ap.add_argument("--queued", action="append", default=[])
    ap.add_argument("--min-dr", type=int)
    ap.add_argument("--badges", nargs="?", const="github", choices=BADGE_ROUTES)
    ap.add_argument("--badge-limit", type=int)
    # Plans saved before the searches went on for good still pass it after an empty search. It changes nothing now.
    ap.add_argument("--refill-empty", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--first", type=int, default=5)
    ap.add_argument("--daily", type=int, default=3)
    a = ap.parse_args()
    saved = load(a.listings)
    saved = saved if isinstance(saved, dict) else {"listings": saved}
    route = a.badges or saved.get("badges")
    route = route if route in BADGE_ROUTES else "wait"
    limit = a.badge_limit or saved.get("badge_limit")
    limit = limit if type(limit) is int and limit > 0 else BADGE_LIMIT
    result = plan(candidates_from(a.directories), load(a.existing), saved.get("listings", []), today=a.today, started=a.started,
                  tz=offset(a.utc_offset), niches=set(a.niche), exclude=set(a.exclude), queued=set(a.queued),
                  min_dr=a.min_dr, badges=route, badge_limit=limit,
                  github=saved.get("github") is True,
                  searches=saved.get("searches") or (), first=a.first, daily=a.daily)
    print(json.dumps(result, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
