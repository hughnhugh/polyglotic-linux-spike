"""Prove release-light comparison inputs against the current checkout.

The eventual routing workflow should run exactly:

    python -I tools/release_light_source.py "$GITHUB_EVENT_NAME" "$GITHUB_EVENT_PATH"

Successful output is suitable for appending to ``GITHUB_OUTPUT``.  Failures write
only to stderr, so a caller cannot accidentally route with unproved inputs.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ZERO_SHA = "0" * 40
INTEGRATION_REF = "release/0.2.0"


class SourceError(ValueError):
    """The event cannot be proved against this checkout."""


def _git(*arguments: str) -> str:
    result = subprocess.run(
        ["git", *arguments],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        detail = result.stderr.strip() or "git did not explain the failure"
        raise SourceError(f"git {' '.join(arguments)} failed: {detail}")
    return result.stdout.strip()


def _checkout_head(event_head: str) -> str:
    # Keep this observation independent of the event value.  That distinction
    # prevents a merge checkout from being mistaken for the PR's source head.
    del event_head
    return _git("rev-parse", "HEAD")


def _pr_source(payload: dict[str, Any]) -> tuple[str, str]:
    pull_request = payload.get("pull_request") or {}
    head = pull_request.get("head") or {}
    base = pull_request.get("base") or {}
    head_repo = (head.get("repo") or {}).get("full_name")
    base_repo = (base.get("repo") or {}).get("full_name")
    if not head_repo or head_repo != base_repo:
        raise SourceError("release-light refuses a fork or unavailable PR head")
    if base.get("ref") != INTEGRATION_REF:
        raise SourceError(f"release-light requires PR base ref {INTEGRATION_REF}")
    return _required_sha(head, "sha", "PR head"), _required_sha(base, "sha", "PR base")


def _push_source(payload: dict[str, Any]) -> tuple[str, str]:
    if payload.get("deleted") or payload.get("ref") != f"refs/heads/{INTEGRATION_REF}":
        raise SourceError("release-light refuses a deleted or obsolete branch")
    head = _required_sha(payload, "after", "push head")
    before = str(payload.get("before", ""))
    if before == ZERO_SHA:
        try:
            base = _git("rev-parse", f"{head}^")
        except SourceError as error:
            raise SourceError(
                "first push has no explicit base and its head parent cannot be resolved"
            ) from error
    else:
        base = _required_sha(payload, "before", "push base")
    return head, base


def _required_sha(container: dict[str, Any], key: str, label: str) -> str:
    value = container.get(key)
    if not isinstance(value, str) or len(value) != 40:
        raise SourceError(f"{label} is missing or is not a 40-character SHA")
    try:
        int(value, 16)
    except ValueError as error:
        raise SourceError(f"{label} is not a hexadecimal SHA") from error
    return value.lower()


def select_and_prove(event_name: str, payload: dict[str, Any]) -> tuple[str, str]:
    if event_name == "pull_request":
        head, base = _pr_source(payload)
    elif event_name == "push":
        head, base = _push_source(payload)
    else:
        raise SourceError(f"unsupported GitHub event: {event_name}")

    checkout = _checkout_head(head).lower()
    if checkout != head:
        raise SourceError(f"checkout HEAD {checkout} does not match event head {head}")
    _git("cat-file", "-e", f"{base}^{{commit}}")
    return head, base


def main(arguments: list[str]) -> int:
    if len(arguments) != 2:
        print(
            "usage: release_light_source.py EVENT_NAME EVENT_PAYLOAD", file=sys.stderr
        )
        return 2
    try:
        payload = json.loads(Path(arguments[1]).read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise SourceError("event payload must be a JSON object")
        head, base = select_and_prove(arguments[0], payload)
    except (OSError, json.JSONDecodeError, SourceError) as error:
        print(f"release-light source: {error}", file=sys.stderr)
        return 1
    print(f"head={head}")
    print(f"base={base}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
