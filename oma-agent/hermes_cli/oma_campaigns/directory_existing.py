"""Find where the product is already listed before a campaign drafts anything for a directory.

A fresh campaign knows nothing about listings made earlier, by hand or by another tool. Before a batch is drafted,
each candidate directory is checked: first against every submission OMA already made for the product, in any
campaign; then by the directory's own lookup where its route has one; otherwise by the researcher searching the
directory and recording what it found. A directory that already lists the product gets no new draft. It waits in the
update queue, which the campaign works through once every new listing is done.

Directories OMA does not list on are recorded too: paid-only listings, kept for one question once every free listing
is done; directories that sign in only with an outside account (Google, GitHub, Microsoft, Discord...), which OMA's
own inbox account cannot use; and directories whose own read ruled them out (entry rules the product doesn't meet,
or the same site as another directory).

A directory whose free listing needs its badge on the product's site is recorded as a badge directory when its form
read finds the rule, so the shortlist follows the owner's badge choice for it even when the catalog said plain free.
"""

from __future__ import annotations

from datetime import UTC, datetime
import json
import os
import sqlite3
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from tools.skill_usage import skill_file_lock

from . import directory_ledger as ledger
from .directory_catalog import badge_not_worth, directory_named_in, directory_names, get_directory, social_sign_in_only
from .directory_provider import DirectoryProviderError
from .directory_routes import DIRECTORY_ROUTES
from .source import _member, read_mapping

EXISTING = "existing-listings.json"
# Routes whose lookup needs only the product URL, so they can answer before any copy is written.
_URL_LOOKUPS = {"curlship", "shapeless-directory", "toolfound-mcp", "azn8"}
_LISTED = {"live", "queued", "existing", "submitted", "awaiting_email", "awaiting_badge"}
_MAX_RECORDS = 2000
SKIP_REASONS = {"paid": "paid listing only",
                "sign_in": "signs in only with an outside account (Google, GitHub, Microsoft, Discord...)",
                "broken": "its own submission form doesn't work",
                "captcha": "needs a person for its CAPTCHA (OMA asks about these once the others are done)",
                "not_a_fit": "its own entry rules turn this product down (stage, customers, team, email domain...)",
                "same_site": "the same site as another directory, so one listing covers both",
                "badge_not_worth": "needs its badge on the site and gives too little back for it",
                "badge_place": "takes its badge only on the homepage or in the footer, where the most OMA adds already stand",
                "badge_limit": "needs its badge on the site, and the owner's limit of badges is reached"}
# Where a directory accepts its badge. Anything but ``any`` (any page, such as "Featured on") shows on every visit.
BADGE_PLACES = ("any", "footer", "homepage")
MAX_PROMINENT_BADGES = 3
_SUBMITTED_STATES = {"submitting", "awaiting-verification", "verifying", "ready-to-publish", "publishing-listing",
                     "queued", "live", "unknown"}
# A blocked attempt counts only when the form went out or the directory already held the product.
_SENT_BLOCKS = {"submission-outcome-uncertain", "existing-provider-record", "badge-review-expired",
                "queued-listing-gone"}


class ExistingListingError(ValueError):
    pass


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _path(home: Path, campaign_id: str) -> Path:
    from .publications import _campaign

    directory, _config = _campaign(home, campaign_id)
    return directory / EXISTING


def product(home: Path) -> tuple[str, str, str]:
    """The verified product URL, its host, and the brand name a directory would list it under."""
    brand = read_mapping(_member(_member(_member(home, "oma"), "brand"), "config.yaml"))
    website = brand.get("website")
    if not isinstance(website, dict) or website.get("status") != "verified" or not isinstance(website.get("url"), str):
        raise ExistingListingError("Verify the brand's website before checking directories.")
    url = website["url"]
    host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    return url, host, str(brand.get("name") or host)


