"""Tests for zymphony.pipeline: process_group orchestration."""

import io
import zipfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from mutagen.id3 import ID3, TIT2, TPE1

from zymphony.naming import ZipPart
from zymphony.pipeline import process_group
from zymphony.spotify import PlaylistInfo

PLAYLIST_ID = "7EAqBCOVkDZcbccjxZmgjp"
PLAYLIST_NAME = "My Test Playlist"
COVER_BYTES = b"\xff\xd8\xff fake cover"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_mp3_in_zip(zip_path: Path, tracks: list[str], artists: list[str] | None = None) -> None:
    """Create a ZIP containing minimal ID3-tagged MP3 files.

    *artists* is a per-track artist list; when omitted every track is
    tagged with ``"Test Artist"``.
    """
    if artists is None:
        artists = ["Test Artist"] * len(tracks)
    with zipfile.ZipFile(zip_path, "w") as zf:
        for name, artist in zip(tracks, artists, strict=True):
            # Create a minimal ID3-only file in memory.
            buf = io.BytesIO()
            tags = ID3()
            tags.add(TIT2(encoding=3, text=name.replace(".mp3", "")))
            tags.add(TPE1(encoding=3, text=artist))
            tags.save(buf, v2_version=3)
            zf.writestr(name, buf.getvalue())


def _make_part(
    zip_path: Path,
    tracks: list[str],
    part_index: int | None,
    artists: list[str] | None = None,
) -> ZipPart:
    _make_mp3_in_zip(zip_path, tracks, artists)
    return ZipPart(path=zip_path, playlist_id=PLAYLIST_ID, part_index=part_index)


def _make_spotify(
    *, name: str = PLAYLIST_NAME, cover_url: str | None = "http://cover"
) -> MagicMock:
    client = MagicMock()
    client.get_playlist_info.return_value = PlaylistInfo(name=name, cover_url=cover_url)
    client.download_cover.return_value = COVER_BYTES
    return client


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


