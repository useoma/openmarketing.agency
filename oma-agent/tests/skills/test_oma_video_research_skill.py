"""oma-video-research: a breakout is measured against its creator, every dropped video is counted, and a page that
couldn't be read is never reported as "nothing found". Pages come from a fake web; no test leaves this machine."""

import datetime as dt
import json
from pathlib import Path
import shutil
import subprocess
import sys
import threading

import pytest

from tests.oma_starters import install_oma_starters
from tools.skills_tool import skill_view

NOW = dt.datetime(2026, 12, 31, 12, 0, tzinfo=dt.UTC)


@pytest.fixture
def tool(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "home"))
    install_oma_starters(tmp_path / "home")
    skill = json.loads(skill_view("oma/oma-video-research"))
    assert skill["success"], skill
    monkeypatch.syspath_prepend(str(Path(skill["skill_dir"]) / "scripts"))
    sys.modules.pop("video_research", None)
    import video_research

    return video_research


class FakeWeb:
    """Pages by a part of their address. A list gives one page after the other."""

    def __init__(self, tool, pages, files=None):
        self.tool, self.pages, self.files, self.asked = tool, pages, files or {}, []
        self.clips = {}  # what yt-dlp would get

    def page(self, url):
        self.asked.append(url)
        for part, page in self.pages.items():
            if part in url:
                return page.pop(0) if isinstance(page, list) else page
        raise self.tool.Unread(f"404 {url}")

    def file(self, url, path, headers=None):
        self.asked.append(url)
        for part, data in self.files.items():
            if part in url:
                path.write_bytes(data)
                return
        raise self.tool.Unread(f"404 {url}")

    def clip(self, url, path):
        if url not in self.clips:
            raise self.tool.Unread(f"no clip {url}")
        path.write_bytes(self.clips[url])


def tiktok_id(days_old):
    return str((int((NOW - dt.timedelta(days=days_old)).timestamp()) << 32) + int(days_old * 1000))


def tiktok(handle, videos):
    """The embed page of a creator or a tag. *videos*: (days old, views)."""
    items = [{"id": tiktok_id(days), "desc": f"video {views}", "playCount": views, "authorUniqueId": handle,
              "playAddr": "https://v16-webapp.tiktokcdn-us.com/clip.mp4", "originCoverUrl": "https://p16-sign.tiktokcdn.com/cover.jpg"} for days, views in videos]
    data = {"source": {"data": {"/embed": {"videoList": items, "userInfo": {"followerCount": 373}}}}}
    return f'<script id="__FRONTITY_CONNECT_STATE__" type="application/json">{json.dumps(data)}</script>'


def shorts(*items):
    """A search or channel page. *items*: (id, words that YouTube reads out for it)."""
    data = {"contents": [{"shortsLockupViewModel": {"accessibilityText": label, "onTap": {"reelWatchEndpoint": {"videoId": video}}}}
                         for video, label in items]}
    return f"<script>var ytInitialData = {json.dumps(data)};</script>"


def short_page(channel, views, posted="2026-12-20T08:00:00-08:00"):
    about = {"title": "A clog trick", "channelId": channel, "author": "Ana", "lengthSeconds": "9", **({"viewCount": str(views)} if views else {})}
    data = {"videoDetails": about, "microformat": {"playerMicroformatRenderer": {
        "publishDate": posted, "ownerProfileUrl": "http://www.youtube.com/@ana"}}}
    return f"<script>var ytInitialPlayerResponse = {json.dumps(data)};var other = 1;</script>"


def channel(count, views="1.2 thousand"):
    return shorts(*((f"usual{i:06d}", f"Usual {i}, {views} views - play Short") for i in range(count)))


def run_find(tool, tmp_path, capsys, web, *args):
    code = tool.main(["find", str(tmp_path / "work"), *args], web=web, now=NOW)
    result, shown = json.loads((tmp_path / "work/find.json").read_text(encoding="utf-8")), capsys.readouterr().out
    assert json.dumps(result["steps"]["videos_seen"]) in shown and all(video["id"] in shown for video in result["videos"])
    return code, result


def test_a_video_counts_against_its_own_creator_and_every_other_one_is_accounted_for(tool, tmp_path, capsys):
    small = tiktok("small", [(30, 40_000), *((n, 1_000) for n in range(3, 13))])
    big = tiktok("big", [(30, 40_000), *((n, 30_000) for n in range(3, 13))])
    code, result = run_find(tool, tmp_path, capsys, FakeWeb(tool, {"@small": small, "@big": big}), "--creator", "small", "--creator", "@big")

    assert code == 0
    assert [(v["creator"], v["views"], v["usual"], v["times"], v["compared_with"]) for v in result["videos"]] == [("@small", 40_000, 1_000, 40.0, 10)]
    steps = result["steps"]
    assert steps["videos_seen"] == 22 == sum(count for step, count in steps.items() if step != "videos_seen")
    assert steps["too_few_views"] == 10 and steps["usual_for_the_creator"] == 11


