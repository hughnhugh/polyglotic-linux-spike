"""Move content written by older releases out of roaming application data."""

from __future__ import annotations

import contextlib
import hashlib
import logging
import os
import shutil
import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

log = logging.getLogger(__name__)

_SQLITE_SUFFIXES = {".db", ".sqlite"}


def _digest(path: Path) -> bytes:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.digest()


def _sqlite_ok(path: Path, *, sqlite_file: bool) -> bool:
    if not sqlite_file:
        return True
    try:
        # closing(): sqlite3's own context manager commits but leaves the file
        # open, and Windows then refuses to replace or remove it.
        with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as database:
            return database.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    except sqlite3.Error:
        return False


def _aside(path: Path) -> Path:
    candidate = path.with_name(f"{path.name}.roaming-copy")
    number = 2
    while candidate.exists():
        candidate = path.with_name(f"{path.name}.roaming-copy-{number}")
        number += 1
    return candidate


def move_content(
    roaming: Path,
    local: Path,
    *,
    after_copy: Callable[[Path], None] | None = None,
) -> list[str]:
    """Move every non-settings file, retaining a complete copy on failure.

    ``after_copy`` is a test seam for a process ending between the verified
    copy and removal. Production never supplies it.
    """
    warnings: list[str] = []
    if roaming == local or not roaming.is_dir():
        return warnings
    for source in sorted(roaming.rglob("*")):
        if not source.is_file() or source.relative_to(roaming).parts[0].startswith(
            "settings.json"
        ):
            continue
        relative = source.relative_to(roaming)
        destination = local / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            if destination.exists():
                if _digest(source) != _digest(destination):
                    aside = _aside(source)
                    source.rename(aside)
                    warnings.append(
                        f"content migration kept differing roaming file: {relative}"
                    )
                    continue
                if not _sqlite_ok(
                    destination, sqlite_file=source.suffix.lower() in _SQLITE_SUFFIXES
                ):
                    raise OSError("existing copied database did not verify")
            else:
                temporary = destination.with_name(f".{destination.name}.moving")
                try:
                    shutil.copy2(source, temporary)
                    if _digest(source) != _digest(temporary) or not _sqlite_ok(
                        temporary, sqlite_file=source.suffix.lower() in _SQLITE_SUFFIXES
                    ):
                        raise OSError("copied file did not verify")
                    os.replace(temporary, destination)
                finally:
                    temporary.unlink(missing_ok=True)
            if after_copy is not None:
                after_copy(relative)
            try:
                source.unlink()
            except OSError as error:
                warnings.append(
                    "content migration will retry removing "
                    f"{relative}: {type(error).__name__}"
                )
        except OSError as error:
            warnings.append(
                f"content migration left {relative} in roaming: {type(error).__name__}"
            )

    for folder in sorted(
        (path for path in roaming.rglob("*") if path.is_dir()),
        key=lambda path: len(path.parts),
        reverse=True,
    ):
        with contextlib.suppress(OSError):
            folder.rmdir()
    return warnings


def log_warnings(warnings: list[str]) -> None:
    """Write warnings held while the content log did not exist yet."""
    for warning in warnings:
        log.warning("%s", warning)