class TestProcessGroupHappyPath:
    def test_creates_output_folder(self, tmp_path):
        input_dir = tmp_path / "input"
        input_dir.mkdir()
        output_dir = tmp_path / "output"
        output_dir.mkdir()

        part = _make_part(input_dir / f"{PLAYLIST_ID}.zip", ["01 Track.mp3"], None)
        process_group(
            PLAYLIST_ID,
            [part],
            spotify=_make_spotify(),
            output_dir=output_dir,
            album_artist="Various Artists",
            delete_zips=False,
        )
        assert (output_dir / PLAYLIST_NAME).is_dir()

    def test_moves_mp3s_to_output_folder(self, tmp_path):
        input_dir = tmp_path / "input"
        input_dir.mkdir()
        output_dir = tmp_path / "output"
        output_dir.mkdir()

        part = _make_part(
            input_dir / f"{PLAYLIST_ID}.zip",
            ["01 First.mp3", "02 Second.mp3"],
            None,
        )
        process_group(
            PLAYLIST_ID,
            [part],
            spotify=_make_spotify(),
            output_dir=output_dir,
            album_artist="Various Artists",
            delete_zips=False,
        )
        dest = output_dir / PLAYLIST_NAME
        assert (dest / "01 First.mp3").exists()
        assert (dest / "02 Second.mp3").exists()

    def test_saves_cover_jpg(self, tmp_path):
        input_dir = tmp_path / "input"
        input_dir.mkdir()
        output_dir = tmp_path / "output"
        output_dir.mkdir()

        part = _make_part(input_dir / f"{PLAYLIST_ID}.zip", ["t.mp3"], None)
        process_group(
            PLAYLIST_ID,
            [part],
            spotify=_make_spotify(cover_url="http://cover"),
            output_dir=output_dir,
            album_artist="VA",
            delete_zips=False,
        )
        cover = output_dir / PLAYLIST_NAME / "cover.jpg"
        assert cover.exists()
        assert cover.read_bytes() == COVER_BYTES

    def test_tags_are_applied(self, tmp_path):
        input_dir = tmp_path / "input"
        input_dir.mkdir()
        output_dir = tmp_path / "output"
        output_dir.mkdir()

        part = _make_part(
            input_dir / f"{PLAYLIST_ID}.zip",
            ["01 Track.mp3", "02 Track.mp3"],
            None,
        )
        process_group(
            PLAYLIST_ID,
            [part],
            spotify=_make_spotify(),
            output_dir=output_dir,
            album_artist="Various Artists",
            delete_zips=False,
        )
        dest = output_dir / PLAYLIST_NAME
        tags = ID3(str(dest / "01 Track.mp3"))
        assert str(tags["TALB"]) == PLAYLIST_NAME
        # Both tracks share "Test Artist", so it is kept as album artist.
        assert str(tags["TPE2"]) == "Test Artist"
        assert str(tags["TRCK"]) == "1/2"
        assert str(tags["TCMP"]) == "1"

    def test_uniform_artist_is_kept_as_album_artist(self, tmp_path):
        input_dir = tmp_path / "input"
        input_dir.mkdir()
        output_dir = tmp_path / "output"
        output_dir.mkdir()

        part = _make_part(
            input_dir / f"{PLAYLIST_ID}.zip",
            ["01 A.mp3", "02 B.mp3"],
            None,
            artists=["Rosalía", "Rosalía"],
        )
        process_group(
            PLAYLIST_ID,
            [part],
            spotify=_make_spotify(),
            output_dir=output_dir,
            album_artist="Various Artists",
            delete_zips=False,
        )
        dest = output_dir / PLAYLIST_NAME
        assert str(ID3(str(dest / "01 A.mp3"))["TPE2"]) == "Rosalía"
        assert str(ID3(str(dest / "02 B.mp3"))["TPE2"]) == "Rosalía"

    def test_mixed_artists_fall_back_to_album_artist(self, tmp_path):
        input_dir = tmp_path / "input"
        input_dir.mkdir()
        output_dir = tmp_path / "output"
        output_dir.mkdir()

        part = _make_part(
            input_dir / f"{PLAYLIST_ID}.zip",
            ["01 A.mp3", "02 B.mp3"],
            None,
            artists=["Daft Punk", "Justice"],
        )
        process_group(
            PLAYLIST_ID,
            [part],
            spotify=_make_spotify(),
            output_dir=output_dir,
            album_artist="Various Artists",
            delete_zips=False,
        )
        dest = output_dir / PLAYLIST_NAME
        assert str(ID3(str(dest / "01 A.mp3"))["TPE2"]) == "Various Artists"
        assert str(ID3(str(dest / "02 B.mp3"))["TPE2"]) == "Various Artists"

    def test_track_numbers_across_two_parts(self, tmp_path):
        input_dir = tmp_path / "input"
        input_dir.mkdir()
        output_dir = tmp_path / "output"
        output_dir.mkdir()

        part0 = _make_part(
            input_dir / f"00. {PLAYLIST_ID}.zip",
            ["a.mp3", "b.mp3"],
            0,
        )
        part1 = _make_part(
            input_dir / f"01. {PLAYLIST_ID}.zip",
            ["c.mp3"],
            1,
        )
        process_group(
            PLAYLIST_ID,
            [part0, part1],
            spotify=_make_spotify(),
            output_dir=output_dir,
            album_artist="VA",
            delete_zips=False,
        )
        dest = output_dir / PLAYLIST_NAME
        assert str(ID3(str(dest / "a.mp3"))["TRCK"]) == "1/3"
        assert str(ID3(str(dest / "b.mp3"))["TRCK"]) == "2/3"
        assert str(ID3(str(dest / "c.mp3"))["TRCK"]) == "3/3"

    def test_deletes_zips_when_configured(self, tmp_path):
        input_dir = tmp_path / "input"
        input_dir.mkdir()
        output_dir = tmp_path / "output"
        output_dir.mkdir()

        zip_path = input_dir / f"{PLAYLIST_ID}.zip"
        part = _make_part(zip_path, ["t.mp3"], None)
        process_group(
            PLAYLIST_ID,
            [part],
            spotify=_make_spotify(),
            output_dir=output_dir,
            album_artist="VA",
            delete_zips=True,
        )
        assert not zip_path.exists()

    def test_does_not_delete_zips_when_not_configured(self, tmp_path):
        input_dir = tmp_path / "input"
        input_dir.mkdir()
        output_dir = tmp_path / "output"
        output_dir.mkdir()

        zip_path = input_dir / f"{PLAYLIST_ID}.zip"
        part = _make_part(zip_path, ["t.mp3"], None)
        process_group(
            PLAYLIST_ID,
            [part],
            spotify=_make_spotify(),
            output_dir=output_dir,
            album_artist="VA",
            delete_zips=False,
        )
        assert zip_path.exists()


# ---------------------------------------------------------------------------
# Edge cases and error handling
# ---------------------------------------------------------------------------


