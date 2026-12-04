from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

DOCUMENTED_COMMAND = (
    'python -I tools/release_light_source.py "$GITHUB_EVENT_NAME" "$GITHUB_EVENT_PATH"'
)


def test_checkout_and_event_agree_before_emitting_gate_inputs(tmp_path: Path) -> None:
    repository = tmp_path / "checkout"
    repository.mkdir()
    _run(repository, "git", "init", "-q")
    _run(repository, "git", "config", "user.email", "test@example.invalid")
    _run(repository, "git", "config", "user.name", "Release Light Test")
    (repository / "tools").mkdir()
    source = Path(__file__).parents[2] / "tools" / "release_light_source.py"
    shutil.copy(source, repository / "tools" / source.name)

    root = _commit(repository, "root")
    base = _commit(repository, "base")
    head = _commit(repository, "head")
    merge = _commit(repository, "merge checkout")
    repo = {"full_name": "polyglotic/polyglotic-desktop"}
    pr = {
        "pull_request": {
            "head": {"sha": head, "repo": repo},
            "base": {"sha": base, "ref": "release/0.2.0", "repo": repo},
            "merge_commit_sha": merge,
        }
    }

    # A PR merge checkout differs from its source head and must not emit inputs.
    mismatch = _invoke(repository, "pull_request", pr)
    assert mismatch.returncode == 1
    assert mismatch.stdout == ""
    assert "does not match event head" in mismatch.stderr

    _run(repository, "git", "checkout", "-q", head)
    agreed = _invoke(repository, "pull_request", pr)
    assert agreed.returncode == 0
    assert agreed.stdout.splitlines() == [f"head={head}", f"base={base}"]

    explicit_push = _invoke(
        repository,
        "push",
        {"ref": "refs/heads/release/0.2.0", "after": head, "before": base},
    )
    assert explicit_push.returncode == 0
    assert explicit_push.stdout.splitlines() == [f"head={head}", f"base={base}"]

    first_push = _invoke(
        repository,
        "push",
        {
            "ref": "refs/heads/release/0.2.0",
            "after": head,
            "before": "0" * 40,
        },
    )
    assert first_push.returncode == 0
    assert first_push.stdout.splitlines() == [f"head={head}", f"base={base}"]

    _run(repository, "git", "checkout", "-q", merge)
    deciding_red = _invoke(repository, "pull_request", pr)
    assert deciding_red.returncode == 1
    assert deciding_red.stdout == ""

    _run(repository, "git", "checkout", "-q", head)
    missing_base = "f" * 40
    absent = _invoke(
        repository,
        "push",
        {
            "ref": "refs/heads/release/0.2.0",
            "after": head,
            "before": missing_base,
        },
    )
    assert absent.returncode == 1
    assert absent.stdout == ""
    assert "cat-file" in absent.stderr

    ineligible_events: list[tuple[str, object]] = [
        (
            "push",
            {
                "ref": "refs/heads/main",
                "after": head,
                "before": base,
            },
        ),
        (
            "push",
            {
                "ref": "refs/heads/release/0.2.0",
                "after": head,
                "before": base,
                "deleted": True,
            },
        ),
    ]
    missing_pr_base_ref = json.loads(json.dumps(pr))
    del missing_pr_base_ref["pull_request"]["base"]["ref"]
    ineligible_events.append(("pull_request", missing_pr_base_ref))
    main_pr = json.loads(json.dumps(pr))
    main_pr["pull_request"]["base"]["ref"] = "main"
    ineligible_events.append(("pull_request", main_pr))
    for event_name, payload in ineligible_events:
        refused_route = _invoke(repository, event_name, payload)
        assert refused_route.returncode == 1
        assert refused_route.stdout == ""

    fork = json.loads(json.dumps(pr))
    fork["pull_request"]["head"]["repo"]["full_name"] = "someone/fork"
    refused = _invoke(repository, "pull_request", fork)
    assert refused.returncode == 1
    assert refused.stdout == ""

    # Mutation plant: if checkout observation is replaced with the event head,
    # the same merge checkout incorrectly passes.  The required red assertion
    # therefore rejects that implementation.
    planted = (repository / "tools" / source.name).read_text(encoding="utf-8")
    planted = planted.replace(
        '    del event_head\n    return _git("rev-parse", "HEAD")',
        "    return event_head",
    )
    (repository / "tools" / source.name).write_text(planted, encoding="utf-8")
    _run(repository, "git", "checkout", "-q", merge)
    planted_result = _invoke(repository, "pull_request", pr)
    with pytest.raises(AssertionError):
        assert planted_result.returncode == 1

    # A first/root push has no parent; the documented comparison cannot be made.
    _run(repository, "git", "checkout", "-q", root)
    unresolved = _invoke(
        repository,
        "push",
        {
            "ref": "refs/heads/release/0.2.0",
            "after": root,
            "before": "0" * 40,
        },
    )
    assert unresolved.returncode == 1
    assert unresolved.stdout == ""
    assert "head parent cannot be resolved" in unresolved.stderr


def _invoke(
    repository: Path, event_name: str, payload: object
) -> subprocess.CompletedProcess[str]:
    event_path = repository / "event.json"
    event_path.write_text(json.dumps(payload), encoding="utf-8")
    environment = dict(
        os.environ,
        GITHUB_EVENT_NAME=event_name,
        GITHUB_EVENT_PATH=str(event_path),
    )
    return subprocess.run(
        ["sh", "-c", DOCUMENTED_COMMAND],
        cwd=repository,
        env=environment,
        check=False,
        text=True,
        capture_output=True,
    )


def _commit(repository: Path, message: str) -> str:
    marker = repository / "history.txt"
    with marker.open("a", encoding="utf-8") as stream:
        stream.write(f"{message}\n")
    _run(repository, "git", "add", marker.name)
    _run(repository, "git", "commit", "-qm", message)
    return _run(repository, "git", "rev-parse", "HEAD").stdout.strip()


def _run(repository: Path, *command: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(command),
        cwd=repository,
        check=True,
        text=True,
        capture_output=True,
    )
