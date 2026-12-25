"""Files get an SxxEyy name before Sonarr imports them: Plex skips names like "פרק 1.mp4"."""
import asyncio

import pytest

from app import arr, jobs

BY_NUM = {(1, e): 100 + e for e in range(1, 14)}
HEB = "[Animeil-Tv] גן העדן שבגיהנום פרק {}.mp4"


def test_hebrew_names_are_understood():
    paths = [f"/d/{HEB.format(n)}" for n in (1, 9, 10)] + ["/d/[Animeil-Tv] גן העדן שבגיהנום פרק 5(1).mp4"]
    assert list(arr.guess_episodes(paths, BY_NUM, None).values()) == [[101], [109], [110], [105]]


def test_season_comes_from_folder_then_caller_and_is_never_invented():
    two = {**BY_NUM, (2, 1): 201}
    assert arr.guess_episodes(["/d/Season 2/פרק 1.mp4"], two, 1) == {"/d/Season 2/פרק 1.mp4": [201]}
    assert arr.guess_episodes(["/d/x/פרק 1.mp4"], two, 2) == {"/d/x/פרק 1.mp4": [201]}
    assert arr.guess_episodes(["/d/x/פרק 1.mp4"], two, None) == {}


def test_files_claiming_the_same_episode_are_left_out():
    assert arr.guess_episodes(["/d/Kaiju 8 a.mp4", "/d/Kaiju 8 b.mp4"], BY_NUM, 1) == {}


def test_tag_file_renames_video_and_its_subtitles(tmp_path):
    for n in ("פרק 1.mp4", "פרק 1.he.srt", "פרק 10.srt"):
        (tmp_path / n).touch()
    new = arr.tag_file(str(tmp_path / "פרק 1.mp4"), "Hell's Paradise", [(1, 1)], 1080)
    assert new == str(tmp_path / "Hells.Paradise.S01E01.1080p.WEB-DL.Telegram.mp4")
    assert {p.name for p in tmp_path.iterdir()} == {"Hells.Paradise.S01E01.1080p.WEB-DL.Telegram.mp4",
                                                    "Hells.Paradise.S01E01.1080p.WEB-DL.Telegram.he.srt", "פרק 10.srt"}


def test_tag_file_keeps_good_names_and_fixes_wrong_ones(tmp_path):
    good, wrong = tmp_path / "Show.S02E03.mkv", tmp_path / "Show.S01E15.mkv"
    good.touch(), wrong.touch()
    assert arr.tag_file(str(good), "Show", [(2, 3)], None) == str(good)
    assert arr.tag_file(str(wrong), "Show", [(2, 4), (2, 5)], None).endswith("Show.S02E04-E05.WEB-DL.Telegram.mkv")


def test_tag_file_never_overwrites(tmp_path):
    (tmp_path / "a.mkv").touch(), (tmp_path / "Show.S01E01.WEB-DL.Telegram.mkv").touch()
    with pytest.raises(RuntimeError):
        arr.tag_file(str(tmp_path / "a.mkv"), "Show", [(1, 1)], None)


def test_single_download_is_named_for_plex():
    j = {"kind": "tv", "target": {"title": "Hell's Paradise"}, "name": "פרק 1.mp4", "file_kind": "video",
         "height": 1080, "season": None, "episode": 1}
    assert jobs.dest_for(j).name == "Hells.Paradise.S01E01.1080p.WEB-DL.Telegram.mp4"


def test_archive_import_sends_sonarr_the_tagged_names(tmp_path, monkeypatch):
    pack, lib = tmp_path / "pack", tmp_path / "lib"
    pack.mkdir()
    for n in (1, 2, 10):
        (pack / HEB.format(n)).touch()
    sent = []

    async def req(method, path, **kw):
        if path == "/manualimport":
            return [{"path": str(p), "episodes": [], "quality": {"quality": {"resolution": 720}}} for p in pack.iterdir()]
        if path == "/episode":
            done = {i for f in sent for i in f["episodeIds"]}
            return [{"id": i, "seasonNumber": s, "episodeNumber": e, "hasFile": i in done, "episodeFileId": i if i in done else 0}
                    for (s, e), i in BY_NUM.items()]
        return {"path": str(lib)}

    async def run_command(cmd, **kw):
        sent.extend(cmd["files"])

    async def quality_for(height):
        return None

    monkeypatch.setattr(arr.sonarr, "req", req)
    monkeypatch.setattr(arr.sonarr, "run_command", run_command)
    monkeypatch.setattr(arr.sonarr, "quality_for", quality_for)
    asyncio.run(arr.import_episode(str(pack), {"id": 1, "title": "Hell's Paradise", "path": str(lib)}, None, None))
    names = sorted(p.name for p in pack.iterdir())
    assert names == [f"Hells.Paradise.S01E{n:02}.720p.WEB-DL.Telegram.mp4" for n in (1, 2, 10)]
    assert sorted(f["path"] for f in sent) == [str(pack / n) for n in names]
