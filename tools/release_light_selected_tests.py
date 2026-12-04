"""Run the bounded pytest selection verified for the current release-light head."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import NoReturn

FULL_SHA = re.compile(r"[0-9a-f]{40}")
RUNNABLE_ROUTES = {"affected-tests", "changed-tests-only"}
NON_TEST_ROUTES = {"docs-only", "workflow-only", "no-changes"}
ROUTES = RUNNABLE_ROUTES | NON_TEST_ROUTES


class WorkerError(Exception):
    """A selection is not safe to execute in this checkout."""


def _git(*args: str) -> str:
    result = subprocess.run(["git", *args], check=False, capture_output=True, text=True)
    if result.returncode:
        raise WorkerError(result.stderr.strip() or "git verification failed")
    return result.stdout.strip()


def _full_sha(value: object, field: str) -> str:
    if not isinstance(value, str) or FULL_SHA.fullmatch(value) is None:
        raise WorkerError(f"{field} must be a full lowercase commit SHA")
    return value


def _test_targets(value: object, head: str) -> list[str]:
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise WorkerError("tests must be a list of paths")
    tests = list(value)
    if tests != sorted(set(tests)):
        raise WorkerError("tests must be sorted and unique")
    for test in tests:
        path = PurePosixPath(test)
        if (
            not test.startswith("tests/")
            or path.suffix != ".py"
            or path.is_absolute()
            or ".." in path.parts
        ):
            raise WorkerError(f"invalid test target: {test!r}")
        expected_blob = _git("rev-parse", f"{head}:{test}")
        target = Path(test)
        if not target.is_file() or _git("hash-object", "--", test) != expected_blob:
            raise WorkerError(f"test target differs from observed head: {test}")
    return tests


def _red(receipt_path: Path, message: str, head: str | None = None) -> NoReturn:
    receipt = {
        "disposition": "refused",
        "observed_head": head,
        "outcome": "red",
        "reason": message,
    }
    receipt_path.write_text(
        json.dumps(receipt, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    print(f"release-light selected tests refused: {message}", file=sys.stderr)
    raise SystemExit(2)


def run(selection_path: Path, receipt_path: Path, expected_head: str) -> int:
    """Validate *selection_path*, run its bounded tests, and write a receipt."""
    observed_checkout: str | None = None
    try:
        expected = _full_sha(expected_head, "expected head")
        observed_checkout = _git("rev-parse", "HEAD")
        if observed_checkout != expected:
            raise WorkerError("expected head does not match the checked out HEAD")
        selection = json.loads(selection_path.read_text(encoding="utf-8"))
        if not isinstance(selection, dict) or set(selection) != {
            "observed_head",
            "comparison_base",
            "route",
            "tests",
        }:
            raise WorkerError("selection fields are malformed")
        observed = _full_sha(selection["observed_head"], "observed head")
        base = _full_sha(selection["comparison_base"], "comparison base")
        if observed != expected:
            raise WorkerError("selection observed head does not match expected head")
        _git("cat-file", "-e", f"{base}^{{commit}}")
        route = selection["route"]
        if not isinstance(route, str) or route not in ROUTES:
            raise WorkerError("selection route is invalid")
        tests = _test_targets(selection["tests"], observed)
        if route in RUNNABLE_ROUTES and not tests:
            raise WorkerError(f"{route} requires a nonempty test selection")
        if route in NON_TEST_ROUTES and tests:
            raise WorkerError(f"{route} requires an empty test selection")
    except (OSError, ValueError, WorkerError) as error:
        _red(receipt_path, str(error), observed_checkout)

    receipt: dict[str, object] = {
        "comparison_base": base,
        "observed_head": observed,
        "route": route,
        "tests": tests,
    }
    if route in NON_TEST_ROUTES:
        receipt.update(disposition=route, outcome="green")
        receipt_path.write_text(
            json.dumps(receipt, sort_keys=True, separators=(",", ":")) + "\n",
            encoding="utf-8",
        )
        return 0
    result = subprocess.run(
        [sys.executable, "-m", "pytest", *tests],
        check=False,
        capture_output=True,
        text=True,
    )
    receipt.update(
        disposition="executed",
        outcome="green" if result.returncode == 0 else "red",
        pytest={
            "returncode": result.returncode,
            "stderr": result.stderr,
            "stdout": result.stdout,
        },
    )
    receipt_path.write_text(
        json.dumps(receipt, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    return result.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selection", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--expected-head", required=True)
    args = parser.parse_args()
    return run(args.selection, args.receipt, args.expected_head)


if __name__ == "__main__":
    raise SystemExit(main())
