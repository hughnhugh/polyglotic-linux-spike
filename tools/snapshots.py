"""One command for every desktop snapshot (polyglotic-hq 1784).

    python -m tools.snapshots --check    # exit 1 and one diff per stale file
    python -m tools.snapshots --update   # refresh them all
    python -m tools.snapshots --update --reason "..."  # when main's imports moved

A recorded file the refresher writes differently, a recorded file that is
missing, and a new file the refresher writes are all stale. A per-platform
snapshot (the wiring) with no record for this system is skipped, as its test
skips. When main's import set moved, `--update` without `--reason` writes the
others, leaves the import set alone and exits 1.

Each snapshot keeps its own refresher (named in REGISTRY, still valid on
its own); this runs them, in REGISTRY's order, in a temporary copy of the
tree, then compares what they wrote with what is recorded. `--check` only
prints; `--update` copies the changed files back, so each file ends up
byte for byte what its own refresher writes. The UI lab's goldens are not
here: approving them stays a person's look (polyglotic-hq 1784's brief).
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from difflib import unified_diff
from pathlib import Path

from tools import qt_lock
from tools.facades import SPLITS

ROOT = Path(__file__).resolve().parents[1]
ONE_COMMAND = "python -m tools.snapshots --update"
REFRESH_EVERY = f"Refresh every snapshot: {ONE_COMMAND}"
REFRESH_TIMEOUT_SECONDS = 900  # The shell recorder runs 25 apps; bound a hang.
IMPORT_SET_FILE = "tests/facades/imports-main.txt"
REASON_PREFIX = "# Reason: "
# What a refresher needs from the tree; `src` is read, never written, so it
# is linked rather than copied.
COPIED = ("tools", "tests", "translations", "pyproject.toml")
LINKED = ("src",)


@dataclass(frozen=True)
class Snapshot:
    name: str
    source: str  # the file whose code refreshes it
    test: str  # the test that fails when it is stale
    writes: tuple[str, ...]  # files or globs, relative to the root
    command: tuple[str, ...]  # its own refresher, run from the root
    env: tuple[tuple[str, str], ...] = ()
    # Recorded per system (wiring-<platform>.json): with no record for this
    # system its test skips, so this skips too instead of creating one.
    per_platform: bool = False


def _command(*args: str) -> tuple[str, ...]:
    return (sys.executable, *args)


REGISTRY: tuple[Snapshot, ...] = (
    Snapshot(
        "translations",
        "tools/i18n/__main__.py",
        "tests/ui/test_translations.py",
        ("translations/*.ts",),
        _command("-m", "tools.i18n", "update"),
    ),
    Snapshot(
        "translation-contract",
        "tools/i18n/__main__.py",
        "tests/ui/test_translations.py",
        ("tests/facades/messages.json",),
        _command("-m", "tools.i18n", "snapshot"),
    ),
    Snapshot(
        "facades",
        "tools/facades.py",
        "tests/test_facades.py",
        tuple(f"tests/facades/{module.rsplit('.', 1)[-1]}.txt" for module in SPLITS),
        _command("-m", "tools.facades", "--update"),
    ),
    Snapshot(
        "import-set",
        "tools/import_set.py",
        "tests/test_start_imports.py",
        (IMPORT_SET_FILE,),
        # The reason is added when run: the one given, else the recorded one.
        _command("-m", "tools.import_set", "--update", "--reason"),
    ),
    Snapshot(
        "wiring",
        "tests/ui/wiring_snapshot.py",
        "tests/ui/test_wiring_snapshot.py",
        (f"tests/facades/wiring-{sys.platform}.json",),
        _command("-m", "tests.ui.wiring_snapshot", "--update"),
        per_platform=True,
    ),
    Snapshot(
        "settings-start-quit",
        "tests/ui/test_settings_start_quit.py",
        "tests/ui/test_settings_start_quit.py",
        ("tests/facades/settings-start-quit.json",),
        _command(
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            "tests/ui/test_settings_start_quit.py",
            "-k",
            "match_the_snapshot",
        ),
        (("POLYGLOTIC_UPDATE_SNAPSHOT", "1"),),
    ),
    Snapshot(
        "shell-order",
        "tests/shell/recorder.py",
        "tests/shell/test_shell_net.py",
        ("tests/shell/recorded_order.json",),
        _command(
            "-m",
            "tests.shell.recorder",
            "all",
            "--work-dir",
            "{work}",
            "--out",
            "tests/shell/recorded_order.json",
        ),
    ),
)
NAMES = tuple(snapshot.name for snapshot in REGISTRY)


class RefreshFailed(RuntimeError):
    """A refresher itself failed, so its snapshot could not be compared."""


def recorded_reason(root: Path) -> str:
    path = root / IMPORT_SET_FILE
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith(REASON_PREFIX):
            return line.removeprefix(REASON_PREFIX)
    return "refreshed with python -m tools.snapshots --update"


def copy_tree(root: Path, dest: Path) -> None:
    for name in COPIED:
        source = root / name
        if source.is_dir():
            shutil.copytree(
                source,
                dest / name,
                ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"),
            )
        elif source.is_file():
            shutil.copy2(source, dest / name)
    for name in LINKED:
        (dest / name).symlink_to(root / name, target_is_directory=True)


def written(root: Path, snapshot: Snapshot) -> Iterator[str]:
    for pattern in snapshot.writes:
        if any(char in pattern for char in "*?["):
            yield from (
                path.relative_to(root).as_posix() for path in sorted(root.glob(pattern))
            )
        else:
            yield pattern


def refresh(snapshot: Snapshot, copy: Path, work: Path, reason: str) -> None:
    command = [
        part.replace("{work}", str(work / snapshot.name)) for part in snapshot.command
    ]
    if snapshot.name == "import-set":
        command.append(reason)
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", **dict(snapshot.env))
    done = subprocess.run(
        command,
        cwd=copy,
        env=env,
        capture_output=True,
        text=True,
        timeout=REFRESH_TIMEOUT_SECONDS,
        check=False,
    )
    if done.returncode:
        raise RefreshFailed(
            f"{snapshot.name}: {' '.join(snapshot.command[1:])} exited "
            f"{done.returncode}\n{done.stdout[-2000:]}{done.stderr[-2000:]}"
        )


def diff(name: str, recorded: bytes | None, current: bytes | None) -> str:
    try:
        old = (recorded or b"").decode("utf-8").splitlines()
        new = (current or b"").decode("utf-8").splitlines()
    except UnicodeDecodeError:
        return f"--- recorded {name}\n+++ current {name}\n(binary file changed)"
    return "\n".join(
        unified_diff(
            old, new, fromfile=f"recorded {name}", tofile=f"current {name}", lineterm=""
        )
    )


def read(path: Path) -> bytes | None:
    return path.read_bytes() if path.is_file() else None


def stale_files(
    root: Path, selected: list[Snapshot], reason: str
) -> dict[str, dict[str, bytes | None]]:
    """Each selected snapshot's changed files, with what its refresher wrote."""
    stale: dict[str, dict[str, bytes | None]] = {}
    with tempfile.TemporaryDirectory(prefix="snapshots-") as temp:
        copy, work = Path(temp) / "repo", Path(temp) / "work"
        copy.mkdir()
        copy_tree(root, copy)
        with qt_lock.held("tools.snapshots"):
            for snapshot in selected:
                refresh(snapshot, copy, work, reason)
        for snapshot in selected:
            recorded = set(written(root, snapshot))
            if snapshot.per_platform and not any(
                (root / name).is_file() for name in recorded
            ):
                continue  # no record for this system: its own test skips too
            # What is recorded and what the refresher wrote: a missing or a
            # new file is stale too.
            changed = {
                name: read(copy / name)
                for name in sorted(recorded | set(written(copy, snapshot)))
                if read(root / name) != read(copy / name)
            }
            if changed:
                stale[snapshot.name] = changed
    return stale


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", action="store_true", help="report stale snapshots")
    action.add_argument("--update", action="store_true", help="refresh them all")
    parser.add_argument("--reason", help="why main's import set changed")
    parser.add_argument("--only", nargs="+", choices=NAMES, help="just these")
    parser.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    root = args.root.resolve()
    selected = [s for s in REGISTRY if not args.only or s.name in args.only]
    given = " ".join((args.reason or "").split())
    reason = given or recorded_reason(root)

    try:
        stale = stale_files(root, selected, reason)
    except RefreshFailed as error:
        print(f"Could not refresh {error}")
        return 2
    if not stale:
        print(f"OK: {len(selected)} snapshots match.")
        return 0
    if args.check:
        for name, files in stale.items():
            print(f"Stale: {name} ({len(files)} file{'s' if len(files) > 1 else ''})")
            for path, current in files.items():
                print(diff(path, read(root / path), current))
        print(f"{len(stale)} stale: {', '.join(stale)}. {REFRESH_EVERY}")
        return 1
    held = "import-set" in stale and not given
    for name, files in stale.items():
        if name == "import-set" and held:
            continue  # never commit the old reason for a moved import set
        for path, current in files.items():
            target = root / path
            if current is None:
                target.unlink()
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(current)
            print(f"Updated {path}")
    if held:
        print(
            "main's import set moved and was not written: give it a reason with"
            ' --reason "..."'
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
