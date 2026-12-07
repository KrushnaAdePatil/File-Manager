"""Core data models and exceptions for the File Manager."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Optional


ConflictPolicy = Literal["rename", "skip", "overwrite"]
SortField = Literal["name", "size", "modified", "extension", "category"]


class FileManagerError(Exception):
    """Base exception for file manager errors."""


class SafetyConfirmationRequired(FileManagerError):
    """Raised when a protected operation is invoked without confirmation."""


class OperationCancelled(FileManagerError):
    """Raised when the user declines a safety confirmation prompt."""


@dataclass(frozen=True)
class FileEntry:
    """Metadata snapshot for a file or directory."""

    name: str
    path: Path
    is_dir: bool
    size: int
    modified_ts: float
    extension: str
    category: Optional[str] = None


@dataclass(frozen=True)
class OrganizeAction:
    """A single planned or executed file move during organization."""

    source: Path
    destination: Path
    category: str
    status: Literal["planned", "moved", "skipped", "overwritten", "error"] = "planned"
    reason: Optional[str] = None


@dataclass
class OrganizePlan:
    """Dry-run plan of files to organize into category folders."""

    root_dir: Path
    actions: list[OrganizeAction] = field(default_factory=list)
    skipped_files: list[Path] = field(default_factory=list)

    @property
    def category_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for action in self.actions:
            if action.status != "skipped":
                counts[action.category] = counts.get(action.category, 0) + 1
        return counts


@dataclass
class OrganizeResult:
    """Outcome of executing an organization plan."""

    root_dir: Path
    moved: list[OrganizeAction] = field(default_factory=list)
    skipped: list[OrganizeAction] = field(default_factory=list)
    errors: list[tuple[Path, str]] = field(default_factory=list)
    cancelled: bool = False
    dry_run: bool = False


@dataclass
class BatchResult:
    """Outcome of a batch move, copy, or delete operation."""

    operation: str
    succeeded: list[tuple[Path, Optional[Path]]] = field(default_factory=list)
    skipped: list[tuple[Path, str]] = field(default_factory=list)
    errors: list[tuple[Path, str]] = field(default_factory=list)
    cancelled: bool = False
