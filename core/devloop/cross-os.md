# Code that must run on more than one system

The status block's `tidy:` lines name a project whose CI runs on more than one. Check only what the change touches, before step 8.

| Check | Why |
|---|---|
| Paths are built with `pathlib` or `os.path`; none starts with a drive or `/tmp` | both exist on one side only |
| Files are opened with `encoding="utf-8"`, and in binary (or with `newline=`) where bytes are compared or hashed | Windows defaults to another encoding and other line ends |
| File names differ by more than case, and hold no `:`, `?`, `*`, `"`, `<` or `>` | Windows and macOS see `A.txt` and `a.txt` as one file |
| Programs are found with `shutil.which`, and arguments passed as a list | shells, quoting and `.cmd` files differ |
| A file is closed before it is renamed or deleted | Windows refuses while anything has it open |
| Process, signal, lock, permission and symlink code has a branch and a test for each system | these differ most |
| Memory and time limits come from the machine, not from this one | a CI runner may have a quarter of the RAM |
| The new test runs in CI on every system listed; a skip says why | "works here" covers one system |

Not run on a system: the report says so.
