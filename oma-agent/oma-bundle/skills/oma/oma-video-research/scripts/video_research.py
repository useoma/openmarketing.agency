"""Find short videos that beat their creator's usual views, and make them watchable.

  python3 -I video_research.py cell --search "clog outfit" --search "shoe charms" ... [--budget 0.50]
  python3 -I video_research.py find FOLDER --search "clog outfit" ... [--reads FOLDER/reads.json]
                                    [--creators FILE] [--creator @name] [--tag shoecharms] [--days 90] [--times 3] [--min-views 10000]
  python3 -I video_research.py watch FOLDER ID_OR_URL [ID_OR_URL ...] [--speech]

cell   With GetAnyAPI in Composio: prints the code for one COMPOSIO_REMOTE_WORKBENCH call, which searches TikTok and
       Instagram Reels by words and prints a link. Save that link's file as FOLDER/reads.json.
find   Keeps a video when it has at least --times the middle value of its creator's other videos. It takes the videos in
       --reads, and reads free public pages itself: YouTube Shorts by words, and the newest TikToks of creators (those named,
       those in FILE, one handle a line, and those behind a tag's best-known videos). Writes FOLDER/find.json and prints
       the count of every step and a line for each video.
watch  For each video a folder FOLDER/watch/<id> with pictures of what happens in it, for vision_analyze. A TikTok or a
       Reel also gives its clip, and with --speech its spoken words and its music: whether any plays, which kind and when. YouTube gives no clip: pictures and no sound.

Exit 0: done, also when some pages failed (they are listed under "failed"). 1: nothing could be read. 2: wrong usage.
Standard library, ffmpeg for watch, uv for --speech and for TikToks that are not among a creator's newest dozen.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
from http.client import HTTPException
import json
from pathlib import Path
import re
import shutil
from statistics import median
import subprocess
import sys
import tempfile
import threading
import time
from urllib.error import HTTPError
from urllib.parse import quote, quote_plus, urlsplit
from urllib.request import Request, urlopen

AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"
GAP = {"www.tiktok.com": 1.5, "www.youtube.com": 0.3}  # seconds between two requests to a site
WAITS = (5, 15)  # seconds before the next try, after "too many requests" or a broken connection
ODD = (AttributeError, IndexError, KeyError, TypeError, ValueError)  # what a page or file in an unknown form ends in
REFUSALS = 3  # pages in a row that a site refuses before the rest of them is left alone
PAGE, CLIP = 8 << 20, 80 << 20  # the most bytes of a page and of a clip
OTHERS = 8  # fewer other videos than this say nothing about what is usual for a creator
FRESH = 2  # days in which a TikTok still collects its views, so it says little about what is usual
SHORTS = 30  # the newest Shorts of a channel that say what is usual there
NEWEST = 20  # the newest videos of a creator in --reads that say what is usual there
SHOWN = 120
COMPETITOR_VIEWS = 1000  # the fewest views of a competitor's video: many are small, and only their own usual views count
COMPETITOR_DAYS = 90
NOT_PROFILES = {"watch", "shorts", "reel", "reels", "p", "tv", "stories", "explore", "video", "playlist", "channel", "c", "user"}  # a video's link, not an account's
COMPETITOR_SHORTS = 5  # the most Shorts of one competitor whose own page is opened
WINDOWS = (1, 7, 30, 90, 180)  # the days TikTok's search can be narrowed to
TIKTOK_CLIPS = re.compile(r"(^|\.)(tiktok(cdn(-[a-z0-9]+)?|v(-[a-z0-9]+)?)?|byteoversea|ibytedtos)\.com$")
REEL_CLIPS = re.compile(r"(^|\.)(cdninstagram\.com|fbcdn\.net)$")
HANDLE = re.compile(r"(?=.*\w)[A-Za-z0-9_.]{2,30}")
SCALE = {"": 1, "thousand": 10**3, "million": 10**6, "billion": 10**9}
AGE = {"second": 0, "minute": 0, "hour": 0, "day": 1, "week": 7, "month": 30, "year": 365}
WHISPER = """import json, sys
import numpy
from faster_whisper import WhisperModel
model = WhisperModel("small", device="cpu", compute_type="int8")
for sound in sys.argv[1:]:
    try:
        parts, info = model.transcribe(numpy.fromfile(sound, numpy.int16).astype(numpy.float32) / 32768, vad_filter=True)
        said = {"language": info.language, "lines": [[round(p.start, 1), round(p.end, 1), p.text.strip()] for p in parts]}
    except Exception as error:
        said = f"not read: {error}"
    print("SAID " + json.dumps(said), flush=True)