def test_the_hit_itself_does_not_raise_what_is_usual(tool):
    assert tool.verdict(9_000, [1_000] * 8) == (1_000, 9.0)
    assert tool.verdict(9_000, [1_000] * 7) == (None, None)


def test_a_creator_who_posts_all_day_is_compared_with_the_new_videos(tool, tmp_path, capsys):
    """Leaving out what is younger than two days once left too few to compare, and the hit was lost."""
    page = tiktok("busy", [(40, 2_200_000), *((n / 10, 500) for n in range(1, 11))])
    _, result = run_find(tool, tmp_path, capsys, FakeWeb(tool, {"@busy": page}), "--creator", "busy")
    assert [(v["times"], v["compared_with_new_ones"]) for v in result["videos"]] == [(4400.0, True)]


def test_a_new_short_without_a_count_on_its_page_takes_the_one_from_the_search(tool, tmp_path, monkeypatch, capsys):
    web = FakeWeb(tool, {
        "results?": shorts(("newshort001", "They called it trash, then this, 66 thousand views, 10 hours ago - play Short"),
                           ("oldshort001", "Old one, 5 million views, 8 months ago - play Short"),
                           ("tinyshort01", "Tiny, 54 views, 1 day ago - play Short")),
        "shorts/newshort001": short_page("UCana", None), "channel/UCana/shorts": channel(30)})
    _, result = run_find(tool, tmp_path, capsys, web, "--search", "clogs prank")
    assert [(v["id"], v["views"], v["usual"], v["times"], v["creator"]) for v in result["videos"]] == [("newshort001", 66_000, 1_200, 55.0, "@ana")]
    assert result["steps"]["too_old"] == 1 and result["steps"]["too_few_views"] == 1
    assert not any("oldshort001" in url for url in web.asked), "a video that can't count costs no request"

    web.files = {"oar2.jpg": b"half"}
    monkeypatch.setattr(tool.shutil, "which", lambda name: None)  # YouTube's pictures need no ffmpeg
    assert tool.main(["watch", str(tmp_path / "work"), "newshort001", "https://www.tiktok.com/@ana/video/" + tiktok_id(5)], web=web, now=NOW) == 0
    seen = json.loads(capsys.readouterr().out)
    assert [item["views"] for item in seen["watched"]] == [66_000] and "needs ffmpeg" in seen["failed"][0]


def test_a_page_without_data_is_read_again_and_then_named_as_failed(tool, tmp_path, capsys):
    good = tiktok("ana", [(30, 40_000), *((n, 1_000) for n in range(3, 13))])
    web = FakeWeb(tool, {"@ana": ["<html>One moment</html>", good], "results?": "<html>Before you continue</html>"})
    code, result = run_find(tool, tmp_path, capsys, web, "--creator", "ana", "--search", "clogs")
    assert code == 0 and len(result["videos"]) == 1
    assert len(result["failed"]) == 1 and 'YouTube search "clogs"' in result["failed"][0]

    code, result = run_find(tool, tmp_path, capsys, FakeWeb(tool, {}), "--search", "clogs")
    assert code == 1 and result["failed"], "nothing could be read: that is not an empty answer"


def test_a_page_in_an_unknown_form_ends_neither_the_run_nor_silently(tool, tmp_path, capsys):
    good = tiktok("ana", [(30, 40_000), *((n, 1_000) for n in range(3, 13))])
    pages = {"@ana": good, "@words": good.replace('"playCount": 40000', '"playCount": "1.2K"'), "@noid": good.replace('"id": ', '"other": ')}
    code, result = run_find(tool, tmp_path, capsys, FakeWeb(tool, pages), *(part for name in ("ana", "words", "noid") for part in ("--creator", name)))
    assert code == 0 and [v["creator"] for v in result["videos"]] == ["@ana"]
    assert len(result["failed"]) == 2 and "words" in result["failed"][0] and "noid" in result["failed"][1]


