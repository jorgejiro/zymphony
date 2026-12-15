"""ZIP extraction, MP3 metadata tagging, and cover art saving."""

import logging
import zipfile
from pathlib import Path

from mutagen.id3 import (
    ID3,
    TALB,
    TCMP,
    TPE2,
    TRCK,
    ID3NoHeaderError,
)

from zymphony.naming import ZipPart

log = logging.getLogger(__name__)


def _part_dir(dest_dir: Path, part: ZipPart) -> Path:
    prefix = "missed-" if part.supplemental else ""
    return dest_dir / f"{prefix}{part.part_index or 0:03d}"


def extract_parts(parts: list[ZipPart], dest_dir: Path) -> None:
    """Extract each ZIP part into a numbered subdirectory of *dest_dir*.

    Supplements use a separate ``missed-<NNN>`` directory so that files from
    different parts never collide, even if they share a filename.
    """
    for part in parts:
        sub = _part_dir(dest_dir, part)
        sub.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(part.path) as zf:
            zf.extractall(sub)
        log.debug("Extracted part %s to %s", part.path.name, sub)


def collect_mp3s(dest_dir: Path, parts: list[ZipPart]) -> list[Path]:
    """Return MP3 paths from *dest_dir* in correct playback order.

    Order: primary parts before supplements, then ascending part index. Sort alphabetically
    by filename (case-insensitive) within each part.  ``parts`` must already be sorted
    (as returned by :func:`~zymphony.naming.group_zips`).
    """
    mp3s: list[Path] = []
    for part in parts:
        sub = _part_dir(dest_dir, part)
        part_mp3s = sorted(sub.rglob("*.mp3"), key=lambda p: p.name.lower())
        if part.supplemental and not part_mp3s:
            raise RuntimeError(f"No MP3 files in supplement {part.path.name}")
        mp3s.extend(part_mp3s)
    return mp3s


def _read_artist(mp3_path: Path) -> str | None:
    """Return the track artist (``TPE1``) of *mp3_path*, or ``None`` if absent.

    Multiple ``TPE1`` values are joined with ``"; "``.  Whitespace-only or
    missing artists yield ``None``.
    """
    try:
        tags = ID3(str(mp3_path))
    except ID3NoHeaderError:
        return None

    frame = tags.get("TPE1")
    if frame is None:
        return None

    text = "; ".join(str(t).strip() for t in frame.text if str(t).strip())
    return text or None


def resolve_album_artist(mp3s: list[Path], default: str) -> str:
    """Choose the album artist for a group of tracks.

    If every track shares the same artist (``TPE1``, compared case- and
    whitespace-insensitively), that shared artist is returned using the
    original spelling of the first track.  Otherwise — including when any
    track lacks an artist — *default* (e.g. ``"Various Artists"``) is used.
    """
    if not mp3s:
        return default

    artists = [_read_artist(mp3) for mp3 in mp3s]
    if any(a is None for a in artists):
        return default

    keys = {a.casefold() for a in artists}
    if len(keys) == 1:
        return artists[0]
    return default


def apply_tags(
    mp3_path: Path,
    *,
    album: str,
    album_artist: str,
    track_number: int,
    total_tracks: int,
) -> None:
    """Apply compilation metadata to *mp3_path* in-place (ID3v2.3).

    Written fields:   album, albumartist, compilation flag, tracknumber.
    Cleared fields:   comment, composer, disc number.
    Untouched fields: title, artist, year, embedded cover art (APIC),
                      and any other existing frames.
    """
    try:
        tags = ID3(str(mp3_path))
    except ID3NoHeaderError:
        tags = ID3()

    tags.setall("TALB", [TALB(encoding=3, text=album)])
    tags.setall("TPE2", [TPE2(encoding=3, text=album_artist)])
    tags.setall("TCMP", [TCMP(encoding=0, text="1")])
    tags.setall("TRCK", [TRCK(encoding=3, text=f"{track_number}/{total_tracks}")])

    tags.delall("COMM")
    tags.delall("TCOM")
    tags.delall("TPOS")

    tags.save(str(mp3_path), v2_version=3)


def save_cover(cover_data: bytes, dest_dir: Path) -> Path:
    """Write *cover_data* as ``cover.jpg`` inside *dest_dir*.

    Returns the path of the written file.
    """
    cover_path = dest_dir / "cover.jpg"
    cover_path.write_bytes(cover_data)
    log.debug("Saved cover to %s (%d bytes)", cover_path, len(cover_data))
    return cover_path
