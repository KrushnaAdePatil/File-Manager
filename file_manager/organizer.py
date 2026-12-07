"""Automated directory organization into Documents, Images, Videos, and Archives."""

from __future__ import annotations

import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Mapping, Optional

from .categories import DEFAULT_CATEGORIES, build_extension_index, classify_extension
from .models import (
    ConflictPolicy,
    FileManagerError,
    OrganizeAction,
    OrganizePlan,
    OrganizeResult,
)
from .utils import ConfirmCallback, require_confirmation, resolve_conflict


HISTORY_FILENAME = ".file_manager_history.json"


def _iter_candidate_files(
    root_dir: Path,
    recursive: bool,
    managed_folders: set[str],
) -> Iterable[Path]:
    """Yield files to consider for organization, skipping category folders and metadata."""
    if not recursive:
        with os.scandir(root_dir) as it:
            for entry in it:
                if entry.name == HISTORY_FILENAME:
                    continue
                if entry.is_file(follow_symlinks=False):
                    yield Path(entry.path)
        return

    for dirpath, dirnames, filenames in os.walk(root_dir, topdown=True):
        current = Path(dirpath)
        if current == root_dir:
            dirnames[:] = [
                d for d in dirnames if d not in managed_folders and not d.startswith(".file_manager")
            ]
        for fname in filenames:
            if fname == HISTORY_FILENAME:
                continue
            yield current / fname


def plan_organization(
    directory: Path | str,
    recursive: bool = False,
    categories: Optional[Mapping[str, Iterable[str]]] = None,
    fallback_category: Optional[str] = None,
    conflict_policy: ConflictPolicy = "rename",
) -> OrganizePlan:
    """Scan a directory and build an organization plan without modifying files."""
    root = Path(directory)
    if not root.exists() or not root.is_dir():
        raise FileManagerError(f"Directory does not exist: {root}")

    cat_map = categories if categories is not None else DEFAULT_CATEGORIES
    ext_index = build_extension_index(cat_map)
    managed_folders = set(cat_map.keys())
    if fallback_category:
        managed_folders.add(fallback_category)

    plan = OrganizePlan(root_dir=root)
    reserved: set[Path] = set()

    candidates = sorted(_iter_candidate_files(root, recursive=recursive, managed_folders=managed_folders))
    for src in candidates:
        category = classify_extension(
            src.suffix,
            extension_index=ext_index,
            fallback_category=fallback_category,
        )
        if category is None:
            plan.skipped_files.append(src)
            continue

        desired = root / category / src.name
        if src.resolve() == desired.resolve():
            plan.skipped_files.append(src)
            continue

        resolved, resolution = resolve_conflict(
            desired,
            policy=conflict_policy,
            reserved=reserved,
            is_dir=False,
        )
        if resolved is None:
            plan.actions.append(
                OrganizeAction(
                    source=src,
                    destination=desired,
                    category=category,
                    status="skipped",
                    reason="destination exists",
                )
            )
            continue

        reserved.add(resolved)
        plan.actions.append(
            OrganizeAction(
                source=src,
                destination=resolved,
                category=category,
                status="planned",
                reason="overwrites existing" if resolution == "overwrite" else None,
            )
        )

    return plan


def _append_history(root_dir: Path, moves: list[OrganizeAction]) -> None:
    """Persist executed move records so the last organization can be undone."""
    if not moves:
        return
    history_path = root_dir / HISTORY_FILENAME
    batches: list[dict] = []
    if history_path.exists():
        try:
            batches = json.loads(history_path.read_text(encoding="utf-8"))
        except Exception:
            batches = []

    batches.append(
        {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "moves": [
                {
                    "source": str(m.source),
                    "destination": str(m.destination),
                    "category": m.category,
                }
                for m in moves
            ],
        }
    )
    history_path.write_text(json.dumps(batches, indent=2), encoding="utf-8")


