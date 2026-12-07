"""Core file operations with validation and safety confirmation gates."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Iterable, Optional

from .models import (
    BatchResult,
    ConflictPolicy,
    FileManagerError,
    OperationCancelled,
)
from .utils import ConfirmCallback, is_subpath, require_confirmation, resolve_conflict


def create_file(
    path: Path | str,
    content: str = "",
    overwrite: bool = False,
    confirm_fn: Optional[ConfirmCallback] = None,
    force: bool = False,
) -> Path:
    """Create a file (and parent directories if needed), confirming overwrites."""
    target = Path(path)
    if target.exists() and target.is_dir():
        raise FileManagerError(f"Cannot create file; path is an existing directory: {target}")

    if target.exists():
        if not overwrite:
            raise FileManagerError(f"File already exists: {target}")
        approved = require_confirmation(
            f"overwrite existing file '{target.name}'",
            [target],
            confirm_fn=confirm_fn,
            force=force,
        )
        if not approved:
            raise OperationCancelled(f"Overwrite cancelled for {target}")

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


def create_directory(path: Path | str, exist_ok: bool = False) -> Path:
    """Create a directory (and missing parent directories)."""
    target = Path(path)
    if target.exists():
        if target.is_file():
            raise FileManagerError(f"Cannot create directory; path is an existing file: {target}")
        if not exist_ok:
            raise FileManagerError(f"Directory already exists: {target}")
        return target
    target.mkdir(parents=True, exist_ok=exist_ok)
    return target


def rename_item(
    path: Path | str,
    new_name: str,
    overwrite: bool = False,
    confirm_fn: Optional[ConfirmCallback] = None,
    force: bool = False,
) -> Path:
    """Rename a file or directory within its current parent directory."""
    source = Path(path)
    if not source.exists() and not source.is_symlink():
        raise FileManagerError(f"Source does not exist: {source}")

    cleaned = new_name.strip()
    if not cleaned or cleaned in {".", ".."} or "/" in cleaned or "\\" in cleaned:
        raise FileManagerError(f"Invalid new name: {new_name!r}")

    target = source.parent / cleaned
    if target == source:
        return source

    if target.exists() or target.is_symlink():
        if not overwrite:
            raise FileManagerError(f"Destination already exists: {target}")
        if target.is_dir() and not source.is_dir():
            raise FileManagerError(f"Cannot overwrite directory with file: {target}")
        if source.is_dir() and not target.is_dir():
            raise FileManagerError(f"Cannot overwrite file with directory: {target}")
        approved = require_confirmation(
            f"overwrite '{target.name}' while renaming '{source.name}'",
            [target],
            confirm_fn=confirm_fn,
            force=force,
        )
        if not approved:
            raise OperationCancelled(f"Rename cancelled for {source}")
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink()

    source.rename(target)
    return target


def _transfer_single(
    source: Path,
    dest_dir: Path,
    mode: str,
    conflict_policy: ConflictPolicy,
    reserved: set[Path],
) -> tuple[Optional[Path], Optional[str]]:
    """Move or copy one source path into dest_dir, returning (dest, skip_reason)."""
    if is_subpath(dest_dir, source) and source.is_dir():
        raise FileManagerError(
            f"Cannot {mode} directory '{source}' into itself or its subdirectory '{dest_dir}'"
        )

    desired = dest_dir / source.name
    if source.resolve() == desired.resolve():
        return None, "source and destination are identical"

    resolved, resolution = resolve_conflict(
        desired,
        policy=conflict_policy,
        reserved=reserved,
        is_dir=source.is_dir(),
    )
    if resolved is None:
        return None, "destination exists (skipped)"

    reserved.add(resolved)

    if resolution == "overwrite" and (resolved.exists() or resolved.is_symlink()):
        if resolved.is_dir():
            shutil.rmtree(resolved)
        else:
            resolved.unlink()

    if mode == "move":
        shutil.move(str(source), str(resolved))
    elif mode == "copy":
        if source.is_dir():
            shutil.copytree(source, resolved)
        else:
            shutil.copy2(source, resolved)
    else:
        raise ValueError(f"Unsupported transfer mode: {mode}")

    return resolved, None


def _batch_transfer(
    sources: Iterable[Path | str],
    dest_dir: Path | str,
    mode: str,
    conflict_policy: ConflictPolicy = "rename",
    confirm_fn: Optional[ConfirmCallback] = None,
    force: bool = False,
) -> BatchResult:
    """Shared implementation for batch move and batch copy."""
    src_paths = [Path(s) for s in sources]
    target_dir = Path(dest_dir)
    result = BatchResult(operation=mode)

    if not src_paths:
        return result

    if target_dir.exists() and not target_dir.is_dir():
        raise FileManagerError(f"Destination is not a directory: {target_dir}")

    existing_sources = [p for p in src_paths if p.exists() or p.is_symlink()]
    if mode == "move" or conflict_policy == "overwrite":
        approved = require_confirmation(
            f"{mode} {len(src_paths)} item(s) into '{target_dir}'",
            existing_sources or src_paths,
            confirm_fn=confirm_fn,
            force=force,
        )
        if not approved:
            result.cancelled = True
            return result
    elif confirm_fn is not None and not force:
        if not confirm_fn(f"{mode} {len(src_paths)} item(s) into '{target_dir}'", existing_sources or src_paths):
            result.cancelled = True
            return result

    target_dir.mkdir(parents=True, exist_ok=True)
    reserved: set[Path] = set()

    for src in src_paths:
        if not src.exists() and not src.is_symlink():
            result.errors.append((src, "Source does not exist"))
            continue
        try:
            dest, skip_reason = _transfer_single(src, target_dir, mode, conflict_policy, reserved)
            if skip_reason is not None:
                result.skipped.append((src, skip_reason))
            else:
                result.succeeded.append((src, dest))
        except Exception as exc:
            result.errors.append((src, str(exc)))

    return result


def batch_move(
    sources: Iterable[Path | str],
    dest_dir: Path | str,
    conflict_policy: ConflictPolicy = "rename",
    confirm_fn: Optional[ConfirmCallback] = None,
    force: bool = False,
) -> BatchResult:
    """Move multiple files or directories into dest_dir with safety confirmation."""
    return _batch_transfer(
        sources=sources,
        dest_dir=dest_dir,
        mode="move",
        conflict_policy=conflict_policy,
        confirm_fn=confirm_fn,
        force=force,
    )


def batch_copy(
    sources: Iterable[Path | str],
    dest_dir: Path | str,
    conflict_policy: ConflictPolicy = "rename",
    confirm_fn: Optional[ConfirmCallback] = None,
    force: bool = False,
) -> BatchResult:
    """Copy multiple files or directories into dest_dir."""
    return _batch_transfer(
        sources=sources,
        dest_dir=dest_dir,
        mode="copy",
        conflict_policy=conflict_policy,
        confirm_fn=confirm_fn,
        force=force,
    )


def batch_delete(
    paths: Iterable[Path | str],
    confirm_fn: Optional[ConfirmCallback] = None,
    force: bool = False,
    trash_dir: Optional[Path | str] = None,
) -> BatchResult:
    """Delete files or directories permanently or to trash_dir after confirmation."""
    targets = [Path(p) for p in paths]
    result = BatchResult(operation="delete")
    if not targets:
        return result

    action_label = f"move {len(targets)} item(s) to trash" if trash_dir else f"permanently delete {len(targets)} item(s)"
    approved = require_confirmation(
        action_label,
        targets,
        confirm_fn=confirm_fn,
        force=force,
    )
    if not approved:
        result.cancelled = True
        return result

    trash_path = Path(trash_dir) if trash_dir is not None else None
    if trash_path is not None:
        trash_path.mkdir(parents=True, exist_ok=True)
    reserved: set[Path] = set()

    for target in targets:
        if not target.exists() and not target.is_symlink():
            result.errors.append((target, "Path does not exist"))
            continue
        try:
            if trash_path is not None:
                dest, _ = resolve_conflict(
                    trash_path / target.name,
                    policy="rename",
                    reserved=reserved,
                    is_dir=target.is_dir(),
                )
                assert dest is not None
                reserved.add(dest)
                shutil.move(str(target), str(dest))
                result.succeeded.append((target, dest))
            else:
                if target.is_dir() and not target.is_symlink():
                    shutil.rmtree(target)
                else:
                    target.unlink()
                result.succeeded.append((target, None))
        except Exception as exc:
            result.errors.append((target, str(exc)))

    return result