"""

HEAR = """import csv, hashlib, io, json, pathlib, sys, tarfile, urllib.request
import numpy, sherpa_onnx
home = pathlib.Path.home() / ".cache/oma-hear"
if not (home / "done").is_file():
    with urllib.request.urlopen("https://github.com/k2-fsa/sherpa-onnx/releases/download/audio-tagging-models/sherpa-onnx-ced-mini-audio-tagging-2024-04-19.tar.bz2", timeout=120) as answer:
        data = answer.read()
    if hashlib.sha256(data).hexdigest() != "bec8bfa0af2c20ec3a9e7c6dd6c92d0fb6e96d6b25370ebe7a48e7283a60a02c":
        sys.exit("the model that hears music is not the file we know")
    home.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as pack:
        for part in pack:
            name = pathlib.PurePosixPath(part.name).name
            if name in ("model.int8.onnx", "class_labels_indices.csv"):
                (home / name).write_bytes(pack.extractfile(part).read())
    (home / "done").touch()
labels = str(home / "class_labels_indices.csv")
with open(labels, encoding="utf-8") as file:
    names = [row[2] for row in csv.reader(file)][1:]
kinds = set(names[names.index("Musical instrument") + 1:names.index("Scary music") + 1]) - {"Background music", "Plucked string instrument", "Song"}
tagger = sherpa_onnx.AudioTagging(sherpa_onnx.AudioTaggingConfig(labels=labels, top_k=len(names),
    model=sherpa_onnx.AudioTaggingModelConfig(ced=str(home / "model.int8.onnx"), num_threads=2)))
