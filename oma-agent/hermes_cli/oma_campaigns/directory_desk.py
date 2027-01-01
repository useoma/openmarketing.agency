"""The searches a listings campaign made for more places to list the product.

A listings campaign never ends: whenever few directories are left, shortlist.py asks for another search and takes turns
between ways of searching (the web, GitHub lists, competitors, buyers and so on). The researcher saves each search here
with the words it used, so the next one goes another way, or the same way with other words.
"""

from __future__ import annotations

from datetime import UTC, datetime
import json
from pathlib import Path

from tools.skill_usage import skill_file_lock
from utils import atomic_write_text

from .source import _member

DESK = "directory-desk.json"
# shortlist.py's WAYS, which says what each one searches (it runs alone, without OMA's modules).
WAYS = ("web", "github-lists", "competitors", "audience", "registries", "integrations", "regions", "roundups",
        "like-the-best")
_MAX_SEARCHES = 300
_MAX_QUERIES, _MAX_QUERY = 30, 200


def searches(directory: Path) -> list[dict]:
    """Every saved search, oldest first. An unreadable record only means that a search may be repeated."""
    try:
        saved = json.loads(_member(directory, DESK).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rows = saved.get("searches") if isinstance(saved, dict) else None
    return [row for row in rows if isinstance(row, dict) and row.get("way") in WAYS] if isinstance(rows, list) else []


def save_search(home: Path, campaign_id: str, way: str, queries: list[str], added: int) -> dict:
    """Keep one finished search: its way, the words it used, and how many new directories it added."""
    from .publications import _campaign

    if way not in WAYS:
        raise ValueError(f"The way is one of: {', '.join(WAYS)}.")
    queries = [query.strip() for query in queries]
    if not 1 <= len(queries) <= _MAX_QUERIES or not all(
            query and len(query) <= _MAX_QUERY and query.isprintable() for query in queries):
        raise ValueError(f"Give the searches you made with --query, up to {_MAX_QUERIES} of at most {_MAX_QUERY} characters.")
    if type(added) is not int or not 0 <= added <= 200:
        raise ValueError("Say how many new directories the search added, 0 to 200.")
    directory, _config = _campaign(home, campaign_id)
    row = {"way": way, "at": datetime.now(UTC).isoformat(timespec="seconds"), "queries": queries, "added": added}
    with skill_file_lock(_member(directory, f".{DESK}.lock")):
        kept = [*searches(directory), row][-_MAX_SEARCHES:]
        atomic_write_text(_member(directory, DESK), json.dumps({"searches": kept}, indent=2, sort_keys=True) + "\n")
    return row