def load(home: Path, campaign_id: str) -> dict[str, dict]:
    """Every directory checked so far, keyed by directory id."""
    try:
        records = json.loads(_path(home, campaign_id).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        raise ExistingListingError("The saved listing checks could not be read.") from None
    return {key: value for key, value in records.items() if isinstance(value, dict)} if isinstance(records, dict) else {}


def _locked(home: Path, campaign_id: str):
    """Held from a change's read to its write: agents check directories in parallel, and each write saves them all."""
    path = _path(home, campaign_id)
    return skill_file_lock(_member(path.parent, f".{path.name}.lock"))


def _save(home: Path, campaign_id: str, records: dict) -> None:
    path = _path(home, campaign_id)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}")
    temporary.write_text(json.dumps(records, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(temporary, path)


def _public_link(url: object) -> str:
    try:
        parsed = urlsplit(url) if isinstance(url, str) else None
    except ValueError:
        parsed = None
    if (parsed is None or parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username
            or parsed.password):
        raise ExistingListingError("Give the listing's public link.")
    return str(url)


def _first_found(previous: dict, answer: str) -> str:
    """When this answer was first saved. Saving it again later is no news: a card queued since then was queued knowing it."""
    return str(previous.get("found_at") or previous.get("checked_at") or _now()) if previous.get(answer) else _now()


def _known(directory_id: str) -> str:
    if directory_id in DIRECTORY_ROUTES:
        return DIRECTORY_ROUTES[directory_id].name
    entry = get_directory(directory_id)
    if entry is None:
        raise ExistingListingError(f"{directory_id} is not a known directory. Add it first with directory-add <url>.")
    return entry["name"]


def record(home: Path, campaign_id: str, directory_id: str, *, listed: bool, url: str | None = None,
           how: str = "searched") -> dict:
    """Save whether a directory already lists the product, and where."""
    name = _known(directory_id)
    if type(listed) is not bool:
        raise ExistingListingError("Say whether the product is listed.")
    if url is not None:
        _public_link(url)
    if not listed and url:
        raise ExistingListingError("A directory without the product has no listing link.")
    with _locked(home, campaign_id):
        records = load(home, campaign_id)
        if directory_id not in records and len(records) >= _MAX_RECORDS:
            raise ExistingListingError("Too many listing checks saved.")
        previous = records.get(directory_id) or {}
        entry = {"directory": directory_id, "name": name, "listed": listed, "checked_at": _now(), "how": how}
        if url:
            entry["url"] = url
        if listed:
            entry["found_at"] = _first_found(previous, "listed")
            entry.update({key: previous[key] for key in ("reviewed_at", "live_url", "live_at", "badge", "badge_rule",
                                                         "badge_place") if previous.get(key)})
        elif previous.get("skipped") or previous.get("badge"):
            entry.update({key: previous[key] for key in ("skipped", "detail", "badge", "badge_rule", "badge_place", "found_at")
                          if key in previous})
        records[directory_id] = entry
        _save(home, campaign_id, records)
    return entry


def skip(home: Path, campaign_id: str, directory_id: str, reason: str, *, detail: str | None = None,
         how: str = "publisher") -> dict:
    """Record that OMA does not list on this directory: paid-only, outside-account sign-in only, or ruled out by its
    own read (entry rules, the same site as another directory)."""
    name = _known(directory_id)
    if reason not in SKIP_REASONS:
        raise ExistingListingError("The reason is " + ", ".join(SKIP_REASONS) + ".")
    if detail is not None and (not isinstance(detail, str) or len(detail) > 500 or not detail.isprintable()):
        raise ExistingListingError("Keep the detail to one short line.")
    with _locked(home, campaign_id):
        records = load(home, campaign_id)
        if records.get(directory_id, {}).get("listed"):
            return records[directory_id]
        if directory_id not in records and len(records) >= _MAX_RECORDS:
            raise ExistingListingError("Too many listing checks saved.")
        entry = {"directory": directory_id, "name": name, "listed": False, "skipped": reason, "checked_at": _now(),
                 "found_at": _first_found(records.get(directory_id) or {}, "skipped"), "how": how}
        if detail and detail.strip():
            entry["detail"] = detail.strip()
        records[directory_id] = entry
        _save(home, campaign_id, records)
    return entry


# What the read does next, by the campaign's badge route (publications.badge_route).
BADGE_NEXT = {
    "owner": "The owner adds badges themselves: go on, and bring back the exact badge code and the page it goes on, "
             "so the writer puts it in the draft's `content.code` and the approval card shows it.",
    "github": "End the read here; OMA closes this directory's listing card itself. It goes with the other badge "
              "directories, a few in each pull request, once shortlist.py's badge_batch is ready.",
    "wait": "End the read here; OMA closes this directory's listing card itself. Badge directories wait until GitHub is "
            "connected, and the weekly report says so.",
    "skip": "End the read here; OMA closes this directory's listing card itself. The owner chose to leave badge "
            "directories out.",
}


def _badges_given_up(home: Path, campaign_id: str) -> set[str]:
    """Directories whose listing ended without one, under every name: their badge has no place on the site any more."""
    from .launches import campaign_listings

    # Oldest first, so the latest listing of each directory decides. One that ended ``badge_only`` still waits for its badge.
    latest = {directory_names(item["directory"]): item for item in campaign_listings(home, campaign_id)}
    return {name for names, item in latest.items() for name in names
            if item["stage"] in ("skipped", "failed", "already_listed") and item.get("next_step") != "badge_only"}


def _badge_refused(records: dict, directory_id: str, place: str | None, route: str, limit: int,
                   given_up: set[str]) -> tuple[str, str] | None:
    """Why this badge does not go on the product's site: the skip's reason and its detail. None when it does."""
    names = directory_names(directory_id)
    if why := badge_not_worth(next((entry for name in names if (entry := get_directory(name))), {})):
        return "badge_not_worth", why
    others = {directory_names(key)[0]: entry for key, entry in records.items()
              if key not in names and key not in given_up and entry.get("badge") and not entry.get("skipped")}.values()
    if place in ("footer", "homepage") and sum(
            entry.get("badge_place") in ("footer", "homepage") for entry in others) >= MAX_PROMINENT_BADGES:
        return "badge_place", f"{MAX_PROMINENT_BADGES} badges stand there already"
    # With GitHub the shortlist keeps to the limit itself; the owner's own badges are decided here, read by read.
    if route == "owner" and len(others) >= limit:
        return "badge_limit", f"{limit} at most"
    return None


def badge(home: Path, campaign_id: str, directory_id: str, *, rule: str, route: str, place: str | None = None,
          limit: int = 10) -> dict:
    """Record that this directory lists the product free only while its badge is on the product's site, and where it
    accepts the badge. One that isn't worth its place on the site is recorded as skipped."""
    name = _known(directory_id)
    if not isinstance(rule, str) or not rule.strip() or len(rule) > 500 or not rule.isprintable():
        raise ExistingListingError("Say the badge rule in one short line.")
    if place is not None and place not in BADGE_PLACES:
        raise ExistingListingError("The badge's place is " + ", ".join(BADGE_PLACES) + ".")
    given_up = _badges_given_up(home, campaign_id)
    with _locked(home, campaign_id):
        records = load(home, campaign_id)
        previous = records.get(directory_id) or {}
        if previous.get("listed"):
            return previous
        if directory_id not in records and len(records) >= _MAX_RECORDS:
            raise ExistingListingError("Too many listing checks saved.")
        entry = {"directory": directory_id, "name": name, "listed": False, "checked_at": _now(), "how": "form read",
                 "found_at": _first_found(previous, "badge"),
                 **{key: previous[key] for key in ("skipped", "detail") if key in previous},
                 "badge": True, "badge_rule": rule.strip()}
        if place := place or previous.get("badge_place"):
            entry["badge_place"] = place
        if not entry.get("skipped") and route != "skip" and (
                refused := _badge_refused(records, directory_id, place, route, limit, given_up)):
            entry.update(skipped=refused[0], detail=refused[1], found_at=_now())
        records[directory_id] = entry
        _save(home, campaign_id, records)
    after = (f"End the read here, with no badge; OMA closes this directory's listing card itself: "
             f"{SKIP_REASONS[entry['skipped']]} ({entry.get('detail') or 'saved before'})."
             if entry.get("skipped") in ("badge_not_worth", "badge_place", "badge_limit") else BADGE_NEXT[route])
    return {**entry, "route": route, "next": after}


def reopen_badges(home: Path, campaign_id: str, *, route: str, limit: int) -> list[str]:
    """Open the badge directories again that had no place on the site and have one now: a listing that held one failed
    for good, or the owner's choice changed. The highest Domain Rating comes first."""
    given_up = _badges_given_up(home, campaign_id)
    opened = []
    with _locked(home, campaign_id):
        records = load(home, campaign_id)
        waiting = [key for key, entry in records.items()
                   if entry.get("skipped") in ("badge_place", "badge_limit") and not entry.get("listed")]
        def rating(key: str) -> int:
            return max((get_directory(name) or {}).get("domain_rating") or 0 for name in directory_names(key))

        for key in sorted(waiting, key=rating, reverse=True):
            entry = records[key]
            if _badge_refused(records, key, entry.get("badge_place"), route, limit, given_up) is None:
                records[key] = {name: value for name, value in entry.items() if name not in ("skipped", "detail")}
                opened.append(key)
        if opened:
            _save(home, campaign_id, records)
    return opened


def unskip(home: Path, campaign_id: str, reason: str) -> list[str]:
    """Forget every skip for this reason (the person opted in to those directories), so they can be drafted."""
    with _locked(home, campaign_id):
        records = load(home, campaign_id)
        cleared = [key for key, entry in records.items() if entry.get("skipped") == reason and not entry.get("listed")]
        for key in cleared:
            records.pop(key)
        if cleared:
            _save(home, campaign_id, records)
    return cleared


def nothing_to_list(home: Path, campaign_id: str, title: str, queued_at: float, *, badges: str) -> str | None:
    """Why the listing card with this title has nothing to write any more: the directory it names was ruled out after the
    card was queued. ``badges`` is the campaign's badge route: with ``owner`` a badge directory is drafted all the same."""
    named = directory_named_in(title)
    if named is None:
        return None
    # A directory the catalog already gives as a badge one was queued for its badge, so finding it again is no news.
    badge_is_news = badges != "owner" and (get_directory(named) or {}).get("cost") != "free_with_badge"
    for entry in _saved(home, campaign_id, named):
        try:
            news = datetime.fromisoformat(str(entry.get("found_at"))).timestamp() >= int(queued_at)
        except ValueError:
            continue
        if news and entry.get("listed"):
            return f"{entry['name']} already lists the product"
        if news and entry.get("skipped"):
            return f"{entry['name']}: {SKIP_REASONS.get(entry['skipped'], entry['skipped'])}"
        if news and entry.get("badge") and badge_is_news:
            return f"{entry['name']} lists for free only with its badge on the site"
    return None


def _listed(records: dict, directory_id: object) -> dict | None:
    """The record that says this directory lists the product, under any ID the directory goes by."""
    return next((records[name] for name in directory_names(str(directory_id))
                 if records.get(name, {}).get("listed")), None)


def save_links(home: Path, campaign_id: str, links: object) -> dict:
    """Keep what the weekly link check (linkcheck.py) found. A listing it saw linking to the product is live, one whose
    page or link is gone is not any more, and one it could not read stays as it was.

    A listing sent through a directory's own form has no delivery route to follow it, so this is where OMA learns that
    the directory published it."""
    rows = links.get("results") if isinstance(links, dict) else None
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ExistingListingError("Give linkcheck.py's own output.")
    sync_submitted(home, campaign_id)
    live, gone = [], []
    with _locked(home, campaign_id):
        records = load(home, campaign_id)
        for row in rows:
            entry = _listed(records, row.get("directory"))
            if entry is None:
                continue
            if row.get("status") in ("linked", "linked_redirect"):
                entry.update(live_url=_public_link(row.get("url")), live_at=entry.get("live_at") or _now())
                live.append(entry["name"])
            elif row.get("status") in ("no_link", "not_found") and entry.pop("live_url", None):
                entry.pop("live_at", None)
                gone.append(entry["name"])
        _save(home, campaign_id, records)
    return {"live": live, "no_longer_live": gone}


def mark_live(home: Path, campaign_id: str, directory_id: str, *, url: str) -> dict:
    """Save the page a listing really went live on, found on the directory. A form often answers with a review or thank-you
    page, and the weekly check would read that one for ever."""
    url = _public_link(url)
    sync_submitted(home, campaign_id)
    with _locked(home, campaign_id):
        records = load(home, campaign_id)
        entry = _listed(records, directory_id)
        if entry is None:
            raise ExistingListingError(f"{directory_id} is not recorded as listing the product.")
        entry.update(live_url=url, live_at=_now())
        _save(home, campaign_id, records)
    return entry


def live_listings(home: Path, campaign_id: str) -> dict[str, str]:
    """The page of every listing a check found live, under each ID its directory goes by."""
    try:
        records = load(home, campaign_id)
    except (OSError, ValueError):
        return {}  # records OMA can't read never make a listing look live
    return {name: entry["live_url"] for key, entry in records.items() if entry.get("listed") and entry.get("live_url")
            for name in directory_names(key)}


def mark_reviewed(home: Path, campaign_id: str, directory_id: str, *, outcome: str) -> dict:
    """After the new listings are done: note that an existing listing was checked against the approved copy."""
    if outcome not in ("accurate", "updated", "needs_person"):
        raise ExistingListingError("The outcome is accurate, updated or needs_person.")
    with _locked(home, campaign_id):
        records = load(home, campaign_id)
        entry = records.get(directory_id)
        if not entry or not entry.get("listed"):
            raise ExistingListingError(f"{directory_id} is not recorded as already listing the product.")
        entry.update(reviewed_at=_now(), review=outcome)
        _save(home, campaign_id, records)
    return entry


def submitted(home: Path, campaign_id: str, host: str) -> dict[str, str | None]:
    """Directories OMA already sent this product to, in any campaign, with the listing link when known."""
    found: dict[str, str | None] = {}
    try:
        with ledger._connect(home) as conn:
            rows = conn.execute("SELECT platform, state, detail, listing_url FROM attempts WHERE product_key = ?",
                                (host,)).fetchall() if conn is not None else []
    except (OSError, ValueError, sqlite3.Error):
        rows = []
    for row in rows:
        if row["state"] in _SUBMITTED_STATES or (row["state"] == "blocked" and row["detail"] in _SENT_BLOCKS):
            found[row["platform"]] = row["listing_url"] or found.get(row["platform"])
    from .publications import _campaign
    from .storage import connect_campaign_data

    campaigns = _campaign(home, campaign_id)[0].parent
    for directory in sorted(campaigns.iterdir()) if campaigns.is_dir() else []:
        if not directory.is_dir() or directory.is_symlink():
            continue
        try:
            with connect_campaign_data(directory) as conn:
                rows = conn.execute(
                    "SELECT r.draft, p.result FROM publications p JOIN publication_revisions r "
                    "ON r.publication_id = p.id AND r.revision = p.revision WHERE p.status = 'published'"
                ).fetchall() if conn is not None else []
        except (OSError, ValueError, sqlite3.Error):
            continue
        for row in rows:
            try:
                draft, result = json.loads(row["draft"]), json.loads(row["result"] or "{}")
            except (TypeError, ValueError):
                continue
            if (isinstance(draft, dict) and draft.get("kind") == "directory-listing"
                    and (draft.get("target") or {}).get("id") == host and isinstance(draft.get("platform"), str)):
                url = result.get("url") if isinstance(result, dict) and isinstance(result.get("url"), str) else None
                found[draft["platform"]] = url or found.get(draft["platform"])
    return found


def check(home: Path, campaign_id: str, directory_ids: list[str], *, inbox: str | None = None) -> list[dict]:
    """Ask each directory whose route can look the product up by its URL; list the rest for a manual search."""
    url, host, brand = product(home)
    records = load(home, campaign_id)
    sent = submitted(home, campaign_id, host)
    results = []
    for directory_id in dict.fromkeys(directory_ids):
        name = _known(directory_id)
        if directory_id in records and (records[directory_id].get("listed") or directory_id not in sent):
            results.append({**records[directory_id], "saved": True})
            continue
        if directory_id in sent:
            link = sent[directory_id]
            results.append(record(home, campaign_id, directory_id, listed=True,
                                  url=link if link and link.startswith(("http://", "https://")) else None,
                                  how="OMA already submitted"))
            continue
        catalog = get_directory(directory_id) or {}
        if directory_id not in DIRECTORY_ROUTES and social_sign_in_only(catalog):
            results.append(skip(home, campaign_id, directory_id, "sign_in", how="catalog",
                                detail="Sign-in: " + ", ".join(catalog.get("sign_in") or [])))
            continue
        lookup = directory_id in _URL_LOOKUPS or (directory_id == "nowfound" and inbox)
        if lookup:
            try:
                provider = DIRECTORY_ROUTES[directory_id].connect(home)
                receipt = provider.status(url, email=inbox) if directory_id == "nowfound" else provider.status(url)
            except (DirectoryProviderError, OSError, ValueError):
                receipt = None
            if receipt and receipt.get("status") in _LISTED | {"missing"}:
                listed = receipt["status"] != "missing"
                results.append(record(home, campaign_id, directory_id, listed=listed,
                                      url=receipt.get("listing_url") if listed else None, how="directory lookup"))
                continue
        entry = get_directory(directory_id) or {}
        results.append({"directory": directory_id, "name": name, "listed": None,
                        "search": f"Search {entry.get('website') or name} for {host} and \"{brand}\" (its own search, "
                                  f"then a web search limited to its site). Record what you find."})
    return results


def _saved(home: Path, campaign_id: str, directory_id: str) -> list[dict]:
    """The directory's records under every ID it goes by, so a draft under one is checked against the other."""
    try:
        records = load(home, campaign_id)
    except ExistingListingError:
        return []
    return [records[name] for name in directory_names(directory_id) if name in records]


def skipped(home: Path, campaign_id: str, directory_id: str) -> dict | None:
    """The saved record when OMA does not list on this directory, else None."""
    return next((entry for entry in _saved(home, campaign_id, directory_id)
                 if entry.get("skipped") and not entry.get("listed")), None)


def sync_submitted(home: Path, campaign_id: str) -> list[dict]:
    """Record every directory OMA already sent the product to as listed, so a fresh start never drafts it again."""
    _url, host, _brand = product(home)
    records = load(home, campaign_id)
    saved = []
    for directory_id, link in submitted(home, campaign_id, host).items():
        if records.get(directory_id, {}).get("listed"):
            continue
        try:
            saved.append(record(home, campaign_id, directory_id, listed=True,
                                url=link if link and link.startswith(("http://", "https://")) else None,
                                how="OMA already submitted"))
        except ExistingListingError:
            continue
    return saved


def already_listed(home: Path, campaign_id: str, directory_id: str) -> dict | None:
    """The saved record when this directory already lists the product, else None."""
    return next((entry for entry in _saved(home, campaign_id, directory_id) if entry.get("listed")), None)