def test_a_tag_gives_creators_and_a_file_of_handles_is_read(tool, tmp_path, capsys):
    page = tiktok("maker", [(30, 40_000), *((n, 1_000) for n in range(3, 13))])
    handles = tmp_path / "creators.txt"
    handles.write_text("# clogs\n@maker\nhttps://www.tiktok.com/@other?lang=en\n../../etc\n", encoding="utf-8")
    web = FakeWeb(tool, {"embed/tag/shoecharms": tiktok("Maker", [(900, 4_100_000)]), "@maker": page, "@other": page})
    _, result = run_find(tool, tmp_path, capsys, web, "--tag", "#shoecharms", "--creators", str(handles))
    assert result["asked"]["tiktok_creators"] == ["maker", "other"]
    assert not any("etc" in url for url in web.asked)


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs ffmpeg")
def test_watch_makes_pictures_of_a_tiktok(tool, tmp_path, capsys):
    clip = tmp_path / "made.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=180x320:d=5", "-pix_fmt", "yuv420p", str(clip)], check=True)
    page = tiktok("ana", [(30, 40_000), *((n, 1_000) for n in range(3, 13))])
    link = f"https://www.tiktok.com/@ana/video/{tiktok_id(30)}"
    web = FakeWeb(tool, {"@ana": page}, {"clip.mp4": clip.read_bytes()})
    assert tool.main(["watch", str(tmp_path / "work"), link, "nonsense", "--speech"], web=web, now=NOW) == 0
    result = json.loads(capsys.readouterr().out)
    folder = Path(result["watched"][0]["folder"])
    assert result["watched"][0]["times"] == 40.0 and result["watched"][0]["seconds"] == 5.0
    assert all((folder / name).stat().st_size > 1000 for name in result["watched"][0]["pictures"])
    assert len(result["failed"]) == 1 and "nonsense" in result["failed"][0]
    assert result["watched"][0]["speech"] == result["watched"][0]["sound"] == "nothing: the clip has no sound"


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs ffmpeg")
def test_a_refused_clip_is_asked_for_with_a_new_link(tool, tmp_path):
    clip = tmp_path / "made.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=180x320:d=2", "-pix_fmt", "yuv420p", str(clip)], check=True)
    page = tiktok("ana", [(30, 40_000), *((n, 1_000) for n in range(3, 13))])
    web = FakeWeb(tool, {"@ana": [page.replace("clip.mp4", "refused.mp4"), page]}, {"clip.mp4": clip.read_bytes()})
    assert tool.watch_tiktok(web, "ana", tiktok_id(30), tmp_path, NOW)["seconds"] == 2.0


def test_a_photo_post_gives_its_cover_and_says_so(tool, tmp_path):
    page = tiktok("ana", [(30, 40_000), *((n, 1_000) for n in range(3, 13))]).replace("https://v16-webapp.tiktokcdn-us.com/clip.mp4", "")
    item = tool.watch_tiktok(FakeWeb(tool, {"@ana": page}, {"cover.jpg": b"cover"}), "ana", tiktok_id(30), tmp_path, NOW)
    assert "photo post" in item["pictures"]["cover.jpg"] and "clip" not in item


def test_a_clip_is_only_fetched_from_tiktok(tool, tmp_path):
    page = tiktok("ana", [(30, 40_000), *((n, 1_000) for n in range(3, 13))])
    for address in ("https://169.254.169.254/clip.mp4", "http://v16.tiktokcdn.com/clip.mp4", "https://tiktokcdn.com.evil.example/clip.mp4"):
        web = FakeWeb(tool, {"@ana": page.replace("https://v16-webapp.tiktokcdn-us.com/clip.mp4", address)})
        with pytest.raises(tool.Unread, match="gives no clip"):
            tool.watch_tiktok(web, "ana", tiktok_id(30), tmp_path, NOW)
        assert all(url.startswith("https://www.tiktok.com/embed/") for url in web.asked), "an address outside TikTok is never asked"


def test_a_short_is_watched_from_youtubes_own_pictures(tool, tmp_path):
    page = short_page("UCana", 66_000).replace('"microformat"', '"storyboards": {"playerStoryboardSpecRenderer": {"spec": '
        '"https://i.ytimg.com/sb/x/storyboard3_L$L/$N.jpg?sqp=a|48#27#100#10#10#0#default#rs$A|90#160#9#3#3#1000#M$M#rs$B"}}, "microformat"')
    web = FakeWeb(tool, {"shorts/newshort001": page, "channel/UCana/shorts": channel(30)}, {"L1/M0.jpg": b"sheet", "oar2.jpg": b"half"})
    item = tool.watch_short(web, "newshort001", tmp_path)
    assert item["pictures"] == {"whole-0.jpg": "small pictures, 3 in a row, one every 1 s", "moment-2.jpg": "large, at about half of the video"}
    assert "no sound" in item["speech"] and "no sound" in item["sound"] and "boards" not in item