RATE, STEP = 16000, 5
for file in sys.argv[1:]:
    try:
        sound = numpy.fromfile(file, numpy.int16).astype(numpy.float32) / 32768
        parts = []
        for at in range(0, max(1, len(sound) - RATE), STEP * RATE):
            stream = tagger.create_stream()
            stream.accept_waveform(RATE, sound[at:at + STEP * RATE])
            parts.append((at // RATE, {found.name: found.prob for found in tagger.compute(stream)}))
        plays = [(at, found) for at, found in parts if found["Music"] >= 0.3]
        most = max(found["Music"] for _, found in parts)
        heard = {"music": "throughout" if len(plays) >= 0.8 * len(parts) else "in parts" if plays else "not sure" if most >= 0.15 else "none"}
        if plays:
            mean = {kind: sum(found[kind] for _, found in plays) / len(plays) for kind in kinds}
            heard["kind"] = [kind for kind in sorted(mean, key=mean.get, reverse=True)[:4] if mean[kind] >= 0.02]
            heard["when"] = [[at, round(min(at + STEP, len(sound) / RATE), 1)] for at, _ in plays]
    except Exception as error:
        heard = f"not read: {error}"
    print("SAID " + json.dumps(heard), flush=True)
"""


class Unread(Exception):
    """A page that could not be read, or that no longer has the data in the place where it was."""


class Web:
    def __init__(self):
        self._next, self._refused, self._lock = {}, {}, threading.Lock()

    def _turn(self, host):
        with self._lock:
            at = max(time.monotonic(), self._next.get(host, 0))
            self._next[host] = at + GAP.get(host, 0)
        time.sleep(max(0, at - time.monotonic()))

    def _read(self, url, most, headers=None):
        host = urlsplit(url).hostname
        for wait in (*WAITS, None):
            if self._refused.get(host, 0) >= REFUSALS:
                raise Unread(f"{host} refuses more requests for now, so this wasn't asked: {url.split('?')[0]}")
            self._turn(host)
            try:
                request = Request(url, headers={"User-Agent": AGENT, "Accept-Language": "en-US,en;q=0.9", **(headers or {})})
                with urlopen(request, timeout=30) as answer:
                    data = answer.read(most + 1)
                if len(data) > most:
                    raise Unread(f"{host}: larger than {most >> 20} MB")
                self._refused[host] = 0
                return data
            except HTTPError as error:
                if wait is None or error.code not in (429, 500, 502, 503):
                    self._refused[host] = self._refused.get(host, 0) + (error.code == 429)
                    raise Unread(f"{host} answered {error.code}: {url.split('?')[0]}") from None
            except (OSError, HTTPException) as error:  # the second: an answer that was cut off
                if wait is None:
                    raise Unread(f"{host}: {error}") from None
            time.sleep(wait)

    def page(self, url):
        return self._read(url, PAGE, {"Cookie": "SOCS=CAI"}).decode("utf-8", "replace")

    def file(self, url, path, headers=None):
        path.write_bytes(self._read(url, CLIP, headers))

    def clip(self, url, path):
        """A public TikTok by yt-dlp, which uv fetches when it isn't there."""
        if not shutil.which("uv"):
            raise Unread(f"{url}: uv is not installed")
        try:
            run = subprocess.run(["uv", "tool", "run", "-q", "--from", "yt-dlp>=2026,<2028", "yt-dlp", "-q", "--no-warnings", "--no-playlist", "--force-overwrites", "--max-filesize",
                                  str(CLIP), "-f", "mp4/best", "-o", str(path), url], capture_output=True, text=True, check=False, timeout=120)
        except subprocess.TimeoutExpired:
            raise Unread(f"{url}: took too long") from None
        if run.returncode or not path.is_file():
            raise Unread(f"{url}: {run.stderr.strip()[-160:]}")


def inside(data, key):
    """Every value of *key*, however deep: both sites move their data around between releases."""
    if isinstance(data, dict):
        for name, value in data.items():
            if name == key:
                yield value
            yield from inside(value, key)
    elif isinstance(data, list):
        for value in data:
            yield from inside(value, key)


def data_of(web, url, start, what):
    """The JSON that begins right after *start* in the page. Now and then a page comes without it: then it is read once more."""
    for _ in range(2):
        page = web.page(url)
        at = page.find(start)
        if at >= 0:
            try:
                return json.JSONDecoder().raw_decode(page, page.index("{", at + len(start)))[0]
            except ValueError:
                continue
    raise Unread(f"{what}: the page has no data now (a check page, or the site changed)")


def verdict(views, others):
    """What is usual for the creator and how often the video has that. (None, None) without enough other videos."""
    if len(others) < OTHERS:
        return None, None
    usual = median(others)
    return usual, round(views / max(usual, 1), 1)


# ---------------------------------------------------------------------------------------------------- YouTube Shorts

def shorts_at(web, url, what):
    """(id, title, views, about how many days old or None) of each Short on a search or channel page."""
    found = {}
    for item in inside(data_of(web, url, "var ytInitialData = ", what), "shortsLockupViewModel"):
        video = next(inside(item, "videoId"), None)
        label = re.fullmatch(r"(.*), ([\d.,]+|No)(?: (thousand|million|billion))? views?(?:, (\d+) (\w+?)s? ago)? - play Short",
                             item.get("accessibilityText") or "", re.S)
        if not video or not label:
            continue
        title, number, scale, count, unit = label.groups()
        views = 0 if number == "No" else round(float(number.replace(",", "")) * SCALE[scale or ""])
        found[video] = (video, title, views, int(count) * AGE.get(unit, 0) if count else None)
    return list(found.values())


def search_shorts(web, words, days):
    """The newest of the month, and for a longer window also those of the year."""
    found = {}
    for only in ("EgQIBBAJ", "EgQIBRAJ")[:1 if days <= 31 else 2]:  # YouTube's own filters: Shorts, this month or this year
        url = f"https://www.youtube.com/results?search_query={quote_plus(words)}&sp={only}&hl=en&gl=US"
        found |= {short[0]: short for short in shorts_at(web, url, f"YouTube search \"{words}\"")}
    return list(found.values())


def check_short(web, video, views=None):
    """The Short beside the newest others of its channel. *views* is what the search showed: a very new Short's own page has none."""
    data = data_of(web, f"https://www.youtube.com/shorts/{video}?hl=en&gl=US", "var ytInitialPlayerResponse = ", f"Short {video}")
    about, more = data.get("videoDetails") or {}, next(inside(data, "playerMicroformatRenderer"), {})
    day, channel = more.get("publishDate") or more.get("uploadDate"), about.get("channelId")
    if not (channel and day):
        raise Unread(f"Short {video}: YouTube shows no date or channel")
    listed = {other: seen for other, _, seen, _ in
              shorts_at(web, f"https://www.youtube.com/channel/{channel}/shorts?hl=en&gl=US", f"YouTube channel {about.get('author')}")}
    views = int(about.get("viewCount") or views or listed.get(video) or 0)
    if not views:
        raise Unread(f"Short {video}: YouTube shows no views")
    others = [seen for other, seen in listed.items() if other != video][:SHORTS]
    usual, often = verdict(views, others)
    return {
        "id": video, "platform": "youtube", "url": f"https://www.youtube.com/shorts/{video}", "text": about.get("title", ""),
        "creator": (more.get("ownerProfileUrl") or "").rsplit("/", 1)[-1] or about.get("author"), "views": views, "posted": day[:10],
        "usual": usual, "times": often, "compared_with": len(others), "seconds": int(about.get("lengthSeconds") or 0),
        "boards": next(inside(data, "playerStoryboardSpecRenderer"), {}).get("spec"),
    }


# ------------------------------------------------------------------------------------------------------------ TikTok

def tiktok_list(web, path):
    data = data_of(web, f"https://www.tiktok.com/embed/{path}", 'id="__FRONTITY_CONNECT_STATE__"', f"TikTok {path}")
    videos = next(inside(data, "videoList"), None)
    if not videos:
        raise Unread(f"TikTok {path}: no public videos there")
    return videos, next(inside(data, "userInfo"), None) or {}


def posted(video):
    """A TikTok's id holds the second in which it was posted."""
    return dt.datetime.fromtimestamp(int(video) >> 32, dt.UTC)


def creator_tiktoks(web, handle, now):
    """The creator's newest videos (TikTok shows about 12), each beside the others."""
    videos, user = tiktok_list(web, f"@{quote(handle)}")
    seen = {video["id"]: int(video.get("playCount") or 0) for video in videos if not video.get("privateItem")}
    items = []
    for video in videos:
        if video["id"] not in seen:
            continue
        others = {other: views for other, views in seen.items() if other != video["id"]}
        settled = {other: views for other, views in others.items() if (now - posted(other)).days >= FRESH}
        if len(settled) >= OTHERS:  # somebody who posts ten times a day has only fresh ones: those are better than none
            others = settled
        usual, often = verdict(seen[video["id"]], list(others.values()))
        items.append({
            "id": video["id"], "platform": "tiktok", "url": f"https://www.tiktok.com/@{handle}/video/{video['id']}",
            "text": (video.get("desc") or "").strip(), "creator": f"@{handle}", "followers": user.get("followerCount"),
            "views": seen[video["id"]], "posted": posted(video["id"]).date().isoformat(), "usual": usual, "times": often,
            "compared_with": len(others), "compared_with_new_ones": len(settled) < OTHERS, "clip": video.get("playAddr"), "cover": video.get("originCoverUrl"),
        })
    return items


# -------------------------------------------------------------------------------------------------------------- find

def handles(names):
    found = {}
    for name in names:
        name = name.split("#")[0].strip()
        name = re.sub(r"^(https?://)?(www\.|m\.)?tiktok\.com/", "", name).split("/")[0].split("?")[0].lstrip("@")
        if name and HANDLE.fullmatch(name):
            found.setdefault(name.lower(), name)
        elif name:
            print(f"Not a TikTok handle, left out: {name[:60]}", file=sys.stderr)
    return list(found.values())


def profiles(path):
    """The competitors' accounts by platform, from a file with one profile link a line."""
    found = {"tiktok": [], "instagram": [], "youtube": []}
    for text in path.read_text(encoding="utf-8").splitlines() if path else []:
        text = text.split("#")[0].strip()
        link = re.match(r"(?:https?://)?(?:www\.|m\.)?(tiktok|instagram|youtube)\.com/((?:(?:channel|c|user)/)?@?[\w.-]+)", text)
        if link and link[2].lower() not in NOT_PROFILES:
            platform, name = link.groups()
            name = name if platform == "youtube" else name.lstrip("@")
            if name.lower() not in (known.lower() for known in found[platform]):
                found[platform].append(name)
        elif text:
            print(f"Not a TikTok, Instagram or YouTube profile link, left out: {text[:60]}", file=sys.stderr)
    return found


def read_before(path, now):
    try:
        reads = json.loads(path.read_text(encoding="utf-8"))
        return beside_their_creators(reads["videos"], reads["accounts"], now), {
            **{key: reads[key] for key in ("calls", "cost_usd", "failed")}, "competitors": reads.get("competitors", [])}
    except (OSError, *ODD):
        raise SystemExit(f"{path} isn't the file that the cell's link gives") from None


def beside_their_creators(videos, accounts, now):
    """The videos that a workbench cell found, each beside the newest others of its creator."""
    items = []
    for video in videos:
        rows = accounts.get(f"{video['platform']}:{video['creator'].lower()}")
        others = [row for row in rows or [] if row[0] != video["id"] and row[1] is not None and row[2]]
        others = [row for row in others if not row[3]] if sum(not row[3] for row in others) >= OTHERS else others  # pinned ones are old hits
        settled = [row for row in others if (now.timestamp() - row[2]) / 86400 >= FRESH]
        others = sorted(settled if len(settled) >= OTHERS else others, key=lambda row: -row[2])[:NEWEST]
        usual, often = verdict(video["views"] or 0, [row[1] for row in others])
        day = dt.datetime.fromtimestamp(video["posted"] or 0, dt.UTC).date().isoformat()
        link = (f"https://www.tiktok.com/@{video['creator']}/video/{video['id']}" if video["platform"] == "tiktok"
                else f"https://www.instagram.com/reel/{video['id']}/")
        items.append({**video, "url": video.get("url") or link, "creator": f"@{video['creator']}", "posted": day, "usual": usual, "times": often, "compared_with": len(others),
                      "creator_read": rows is not None})
    return items


def find(args, web, now):
    searched, reads = read_before(args.reads, now) if args.reads else ([], {})  # first: a wrong file must not cost minutes
    steps, failed, pool = dict.fromkeys(("videos_seen", "too_old", "too_few_views", "views_hidden", "not_checked", "unreadable", "too_little_to_compare",
                                         "usual_for_the_creator", "kept"), 0), [], ThreadPoolExecutor(4)

    def each(what, work, things):
        """The answers that came; what failed is noted and never counted as "nothing found"."""
        jobs = [pool.submit(work, thing) for thing in things]
        for number, job in enumerate(jobs, 1):
            if number % 10 == 0 or number == len(jobs):
                print(f"{what}: {number} of {len(jobs)}", file=sys.stderr, flush=True)
            try:
                yield job.result()
            except (Unread, *ODD) as error:
                failed.append(str(error) if isinstance(error, Unread) else f"{what}, {str(things[number - 1])[:80]}: a form that we don't know ({error!r})")
                steps["unreadable"] += work is check

    def check(seen):
        return check_short(web, seen[0], seen[2])

    shorts, checked = {}, []
    for answer in each("YouTube searches", lambda words: search_shorts(web, words, args.days), args.search):
        shorts |= {item[0]: item for item in answer}
    # A competitor's channel is read first: its Shorts have their own limits, also when a search finds them too.
    rivals, hits, oldest_short = profiles(args.competitors), [], max(args.days, COMPETITOR_DAYS)
    for listed in each("YouTube competitors", lambda name: shorts_at(web, f"https://www.youtube.com/{name}/shorts?hl=en&gl=US", f"YouTube {name}"), rivals["youtube"]):
        steps["videos_seen"] += len(listed)
        good = []
        for short in listed:
            shorts.pop(short[0], None)
            _, often = verdict(short[2], [other[2] for other in listed if other[0] != short[0]][:SHORTS])
            why = ("too_old" if short[3] is not None and short[3] > oldest_short else "too_few_views" if short[2] < min(args.min_views, COMPETITOR_VIEWS)
                   else "too_little_to_compare" if often is None else "usual_for_the_creator" if often < args.times else None)
            if why:
                steps[why] += 1
            else:
                good.append(short)
        good.sort(key=lambda short: -short[2])
        steps["not_checked"] += len(good[COMPETITOR_SHORTS:])
        hits += good[:COMPETITOR_SHORTS]
    checked += [{**item, "competitor": True} for item in each("Competitors' Shorts", check, hits)]
    steps["videos_seen"] += len(shorts)
    young = [s for s in shorts.values() if s[3] is None or s[3] <= args.days]
    seen = sorted((s for s in young if s[2] >= args.min_views), key=lambda s: -s[2])
    steps["too_old"] += len(shorts) - len(young)
    steps["too_few_views"] += len(young) - len(seen)
    steps["not_checked"] += max(0, len(seen) - args.check)
    checked += each("Shorts beside their channel", check, seen[:args.check])

    people = [*args.creator, *(args.creators.read_text(encoding="utf-8").splitlines() if args.creators else [])]
    for videos, _ in each("TikTok tags", lambda tag: tiktok_list(web, f"tag/{quote(tag.lstrip('#'))}"), args.tag):
        people += [video.get("authorUniqueId") or "" for video in videos]
    already = set(reads.get("competitors", []))  # the paid reads have all their videos
    for item in searched:
        if item["creator"].lstrip("@").lower() in {name.lower() for name in rivals.get(item["platform"], [])}:
            item["competitor"] = True
    for name in rivals["instagram"]:
        if f"instagram:{name.lower()}" not in already:
            failed.append(f"Instagram @{name}: a competitor that only the paid reads can show")
    known = {name.lower() for name in rivals["tiktok"]}
    people = handles([*people, *(name for name in rivals["tiktok"] if f"tiktok:{name.lower()}" not in already)])
    tiktoks = [item for items in each("TikTok creators", lambda name: creator_tiktoks(web, name, now), people) for item in items]
    pool.shutdown()
    for item in tiktoks:
        if item["creator"].lstrip("@").lower() in known:
            item["competitor"] = True
    here = {item["id"] for item in searched}
    tiktoks = [item for item in tiktoks if item["id"] not in here]
    steps["videos_seen"] += len(tiktoks) + len(here)
    failed += reads.get("failed", [])

    kept = []
    for item in checked + tiktoks + searched:
        # A competitor is often small, and what worked for it stays useful longer.
        days, least = (max(args.days, COMPETITOR_DAYS), min(args.min_views, COMPETITOR_VIEWS)) if item.get("competitor") else (args.days, args.min_views)
        oldest = (now - dt.timedelta(days=days)).date().isoformat()
        why = ("too_old" if item["posted"] < oldest else "views_hidden" if item["views"] is None else "too_few_views" if item["views"] < least
               else "not_checked" if not item.get("creator_read", True) else "too_little_to_compare" if item["times"] is None else "usual_for_the_creator" if item["times"] < args.times else "kept")
        steps[why] += 1
        if why == "kept":
            kept.append({key: value for key, value in item.items() if key not in ("boards", "clip", "cover", "creator_read")})
    kept.sort(key=lambda item: -item["times"])
    asked = {"search": args.search, "tag": args.tag, "tiktok_creators": people, "competitors": rivals, "days": args.days, "times": args.times,
             "min_views": args.min_views}
    way = "getanyapi" if args.reads else "free"
    paid = {"paid_reads": reads["calls"], "cost_usd": reads["cost_usd"]} if reads else {}
    return {"read_at": now.isoformat(timespec="seconds"), "way": way, **paid, "asked": asked, "steps": steps, "failed": failed, "videos": kept}


def line(item):
    text = " ".join(item["text"].split())[:110]
    liked = f", {100 * item['likes'] / item['views']:.1f}% liked" if item.get("likes") and item["views"] else ""
    return f"{item['id']} {item['platform']} {item['creator']} {item['times']}x {item['views']} views{liked}{' AD' if item.get('paid') else ''}{' COMPETITOR' if item.get('competitor') else ''} {item['posted']} | {text}"


def cell(args):
    """The code for one call of Composio's workbench."""
    rivals = profiles(args.competitors)
    want = {"search": list(dict.fromkeys(args.search)), "competitors": [[platform, name] for platform in ("tiktok", "instagram") for name in rivals[platform]], "days": args.days, "min_views": args.min_views, "budget": args.budget, "accounts": args.accounts,
            "window": next((days for days in WINDOWS if days >= args.days), 0), "seconds": 150, "file": "/mnt/files/video_reads.json"}
    return f"WANT = {want!r}\n" + (Path(__file__).resolve().parent / "getanyapi_cell.py").read_text(encoding="utf-8")


# ------------------------------------------------------------------------------------------------------------- watch

def ffmpeg(*args):
    run = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", *map(str, args)], capture_output=True, text=True, check=False)
    if run.returncode:
        raise Unread(f"ffmpeg: {run.stderr.strip()[-200:]}")


def length(clip):
    run = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(clip)],
                         capture_output=True, text=True, check=False)
    try:
        return float(run.stdout)
    except ValueError:
        raise Unread("the downloaded clip can't be opened") from None


