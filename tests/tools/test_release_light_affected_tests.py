from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

COMMAND = Path(__file__).parents[2] / "tools" / "release_light_affected_tests.py"


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, text=True
    ).stdout.strip()


def commit(repo: Path, message: str) -> str:
    git(repo, "add", "-A")
    git(repo, "commit", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def run(
    repo: Path,
    base: str,
    mapping: dict[str, list[str]],
    command: Path = COMMAND,
) -> subprocess.CompletedProcess[str]:
    mapping_path = repo.parent / f"{repo.name}-mapping.json"
    mapping_path.write_text(json.dumps(mapping), encoding="utf-8")
    return subprocess.run(
        [
            sys.executable,
            str(command),
            "--base",
            base,
            "--head",
            "HEAD",
            "--mapping",
            str(mapping_path),
        ],
        cwd=repo,
        check=False,
        capture_output=True,
        text=True,
    )


def new_repo(tmp_path: Path) -> tuple[Path, str]:
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "test@example.invalid")
    git(repo, "config", "user.name", "Test")
    (repo / "README.md").write_text("base\n", encoding="utf-8")
    return repo, commit(repo, "base")


def write(repo: Path, path: str, value: str = "changed\n") -> None:
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(value, encoding="utf-8")


def test_unrelated_changed_test_cannot_cover_unmapped_release_source(
    tmp_path: Path,
) -> None:
    repo, base = new_repo(tmp_path)
    write(repo, "src/release.py")
    write(repo, "tests/test_unrelated.py")
    head = commit(repo, "source and unrelated test")

    missing = run(repo, base, {})
    assert missing.returncode == 2
    assert "unmapped production path(s): src/release.py" in missing.stderr
    # This is the rejected 1586 plant: any changed test purportedly covers source.
    assert "tests/test_unrelated.py" in git(repo, "diff", "--name-only", base, head)

    # Run the same comparison through the rejected 1586 shortcut.  The original
    # return-code assertion must catch this mutation rather than merely observing
    # that an unrelated changed test happens to be present.
    plant = tmp_path / "accept-any-changed-test.py"
    selector_source = COMMAND.read_text(encoding="utf-8")
    planted_source = selector_source.replace(
        'if missing:\n        raise SelectionError("unmapped production path(s): " + ',
        'if missing and not tests:\n        raise SelectionError("unmapped production path(s): " + ',
    )
    planted_source = planted_source.replace(
        "    for path in production:\n        mapped = mapping[path]",
        "    for path in (path for path in production if path in mapping):\n"
        "        mapped = mapping[path]",
    )
    assert planted_source != selector_source
    plant.write_text(planted_source, encoding="utf-8")
    planted = run(repo, base, {}, plant)
    assert planted.returncode == 0
    with pytest.raises(AssertionError):
        assert planted.returncode == 2

    exact = run(repo, base, {"src/release.py": ["tests/test_unrelated.py"]})
    assert exact.returncode == 0
    assert json.loads(exact.stdout) == {
        "head_sha": head,
        "route_type": "affected-tests",
        "tests": ["tests/test_unrelated.py"],
    }

    write(repo, "assets/release.toml")
    commit(repo, "second product path")
    partial = run(repo, base, {"src/release.py": ["tests/test_unrelated.py"]})
    assert partial.returncode == 2
    assert "assets/release.toml" in partial.stderr

    git(repo, "mv", "tests/test_unrelated.py", "tests/test_renamed.py")
    commit(repo, "rename mapped test")
    renamed = run(
        repo,
        base,
        {
            "src/release.py": ["tests/test_unrelated.py"],
            "assets/release.toml": ["tests/test_unrelated.py"],
        },
    )
    assert renamed.returncode == 2
    assert "mapped test does not exist at head" in renamed.stderr

    (repo / "tests/test_renamed.py").unlink()
    commit(repo, "delete renamed test")
    deleted = run(
        repo,
        base,
        {
            "src/release.py": ["tests/test_renamed.py"],
            "assets/release.toml": ["tests/test_renamed.py"],
        },
    )
    assert deleted.returncode == 2
    assert "mapped test does not exist at head" in deleted.stderr

    write(repo, "surprise.bin")
    commit(repo, "unknown path")
    unknown = run(repo, base, {})
    assert unknown.returncode == 2
    assert "surprise.bin" in unknown.stderr

    repo, base = new_repo(tmp_path / "source-to-docs")
    write(repo, "src/runtime.py", "runtime\n")
    base = commit(repo, "tracked production source")
    (repo / "docs").mkdir()
    git(repo, "mv", "src/runtime.py", "docs/runtime.md")
    commit(repo, "move source to docs")
    source_to_docs = run(repo, base, {})
    assert source_to_docs.returncode == 2
    assert source_to_docs.stdout == ""
    assert "unmapped production path(s): src/runtime.py" in source_to_docs.stderr

    repo, base = new_repo(tmp_path / "source-to-source")
    write(repo, "src/old_runtime.py", "runtime\n")
    write(repo, "tests/test_runtime.py")
    base = commit(repo, "tracked source and test")
    git(repo, "mv", "src/old_runtime.py", "src/new_runtime.py")
    source_rename_head = commit(repo, "rename source")
    source_mapping = {
        "src/new_runtime.py": ["tests/test_runtime.py"],
        "src/old_runtime.py": ["tests/test_runtime.py"],
    }
    for rename_setting in ("true", "false", "copies"):
        git(repo, "config", "diff.renames", rename_setting)
        source_rename = run(repo, base, source_mapping)
        assert json.loads(source_rename.stdout) == {
            "head_sha": source_rename_head,
            "route_type": "affected-tests",
            "tests": ["tests/test_runtime.py"],
        }

    one_sided_rename = run(
        repo, base, {"src/new_runtime.py": ["tests/test_runtime.py"]}
    )
    assert one_sided_rename.returncode == 2
    assert "unmapped production path(s): src/old_runtime.py" in one_sided_rename.stderr


