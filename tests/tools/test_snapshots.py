"""One command refreshes every desktop snapshot (polyglotic-hq 1784).

Each test runs the real `python -m tools.snapshots` (or the real snapshot
test) as a subprocess against a temporary copy of the repository, so a
planted stale snapshot never touches the working tree.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from tools.snapshots import REGISTRY

REPO = Path(__file__).resolve().parents[2]
ONE_COMMAND = "python -m tools.snapshots --update"
RUN_TIMEOUT_SECONDS = 600  # The shell recorder alone runs 25 subprocesses.

FACADES = "tests/facades/main.txt"
IMPORT_SET = "tests/facades/imports-main.txt"
SETTINGS = "tests/facades/settings-start-quit.json"
SHELL = "tests/shell/recorded_order.json"


def copy_repo(dest: Path) -> Path:
    for folder in ("src", "tools", "tests", "translations"):
        shutil.copytree(
            REPO / folder,
            dest / folder,
            ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"),
        )
    shutil.copy2(REPO / "pyproject.toml", dest / "pyproject.toml")
    return dest


def edit_line(path: Path, index: int, new: str) -> None:
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    assert lines[index] != new + "\n"
    lines[index] = new + "\n"
    path.write_bytes("".join(lines).encode("utf-8"))


def make_stale_pair(root: Path) -> None:
    """One line of the facades record and one of the import set."""
    edit_line(root / FACADES, 0, "planted\tnowhere\tplanted")
    edit_line(root / IMPORT_SET, -1, "zz_planted_module")


def run(command: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    return subprocess.run(
        command,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=RUN_TIMEOUT_SECONDS,
        check=False,
    )


def snapshots(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """The tool from this checkout, pointed at `root`."""
    command = [sys.executable, "-m", "tools.snapshots", "--root", str(root), *args]
    return run(command, REPO)


def test_check_lists_every_stale_snapshot_with_one_diff(tmp_path: Path) -> None:
    root = copy_repo(tmp_path / "repo")
    make_stale_pair(root)

    done = snapshots(root, "--check", "--only", "facades", "import-set")

    assert done.returncode == 1, done.stdout + done.stderr
    assert "facades" in done.stdout
    assert "import-set" in done.stdout
    headers = [line for line in done.stdout.splitlines() if line.startswith("--- ")]
    assert sorted(headers) == sorted(
        [f"--- recorded {FACADES}", f"--- recorded {IMPORT_SET}"]
    )
    assert "+zz_planted_module" not in done.stdout  # the recorded side is "-"
    assert "-zz_planted_module" in done.stdout.splitlines()
    assert ONE_COMMAND in done.stdout

    clean = snapshots(REPO, "--check", "--only", "facades", "import-set")
    assert clean.returncode == 0, clean.stdout + clean.stderr
    assert len(clean.stdout.splitlines()) == 1
    assert clean.stdout.startswith("OK")


def test_update_refreshes_them_all(tmp_path: Path) -> None:
    root = copy_repo(tmp_path / "with-tool")
    alone = copy_repo(tmp_path / "alone")
    make_stale_pair(root)
    make_stale_pair(alone)
    recorded_reason = next(
        line.removeprefix("# Reason: ")
        for line in (REPO / IMPORT_SET).read_text(encoding="utf-8").splitlines()
        if line.startswith("# Reason: ")
    )

    # The import set moved, so --update wants a reason (desk desktop-fd1):
    # given the recorded one, it writes what the refresher alone writes.
    updated = snapshots(
        root,
        "--update",
        "--only",
        "facades",
        "import-set",
        "--reason",
        recorded_reason,
    )
    assert updated.returncode == 0, updated.stdout + updated.stderr
    checked = snapshots(root, "--check", "--only", "facades", "import-set")
    assert checked.returncode == 0, checked.stdout + checked.stderr

    for command in (
        [sys.executable, "-m", "tools.facades", "--update"],
        [
            sys.executable,
            "-m",
            "tools.import_set",
            "--update",
            "--reason",
            recorded_reason,
        ],
    ):
        done = run(command, alone)
        assert done.returncode == 0, done.stdout + done.stderr
    for name in (FACADES, IMPORT_SET):
        assert (root / name).read_bytes() == (alone / name).read_bytes(), name


def plant_facades(root: Path) -> None:
    edit_line(root / FACADES, 0, "planted\tnowhere\tplanted")


def plant_import_set(root: Path) -> None:
    edit_line(root / IMPORT_SET, -1, "zz_planted_module")


def plant_settings(root: Path) -> None:
    path = root / SETTINGS
    text = path.read_text(encoding="utf-8")
    assert '"start"' in text
    path.write_bytes(text.replace('"start"', '"started"', 1).encode("utf-8"))


def plant_shell(root: Path) -> None:
    path = root / SHELL
    recorded = json.loads(path.read_text(encoding="utf-8"))
    recorded["early_exit_not_agreed"]["exit_code"] = 99
    path.write_text(json.dumps(recorded, indent=2) + "\n", encoding="utf-8")


@pytest.mark.parametrize(
    ("test", "plant"),
    [
        (
            "tests/test_start_imports.py::test_importing_main_has_the_snapshot_import_set",
            plant_import_set,
        ),
        ("tests/test_facades.py::test_the_recorded_imports_are_today_s", plant_facades),
        (
            "tests/ui/test_settings_start_quit.py::test_settings_writes_match_the_snapshot",
            plant_settings,
        ),
        (
            "tests/shell/test_shell_net.py::test_early_exits_match_recorded_order[early_exit_not_agreed]",
            plant_shell,
        ),
    ],
    ids=["import-set", "facades", "settings", "shell"],
)
def test_every_snapshot_test_names_the_one_command(
    test: str, plant: object, tmp_path: Path
) -> None:
    root = copy_repo(tmp_path / "repo")
    assert callable(plant)
    plant(root)

    done = run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", test], root
    )

    assert done.returncode == 1, done.stdout + done.stderr
    assert ONE_COMMAND in done.stdout, done.stdout[-3000:]


# Files whose `--update` is not a snapshot refresher, each with why.
NOT_SNAPSHOTS = {
    # The app's own `--updates FEED` option.
    "tests/test_private_desktop.py": "the app's --updates option",
    "tests/test_unknown_arguments.py": "the app's --updates option",
    "tests/ui/test_main_one_copy.py": "the app's --updates option",
    "tools/learner_start.py": "the app's --updates option",
    "tools/linux_packed_tour.py": "the app's --updates option",
    "tools/macos_bundle_home.py": "the app's --updates option",
    "tools/package/linux_update_fedora.sh": "the app's --updates option",
    "tools/package/linux_update_rehearsal.sh": "the app's --updates option",
    "tools/package/macos_update_from_release.sh": "the app's --updates option",
    "tools/package/macos_update_rehearsal.sh": "the app's --updates option",
    "tools/heading_fonts.sh": "fonttools' --update-name-table",
    # Ratchets: their --update only lowers a recorded count; growth is fixed
    # in the code, never re-recorded.
    "tools/literals.py": "a ratchet, not a snapshot",
    "tests/tools/test_literals.py": "a ratchet, not a snapshot",
    "tools/size_ratchet.py": "a ratchet, not a snapshot",
    "tests/tools/test_size_ratchet.py": "a ratchet, not a snapshot",
    # The one command and its own tests.
    "tools/snapshots.py": "the one command",
    "tests/tools/test_snapshots.py": "the one command's tests",
}


def test_every_refresher_is_registered() -> None:
    found = subprocess.run(
        ["git", "grep", "-l", "--", "--update", "tools", "tests"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    covered = {
        path
        for snapshot in REGISTRY
        for path in (snapshot.source, snapshot.test, *snapshot.writes)
    }

    unregistered = sorted(set(found) - covered - set(NOT_SNAPSHOTS))

    assert unregistered == [], (
        "Snapshot refreshers missing from tools/snapshots.py's REGISTRY "
        "(or add a non-snapshot to NOT_SNAPSHOTS with why)"
    )
    assert "tests/ui/wiring_snapshot.py" in found  # the grep sees refreshers


MISSING = "tests/facades/caption_layout.txt"


def test_check_reports_a_snapshot_whose_file_is_missing(tmp_path: Path) -> None:
    """A recorded facade file that is gone (a module new to SPLITS) is stale."""
    root = copy_repo(tmp_path / "repo")
    (root / MISSING).unlink()

    done = snapshots(root, "--check", "--only", "facades")

    assert done.returncode == 1, done.stdout + done.stderr
    assert not done.stdout.startswith("OK"), done.stdout
    assert "Stale: facades (1 file)" in done.stdout
    assert f"--- recorded {MISSING}" in done.stdout.splitlines()
    assert f"+++ current {MISSING}" in done.stdout.splitlines()


def test_update_writes_a_snapshot_whose_file_is_missing(tmp_path: Path) -> None:
    root = copy_repo(tmp_path / "with-tool")
    alone = copy_repo(tmp_path / "alone")
    for tree in (root, alone):
        (tree / MISSING).unlink()

    updated = snapshots(root, "--update", "--only", "facades")
    assert updated.returncode == 0, updated.stdout + updated.stderr
    assert f"Updated {MISSING}" in updated.stdout

    done = run([sys.executable, "-m", "tools.facades", "--update"], alone)
    assert done.returncode == 0, done.stdout + done.stderr
    assert (root / MISSING).read_bytes() == (alone / MISSING).read_bytes()
    facades_test = run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
        + ["tests/test_facades.py"],
        root,
    )
    assert facades_test.returncode == 0, facades_test.stdout[-2000:]


def test_a_system_with_no_wiring_record_is_still_skipped(tmp_path: Path) -> None:
    """The one case the skip is for: no wiring-<platform>.json on this system."""
    root = copy_repo(tmp_path / "repo")
    record = root / f"tests/facades/wiring-{sys.platform}.json"
    record.unlink(missing_ok=True)

    checked = snapshots(root, "--check", "--only", "wiring")
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert checked.stdout.startswith("OK")
    updated = snapshots(root, "--update", "--only", "wiring")
    assert updated.returncode == 0, updated.stdout + updated.stderr
    assert not record.exists()


def test_update_wants_a_reason_when_the_import_set_moved(tmp_path: Path) -> None:
    root = copy_repo(tmp_path / "repo")
    edit_line(root / IMPORT_SET, -1, "zz_planted_module")
    planted = (root / IMPORT_SET).read_bytes()

    without = snapshots(root, "--update", "--only", "facades", "import-set")

    assert without.returncode != 0, without.stdout + without.stderr
    assert '--reason "..."' in without.stdout
    assert (root / IMPORT_SET).read_bytes() == planted  # the old reason not committed

    given = snapshots(root, "--update", "--only", "import-set", "--reason", "1784 test")

    assert given.returncode == 0, given.stdout + given.stderr
    assert "# Reason: 1784 test" in (root / IMPORT_SET).read_text(encoding="utf-8")
    assert snapshots(root, "--check", "--only", "import-set").returncode == 0