def from_tiktok(address, video):
    link = urlsplit(address or "")
    if link.scheme != "https" or not TIKTOK_CLIPS.search(link.hostname or ""):
        raise Unread(f"{video}: TikTok gives no clip of it")
    return link.geturl()


def pictures_of(clip, item):
    item["seconds"] = round(length(clip), 1)
    ffmpeg("-t", 3, "-i", clip, "-vf", "fps=4,scale=270:-2,tile=6x2", "-frames:v", 1, clip.with_name("opening.jpg"))
    ffmpeg("-i", clip, "-vf", f"fps={16 / max(item['seconds'], 1):.4f},scale=270:-2,tile=8x2", "-frames:v", 1, clip.with_name("whole.jpg"))
    return {**item, "clip": "clip.mp4", "pictures": {
        "opening.jpg": "the first 3 seconds, 4 pictures a second, row by row",
        "whole.jpg": f"the whole video, a picture every {item['seconds'] / 16:.1f} s, row by row"}}


def watch_tiktok(web, handle, video, folder, now, before=None):
    """TikTok's own page has the newest dozen with a clip each. Older ones come from *before* (what --reads knew) or yt-dlp."""
    clip, headers, item = folder / "clip.mp4", {"Referer": "https://www.tiktok.com/"}, None
    refused = Unread(f"{video}: not among the newest videos that TikTok shows of @{handle} now (older, or taken down)")
    for _ in range(2):  # now and then a link is refused, and the next one for the same clip works
        try:
            fresh = next((item for item in creator_tiktoks(web, handle, now) if item["id"] == video), None)
        except Unread as error:
            fresh, refused = None, error
        if fresh is None:
            break
        address, cover, item = fresh.pop("clip"), fresh.pop("cover"), fresh
        if not address and cover:
            web.file(from_tiktok(cover, video), folder / "cover.jpg", headers)
            merged = {key: value for key, value in {**item, **(before or {})}.items() if key != "clip"}
            return {**merged, "pictures": {"cover.jpg": "the first picture. This is a photo post: TikTok gives no others and no clip"}}
        try:
            web.file(from_tiktok(address, video), clip, headers)
            return pictures_of(clip, {**item, **(before or {})})
        except Unread as error:
            refused = error
    url = f"https://www.tiktok.com/@{handle}/video/{video}"
    known = {**(item or {}), **(before or {})} or {"id": video, "platform": "tiktok", "url": url, "creator": f"@{handle}", "usual": None, "times": None}
    for fetch in (lambda: web.file(from_tiktok((before or {}).get("clip"), video), clip, headers), lambda: web.clip(url, clip)):
        try:
            fetch()
        except Unread:
            continue
        return pictures_of(clip, known)
    raise refused


