"""File category definitions and classification helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping, Optional, Iterable


DEFAULT_CATEGORIES: dict[str, frozenset[str]] = {
    "Documents": frozenset(
        {
            ".pdf",
            ".doc",
            ".docx",
            ".txt",
            ".rtf",
            ".odt",
            ".ods",
            ".odp",
            ".xls",
            ".xlsx",
            ".xlsm",
            ".csv",
            ".tsv",
            ".ppt",
            ".pptx",
            ".md",
            ".markdown",
            ".epub",
            ".pages",
            ".numbers",
            ".key",
            ".tex",
            ".log",
            ".json",
            ".xml",
            ".yaml",
            ".yml",
        }
    ),
    "Images": frozenset(
        {
            ".jpg",
            ".jpeg",
            ".png",
            ".gif",
            ".bmp",
            ".svg",
            ".webp",
            ".tiff",
            ".tif",
            ".ico",
            ".heic",
            ".heif",
            ".avif",
            ".raw",
            ".cr2",
            ".nef",
            ".psd",
        }
    ),
    "Videos": frozenset(
        {
            ".mp4",
            ".mkv",
            ".avi",
            ".mov",
            ".wmv",
            ".flv",
            ".webm",
            ".m4v",
            ".mpeg",
            ".mpg",
            ".3gp",
            ".ts",
            ".vob",
            ".ogv",
        }
    ),
    "Archives": frozenset(
        {
            ".zip",
            ".rar",
            ".7z",
            ".tar",
            ".gz",
            ".bz2",
            ".xz",
            ".tgz",
            ".tbz2",
            ".txz",
            ".zst",
            ".iso",
            ".cab",
            ".lz",
            ".lzma",
        }
    ),
}


def build_extension_index(
    categories: Optional[Mapping[str, Iterable[str]]] = None,
) -> dict[str, str]:
    """Build a lowercase extension -> category lookup map."""
    source = categories if categories is not None else DEFAULT_CATEGORIES
    index: dict[str, str] = {}
    for category, extensions in source.items():
        for ext in extensions:
            norm = ext.lower() if ext.startswith(".") else f".{ext.lower()}"
            index[norm] = category
    return index


_DEFAULT_EXT_INDEX = build_extension_index(DEFAULT_CATEGORIES)


def classify_extension(
    extension: str,
    extension_index: Optional[Mapping[str, str]] = None,
    fallback_category: Optional[str] = None,
) -> Optional[str]:
    """Return the category name for a file extension, or fallback_category."""
    if not extension:
        return fallback_category
    norm = extension.lower() if extension.startswith(".") else f".{extension.lower()}"
    lookup = extension_index if extension_index is not None else _DEFAULT_EXT_INDEX
    return lookup.get(norm, fallback_category)


def classify_file(
    path: Path | str,
    extension_index: Optional[Mapping[str, str]] = None,
    fallback_category: Optional[str] = None,
) -> Optional[str]:
    """Return the category name for a file path based on its suffix."""
    p = Path(path)
    return classify_extension(
        p.suffix,
        extension_index=extension_index,
        fallback_category=fallback_category,
    )