def test_the_specks_of_a_very_short_short_are_not_passed_off_as_pictures(tool, tmp_path):
    page = short_page("UCana", 66_000).replace('"microformat"', '"storyboards": {"playerStoryboardSpecRenderer": {"spec": '
        '"https://i.ytimg.com/sb/x/storyboard3_L$L/$N.jpg?sqp=a|48#27#100#10#10#0#default#rs$A"}}, "microformat"')
    web = FakeWeb(tool, {"shorts/newshort001": page, "channel/UCana/shorts": channel(30)}, {"L0/default.jpg": b"specks", "oar2.jpg": b"half"})
    assert list(tool.watch_short(web, "newshort001", tmp_path)["pictures"]) == ["moment-2.jpg"]


# ---- with GetAnyAPI -------------------------------------------------------------------------------------------------

DAY = 86400


def row(video, views, days, **more):
    return {"id": video, "views": views, "createdUtc": int(NOW.timestamp() - days * DAY), "caption": f"clogs {video}", **more}


def run_cell(tool, monkeypatch, capsys, tmp_path, answer, *args):
    """Runs the printed code as the workbench does, with *answer* in place of the paid reads."""
    monkeypatch.setattr("time.time", lambda: NOW.timestamp())
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    assert tool.main(["cell", *args]) == 0
    code = capsys.readouterr().out.replace("/mnt/files/video_reads.json", str(tmp_path / "reads.json"))
    asked = []

    def run_composio_tool(name, arguments):
        asked.append((name, arguments))
        print("a long preview")
        rows, error = answer(name, arguments)
        data = {"reels" if "INSTAGRAM" in name else "videos": rows}
        return {"data": {"output": {"data": data}}, "instant_charge": {"amount": "0.000250"}}, error

    exec(compile(code, "cell", "exec"), {"run_composio_tool": run_composio_tool, "upload_local_file": lambda path: ({"s3_url": "https://files/x"}, None)})
    return asked, capsys.readouterr().out


def paid_reads(name, asked):
    if name == "GETANYAPI_TIKTOK_SEARCH_KEYWORD":
        return [row("7001", 90_000, 20, author="Ana", videoUrl="https://v16m.tiktokcdn-us.com/ana.mp4"), row("7002", 500, 3, author="tiny"),
                row("7003", 900_000, 400, author="old")], None
    if name == "GETANYAPI_INSTAGRAM_REELS_SEARCH":
        return [row("1", 50_000, 10, shortcode="DhGRx", username="bo", url="https://www.instagram.com/reel/DhGRx/", videoUrl="https://x.cdninstagram.com/bo.mp4"),
                row("2", None, 10, shortcode="Hidden", username="cy", url="https://www.instagram.com/reel/Hidden/")], None
    if name == "GETANYAPI_TIKTOK_PROFILE_VIDEOS":
        return [row("7001", 90_000, 20), row("6000", 5_000_000, 300, isPinned=True), *(row(str(100 + n), 1_000, n + 3) for n in range(12))], None
    return [row("1", 50_000, 10, shortcode="DhGRx"), *(row(str(n), 40_000, n + 3, shortcode=f"other{n}") for n in range(12))], None


def test_paid_reads_find_by_words_and_are_judged_by_the_same_rule(tool, tmp_path, monkeypatch, capsys):
    asked, shown = run_cell(tool, monkeypatch, capsys, tmp_path, paid_reads, "--search", "clogs funny")
    assert "LINK https://files/x" in shown and "a long preview" not in shown
    assert all(float(arguments["max_cost_usd"]) <= 0.004 for _, arguments in asked)
    assert {arguments.get("date_posted") for name, arguments in asked if "SEARCH_KEYWORD" in name} == {90}
    assert sorted(arguments["handle"] for name, arguments in asked if "handle" in arguments) == ["Ana", "bo"], "no read for a video that can't count"

    code, result = run_find(tool, tmp_path, capsys, FakeWeb(tool, {}), "--reads", str(tmp_path / "reads.json"))
    assert code == 0 and result["way"] == "getanyapi" and result["cost_usd"] == len(asked) * 0.00025
    assert [(v["id"], v["creator"], v["usual"], v["times"]) for v in result["videos"]] == [("7001", "@Ana", 1_000, 90.0)]
    steps = result["steps"]
    assert steps["videos_seen"] == 5 == sum(count for step, count in steps.items() if step != "videos_seen")
    assert (steps["too_old"], steps["too_few_views"], steps["views_hidden"], steps["usual_for_the_creator"]) == (1, 1, 1, 1)
    assert "tiktokcdn" not in (tmp_path / "work/find.json").read_text(encoding="utf-8")