class TestProcessGroupEdgeCases:
    def test_replaces_existing_output_folder(self, tmp_path):
        input_dir = tmp_path / "input"
        input_dir.mkdir()
        output_dir = tmp_path / "output"
        output_dir.mkdir()
        # A previous run left a folder with stale content.
        existing = output_dir / PLAYLIST_NAME
        existing.mkdir()
        stale = existing / "stale-old-track.mp3"
        stale.write_text("outdated")

        zip_path = input_dir / f"{PLAYLIST_ID}.zip"
        part = _make_part(zip_path, ["fresh.mp3"], None)
        spotify = _make_spotify()

        process_group(
            PLAYLIST_ID,
            [part],
            spotify=spotify,
            output_dir=output_dir,
            album_artist="VA",
            delete_zips=False,
        )
        # Stale content is gone; the folder is rebuilt from the new ZIP.
        assert not stale.exists()
        assert (existing / "fresh.mp3").exists()
        spotify.download_cover.assert_called_once()

    def test_raises_when_zip_has_no_mp3s(self, tmp_path):
        input_dir = tmp_path / "input"
        input_dir.mkdir()
        output_dir = tmp_path / "output"
        output_dir.mkdir()

        zip_path = input_dir / f"{PLAYLIST_ID}.zip"
        with zipfile.ZipFile(zip_path, "w") as zf:
            zf.writestr("readme.txt", "no audio here")
        part = ZipPart(path=zip_path, playlist_id=PLAYLIST_ID, part_index=None)

        with pytest.raises(RuntimeError, match="No MP3 files"):
            process_group(
                PLAYLIST_ID,
                [part],
                spotify=_make_spotify(),
                output_dir=output_dir,
                album_artist="VA",
                delete_zips=False,
            )

    def test_cleans_up_partial_output_on_failure(self, tmp_path):
        input_dir = tmp_path / "input"
        input_dir.mkdir()
        output_dir = tmp_path / "output"
        output_dir.mkdir()

        part = _make_part(input_dir / f"{PLAYLIST_ID}.zip", ["t.mp3"], None)
        spotify = _make_spotify()
        spotify.download_cover.side_effect = RuntimeError("network error")

        with pytest.raises(RuntimeError, match="network error"):
            process_group(
                PLAYLIST_ID,
                [part],
                spotify=spotify,
                output_dir=output_dir,
                album_artist="VA",
                delete_zips=False,
            )
        # Partial output folder must not linger.
        assert not (output_dir / PLAYLIST_NAME).exists()

    def test_does_not_delete_zips_on_failure(self, tmp_path):
        input_dir = tmp_path / "input"
        input_dir.mkdir()
        output_dir = tmp_path / "output"
        output_dir.mkdir()

        zip_path = input_dir / f"{PLAYLIST_ID}.zip"
        part = _make_part(zip_path, ["t.mp3"], None)
        spotify = _make_spotify()
        spotify.download_cover.side_effect = RuntimeError("network error")

        with pytest.raises(RuntimeError):
            process_group(
                PLAYLIST_ID,
                [part],
                spotify=spotify,
                output_dir=output_dir,
                album_artist="VA",
                delete_zips=True,  # requested, but must not happen on failure
            )
        assert zip_path.exists()

    def test_no_cover_download_when_cover_url_is_none(self, tmp_path):
        input_dir = tmp_path / "input"
        input_dir.mkdir()
        output_dir = tmp_path / "output"
        output_dir.mkdir()

        part = _make_part(input_dir / f"{PLAYLIST_ID}.zip", ["t.mp3"], None)
        spotify = _make_spotify(cover_url=None)

        process_group(
            PLAYLIST_ID,
            [part],
            spotify=spotify,
            output_dir=output_dir,
            album_artist="VA",
            delete_zips=False,
        )
        spotify.download_cover.assert_not_called()
        assert not (output_dir / PLAYLIST_NAME / "cover.jpg").exists()

    def test_folder_name_sanitized(self, tmp_path):
        input_dir = tmp_path / "input"
        input_dir.mkdir()
        output_dir = tmp_path / "output"
        output_dir.mkdir()

        part = _make_part(input_dir / f"{PLAYLIST_ID}.zip", ["t.mp3"], None)
        process_group(
            PLAYLIST_ID,
            [part],
            spotify=_make_spotify(name='Rock: "Best of" 2024'),
            output_dir=output_dir,
            album_artist="VA",
            delete_zips=False,
        )
        assert (output_dir / "Rock_ _Best of_ 2024").is_dir()
