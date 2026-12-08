"""Command-line interface and interactive shell for the File Manager."""

from __future__ import annotations

import argparse
import shlex
import sys
from pathlib import Path
from typing import Optional, Sequence

from .models import BatchResult, FileEntry, FileManagerError, OrganizePlan, OrganizeResult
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
from .search import list_directory, search_files
from .utils import format_size, format_timestamp


def cli_confirm(summary: str, targets: list[Path], auto_yes: bool = False) -> bool:
    """Prompt the user in the terminal before a destructive or batch action."""
    if auto_yes:
        return True
    print(f"\n[CONFIRMATION REQUIRED] About to {summary}:")
    preview = targets[:10]
    for item in preview:
        print(f"  - {item}")
    if len(targets) > 10:
        print(f"  ... and {len(targets) - 10} more item(s)")
    try:
        answer = input("Proceed? [y/N]: ").strip().lower()
    except EOFError:
        return False
    return answer in {"y", "yes"}


def render_entries(entries: list[FileEntry], base_dir: Optional[Path] = None) -> str:
    """Format FileEntry items into a readable table."""
    if not entries:
        return "(no matching items)"

    rows: list[tuple[str, str, str, str, str]] = []
    for entry in entries:
        if base_dir is not None:
            try:
                display_name = str(entry.path.relative_to(base_dir))
            except ValueError:
                display_name = entry.name
        else:
            display_name = entry.name

        if entry.is_dir:
            display_name = f"{display_name}/"
            size_str = "<DIR>"
            ext_str = "-"
            cat_str = "Folder"
        else:
            size_str = format_size(entry.size)
            ext_str = entry.extension or "-"
            cat_str = entry.category or "Uncategorized"

        mod_str = format_timestamp(entry.modified_ts)
        rows.append((display_name, ext_str, size_str, mod_str, cat_str))

    headers = ("Name", "Ext", "Size", "Modified", "Category")
    widths = [
        max(len(headers[i]), *(len(r[i]) for r in rows))
        for i in range(5)
    ]
    widths[0] = min(max(widths[0], 12), 52)

    def _fmt_row(cols: tuple[str, str, str, str, str]) -> str:
        name = cols[0]
        if len(name) > widths[0]:
            name = name[: widths[0] - 3] + "..."
        return (
            f"{name:<{widths[0]}}  "
            f"{cols[1]:<{widths[1]}}  "
            f"{cols[2]:>{widths[2]}}  "
            f"{cols[3]:<{widths[3]}}  "
            f"{cols[4]:<{widths[4]}}"
        )

    lines = [_fmt_row(headers), "-" * (sum(widths) + 8)]
    lines.extend(_fmt_row(r) for r in rows)
    lines.append(f"\nTotal: {len(entries)} item(s)")
    return "\n".join(lines)


def _print_plan_preview(plan: OrganizePlan) -> None:
    """Display planned categorization breakdown before execution."""
    counts = plan.category_counts
    if not counts:
        print("No files to organize.")
        return
    print(f"\nOrganization preview for: {plan.root_dir}")
    for cat, count in sorted(counts.items()):
        print(f"  {cat}: {count} file(s)")
    for action in plan.actions[:12]:
        if action.status != "skipped":
            print(f"  [{action.category}] {action.source.name} -> {action.destination.relative_to(plan.root_dir)}")
    if len(plan.actions) > 12:
        print(f"  ... and {len(plan.actions) - 12} more planned action(s)")


def _print_organize_result(result: OrganizeResult) -> None:
    if result.cancelled:
        print("Organization cancelled.")
        return
    prefix = "[DRY RUN] " if result.dry_run else ""
    print(
        f"{prefix}Organized: {len(result.moved)} moved, "
        f"{len(result.skipped)} skipped, {len(result.errors)} error(s)."
    )
    for path, err in result.errors:
        print(f"  ERROR {path}: {err}")