def test_no_field_in_another_form_ends_the_paid_run(tool, tmp_path, monkeypatch, capsys):
    """One odd row would otherwise lose everything that was paid for."""
    values = ("1.2K", "", "12", -1, 2.5, 10**20, True, [], ["x"], {}, {"x": 1}, None)
    whole = row("8000", 90_000, 20, author="odd", authorHandle="odd", username="odd", shortcode="odd00", url="https://x", likes=1, comments=1,
                durationSeconds=9, authorFollowers=5, isPinned=False, paidPartnership=False, videoUrl="https://v16m.tiktokcdn-us.com/o.mp4")
    odd = [{**whole, "id": f"{8000 + n}", "shortcode": f"odd{n}", field: value}
           for n, (field, value) in enumerate((field, value) for field in whole for value in values)]

    def answer(name, asked):
        rows, error = paid_reads(name, asked)
        return ([None, "x", *odd, *rows] if asked.get("handle") not in ("Ana", "bo") else rows), error

    file = tmp_path / "competitors.txt"
    file.write_text("tiktok.com/@oddrival\ninstagram.com/oddrival", encoding="utf-8")
    _, shown = run_cell(tool, monkeypatch, capsys, tmp_path, answer, "--search", "clogs", "--competitors", str(file))
    assert "LINK https://files/x" in shown
    # Most odd rows are kept, more than `find` prints, so its file is what counts here.
    assert tool.main(["find", str(tmp_path / "work"), "--reads", str(tmp_path / "reads.json")], web=FakeWeb(tool, {}), now=NOW) == 0
    result = json.loads((tmp_path / "work/find.json").read_text(encoding="utf-8"))
    assert "7001" in {video["id"] for video in result["videos"]}


def test_a_video_without_views_does_not_end_a_run_that_takes_every_video(tool, tmp_path, monkeypatch, capsys):
    _, shown = run_cell(tool, monkeypatch, capsys, tmp_path, paid_reads, "--search", "clogs", "--min-views", "0")
    assert "LINK https://files/x" in shown


def test_a_reel_takes_its_clip_link_from_its_creators_list_when_the_search_has_none(tool, tmp_path, monkeypatch, capsys):
    def link_in_the_list_only(name, asked):
        rows, error = paid_reads(name, asked)
        if "REELS_SEARCH" in name:
            rows = [{key: value for key, value in each.items() if key != "videoUrl"} for each in rows]
        if "USER_REELS" in name:
            rows[0]["videoUrl"] = "https://x.cdninstagram.com/list.mp4"
        return rows, error

    run_cell(tool, monkeypatch, capsys, tmp_path, link_in_the_list_only, "--search", "clogs")
    clips = {video["id"]: video["clip"] for video in json.loads((tmp_path / "reads.json").read_text(encoding="utf-8"))["videos"]}
    assert clips["DhGRx"] == "https://x.cdninstagram.com/list.mp4"


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs ffmpeg")
def test_a_clip_that_cannot_be_opened_is_not_called_silent(tool, tmp_path):
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"half a clip")
    assert all(answer.startswith("not read: ffmpeg") for answer in tool.heard([broken])[0])


def test_a_wrong_reads_file_is_noticed_before_anything_is_read(tool, tmp_path):
    web = FakeWeb(tool, {})
    for text in (None, "<html>expired</html>", "{}", '{"videos": [], "accounts": {}}', '{"videos": [{"id": "1"}], "accounts": {}, "calls": 1, "cost_usd": 0, "failed": []}'):
        if text:
            (tmp_path / "reads.json").write_text(text, encoding="utf-8")
        with pytest.raises(SystemExit, match="isn't the file"):
            tool.main(["find", str(tmp_path / "work"), "--reads", str(tmp_path / "reads.json"), "--creator", "ana"], web=web, now=NOW)
    assert web.asked == []


