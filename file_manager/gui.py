"""Tkinter desktop GUI for the Automated File Manager."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Optional

from .models import FileEntry, FileManagerError, SortField
from .operations import (
    batch_copy,
    batch_delete,
    batch_move,
    create_directory,
    create_file,
    rename_item,
)
from .organizer import execute_organization, plan_organization, undo_last_organization
from .search import list_directory, search_files
from .utils import format_size, format_timestamp


class FileManagerApp(tk.Tk):
    """Desktop GUI wrapping the Automated File Manager engine."""

    def __init__(self, initial_dir: Optional[Path | str] = None) -> None:
        super().__init__()
        self.title("Automated File Manager")
        self.geometry("1080x680")
        self.minsize(860, 520)

        start = Path(initial_dir).resolve() if initial_dir else Path.home()
        if not start.exists() or not start.is_dir():
            start = Path.cwd()

        self.current_dir = start
        self._entries_by_iid: dict[str, FileEntry] = {}

        self.path_var = tk.StringVar(value=str(self.current_dir))
        self.search_var = tk.StringVar(value="")
        self.recursive_var = tk.BooleanVar(value=True)
        self.category_var = tk.StringVar(value="All")
        self.sort_var = tk.StringVar(value="name")
        self.desc_var = tk.BooleanVar(value=False)
        self.status_var = tk.StringVar(value="Ready")

        self._configure_style()
        self._build_ui()
        self.refresh_view()

    def _configure_style(self) -> None:
        style = ttk.Style(self)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("Treeview", rowheight=26, font=("Segoe UI", 10))
        style.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"))

    def _build_ui(self) -> None:
        # Top navigation bar
        nav_frame = ttk.Frame(self, padding=(10, 8, 10, 4))
        nav_frame.pack(fill=tk.X)

        ttk.Button(nav_frame, text="Up", width=5, command=self._go_up).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(nav_frame, text="Home", width=6, command=self._go_home).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(nav_frame, text="Refresh", width=8, command=self.refresh_view).pack(side=tk.LEFT, padx=(0, 8))

        path_entry = ttk.Entry(nav_frame, textvariable=self.path_var)
        path_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
        path_entry.bind("<Return>", lambda _e: self._navigate_from_entry())

        ttk.Button(nav_frame, text="Go", width=5, command=self._navigate_from_entry).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(nav_frame, text="Browse...", command=self._browse_dir).pack(side=tk.LEFT)

        # Action toolbar
        action_frame = ttk.Frame(self, padding=(10, 4, 10, 4))
        action_frame.pack(fill=tk.X)

        ttk.Button(action_frame, text="New File", command=self._on_new_file).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(action_frame, text="New Folder", command=self._on_new_folder).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(action_frame, text="Rename", command=self._on_rename).pack(side=tk.LEFT, padx=(0, 10))

        ttk.Button(action_frame, text="Batch Copy...", command=self._on_batch_copy).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(action_frame, text="Batch Move...", command=self._on_batch_move).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(action_frame, text="Delete", command=self._on_delete).pack(side=tk.LEFT, padx=(0, 12))

        ttk.Button(action_frame, text="Auto-Organize", command=self._on_organize).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(action_frame, text="Undo Organize", command=self._on_undo_organize).pack(side=tk.LEFT)

        # Search and sort bar
        filter_frame = ttk.Frame(self, padding=(10, 4, 10, 8))
        filter_frame.pack(fill=tk.X)

        ttk.Label(filter_frame, text="Wildcard Search:").pack(side=tk.LEFT, padx=(0, 4))
        search_entry = ttk.Entry(filter_frame, textvariable=self.search_var, width=28)
        search_entry.pack(side=tk.LEFT, padx=(0, 4))
        search_entry.bind("<Return>", lambda _e: self.refresh_view())

        ttk.Button(filter_frame, text="Search", command=self.refresh_view).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(filter_frame, text="Clear", command=self._clear_search).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Checkbutton(
            filter_frame,
            text="Recursive",
            variable=self.recursive_var,
            command=self.refresh_view,
        ).pack(side=tk.LEFT, padx=(0, 12))

        ttk.Label(filter_frame, text="Category:").pack(side=tk.LEFT, padx=(0, 4))
        cat_combo = ttk.Combobox(
            filter_frame,
            textvariable=self.category_var,
            values=["All", "Documents", "Images", "Videos", "Archives"],
            state="readonly",
            width=12,
        )
        cat_combo.pack(side=tk.LEFT, padx=(0, 12))
        cat_combo.bind("<<ComboboxSelected>>", lambda _e: self.refresh_view())

        ttk.Label(filter_frame, text="Sort:").pack(side=tk.LEFT, padx=(0, 4))
        sort_combo = ttk.Combobox(
            filter_frame,
            textvariable=self.sort_var,
            values=["name", "size", "modified", "extension", "category"],
            state="readonly",
            width=11,
        )
        sort_combo.pack(side=tk.LEFT, padx=(0, 4))
        sort_combo.bind("<<ComboboxSelected>>", lambda _e: self.refresh_view())

        ttk.Checkbutton(
            filter_frame,
            text="Desc",
            variable=self.desc_var,
            command=self.refresh_view,
        ).pack(side=tk.LEFT)

        # File list treeview
        tree_frame = ttk.Frame(self, padding=(10, 0, 10, 6))
        tree_frame.pack(fill=tk.BOTH, expand=True)

        columns = ("name", "extension", "size", "modified", "category")
        self.tree = ttk.Treeview(tree_frame, columns=columns, show="headings", selectmode="extended")

        col_specs = [
            ("name", "Name", 340, tk.W),
            ("extension", "Extension", 90, tk.CENTER),
            ("size", "Size", 110, tk.E),
            ("modified", "Modified", 175, tk.CENTER),
            ("category", "Category", 120, tk.CENTER),
        ]
        for col_id, heading, width, anchor in col_specs:
            self.tree.heading(col_id, text=heading, command=lambda c=col_id: self._sort_by_column(c))
            self.tree.column(col_id, width=width, anchor=anchor)

        y_scroll = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=self.tree.yview)
        x_scroll = ttk.Scrollbar(tree_frame, orient=tk.HORIZONTAL, command=self.tree.xview)
        self.tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")
        x_scroll.grid(row=1, column=0, sticky="ew")
        tree_frame.rowconfigure(0, weight=1)
        tree_frame.columnconfigure(0, weight=1)

        self.tree.bind("<Double-1>", self._on_double_click)
        self.tree.bind("<<TreeviewSelect>>", self._on_selection_change)

        # Status bar
        status_bar = ttk.Label(self, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W, padding=(8, 4))
        status_bar.pack(fill=tk.X, side=tk.BOTTOM)

    def _confirm_dialog(self, summary: str, targets: list[Path]) -> bool:
        preview = "\n".join(f"• {p.name}" for p in targets[:10])
        if len(targets) > 10:
            preview += f"\n... and {len(targets) - 10} more item(s)"
        return messagebox.askyesno(
            "Safety Confirmation",
            f"Are you sure you want to {summary}?\n\n{preview}",
            parent=self,
        )

    def _selected_entries(self) -> list[FileEntry]:
        return [
            self._entries_by_iid[iid]
            for iid in self.tree.selection()
            if iid in self._entries_by_iid
        ]

    def _navigate(self, target: Path) -> None:
        resolved = target.resolve()
        if not resolved.exists() or not resolved.is_dir():
            messagebox.showerror("Invalid Directory", f"Directory does not exist:\n{resolved}", parent=self)
            return
        self.current_dir = resolved
        self.path_var.set(str(resolved))
        self.refresh_view()

    def _navigate_from_entry(self) -> None:
        self._navigate(Path(self.path_var.get().strip()))

    def _browse_dir(self) -> None:
        chosen = filedialog.askdirectory(initialdir=str(self.current_dir), parent=self)
        if chosen:
            self._navigate(Path(chosen))

    def _go_up(self) -> None:
        parent = self.current_dir.parent
        if parent != self.current_dir:
            self._navigate(parent)

    def _go_home(self) -> None:
        self._navigate(Path.home())

    def _clear_search(self) -> None:
        self.search_var.set("")
        self.category_var.set("All")
        self.refresh_view()

    def _sort_by_column(self, col_id: str) -> None:
        sort_field: SortField = col_id  # type: ignore[assignment]
        if self.sort_var.get() == sort_field:
            self.desc_var.set(not self.desc_var.get())
        else:
            self.sort_var.set(sort_field)
            self.desc_var.set(False)
        self.refresh_view()

    def refresh_view(self) -> None:
        self.tree.delete(*self.tree.get_children())
        self._entries_by_iid.clear()

        query = self.search_var.get().strip()
        cat_filter = self.category_var.get()
        category = None if cat_filter == "All" else cat_filter
        sort_by: SortField = self.sort_var.get()  # type: ignore[assignment]
        desc = self.desc_var.get()

        try:
            if query:
                entries = search_files(
                    self.current_dir,
                    pattern=query,
                    recursive=self.recursive_var.get(),
                    category=category,
                    sort_by=sort_by,
                    descending=desc,
                    dirs_first=True,
                )
            else:
                entries = list_directory(
                    self.current_dir,
                    sort_by=sort_by,
                    descending=desc,
                    dirs_first=True,
                    category=category,
                )
        except FileManagerError as exc:
            messagebox.showerror("Error", str(exc), parent=self)
            return

        for idx, entry in enumerate(entries):
            try:
                rel_name = str(entry.path.relative_to(self.current_dir))
            except ValueError:
                rel_name = entry.name

            display_name = f"[DIR] {rel_name}" if entry.is_dir else rel_name
            size_text = "<DIR>" if entry.is_dir else format_size(entry.size)
            ext_text = "-" if entry.is_dir else (entry.extension or "-")
            mod_text = format_timestamp(entry.modified_ts)
            cat_text = "Folder" if entry.is_dir else (entry.category or "Uncategorized")

            iid = f"row_{idx}"
            self._entries_by_iid[iid] = entry
            self.tree.insert("", tk.END, iid=iid, values=(display_name, ext_text, size_text, mod_text, cat_text))

        mode_note = f"Search '{query}'" if query else str(self.current_dir)
        self.status_var.set(f"{len(entries)} item(s) — {mode_note}")

    def _on_double_click(self, _event: tk.Event) -> None:
        selected = self._selected_entries()
        if len(selected) == 1 and selected[0].is_dir:
            self.search_var.set("")
            self._navigate(selected[0].path)

    def _on_selection_change(self, _event: tk.Event) -> None:
        selected = self._selected_entries()
        if not selected:
            return
        total_bytes = sum(e.size for e in selected if not e.is_dir)
        self.status_var.set(f"{len(selected)} selected ({format_size(total_bytes)})")

    def _on_new_file(self) -> None:
        name = simpledialog.askstring("New File", "Enter file name:", parent=self)
        if not name:
            return
        try:
            create_file(self.current_dir / name.strip())
            self.refresh_view()
            self.status_var.set(f"Created file '{name.strip()}'")
        except FileManagerError as exc:
            messagebox.showerror("Create File Failed", str(exc), parent=self)

    def _on_new_folder(self) -> None:
        name = simpledialog.askstring("New Folder", "Enter folder name:", parent=self)
        if not name:
            return
        try:
            create_directory(self.current_dir / name.strip())
            self.refresh_view()
            self.status_var.set(f"Created folder '{name.strip()}'")
        except FileManagerError as exc:
            messagebox.showerror("Create Folder Failed", str(exc), parent=self)

    def _on_rename(self) -> None:
        selected = self._selected_entries()
        if len(selected) != 1:
            messagebox.showinfo("Rename", "Please select exactly one file or folder to rename.", parent=self)
            return
        entry = selected[0]
        new_name = simpledialog.askstring(
            "Rename",
            f"Enter new name for '{entry.name}':",
            initialvalue=entry.name,
            parent=self,
        )
        if not new_name:
            return
        try:
            rename_item(entry.path, new_name, confirm_fn=self._confirm_dialog)
            self.refresh_view()
            self.status_var.set(f"Renamed '{entry.name}' to '{new_name}'")
        except FileManagerError as exc:
            messagebox.showerror("Rename Failed", str(exc), parent=self)

    def _on_batch_move(self) -> None:
        selected = self._selected_entries()
        if not selected:
            messagebox.showinfo("Batch Move", "Select one or more items first.", parent=self)
            return
        dest = filedialog.askdirectory(title="Select Destination Folder", initialdir=str(self.current_dir), parent=self)
        if not dest:
            return
        try:
            res = batch_move([e.path for e in selected], dest, confirm_fn=self._confirm_dialog)
            self.refresh_view()
            if res.cancelled:
                self.status_var.set("Batch move cancelled.")
            else:
                self.status_var.set(
                    f"Moved {len(res.succeeded)} item(s), {len(res.skipped)} skipped, {len(res.errors)} error(s)."
                )
        except FileManagerError as exc:
            messagebox.showerror("Batch Move Failed", str(exc), parent=self)

    def _on_batch_copy(self) -> None:
        selected = self._selected_entries()
        if not selected:
            messagebox.showinfo("Batch Copy", "Select one or more items first.", parent=self)
            return
        dest = filedialog.askdirectory(title="Select Destination Folder", initialdir=str(self.current_dir), parent=self)
        if not dest:
            return
        try:
            res = batch_copy([e.path for e in selected], dest, confirm_fn=self._confirm_dialog)
            self.refresh_view()
            if res.cancelled:
                self.status_var.set("Batch copy cancelled.")
            else:
                self.status_var.set(
                    f"Copied {len(res.succeeded)} item(s), {len(res.skipped)} skipped, {len(res.errors)} error(s)."
                )
        except FileManagerError as exc:
            messagebox.showerror("Batch Copy Failed", str(exc), parent=self)

    def _on_delete(self) -> None:
        selected = self._selected_entries()
        if not selected:
            messagebox.showinfo("Delete", "Select one or more items to delete.", parent=self)
            return
        try:
            res = batch_delete([e.path for e in selected], confirm_fn=self._confirm_dialog)
            self.refresh_view()
            if res.cancelled:
                self.status_var.set("Delete cancelled.")
            else:
                self.status_var.set(f"Deleted {len(res.succeeded)} item(s), {len(res.errors)} error(s).")
        except FileManagerError as exc:
            messagebox.showerror("Delete Failed", str(exc), parent=self)

    def _on_organize(self) -> None:
        try:
            plan = plan_organization(self.current_dir)
        except FileManagerError as exc:
            messagebox.showerror("Organize Failed", str(exc), parent=self)
            return

        counts = plan.category_counts
        if not counts:
            messagebox.showinfo(
                "Auto-Organize",
                "No unorganized Documents, Images, Videos, or Archives found in this folder.",
                parent=self,
            )
            return

        breakdown = "\n".join(f"• {cat}: {count} file(s)" for cat, count in sorted(counts.items()))
        if not messagebox.askyesno(
            "Confirm Auto-Organize",
            f"Organize files in:\n{self.current_dir}\n\nPlanned folders:\n{breakdown}\n\nProceed?",
            parent=self,
        ):
            self.status_var.set("Auto-organize cancelled.")
            return

        res = execute_organization(plan, force=True)
        self.refresh_view()
        self.status_var.set(
            f"Organized {len(res.moved)} file(s), {len(res.skipped)} skipped, {len(res.errors)} error(s)."
        )

    def _on_undo_organize(self) -> None:
        try:
            res = undo_last_organization(self.current_dir, confirm_fn=self._confirm_dialog)
            self.refresh_view()
            if res.cancelled:
                self.status_var.set("Undo cancelled.")
            else:
                self.status_var.set(f"Restored {len(res.moved)} file(s) from last organization.")
        except FileManagerError as exc:
            messagebox.showinfo("Undo Organize", str(exc), parent=self)


def launch_gui(initial_dir: Optional[Path | str] = None) -> None:
    """Start the Tkinter File Manager GUI."""
    app = FileManagerApp(initial_dir=initial_dir)
    app.mainloop()
