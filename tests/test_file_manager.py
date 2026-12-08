"""Comprehensive unit and integration tests for the Automated File Manager."""

from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from file_manager import (
    OperationCancelled,
    SafetyConfirmationRequired,
    batch_copy,
    batch_delete,
    batch_move,
    classify_file,
    create_directory,
    create_file,
    list_directory,
    organize_directory,
    plan_organization,
    rename_item,
    search_files,
    undo_last_organization,
)
from file_manager.cli import main as cli_main


class TestCategories(unittest.TestCase):
    def test_default_categories(self) -> None:
        self.assertEqual(classify_file("report.PDF"), "Documents")
        self.assertEqual(classify_file("notes.docx"), "Documents")
        self.assertEqual(classify_file("photo.PNG"), "Images")
        self.assertEqual(classify_file("clip.mp4"), "Videos")
        self.assertEqual(classify_file("backup.tar.gz"), "Archives")
        self.assertIsNone(classify_file("program.py"))
        self.assertIsNone(classify_file("README"))


class TestOrganizer(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _seed_unorganized(self) -> None:
        (self.root / "invoice.pdf").write_text("pdf", encoding="utf-8")
        (self.root / "readme.txt").write_text("txt", encoding="utf-8")
        (self.root / "vacation.jpg").write_bytes(b"jpg")
        (self.root / "trailer.mkv").write_bytes(b"mkv")
        (self.root / "bundle.zip").write_bytes(b"zip")
        (self.root / "script.py").write_text("print(1)", encoding="utf-8")

    def test_dry_run_does_not_move_files(self) -> None:
        self._seed_unorganized()
        result = organize_directory(self.root, dry_run=True)
        self.assertTrue(result.dry_run)
        self.assertEqual(len(result.moved), 5)
        self.assertTrue((self.root / "invoice.pdf").exists())
        self.assertFalse((self.root / "Documents").exists())

    def test_organize_and_undo(self) -> None:
        self._seed_unorganized()
        with self.assertRaises(SafetyConfirmationRequired):
            organize_directory(self.root)

        result = organize_directory(self.root, force=True)
        self.assertFalse(result.cancelled)
        self.assertEqual(len(result.moved), 5)
        self.assertTrue((self.root / "Documents" / "invoice.pdf").exists())
        self.assertTrue((self.root / "Documents" / "readme.txt").exists())
        self.assertTrue((self.root / "Images" / "vacation.jpg").exists())
        self.assertTrue((self.root / "Videos" / "trailer.mkv").exists())
        self.assertTrue((self.root / "Archives" / "bundle.zip").exists())
        # Uncategorized file stays in place when fallback_category is None
        self.assertTrue((self.root / "script.py").exists())

        # Re-running is idempotent
        second_plan = plan_organization(self.root)
        self.assertEqual(second_plan.actions, [])

        # Undo restores files and removes empty category folders
        undo_res = undo_last_organization(self.root, force=True)
        self.assertEqual(len(undo_res.moved), 5)
        self.assertTrue((self.root / "invoice.pdf").exists())
        self.assertTrue((self.root / "vacation.jpg").exists())
        self.assertFalse((self.root / "Images").exists())

    def test_conflict_policies(self) -> None:
        docs_dir = self.root / "Documents"
        docs_dir.mkdir()
        (docs_dir / "notes.txt").write_text("existing", encoding="utf-8")
        (self.root / "notes.txt").write_text("new_one", encoding="utf-8")

        res_skip = organize_directory(self.root, conflict_policy="skip", force=True)
        self.assertEqual(len(res_skip.skipped), 1)
        self.assertEqual((docs_dir / "notes.txt").read_text(encoding="utf-8"), "existing")
        self.assertTrue((self.root / "notes.txt").exists())

        res_rename = organize_directory(self.root, conflict_policy="rename", force=True)
        self.assertEqual(len(res_rename.moved), 1)
        self.assertTrue((docs_dir / "notes (1).txt").exists())
        self.assertEqual((docs_dir / "notes (1).txt").read_text(encoding="utf-8"), "new_one")


class TestOperations(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_create_and_rename(self) -> None:
        f = create_file(self.root / "sub" / "hello.txt", content="hi")
        self.assertEqual(f.read_text(encoding="utf-8"), "hi")

        d = create_directory(self.root / "folder_a")
        self.assertTrue(d.is_dir())

        renamed = rename_item(f, "world.txt")
        self.assertEqual(renamed.name, "world.txt")
        self.assertFalse(f.exists())
        self.assertTrue(renamed.exists())

        with self.assertRaises(Exception):
            rename_item(renamed, "sub/bad.txt")

        # Overwrite requires confirmation
        other = create_file(renamed.parent / "existing.txt", content="old")
        with self.assertRaises(SafetyConfirmationRequired):
            rename_item(renamed, "existing.txt", overwrite=True)

        with self.assertRaises(OperationCancelled):
            rename_item(renamed, "existing.txt", overwrite=True, confirm_fn=lambda _s, _t: False)

        final = rename_item(renamed, "existing.txt", overwrite=True, confirm_fn=lambda _s, _t: True)
        self.assertEqual(final.read_text(encoding="utf-8"), "hi")
        self.assertEqual(final, other)

    def test_batch_move_copy_delete_with_safety(self) -> None:
        f1 = create_file(self.root / "a.txt", content="A")
        f2 = create_file(self.root / "b.txt", content="B")
        sub = create_directory(self.root / "pack")
        create_file(sub / "inside.txt", content="inside")
        dest_copy = create_directory(self.root / "copied")
        dest_move = create_directory(self.root / "moved")

        # Batch copy works and copies folders too
        copy_res = batch_copy([f1, f2, sub], dest_copy)
        self.assertEqual(len(copy_res.succeeded), 3)
        self.assertTrue((dest_copy / "a.txt").exists())
        self.assertTrue((dest_copy / "pack" / "inside.txt").exists())
        self.assertTrue(f1.exists())

        # Batch move requires confirmation
        with self.assertRaises(SafetyConfirmationRequired):
            batch_move([f1, f2], dest_move)

        cancelled_move = batch_move([f1, f2], dest_move, confirm_fn=lambda _s, _t: False)
        self.assertTrue(cancelled_move.cancelled)
        self.assertTrue(f1.exists())

        ok_move = batch_move([f1, f2], dest_move, confirm_fn=lambda _s, _t: True)
        self.assertEqual(len(ok_move.succeeded), 2)
        self.assertFalse(f1.exists())
        self.assertTrue((dest_move / "a.txt").exists())

        # Batch delete requires confirmation
        with self.assertRaises(SafetyConfirmationRequired):
            batch_delete([dest_move / "a.txt"])

        cancelled_del = batch_delete([dest_move / "a.txt"], confirm_fn=lambda _s, _t: False)
        self.assertTrue(cancelled_del.cancelled)
        self.assertTrue((dest_move / "a.txt").exists())

        # Delete to trash first, then permanent delete
        trash_dir = self.root / ".trash"
        trash_res = batch_delete([dest_move / "a.txt"], trash_dir=trash_dir, force=True)
        self.assertEqual(len(trash_res.succeeded), 1)
        self.assertFalse((dest_move / "a.txt").exists())
        self.assertTrue((trash_dir / "a.txt").exists())

        perm_res = batch_delete([dest_move / "b.txt", dest_copy], force=True)
        self.assertEqual(len(perm_res.succeeded), 2)
        self.assertFalse(dest_copy.exists())


class TestSearchAndSort(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

        self.f_small = create_file(self.root / "alpha.txt", content="1")
        self.f_med = create_file(self.root / "nested" / "beta_01.jpg", content="12345")
        self.f_large = create_file(self.root / "gamma.pdf", content="1234567890")
        self.f_archive = create_file(self.root / "nested" / "delta.zip", content="123")

        os.utime(self.f_small, (1_700_000_100, 1_700_000_100))
        os.utime(self.f_med, (1_700_000_300, 1_700_000_300))
        os.utime(self.f_large, (1_700_000_200, 1_700_000_200))
        os.utime(self.f_archive, (1_700_000_400, 1_700_000_400))

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_wildcard_search(self) -> None:
        jpgs = search_files(self.root, pattern="beta_??.jpg", include_dirs=False)
        self.assertEqual([e.name for e in jpgs], ["beta_01.jpg"])

        multi = search_files(self.root, pattern="*.txt, *.zip", include_dirs=False, sort_by="name")
        self.assertEqual([e.name for e in multi], ["alpha.txt", "delta.zip"])

        top_only = search_files(self.root, pattern="*", recursive=False, include_dirs=False, sort_by="name")
        self.assertEqual([e.name for e in top_only], ["alpha.txt", "gamma.pdf"])

    def test_sort_by_size_modified_and_extension(self) -> None:
        by_size = search_files(self.root, pattern="*", include_dirs=False, sort_by="size", descending=True)
        self.assertEqual([e.name for e in by_size], ["gamma.pdf", "beta_01.jpg", "delta.zip", "alpha.txt"])

        by_mod = search_files(self.root, pattern="*", include_dirs=False, sort_by="modified")
        self.assertEqual([e.name for e in by_mod], ["alpha.txt", "gamma.pdf", "beta_01.jpg", "delta.zip"])

        by_ext = search_files(self.root, pattern="*", include_dirs=False, sort_by="extension")
        self.assertEqual([e.extension for e in by_ext], [".jpg", ".pdf", ".txt", ".zip"])

    def test_list_and_category_filter(self) -> None:
        docs = search_files(self.root, pattern="*", category="Documents", include_dirs=False, sort_by="name")
        self.assertEqual([e.name for e in docs], ["alpha.txt", "gamma.pdf"])
        top = list_directory(self.root)
        self.assertTrue(top[0].is_dir)
        self.assertEqual(top[0].name, "nested")


class TestCLI(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_cli_end_to_end(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(cli_main(["create", str(self.root / "doc1.pdf"), "--content", "hello"]), 0)
            self.assertEqual(cli_main(["create", str(self.root / "pic1.png"), "--content", "img"]), 0)
            self.assertEqual(cli_main(["search", str(self.root), "*.p*", "--sort", "size"]), 0)
            self.assertEqual(cli_main(["organize", str(self.root), "--yes"]), 0)
            self.assertTrue((self.root / "Documents" / "doc1.pdf").exists())
            self.assertTrue((self.root / "Images" / "pic1.png").exists())
            self.assertEqual(cli_main(["undo", str(self.root), "--yes"]), 0)
            self.assertTrue((self.root / "doc1.pdf").exists())
            self.assertEqual(cli_main(["rename", str(self.root / "doc1.pdf"), "doc2.pdf"]), 0)
            self.assertTrue((self.root / "doc2.pdf").exists())
            dest = self.root / "bucket"
            self.assertEqual(cli_main(["create", str(dest), "--dir"]), 0)
            # Declining confirmation cancels copy
            with patch("builtins.input", return_value="n"):
                self.assertEqual(cli_main(["copy", str(self.root / "doc2.pdf"), "--dest", str(dest)]), 0)
            self.assertFalse((dest / "doc2.pdf").exists())
            # Confirming with --yes executes copy
            self.assertEqual(cli_main(["copy", str(self.root / "doc2.pdf"), "--dest", str(dest), "--yes"]), 0)
            self.assertTrue((dest / "doc2.pdf").exists())
            self.assertEqual(cli_main(["move", str(self.root / "pic1.png"), "--dest", str(dest), "--yes"]), 0)
            self.assertTrue((dest / "pic1.png").exists())
            self.assertEqual(cli_main(["delete", str(dest / "pic1.png"), "--yes"]), 0)
            self.assertFalse((dest / "pic1.png").exists())


if __name__ == "__main__":
    unittest.main()
