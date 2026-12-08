"""Fast os.scandir-based wildcard searching and sorting."""

from __future__ import annotations

import fnmatch
import os
import re
from pathlib import Path
from typing import Iterable, Optional

from .categories import classify_extension
from .models import FileEntry, FileManagerError, SortField
from .organizer import HISTORY_FILENAME


def _parse_patterns(pattern: str) -> list[str]:
    """Split a wildcard query like '*.png, *.jpg' into normalized pattern strings."""
    parts = [p.strip() for p in re.split(r"[,;]+", pattern) if p.strip()]
    return parts or ["*"]


def _compile_wildcard_regex(pattern: str, case_sensitive: bool) -> re.Pattern[str]:
    """Compile a glob wildcard pattern into a regex for fast repeated matching."""
    regex_str = fnmatch.translate(pattern)
    flags = 0 if case_sensitive else re.IGNORECASE
    return re.compile(regex_str, flags)


def _build_entry(dir_entry: os.DirEntry[str]) -> Optional[FileEntry]:
    """Convert an os.DirEntry into a FileEntry using minimal stat calls."""
    try:
        is_dir = dir_entry.is_dir(follow_symlinks=False)
        stat_info = dir_entry.stat(follow_symlinks=False)
    except OSError:
        return None

    name = dir_entry.name
    if is_dir:
        ext = ""
        category = None
        size = 0
    else:
        _, raw_ext = os.path.splitext(name)
        ext = raw_ext.lower()
        category = classify_extension(ext)
        size = stat_info.st_size

    return FileEntry(
        name=name,
        path=Path(dir_entry.path),
        is_dir=is_dir,
        size=size,
        modified_ts=stat_info.st_mtime,
        extension=ext,
        category=category,
    )


def search_files(
    directory: Path | str,
    pattern: str = "*",
    recursive: bool = True,
    case_sensitive: bool = False,
    include_dirs: bool = True,
    include_hidden: bool = False,
    extension: Optional[str] = None,
    category: Optional[str] = None,
    min_size: Optional[int] = None,
    max_size: Optional[int] = None,
    sort_by: SortField = "name",
    descending: bool = False,
    dirs_first: bool = False,
) -> list[FileEntry]:
    """Search a directory quickly with wildcards, filters, and sorting."""
    root = Path(directory)
    if not root.exists() or not root.is_dir():
        raise FileManagerError(f"Directory does not exist: {root}")

    patterns = _parse_patterns(pattern)
    compiled = [
        (
            ("/" in pat or "\\" in pat),
            _compile_wildcard_regex(pat.replace("\\", "/"), case_sensitive=case_sensitive),
        )
        for pat in patterns
    ]

    norm_ext: Optional[str] = None
    if extension:
        norm_ext = extension.lower() if extension.startswith(".") else f".{extension.lower()}"

    norm_cat = category.lower() if category else None
    root_str = os.fspath(root)

    matches: list[FileEntry] = []
    stack: list[str] = [root_str]

    while stack:
        current_dir = stack.pop()
        try:
            with os.scandir(current_dir) as it:
                for dir_entry in it:
                    name = dir_entry.name
                    if name == HISTORY_FILENAME:
                        continue
                    if not include_hidden and name.startswith("."):
                        continue

                    try:
                        is_dir = dir_entry.is_dir(follow_symlinks=False)
                    except OSError:
                        continue

                    if recursive and is_dir:
                        stack.append(dir_entry.path)

                    if is_dir and not include_dirs:
                        continue

                    rel_posix = os.path.relpath(dir_entry.path, root_str).replace("\\", "/")
                    if not any(
                        rx.match(rel_posix if is_path_pat else name)
                        for is_path_pat, rx in compiled
                    ):
                        continue

                    entry = _build_entry(dir_entry)
                    if entry is None:
                        continue

                    if norm_ext is not None and entry.extension != norm_ext:
                        continue
                    if norm_cat is not None and (entry.category or "").lower() != norm_cat:
                        continue
                    if min_size is not None and (entry.is_dir or entry.size < min_size):
                        continue
                    if max_size is not None and (entry.is_dir or entry.size > max_size):
                        continue

                    matches.append(entry)
        except OSError:
            continue

    return sort_entries(
        matches,
        sort_by=sort_by,
        descending=descending,
        dirs_first=dirs_first,
    )


def list_directory(
    directory: Path | str,
    sort_by: SortField = "name",
    descending: bool = False,
    dirs_first: bool = True,
    include_hidden: bool = False,
    category: Optional[str] = None,
) -> list[FileEntry]:
    """List immediate children of a directory with sorting."""
    return search_files(
        directory=directory,
        pattern="*",
        recursive=False,
        include_dirs=True,
        include_hidden=include_hidden,
        category=category,
        sort_by=sort_by,
        descending=descending,
        dirs_first=dirs_first,
    )


def sort_entries(
    entries: Iterable[FileEntry],
    sort_by: SortField = "name",
    descending: bool = False,
    dirs_first: bool = True,
) -> list[FileEntry]:
    """Sort FileEntry objects by name, size, modified date, extension, or category."""
    items = list(entries)

    def _primary_key(entry: FileEntry):
        if sort_by == "name":
            return (entry.name.lower(), entry.name)
        if sort_by == "size":
            return (entry.size, entry.name.lower())
        if sort_by == "modified":
            return (entry.modified_ts, entry.name.lower())
        if sort_by == "extension":
            return (entry.extension, entry.name.lower())
        if sort_by == "category":
            return ((entry.category or "~").lower(), entry.name.lower())
        raise ValueError(f"Unsupported sort field: {sort_by}")

    if not dirs_first:
        items.sort(key=_primary_key, reverse=descending)
        return items

    dirs = [e for e in items if e.is_dir]
    files = [e for e in items if not e.is_dir]
    dirs.sort(key=_primary_key, reverse=descending)
    files.sort(key=_primary_key, reverse=descending)
    return dirs + files