def _print_batch_result(result: BatchResult) -> None:
    if result.cancelled:
        print(f"{result.operation.capitalize()} cancelled.")
        return
    print(
        f"{result.operation.capitalize()} complete: "
        f"{len(result.succeeded)} succeeded, {len(result.skipped)} skipped, {len(result.errors)} error(s)."
    )
    for path, reason in result.skipped:
        print(f"  SKIPPED {path}: {reason}")
    for path, err in result.errors:
        print(f"  ERROR {path}: {err}")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="file-manager",
        description="Automated File Manager for organizing, managing, searching, and sorting files.",
    )
    parser.add_argument("--gui", action="store_true", help="Launch the desktop GUI (default when no subcommand is given).")
    parser.add_argument("--cli", action="store_true", help="Launch the interactive terminal shell.")
    subparsers = parser.add_subparsers(dest="command")

    # list
    p_list = subparsers.add_parser("list", help="List directory contents with sorting.")
    p_list.add_argument("directory", nargs="?", default=".", help="Directory to list.")
    p_list.add_argument("--sort", choices=["name", "size", "modified", "extension", "category"], default="name")
    p_list.add_argument("--desc", action="store_true", help="Sort descending.")
    p_list.add_argument("--category", help="Filter by category (Documents, Images, Videos, Archives).")
    p_list.add_argument("--hidden", action="store_true", help="Include hidden dotfiles.")

    # search
    p_search = subparsers.add_parser("search", help="Fast wildcard search.")
    p_search.add_argument("directory", help="Root directory to search.")
    p_search.add_argument("pattern", nargs="?", default="*", help="Wildcard pattern(s), e.g. '*.pdf' or '*.png,*.jpg'.")
    p_search.add_argument("--no-recursive", action="store_true", help="Only search top-level directory.")
    p_search.add_argument("--case-sensitive", action="store_true", help="Use case-sensitive matching.")
    p_search.add_argument("--ext", help="Filter by extension.")
    p_search.add_argument("--category", help="Filter by category.")
    p_search.add_argument("--min-size", type=int, help="Minimum file size in bytes.")
    p_search.add_argument("--max-size", type=int, help="Maximum file size in bytes.")
    p_search.add_argument("--files-only", action="store_true", help="Exclude directories from results.")
    p_search.add_argument("--sort", choices=["name", "size", "modified", "extension", "category"], default="name")
    p_search.add_argument("--desc", action="store_true", help="Sort descending.")

    # organize
    p_org = subparsers.add_parser("organize", help="Automatically categorize and sort files into dedicated folders.")
    p_org.add_argument("directory", help="Directory to organize.")
    p_org.add_argument("--recursive", action="store_true", help="Also organize files from nested subdirectories.")
    p_org.add_argument("--dry-run", action="store_true", help="Preview changes without moving files.")
    p_org.add_argument("--conflict", choices=["rename", "skip", "overwrite"], default="rename")
    p_org.add_argument("--others", action="store_true", help="Move uncategorized files into an 'Others' folder.")
    p_org.add_argument("-y", "--yes", action="store_true", help="Skip confirmation prompt.")

    # undo
    p_undo = subparsers.add_parser("undo", help="Undo the last organization run in a directory.")
    p_undo.add_argument("directory", help="Organized directory to undo.")
    p_undo.add_argument("-y", "--yes", action="store_true", help="Skip confirmation prompt.")

    # create
    p_create = subparsers.add_parser("create", help="Create a file or directory.")
    p_create.add_argument("path", help="Path to create.")
    p_create.add_argument("--dir", action="store_true", help="Create a directory instead of a file.")
    p_create.add_argument("--content", default="", help="Initial file text content.")
    p_create.add_argument("--overwrite", action="store_true", help="Overwrite if file exists.")
    p_create.add_argument("-y", "--yes", action="store_true", help="Skip overwrite confirmation.")

    # rename
    p_rename = subparsers.add_parser("rename", help="Rename a file or directory.")
    p_rename.add_argument("path", help="Existing file or directory path.")
    p_rename.add_argument("new_name", help="New filename (without directory separators).")
    p_rename.add_argument("--overwrite", action="store_true", help="Overwrite if target exists.")
    p_rename.add_argument("-y", "--yes", action="store_true", help="Skip overwrite confirmation.")

    # move
    p_move = subparsers.add_parser("move", help="Batch move files/directories into a destination folder.")
    p_move.add_argument("sources", nargs="+", help="Source paths to move.")
    p_move.add_argument("--dest", required=True, help="Destination directory.")
    p_move.add_argument("--conflict", choices=["rename", "skip", "overwrite"], default="rename")
    p_move.add_argument("-y", "--yes", action="store_true", help="Skip confirmation prompt.")

    # copy
    p_copy = subparsers.add_parser("copy", help="Batch copy files/directories into a destination folder.")
    p_copy.add_argument("sources", nargs="+", help="Source paths to copy.")
    p_copy.add_argument("--dest", required=True, help="Destination directory.")
    p_copy.add_argument("--conflict", choices=["rename", "skip", "overwrite"], default="rename")
    p_copy.add_argument("-y", "--yes", action="store_true", help="Skip confirmation prompt.")

    # delete
    p_del = subparsers.add_parser("delete", help="Delete files or directories with safety confirmation.")
    p_del.add_argument("paths", nargs="+", help="Paths to delete.")
    p_del.add_argument("--trash", help="Move to trash folder instead of permanent delete.")
    p_del.add_argument("-y", "--yes", action="store_true", help="Skip confirmation prompt.")

    # interactive
    p_int = subparsers.add_parser("interactive", help="Start interactive file manager shell.")
    p_int.add_argument("directory", nargs="?", default=".", help="Initial working directory.")

    return parser