def watch_reel(web, video, folder, before):
    link = urlsplit((before or {}).get("clip") or "")
    if link.scheme != "https" or not REEL_CLIPS.search(link.hostname or ""):
        raise Unread(f"{video}: a Reel can be watched only when --reads found it")
    try:
        web.file(link.geturl(), folder / "clip.mp4")
    except Unread as error:
        raise Unread(f"{video}: its link from --reads doesn't work any more ({error}). Run the cell again") from None
    return pictures_of(folder / "clip.mp4", dict(before))


def watch_short(web, video, folder, before=None):
    """YouTube gives servers no clip. Its own preview pictures show the whole Short, small, and three moments large."""
    item, pictures = check_short(web, video, (before or {}).get("views")), {}
    spec = (item.pop("boards") or "").split("|")
    try:
        _, high, count, across, down, every, name, sign = spec[-1].split("#")[:8]
        high, count, across, down, every = (int(number or 0) for number in (high, count, across, down, every))
    except ValueError:  # none, or in a form that we don't know: the large pictures are left
        high = 0
    if len(spec) > 1 and high >= 90:  # a Short under about 10 seconds has only specks of 27 pixels
        level = len(spec) - 2
        for sheet in range(min(4, -(-count // max(across * down, 1)))):
            url = spec[0].replace("$L", str(level)).replace("$N", name.replace("$M", str(sheet))) + f"&sigh={quote(sign, safe='$')}"
            try:
                web.file(url, folder / f"whole-{sheet}.jpg")
            except Unread:
                break
            pictures[f"whole-{sheet}.jpg"] = (f"small pictures, {across} in a row, " + (f"one every {every / 1000:g} s" if every
                                              else f"{count} in all, spread over the {item['seconds']} s"))
    for number, moment in ((1, "a quarter"), (2, "half"), (3, "three quarters")):
        try:
            web.file(f"https://i.ytimg.com/vi/{video}/oar{number}.jpg", folder / f"moment-{number}.jpg")
            pictures[f"moment-{number}.jpg"] = f"large, at about {moment} of the video"
        except Unread:
            continue
    if not pictures:
        raise Unread(f"Short {video}: YouTube gives no pictures of it")
    return {**item, "pictures": pictures, "speech": "not read: YouTube gives no sound", "sound": "not read: YouTube gives no sound"}


def silent(clip):
    run = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", str(clip)],
                         capture_output=True, text=True, check=False)
    return not run.returncode and not run.stdout.strip()


def listen(program, packages, sounds):
    """One answer for each sound, from a free model on this machine."""
    if not shutil.which("uv"):
        return ["not read: uv is not installed"] * len(sounds)
    script = Path(sounds[0]).with_name("listen.py")
    script.write_text(program, encoding="utf-8")
    run = subprocess.run(["uv", "run", "-q", "--no-project", "--python", "3.12", *(part for name in packages for part in ("--with", name)), "python", str(script), *sounds],
                         capture_output=True, text=True, check=False)
    lines = [json.loads(line[5:]) for line in run.stdout.splitlines() if line.startswith("SAID ")]
    return lines + [f"not read: {run.stderr.strip()[-200:]}"] * (len(sounds) - len(lines))


def heard(clips):
    """(what is said, whether music plays and which kind) of each clip. The first run downloads the two models (about 550 MB)."""
    said, sound_of = {}, {}
    with tempfile.TemporaryDirectory() as temp:
        sounds = {}
        for number, clip in enumerate(clips):
            sound = Path(temp) / f"{number}.pcm"
            try:
                ffmpeg("-i", clip, "-vn", "-ac", 1, "-ar", 16000, "-f", "s16le", sound)
                sounds[clip] = str(sound)
            except Unread as error:
                said[clip] = sound_of[clip] = "nothing: the clip has no sound" if silent(clip) else f"not read: {error}"
        if sounds:
            said |= dict(zip(sounds, listen(WHISPER, ["faster-whisper>=1.1,<2"], [*sounds.values()]), strict=True))
            sound_of |= dict(zip(sounds, listen(HEAR, ["sherpa-onnx>=1.10,<2", "numpy>=1.26,<3"], [*sounds.values()]), strict=True))
    return [(said[clip], sound_of[clip]) for clip in clips]


def watch(args, web, now):
    known, clips = {}, {}
    if (args.folder / "find.json").is_file():
        known = {item["id"]: item for item in json.loads((args.folder / "find.json").read_text(encoding="utf-8"))["videos"]}
    if (args.folder / "clips.json").is_file():
        clips = json.loads((args.folder / "clips.json").read_text(encoding="utf-8"))
    done, failed = [], []
    for name in dict.fromkeys(args.videos):
        url = known[name]["url"] if name in known else name
        tiktok = re.search(r"tiktok\.com/@([A-Za-z0-9_.]+)/video/(\d{15,20})", url)
        youtube = re.search(r"(?:youtube\.com/(?:shorts/|watch\?v=)|youtu\.be/)([\w-]{11})", url)
        reel = re.search(r"instagram\.com/(?:[\w.]+/)?(?:reels?|p)/([\w-]{5,20})", url)
        if not (tiktok or youtube or reel):
            failed.append(f"{name}: not an id from find.json, and no link to a TikTok, a Reel or a Short")
            continue
        if not (youtube or (shutil.which("ffmpeg") and shutil.which("ffprobe"))):
            failed.append(f"{name}: a TikTok or a Reel needs ffmpeg and ffprobe")
            continue
        video = tiktok[2] if tiktok else (youtube or reel)[1]
        before = {**known[video], "clip": clips.get(video)} if video in known else None
        folder = args.folder / "watch" / video
        folder.mkdir(parents=True, exist_ok=True)
        try:
            item = (watch_tiktok(web, *tiktok.groups(), folder, now, before) if tiktok
                    else watch_short(web, video, folder, before) if youtube else watch_reel(web, video, folder, before))
            done.append({**item, "folder": str(folder)})
        except (Unread, *ODD) as error:
            failed.append(str(error) if isinstance(error, Unread) else f"{video}: a form that we don't know ({error!r})")
    clipped = [item for item in done if item.get("clip")]
    if args.speech and clipped:
        for item, (said, sound) in zip(clipped, heard([Path(item["folder"]) / "clip.mp4" for item in clipped]), strict=True):
            item["speech"], item["sound"] = said, sound
    for item in done:
        (Path(item["folder"]) / "video.json").write_text(json.dumps(item, indent=1, ensure_ascii=False), encoding="utf-8")
    return {"watched": done, "failed": failed}


def main(argv=None, web=None, now=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    zero = commands.add_parser("cell")
    zero.add_argument("--budget", type=float, default=0.5, help="the most this one run may cost, in dollars")
    zero.add_argument("--accounts", type=int, default=220, help="the most TikTok creators to read, and half as many on Instagram")
    zero.add_argument("--search", action="append", required=True, help="words for TikTok and Reels")
    one = commands.add_parser("find")
    one.add_argument("folder", type=Path)
    one.add_argument("--search", action="append", default=[], help="words for YouTube Shorts")
    one.add_argument("--tag", action="append", default=[], help="a TikTok tag: finds creators, not new videos")
    one.add_argument("--creator", action="append", default=[], help="a TikTok handle or profile link")
    one.add_argument("--creators", type=Path, help="a file with one TikTok handle a line")
    one.add_argument("--reads", type=Path, help="the file that the cell's link gives")
    one.add_argument("--times", type=float, default=3, help="how many times the creator's usual views make a breakout")
    for command in (zero, one):
        command.add_argument("--days", type=int, default=90)
        command.add_argument("--min-views", type=int, default=10000)
        command.add_argument("--competitors", type=Path, help="a file with one TikTok, Instagram or YouTube profile link a line")
    one.add_argument("--check", type=int, default=40, help="the most Shorts whose channel is opened, those with most views first")
    two = commands.add_parser("watch")
    two.add_argument("folder", type=Path)
    two.add_argument("videos", nargs="+", metavar="ID_OR_URL")
    two.add_argument("--speech", action="store_true", help="also write down what is said in the TikToks")
    args = parser.parse_args(argv)
    if args.command != "watch" and args.competitors and not args.competitors.is_file():
        parser.error(f"{args.competitors} is not there")
    if args.command == "cell":
        print(cell(args))
        return 0
    if args.command == "find" and not (args.search or args.tag or args.creator or args.creators or args.reads or args.competitors):
        parser.error("find needs --reads, a --search, a --tag, a --creator, --creators or --competitors")
    if args.command == "find" and args.creators and not args.creators.is_file():
        parser.error(f"{args.creators} is not there")
    args.folder.mkdir(parents=True, exist_ok=True)
    web, now = web or Web(), now or dt.datetime.now(dt.UTC)
    if args.command == "watch":
        result = watch(args, web, now)
        print(json.dumps(result, indent=1, ensure_ascii=False))
        return 0 if result["watched"] else 1
    result = find(args, web, now)
    (args.folder / "find.json").write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    if args.reads:  # signed links of a day: watch needs them, nobody has to read them
        links = {video["id"]: video.get("clip") for video in json.loads(args.reads.read_text(encoding="utf-8"))["videos"]}
        (args.folder / "clips.json").write_text(json.dumps(links), encoding="utf-8")
    videos = result.pop("videos")
    print(json.dumps(result, indent=1, ensure_ascii=False))
    for item in videos[:SHOWN]:
        print(line(item))
    if len(videos) > SHOWN:
        print(f"... and {len(videos) - SHOWN} more in {args.folder / 'find.json'}")
    return 0 if result["steps"]["videos_seen"] else 1


if __name__ == "__main__":
    sys.exit(main())