def test_a_video_from_the_reads_is_watched_by_its_id_and_keeps_its_numbers(tool, tmp_path, monkeypatch, capsys):
    """The paid search gives no link for it here, and its clip link is one that only TikTok's own page can open."""
    def without_clip(name, asked):
        rows, error = paid_reads(name, asked)
        return [{key: value for key, value in each.items() if key != "videoUrl"} for each in rows], error

    video = tiktok_id(20)
    run_cell(tool, monkeypatch, capsys, tmp_path, without_clip, "--search", "clogs")
    reads = tmp_path / "reads.json"
    reads.write_text(reads.read_text(encoding="utf-8").replace("7001", video), encoding="utf-8")
    _, result = run_find(tool, tmp_path, capsys, FakeWeb(tool, {}), "--reads", str(reads))
    assert result["videos"][0]["url"] == f"https://www.tiktok.com/@Ana/video/{video}"

    monkeypatch.setattr(tool, "pictures_of", lambda clip, item: {**item, "clip": clip.name, "pictures": {}})
    monkeypatch.setattr(tool.shutil, "which", lambda name: name)
    web = FakeWeb(tool, {})
    web.clips[result["videos"][0]["url"]] = b"clip"
    assert tool.main(["watch", str(tmp_path / "work"), video], web=web, now=NOW) == 0
    [seen] = json.loads(capsys.readouterr().out)["watched"]
    assert (seen["times"], seen["usual"], seen["clip"]) == (90.0, 1_000, "clip.mp4")


def rivals_file(tmp_path, *lines):
    path = tmp_path / "competitors.txt"
    path.write_text("\n".join(lines), encoding="utf-8")
    return str(path)


def test_paid_reads_take_the_competitors_first_and_judge_them_by_their_own_views(tool, tmp_path, monkeypatch, capsys):
    """A small competitor counts from 1,000 views and for 90 days. The same video from a stranger falls out."""
    def answer(name, asked):
        if asked.get("handle") == "Rival":
            return [row("8001", 6_000, 60), *(row(str(200 + n), 500, n + 3) for n in range(12))], None
        if asked.get("handle") == "rival.shop":
            return [row("5", 9_000, 40, shortcode="RivalReel"), *(row(str(n), 700, n + 3, shortcode=f"r{n}") for n in range(12))], None
        rows, error = paid_reads(name, asked)
        return rows + ([row("9001", 6_000, 60, author="stranger")] if "SEARCH_KEYWORD" in name else []), error

    file = rivals_file(tmp_path, "https://www.tiktok.com/@Rival?lang=en", "instagram.com/rival.shop/  # Reels", "tiktok.com/@rival")
    asked, _ = run_cell(tool, monkeypatch, capsys, tmp_path, answer, "--search", "clogs", "--days", "30", "--competitors", file)
    handles = [arguments["handle"] for _, arguments in asked if "handle" in arguments]
    assert set(handles[:2]) == {"Rival", "rival.shop"} and len(handles) == len(set(handles))
    web = FakeWeb(tool, {})
    code, result = run_find(tool, tmp_path, capsys, web, "--reads", str(tmp_path / "reads.json"), "--days", "30", "--competitors", file)
    assert code == 0 and web.asked == [] and result["failed"] == [], "what was paid for is not read again"
    assert {(v["id"], v.get("competitor", False)) for v in result["videos"]} == {("8001", True), ("RivalReel", True), ("7001", False)}
    assert next(v for v in result["videos"] if v["id"] == "8001")["times"] == 12.0
    steps = result["steps"]
    assert steps["videos_seen"] == sum(count for step, count in steps.items() if step != "videos_seen")


def test_the_free_way_reads_competitors_tiktoks_and_shorts_and_names_the_reels_it_cannot_see(tool, tmp_path, capsys):
    usual = [(f"usual{i:06d}", f"Usual {i}, 1.2 thousand views - play Short") for i in range(12)]
    web = FakeWeb(tool, {
        "embed/@rival": tiktok("rival", [(20, 9_000), *((n + 3, 500) for n in range(11))]),
        "youtube.com/@rival/shorts": shorts(("rivalshort1", "A hit, 9 thousand views - play Short"), *usual),
        "shorts/rivalshort1": short_page("UCrival", 9_000), "channel/UCrival/shorts": channel(12)})
    file = rivals_file(tmp_path, "https://www.tiktok.com/@rival", "https://www.youtube.com/@rival", "https://www.instagram.com/rival/", "a shop in town")
    code, result = run_find(tool, tmp_path, capsys, web, "--competitors", file)
    assert code == 0 and {v["platform"] for v in result["videos"]} == {"tiktok", "youtube"}
    assert all(v["competitor"] and v["times"] >= 3 for v in result["videos"])
    assert [line for line in result["failed"] if "Instagram @rival" in line]
    steps = result["steps"]
    assert steps["videos_seen"] == 25 == sum(count for step, count in steps.items() if step != "videos_seen")