def execute_organization(
    plan: OrganizePlan,
    confirm_fn: Optional[ConfirmCallback] = None,
    force: bool = False,
    dry_run: bool = False,
    record_history: bool = True,
) -> OrganizeResult:
    """Execute a pre-computed organization plan with optional dry-run and confirmation."""
    result = OrganizeResult(root_dir=plan.root_dir, dry_run=dry_run)
    actionable = [a for a in plan.actions if a.status == "planned"]

    for action in plan.actions:
        if action.status == "skipped":
            result.skipped.append(action)

    if dry_run or not actionable:
        if dry_run:
            result.moved.extend(actionable)
        return result

    targets = [a.source for a in actionable]
    approved = require_confirmation(
        f"organize {len(actionable)} file(s) inside '{plan.root_dir}'",
        targets,
        confirm_fn=confirm_fn,
        force=force,
    )
    if not approved:
        result.cancelled = True
        return result

    succeeded_for_history: list[OrganizeAction] = []
    for action in actionable:
        try:
            action.destination.parent.mkdir(parents=True, exist_ok=True)
            if action.reason == "overwrites existing" and action.destination.exists():
                action.destination.unlink()
                final_status = "overwritten"
            else:
                final_status = "moved"
            shutil.move(str(action.source), str(action.destination))
            done_action = OrganizeAction(
                source=action.source,
                destination=action.destination,
                category=action.category,
                status=final_status,
                reason=action.reason,
            )
            result.moved.append(done_action)
            succeeded_for_history.append(done_action)
        except Exception as exc:
            result.errors.append((action.source, str(exc)))

    if record_history and succeeded_for_history:
        _append_history(plan.root_dir, succeeded_for_history)

    return result


def organize_directory(
    directory: Path | str,
    recursive: bool = False,
    categories: Optional[Mapping[str, Iterable[str]]] = None,
    fallback_category: Optional[str] = None,
    conflict_policy: ConflictPolicy = "rename",
    confirm_fn: Optional[ConfirmCallback] = None,
    force: bool = False,
    dry_run: bool = False,
) -> OrganizeResult:
    """Plan and execute organization of a directory in one step."""
    plan = plan_organization(
        directory=directory,
        recursive=recursive,
        categories=categories,
        fallback_category=fallback_category,
        conflict_policy=conflict_policy,
    )
    return execute_organization(
        plan=plan,
        confirm_fn=confirm_fn,
        force=force,
        dry_run=dry_run,
    )


def undo_last_organization(
    directory: Path | str,
    confirm_fn: Optional[ConfirmCallback] = None,
    force: bool = False,
    remove_empty_category_dirs: bool = True,
) -> OrganizeResult:
    """Undo the most recent recorded organization batch for a directory."""
    root = Path(directory)
    history_path = root / HISTORY_FILENAME
    if not history_path.exists():
        raise FileManagerError(f"No organization history found in {root}")

    try:
        batches = json.loads(history_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise FileManagerError(f"Failed to read organization history: {exc}") from exc

    if not batches:
        raise FileManagerError(f"Organization history is empty in {root}")

    last_batch = batches[-1]
    moves = last_batch.get("moves", [])
    result = OrganizeResult(root_dir=root)
    if not moves:
        batches.pop()
        history_path.write_text(json.dumps(batches, indent=2), encoding="utf-8")
        return result

    targets = [Path(m["destination"]) for m in moves]
    approved = require_confirmation(
        f"undo organization of {len(moves)} file(s) in '{root}'",
        targets,
        confirm_fn=confirm_fn,
        force=force,
    )
    if not approved:
        result.cancelled = True
        return result

    touched_dirs: set[Path] = set()
    for item in reversed(moves):
        orig_src = Path(item["source"])
        curr_dst = Path(item["destination"])
        category = item.get("category", "")
        if not curr_dst.exists():
            result.errors.append((curr_dst, "Moved file no longer exists"))
            continue
        try:
            orig_src.parent.mkdir(parents=True, exist_ok=True)
            restore_target, resolution = resolve_conflict(orig_src, policy="rename")
            assert restore_target is not None
            shutil.move(str(curr_dst), str(restore_target))
            touched_dirs.add(curr_dst.parent)
            result.moved.append(
                OrganizeAction(
                    source=curr_dst,
                    destination=restore_target,
                    category=category,
                    status="moved",
                    reason="renamed on conflict" if resolution == "rename" else None,
                )
            )
        except Exception as exc:
            result.errors.append((curr_dst, str(exc)))

    if remove_empty_category_dirs:
        for folder in touched_dirs:
            try:
                if folder.exists() and folder.is_dir() and not any(folder.iterdir()):
                    folder.rmdir()
            except OSError:
                pass

    batches.pop()
    if batches:
        history_path.write_text(json.dumps(batches, indent=2), encoding="utf-8")
    else:
        history_path.unlink(missing_ok=True)

    return result
