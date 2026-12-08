"""Automated File Manager package."""

from .categories import DEFAULT_CATEGORIES, build_extension_index, classify_extension, classify_file
from .models import (
    BatchResult,
    ConflictPolicy,
    FileEntry,
    FileManagerError,
    OperationCancelled,
    OrganizeAction,
    OrganizePlan,
    OrganizeResult,
    SafetyConfirmationRequired,
    SortField,
)
from .operations import (
    batch_copy,
    batch_delete,
    batch_move,
    create_directory,
    create_file,
    rename_item,
)
from .organizer import (
    execute_organization,
    organize_directory,
    plan_organization,
    undo_last_organization,
)
from .search import list_directory, search_files, sort_entries

__all__ = [
    "BatchResult",
    "ConflictPolicy",
    "DEFAULT_CATEGORIES",
    "FileEntry",
    "FileManagerError",
    "OperationCancelled",
    "OrganizeAction",
    "OrganizePlan",
    "OrganizeResult",
    "SafetyConfirmationRequired",
    "SortField",
    "batch_copy",
    "batch_delete",
    "batch_move",
    "build_extension_index",
    "classify_extension",
    "classify_file",
    "create_directory",
    "create_file",
    "execute_organization",
    "list_directory",
    "organize_directory",
    "plan_organization",
    "rename_item",
    "search_files",
    "sort_entries",
    "undo_last_organization",
]