def run_interactive_shell(start_dir: Path | str = ".") -> int:
    """Interactive terminal shell for managing and organizing files."""
    cwd = Path(start_dir).resolve()
    if not cwd.exists() or not cwd.is_dir():
        cwd = Path.cwd()

    print("Automated File Manager — Interactive Shell")
    print("Commands: ls, cd <dir>, search <pattern>, organize, undo, mkdir <name>,")
    print("          touch <name>, rename <old> <new>, move <src...> <dest>,")
    print("          copy <src...> <dest>, rm <path...>, help, exit")

    while True:
        try:
            raw = input(f"\n[{cwd}]> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting.")
            return 0

        if not raw:
            continue

        try:
            tokens = [tok.strip('"').strip("'") for tok in shlex.split(raw, posix=False)]
        except ValueError as exc:
            print(f"Parse error: {exc}")
            continue

        cmd = tokens[0].lower()
        args = tokens[1:]

        try:
            if cmd in {"exit", "quit", "q"}:
                return 0
            if cmd == "help":
                print(
                    "ls [--sort name|size|modified|extension] [--desc]\n"
                    "cd <path>\n"
                    "search <wildcard_pattern> [--sort ...] [--desc]\n"
                    "organize [--dry-run] [--recursive]\n"
                    "undo\n"
                    "touch <file> | mkdir <folder> | rename <old> <new>\n"
                    "move <src...> <dest_dir> | copy <src...> <dest_dir> | rm <path...>"
                )
            elif cmd == "cd":
                target = cwd / args[0] if args else Path.home()
                resolved = target.resolve()
                if not resolved.is_dir():
                    print(f"Not a directory: {resolved}")
                else:
                    cwd = resolved
            elif cmd == "ls":
                sort_by = "name"
                desc = "--desc" in args
                if "--sort" in args:
                    idx = args.index("--sort")
                    if idx + 1 < len(args):
                        sort_by = args[idx + 1]
                entries = list_directory(cwd, sort_by=sort_by, descending=desc)  # type: ignore[arg-type]
                print(render_entries(entries))
            elif cmd == "search":
                pattern = args[0] if args and not args[0].startswith("--") else "*"
                sort_by = "name"
                desc = "--desc" in args
                if "--sort" in args:
                    idx = args.index("--sort")
                    if idx + 1 < len(args):
                        sort_by = args[idx + 1]
                entries = search_files(cwd, pattern=pattern, sort_by=sort_by, descending=desc)  # type: ignore[arg-type]
                print(render_entries(entries, base_dir=cwd))
            elif cmd == "organize":
                dry_run = "--dry-run" in args
                recursive = "--recursive" in args
                plan = plan_organization(cwd, recursive=recursive)
                _print_plan_preview(plan)
                result = execute_organization(
                    plan,
                    confirm_fn=lambda s, t: cli_confirm(s, t),
                    dry_run=dry_run,
                )
                _print_organize_result(result)
            elif cmd == "undo":
                res = undo_last_organization(cwd, confirm_fn=lambda s, t: cli_confirm(s, t))
                _print_organize_result(res)
            elif cmd == "touch" and args:
                p = create_file(cwd / args[0])
                print(f"Created file: {p}")
            elif cmd == "mkdir" and args:
                p = create_directory(cwd / args[0])
                print(f"Created directory: {p}")
            elif cmd == "rename" and len(args) >= 2:
                p = rename_item(cwd / args[0], args[1], confirm_fn=lambda s, t: cli_confirm(s, t))
                print(f"Renamed to: {p}")
            elif cmd == "move" and len(args) >= 2:
                srcs = [cwd / a for a in args[:-1]]
                dest = cwd / args[-1]
                _print_batch_result(batch_move(srcs, dest, confirm_fn=lambda s, t: cli_confirm(s, t)))
            elif cmd == "copy" and len(args) >= 2:
                srcs = [cwd / a for a in args[:-1]]
                dest = cwd / args[-1]
                _print_batch_result(batch_copy(srcs, dest, confirm_fn=lambda s, t: cli_confirm(s, t)))
            elif cmd in {"rm", "delete"} and args:
                targets = [cwd / a for a in args]
                _print_batch_result(batch_delete(targets, confirm_fn=lambda s, t: cli_confirm(s, t)))
            else:
                print(f"Unknown or incomplete command: {raw!r}. Type 'help'.")
        except FileManagerError as exc:
            print(f"Error: {exc}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.cli:
        return run_interactive_shell()

    if args.gui or args.command is None:
        try:
            from .gui import launch_gui

            launch_gui()
            return 0
        except Exception as exc:
            if args.gui:
                print(f"Failed to launch GUI: {exc}", file=sys.stderr)
                return 1
            return run_interactive_shell()

    try:
        if args.command == "interactive":
            return run_interactive_shell(args.directory)

        if args.command == "list":
            entries = list_directory(
                args.directory,
                sort_by=args.sort,
                descending=args.desc,
                include_hidden=args.hidden,
                category=args.category,
            )
            print(render_entries(entries))
            return 0

        if args.command == "search":
            root = Path(args.directory)
            entries = search_files(
                root,
                pattern=args.pattern,
                recursive=not args.no_recursive,
                case_sensitive=args.case_sensitive,
                include_dirs=not args.files_only,
                extension=args.ext,
                category=args.category,
                min_size=args.min_size,
                max_size=args.max_size,
                sort_by=args.sort,
                descending=args.desc,
            )
            print(render_entries(entries, base_dir=root))
            return 0

        if args.command == "organize":
            plan = plan_organization(
                args.directory,
                recursive=args.recursive,
                fallback_category="Others" if args.others else None,
                conflict_policy=args.conflict,
            )
            _print_plan_preview(plan)
            result = execute_organization(
                plan,
                confirm_fn=lambda s, t: cli_confirm(s, t, auto_yes=args.yes),
                force=args.yes,
                dry_run=args.dry_run,
            )
            _print_organize_result(result)
            return 0 if not result.errors else 1

        if args.command == "undo":
            result = undo_last_organization(
                args.directory,
                confirm_fn=lambda s, t: cli_confirm(s, t, auto_yes=args.yes),
                force=args.yes,
            )
            _print_organize_result(result)
            return 0 if not result.errors else 1

        if args.command == "create":
            if args.dir:
                created = create_directory(args.path)
            else:
                created = create_file(
                    args.path,
                    content=args.content,
                    overwrite=args.overwrite,
                    confirm_fn=lambda s, t: cli_confirm(s, t, auto_yes=args.yes),
                    force=args.yes,
                )
            print(f"Created: {created}")
            return 0

        if args.command == "rename":
            renamed = rename_item(
                args.path,
                args.new_name,
                overwrite=args.overwrite,
                confirm_fn=lambda s, t: cli_confirm(s, t, auto_yes=args.yes),
                force=args.yes,
            )
            print(f"Renamed to: {renamed}")
            return 0

        if args.command == "move":
            res = batch_move(
                args.sources,
                args.dest,
                conflict_policy=args.conflict,
                confirm_fn=lambda s, t: cli_confirm(s, t, auto_yes=args.yes),
                force=args.yes,
            )
            _print_batch_result(res)
            return 0 if not res.errors else 1

        if args.command == "copy":
            res = batch_copy(
                args.sources,
                args.dest,
                conflict_policy=args.conflict,
                confirm_fn=lambda s, t: cli_confirm(s, t, auto_yes=args.yes),
                force=args.yes,
            )
            _print_batch_result(res)
            return 0 if not res.errors else 1

        if args.command == "delete":
            res = batch_delete(
                args.paths,
                confirm_fn=lambda s, t: cli_confirm(s, t, auto_yes=args.yes),
                force=args.yes,
                trash_dir=args.trash,
            )
            _print_batch_result(res)
            return 0 if not res.errors else 1

    except FileManagerError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0
