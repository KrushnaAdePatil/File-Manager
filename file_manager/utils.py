"""Shared utilities for conflict resolution, confirmations, and formatting."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from .models import ConflictPolicy, SafetyConfirmationRequired


ConfirmCallback = Callable[[str, list[Path]], bool]


def format_size(num_bytes: int) -> str:
    """Format a byte count into a human-readable string."""
    if num_bytes < 1024:
        return f"{num_bytes} B"
    value = float(num_bytes)
    for unit in ("KB", "MB", "GB", "TB", "PB"):
        value /= 1024.0
        if value < 1024.0 or unit == "PB":
            return f"{value:.1f} {unit}"
    return f"{num_bytes} B"


def format_timestamp(timestamp: float) -> str:
    """Format a POSIX timestamp as YYYY-MM-DD HH:MM:SS."""
    return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")


def resolve_conflict(
    target: Path,
    policy: ConflictPolicy = "rename",
    reserved: Optional[set[Path]] = None,
    is_dir: bool = False,
) -> tuple[Optional[Path], str]:
    """Resolve destination path collisions according to policy.

    Returns (resolved_path_or_none, resolution_kind) where resolution_kind is
    one of 'proceed', 'rename', 'overwrite', or 'skip'.
    """
    taken = reserved if reserved is not None else set()

    def _is_taken(candidate: Path) -> bool:
        return candidate in taken or candidate.exists() or candidate.is_symlink()

    if not _is_taken(target):
        return target, "proceed"

    if policy == "skip":
        return None, "skip"

    if policy == "overwrite":
        return target, "overwrite"

    if policy == "rename":
        parent = target.parent
        stem = target.name if is_dir else target.stem
        suffix = "" if is_dir else target.suffix
        counter = 1
        while True:
            candidate = parent / f"{stem} ({counter}){suffix}"
            if not _is_taken(candidate):
                return candidate, "rename"
            counter += 1

    raise ValueError(f"Unsupported conflict policy: {policy}")


def require_confirmation(
    action_summary: str,
    targets: list[Path],
    confirm_fn: Optional[ConfirmCallback] = None,
    force: bool = False,
) -> bool:
    """Enforce safety confirmation before destructive or batch operations."""
    if not targets or force:
        return True
    if confirm_fn is None:
        raise SafetyConfirmationRequired(
            f"Safety confirmation required before {action_summary} ({len(targets)} item(s))."
        )
    return bool(confirm_fn(action_summary, targets))


def is_subpath(child: Path, parent: Path) -> bool:
    """Return True if child resolves inside parent (or equals parent)."""
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False
