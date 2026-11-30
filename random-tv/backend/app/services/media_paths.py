"""Safe access to the media library.

Everything here works with paths relative to MEDIA_ROOT. Nothing may leave that
root: absolute paths, "..", symbolic links and Windows junctions are refused.
"""
import enum
import os
import re
import stat
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from app.core.config import settings

VIDEO_EXTENSIONS = {".mp4", ".mkv", ".webm", ".m4v", ".avi", ".mov"}

MAX_FOLDER_LENGTH = 500
# How deep the admin's folder picker goes, and how much it lists.
LISTED_DEPTH = 3
MAX_LISTED_FOLDERS = 500

_DRIVE_RE = re.compile(r"^[A-Za-z]:")


class InvalidMediaPath(ValueError):
    """The path is malformed or would leave MEDIA_ROOT."""


class MediaRootUnavailable(RuntimeError):
    """MEDIA_ROOT is missing or unreadable (e.g. the mount failed)."""


class FileCheck(enum.Enum):
    PRESENT = "present"
    MISSING = "missing"
    # The server could not tell; must not be taken as a removed file.
    UNKNOWN = "unknown"


def media_root() -> Path:
    return Path(settings.media_root)


def normalize_folder(value: str) -> str:
    """Validate a folder typed in the browser and return it as "a/b"."""
    folder = value.strip()
    if any(ord(char) < 32 for char in folder):
        raise InvalidMediaPath("A pasta contém caracteres inválidos.")
    if folder.startswith("/") or "\\" in folder or _DRIVE_RE.match(folder):
        raise InvalidMediaPath(
            "Use um caminho relativo à raiz de mídia, separado por “/” (ex.: friends)."
        )
    parts = [part for part in folder.split("/") if part]
    if not parts:
        raise InvalidMediaPath("Informe a pasta dos vídeos.")
    if any(part in (".", "..") or part != part.strip() for part in parts):
        raise InvalidMediaPath("A pasta não pode sair da raiz de mídia.")
    normalized = "/".join(parts)
    if len(normalized) > MAX_FOLDER_LENGTH:
        raise InvalidMediaPath("O caminho da pasta é longo demais.")
    return normalized


def is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def resolve_inside(root: Path, relative: str) -> Path:
    """Join ``relative`` to ``root``, refusing links and anything outside the root."""
    current = root
    try:
        for part in normalize_folder(relative).split("/"):
            current = current / part
            if is_link(current):
                raise InvalidMediaPath("A pasta não pode passar por links simbólicos.")
        inside = current.resolve().is_relative_to(root.resolve())
    except OSError as exc:
        raise InvalidMediaPath("O servidor não tem acesso a essa pasta.") from exc
    if not inside:
        raise InvalidMediaPath("A pasta não pode sair da raiz de mídia.")
    return current


def canonical_folder(root: Path, folder: str) -> str:
    """Use the spelling found on disk, as some file systems ignore upper/lower case."""
    current, parts = root, []
    for part in folder.split("/"):
        try:
            names = os.listdir(current)
        except OSError:
            names = []
        if part not in names and (current / part).exists():
            same = [name for name in names if name.lower() == part.lower()]
            part = same[0] if len(same) == 1 else part
        parts.append(part)
        current = current / part
    return "/".join(parts)


def folders_overlap(a: str, b: str) -> bool:
    """Whether the folders are the same or one is inside the other."""
    a, b = a.lower() + "/", b.lower() + "/"
    return a.startswith(b) or b.startswith(a)


def ensure_root(root: Path) -> None:
    """Raise unless the media root can be listed."""
    try:
        with os.scandir(root):
            pass
    except OSError as exc:
        raise MediaRootUnavailable(
            f"A raiz de mídia {root.as_posix()} não está acessível. "
            "Verifique se a pasta está montada no Docker."
        ) from exc


def is_root_empty(root: Path) -> bool:
    """A mount point whose mount failed looks like an empty folder."""
    try:
        with os.scandir(root) as entries:
            return all(entry.name == ".gitkeep" for entry in entries)
    except OSError:
        return True


def check_file(relative: str, root: Path | None = None) -> FileCheck:
    """Tell whether a library file is really there, without guessing."""
    root = root or media_root()
    try:
        current = root
        for part in relative.split("/"):
            current = current / part
            if is_link(current):
                return FileCheck.MISSING  # links are never served as part of the library
        mode = current.lstat().st_mode
    except (FileNotFoundError, NotADirectoryError):
        # Only a healthy root can confirm that the file is gone.
        return FileCheck.UNKNOWN if is_root_empty(root) else FileCheck.MISSING
    except OSError:
        return FileCheck.UNKNOWN
    return FileCheck.PRESENT if stat.S_ISREG(mode) else FileCheck.MISSING


def sort_key(path: str) -> str:
    return path.lower()


@dataclass
class FolderListing:
    files: list[Path] = field(default_factory=list)
    # What could not be listed: its content is unknown, not removed.
    unreadable: list[Path] = field(default_factory=list)
    links: list[Path] = field(default_factory=list)


def walk_videos(folder: Path) -> FolderListing:
    """List the videos below ``folder`` without ever following links."""
    listing = FolderListing()
    pending = [folder]
    while pending:
        current = pending.pop()
        try:
            with os.scandir(current) as scan:
                entries = list(scan)
        except OSError:
            listing.unreadable.append(current)
            continue
        for entry in entries:
            path = Path(entry.path)
            try:
                if entry.is_symlink() or entry.is_junction():
                    listing.links.append(path)
                elif entry.is_dir(follow_symlinks=False):
                    pending.append(path)
                elif (
                    entry.is_file(follow_symlinks=False)
                    and path.suffix.lower() in VIDEO_EXTENSIONS
                ):
                    listing.files.append(path)
            except OSError:
                listing.unreadable.append(path)
    listing.files.sort(key=lambda p: sort_key(p.as_posix()))
    return listing


def subfolders(folder: Path) -> list[Path]:
    """Direct sub-folders, ignoring links. Raises OSError if ``folder`` is unreadable."""
    with os.scandir(folder) as entries:
        paths = [
            Path(entry.path)
            for entry in entries
            if not entry.is_symlink()
            and not entry.is_junction()
            and entry.is_dir(follow_symlinks=False)
        ]
    return sorted(paths, key=lambda p: p.name.lower())


@dataclass
class MediaFolder:
    path: str
    video_count: int


def list_folders(root: Path | None = None) -> list[MediaFolder]:
    """Folders the admin may pick, with how many videos each one holds."""
    root = root or media_root()
    ensure_root(root)
    folders = list(_walk_folders(root))
    counts = dict.fromkeys(folders, 0)
    for file in walk_videos(root).files:
        for parent in file.parents:
            if parent == root:
                break
            if parent in counts:
                counts[parent] += 1
    return [MediaFolder(f.relative_to(root).as_posix(), counts[f]) for f in folders]


def _walk_folders(root: Path) -> Iterator[Path]:
    remaining = MAX_LISTED_FOLDERS
    pending = [(root, 0)]
    while pending and remaining > 0:
        current, depth = pending.pop()
        if depth > 0:
            remaining -= 1
            yield current
        if depth >= LISTED_DEPTH:
            continue
        try:
            children = subfolders(current)
        except OSError:
            continue
        pending.extend((child, depth + 1) for child in reversed(children))