def test_a_competitors_short_keeps_its_own_limits_when_a_search_finds_it_and_old_hits_take_no_checks(tool, tmp_path, capsys):
    usual = [(f"usual{i:06d}", f"Usual {i}, 900 views, {i + 3} days ago - play Short") for i in range(12)]
    old = [(f"oldhit{i:05d}", f"Old {i}, 9{i} thousand views, 1 year ago - play Short") for i in range(6)]
    hit = ("rivalshort1", "A hit, 5 thousand views, 20 days ago - play Short")
    web = FakeWeb(tool, {
        "results?search_query": shorts(hit), "youtube.com/@rival/shorts": shorts(hit, *old, *usual),
        "shorts/rivalshort1": short_page("UCrival", 5_000, "2026-12-11T08:00:00-08:00"), "channel/UCrival/shorts": channel(12)})
    file = rivals_file(tmp_path, "youtube.com/@rival", "https://www.youtube.com/shorts/rivalshort1", "https://www.instagram.com/reel/abc/")
    code, result = run_find(tool, tmp_path, capsys, web, "--search", "clogs", "--days", "30", "--competitors", file)
    assert code == 0 and [(v["id"], v["competitor"]) for v in result["videos"]] == [("rivalshort1", True)]
    assert result["asked"]["competitors"] == {"tiktok": [], "instagram": [], "youtube": ["@rival"]}, "a video's link is no account"
    steps = result["steps"]
    assert steps["too_old"] == 6 and not [url for url in web.asked if "oldhit" in url]
    assert steps["videos_seen"] == 19 == sum(count for step, count in steps.items() if step != "videos_seen")


def test_a_competitor_the_cell_met_only_in_a_search_is_still_read(tool, tmp_path, monkeypatch, capsys):
    run_cell(tool, monkeypatch, capsys, tmp_path, paid_reads, "--search", "clogs")  # without the competitors
    web = FakeWeb(tool, {"embed/@Ana": tiktok("Ana", [(40, 6_000), *((n + 3, 500) for n in range(11))])})
    file = rivals_file(tmp_path, "tiktok.com/@Ana", "instagram.com/bo")
    _, result = run_find(tool, tmp_path, capsys, web, "--reads", str(tmp_path / "reads.json"), "--days", "30", "--competitors", file)
    assert {v["views"] for v in result["videos"]} == {90_000, 6_000} and all(v["competitor"] for v in result["videos"])
    assert [line for line in result["failed"] if "Instagram @bo" in line]


def test_the_budget_ends_the_reads_and_says_so(tool, tmp_path, monkeypatch, capsys):
    asked, shown = run_cell(tool, monkeypatch, capsys, tmp_path, paid_reads, "--search", "clogs", "--budget", "0.003")
    assert asked == [] and "the budget was used up" in shown


def test_a_second_try_is_the_same_read_and_a_failure_is_named(tool, tmp_path, monkeypatch, capsys):
    def broken(name, asked):
        return paid_reads(name, asked) if "TIKTOK" in name else ([], "upstream is down")

    asked, _ = run_cell(tool, monkeypatch, capsys, tmp_path, broken, "--search", "clogs")
    keys = [arguments["idempotency_key"] for name, arguments in asked if "REELS_SEARCH" in name]
    assert len(keys) == 2 and len(set(keys)) == 1
    asked, _ = run_cell(tool, monkeypatch, capsys, tmp_path,
                        lambda name, asked: ([], "12 validation errors for Output") if "REELS" in name else paid_reads(name, asked), "--search", "clogs")
    assert len({arguments["idempotency_key"] for name, arguments in asked if "REELS_SEARCH" in name}) == 2, "the same key gives the same broken answer"

    run_cell(tool, monkeypatch, capsys, tmp_path, broken, "--search", "clogs")
    _, result = run_find(tool, tmp_path, capsys, FakeWeb(tool, {}), "--reads", str(tmp_path / "reads.json"))
    assert any("INSTAGRAM_REELS_SEARCH clogs: upstream is down" in line for line in result["failed"])


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs ffmpeg")
def test_watch_opens_a_reel_only_from_the_link_that_the_reads_gave(tool, tmp_path):
    clip = tmp_path / "made.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=180x320:d=2", "-pix_fmt", "yuv420p", str(clip)], check=True)
    web = FakeWeb(tool, {}, {"bo.mp4": clip.read_bytes()})
    before = {"id": "DhGRx", "times": 5.0, "clip": "https://x.cdninstagram.com/bo.mp4"}
    item = tool.watch_reel(web, "DhGRx", tmp_path, before)
    assert item["seconds"] == 2.0 and item["clip"] == "clip.mp4" and item["times"] == 5.0
    for address in ("https://169.254.169.254/bo.mp4", "https://cdninstagram.com.evil.example/bo.mp4", None):
        with pytest.raises(tool.Unread):
            tool.watch_reel(web, "DhGRx", tmp_path, {**before, "clip": address})
    assert len(web.asked) == 1


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs ffmpeg")
def test_a_tiktok_older_than_the_newest_dozen_is_still_watched(tool, tmp_path):
    clip = tmp_path / "made.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=180x320:d=2", "-pix_fmt", "yuv420p", str(clip)], check=True)
    old, page = tiktok_id(200), tiktok("ana", [(n, 1_000) for n in range(3, 13)])
    web = FakeWeb(tool, {"@ana": page})
    with pytest.raises(tool.Unread, match="not among the newest"):
        tool.watch_tiktok(web, "ana", old, tmp_path, NOW)
    web.clips[f"https://www.tiktok.com/@ana/video/{old}"] = clip.read_bytes()
    alone = tool.watch_tiktok(web, "ana", old, tmp_path, NOW)
    known = tool.watch_tiktok(web, "ana", old, tmp_path, NOW, {"id": old, "times": 7.0, "clip": "https://v16-webapp-prime.tiktok.com/refused"})
    assert (alone["times"], known["times"], known["clip"]) == (None, 7.0, "clip.mp4")