def test_docs_only_and_workflow_only_changes_use_explicit_routes(
    tmp_path: Path,
) -> None:
    repo, base = new_repo(tmp_path)
    write(repo, "docs/release.md")
    docs_head = commit(repo, "docs")
    docs = run(repo, base, {})
    assert json.loads(docs.stdout) == {
        "head_sha": docs_head,
        "route_type": "docs-only",
        "tests": [],
    }

    write(repo, "tests/test_docs.py")
    docs_test_head = commit(repo, "docs and test")
    docs_and_test = run(repo, base, {})
    assert json.loads(docs_and_test.stdout) == {
        "head_sha": docs_test_head,
        "route_type": "changed-tests-only",
        "tests": ["tests/test_docs.py"],
    }

    repo, base = new_repo(tmp_path / "workflow")
    write(repo, ".github/workflows/release.yml")
    workflow_head = commit(repo, "workflow")
    workflow = run(repo, base, {})
    assert json.loads(workflow.stdout) == {
        "head_sha": workflow_head,
        "route_type": "workflow-only",
        "tests": [],
    }
    write(repo, "tests/test_workflow.py")
    workflow_test_head = commit(repo, "workflow and test")
    workflow_and_test = run(repo, base, {})
    assert json.loads(workflow_and_test.stdout) == {
        "head_sha": workflow_test_head,
        "route_type": "workflow-only",
        "tests": ["tests/test_workflow.py"],
    }

    repo, base = new_repo(tmp_path / "mixed")
    write(repo, "docs/product.md")
    write(repo, "src/product.py")
    write(repo, "tests/test_product.py")
    mixed_head = commit(repo, "mixed")
    mixed = run(repo, base, {"src/product.py": ["tests/test_product.py"]})
    assert json.loads(mixed.stdout) == {
        "head_sha": mixed_head,
        "route_type": "affected-tests",
        "tests": ["tests/test_product.py"],
    }
