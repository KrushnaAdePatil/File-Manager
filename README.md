# Automated File Manager

A Python file management system (CLI + Desktop GUI) for organizing unorganized directories, performing safe batch file operations, and running fast wildcard searches with flexible sorting.

## Features

- **Automated Directory Organization**: Categorizes and moves files into dedicated `Documents`, `Images`, `Videos`, and `Archives` folders, with dry-run previews, collision handling (`rename`, `skip`, `overwrite`), and one-step **Undo**.
- **File Operations with Safety Confirmations**: Create files/folders, rename items, and perform batch move, copy, and delete (permanent or to a trash directory) with mandatory safety confirmation gates.
- **Fast Wildcard Searching & Sorting**: `os.scandir`-powered recursive/non-recursive wildcard search (`*`, `?`, `[seq]`, multi-pattern queries like `*.png, *.jpg`), category/extension/size filters, and sorting by **size**, **modification date**, **extension**, **category**, or **name**.
- **Zero External Dependencies**: Uses only the Python standard library (`tkinter` for the GUI, `unittest` for tests).

## Project Structure

- `main.py` — Unified entry point (CLI, interactive shell, or `--gui`)
- `file_manager/categories.py` — Extension mappings for `Documents`, `Images`, `Videos`, `Archives`
- `file_manager/models.py` — Dataclasses and custom exceptions (`SafetyConfirmationRequired`, `OperationCancelled`)
- `file_manager/organizer.py` — Dry-run planning, auto-organization, and undo history
- `file_manager/operations.py` — Create, rename, batch move/copy/delete with confirmation checks
- `file_manager/search.py` — Fast `os.scandir` wildcard search and multi-key sorting
- `file_manager/cli.py` — Subcommand CLI and interactive terminal shell
- `file_manager/gui.py` — Desktop GUI (`tkinter` / `ttk`)
- `tests/test_file_manager.py` — Unit and integration test suite

## Usage

### Launch Desktop GUI
```bash
python main.py
# or explicitly:
python main.py --gui
```

### Launch Interactive Terminal Shell
```bash
python main.py interactive
# or:
python main.py --cli
```

### CLI Subcommands
```bash
# Preview automated organization without moving files
python main.py organize "C:\Path\To\Downloads" --dry-run

# Organize files (prompts for confirmation unless -y is passed)
python main.py organize "C:\Path\To\Downloads"

# Undo the most recent organization in a directory
python main.py undo "C:\Path\To\Downloads"

# Fast wildcard search sorted by size (descending)
python main.py search "C:\Path\To\Dir" "*.pdf, *.docx" --sort size --desc

# List directory sorted by modification date
python main.py list "C:\Path\To\Dir" --sort modified --desc

# Create, rename, batch move, copy, delete (with safety confirmation)
python main.py create "C:\Path\To\Dir\notes.txt" --content "Hello"
python main.py rename "C:\Path\To\Dir\notes.txt" "todo.txt"
python main.py copy file1.txt file2.txt --dest "C:\Backup"
python main.py move file1.txt file2.txt --dest "C:\Archive"
python main.py delete old1.txt old2.txt
```

## Running Tests

```bash
python -m unittest discover -s tests -v
# or run the test file directly:
python tests/test_file_manager.py
```