def test_reads_side_by_side_all_fit_a_small_budget(tool, tmp_path, monkeypatch, capsys):
    """Each read holds its price cap back until its real price is known: the others wait for it, and don't give up."""
    pause = threading.Event()

    def slow(name, asked):
        pause.wait(0.02)
        return paid_reads(name, asked)

    words = [part for word in ("clogs", "charms", "slippers") for part in ("--search", word)]
    asked, shown = run_cell(tool, monkeypatch, capsys, tmp_path, slow, *words, "--budget", "0.009")
    assert len(asked) == 9 + 2 and "0 failed" in shown


def test_a_refused_clip_and_then_a_refused_page_is_a_failure_and_no_crash(tool, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(tool.shutil, "which", lambda name: name)
    page = tiktok("ana", [(n, 1_000) for n in range(3, 13)])

    class Refusing(FakeWeb):
        def page(self, url):
            if self.asked.count(url):
                raise self.tool.Unread("www.tiktok.com answered 429")
            return super().page(url)

    code = tool.main(["watch", str(tmp_path / "work"), f"https://www.tiktok.com/@ana/video/{tiktok_id(5)}"], web=Refusing(tool, {"@ana": page}), now=NOW)
    assert code == 1 and json.loads(capsys.readouterr().out)["failed"] == ["www.tiktok.com answered 429"]


def test_an_answer_that_is_cut_off_is_unread(tool, monkeypatch):
    from http.client import IncompleteRead

    class Cut:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self, most):
            raise IncompleteRead(b"half")

    monkeypatch.setattr(tool, "urlopen", lambda *_, **__: Cut())
    monkeypatch.setattr(tool.time, "sleep", lambda seconds: None)
    with pytest.raises(tool.Unread, match="IncompleteRead"):
        tool.Web().page("https://www.youtube.com/x")


@pytest.mark.parametrize("boards", [None, "https://i.ytimg.com/sb|48#x", "https://i.ytimg.com/sb|a#b#c#d#e#f#g#h"])
def test_preview_pictures_in_an_unknown_form_leave_the_large_ones(tool, tmp_path, monkeypatch, boards):
    monkeypatch.setattr(tool, "check_short", lambda web, video, views: {"id": video, "seconds": 9, "boards": boards})
    item = tool.watch_short(FakeWeb(tool, {}, {"oar2.jpg": b"picture"}), "abcdefghijk", tmp_path)
    assert list(item["pictures"]) == ["moment-2.jpg"]


def test_watch_writes_down_what_is_said_and_whether_music_plays(tool, tmp_path, monkeypatch):
    """A video of ours got music that its trend doesn't have: nothing in the trend's file said so."""
    clip = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=180x320:d=2", "-f", "lavfi", "-i", "sine=d=2", "-pix_fmt", "yuv420p", str(clip)], check=True)
    said, sound = {"language": "en", "lines": [[0.0, 2.0, "Hello."]]}, {"music": "none"}
    answers = {tool.WHISPER: [said], tool.HEAR: [sound]}
    monkeypatch.setattr(tool, "listen", lambda program, packages, sounds: answers[program])
    assert tool.heard([clip]) == [(said, sound)]
    monkeypatch.undo()
    monkeypatch.setattr(tool.shutil, "which", lambda name: None if name == "uv" else name)
    assert tool.listen(tool.HEAR, [], ["a.pcm"]) == ["not read: uv is not installed"]
