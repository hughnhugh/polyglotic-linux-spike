"""Authenticate the real cross-platform fixture family."""

import hashlib
import json
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# A fixed one-third probability keeps an existing path's visibility unchanged when
# other fixtures are added. The score spans the full unsigned 64-bit range.
HELD_OUT_SCORE_LIMIT = 2**64 // 3
UPDATE_HINT = "run: python -m tools.proof fixtures update"


class ManifestError(ValueError):
    """The fixture family is incomplete, changed, or improperly disclosed."""


@dataclass(frozen=True)
class Fixture:
    path: str
    kind: str
    sha256: str
    commit: str
    held_out: bool


def _digest(path: Path) -> str:
    """A text file's hash with LF endings, as Git stores it: a Windows
    checkout writes CRLF (`* text=auto`), as `tools/protocol_examples.py`
    allows for. A file with a NUL byte is binary (Git's own test) and is
    hashed as it is."""
    data = path.read_bytes()
    if b"\0" not in data:
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def _kind(path: str) -> str:
    if path.startswith("tests/protocol_examples/"):
        return "protocol_bundle"
    if path.startswith("fixtures/rebuild/learning/"):
        return "learning_rebuild"
    if path.startswith("fixtures/rebuild/"):
        return "caption_rebuild"
    raise ManifestError(f"unrecognised fixture path: {path}")


def fixture_paths(root: Path) -> set[str]:
    """Return every file owned by the fixture family in ``root``."""
    paths = {
        path.relative_to(root).as_posix()
        for path in (root / "fixtures" / "rebuild").rglob("*")
        if path.is_file()
    }
    paths.update(
        path.relative_to(root).as_posix()
        for path in (root / "tests" / "protocol_examples").rglob("*")
        if path.is_file()
    )
    return paths


def is_held_out(path: str) -> bool:
    score = int.from_bytes(hashlib.sha256(path.encode()).digest()[:8], "big")
    return score < HELD_OUT_SCORE_LIMIT


def _last_commit(root: Path, fixture_path: str) -> str:
    """The commit that last changed ``fixture_path``. A shallow clone can't
    say, so it is refused rather than recorded wrongly."""
    shallow = subprocess.run(
        ["git", "rev-parse", "--is-shallow-repository"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    if shallow == "true":
        raise ManifestError(
            f"a shallow clone can't name the commit for {fixture_path}: "
            "fetch the full history (git fetch --unshallow), then run: "
            "python -m tools.proof fixtures update"
        )
    commit = subprocess.run(
        ["git", "log", "-1", "--format=%H", "--", fixture_path],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    if not commit:
        raise ManifestError(f"fixture has no commit: {fixture_path}")
    return commit


def update_manifest(path: Path) -> None:
    """Rewrite ``path`` from the fixture family currently on disk."""
    root = path.parent.parent
    # A file whose content is unchanged keeps the commit already recorded for
    # it: clones see different merge histories (Codex Cloud's is shallow), so
    # asking git again would rewrite the manifest without any fixture changing.
    recorded: dict[str, tuple[str, str]] = {}
    if path.exists():
        for item in json.loads(path.read_text("utf-8")).get("fixtures", []):
            recorded[item["path"]] = (item["sha256"], item["commit"])
    fixtures = []
    for fixture_path in sorted(fixture_paths(root)):
        digest = _digest(root / fixture_path)
        kept = recorded.get(fixture_path)
        commit = (
            kept[1] if kept and kept[0] == digest else _last_commit(root, fixture_path)
        )
        fixtures.append(
            {
                "path": fixture_path,
                "kind": _kind(fixture_path),
                "sha256": digest,
                "commit": commit,
                "held_out": is_held_out(fixture_path),
            }
        )
    document = {
        "schema_version": 3,
        "held_out_rule": (
            "sha256(path)'s first 8 bytes as an unsigned integer are less than "
            "one third of 2^64"
        ),
        "fixtures": fixtures,
    }
    path.write_text(json.dumps(document, indent=2) + "\n", "utf-8")


class FixtureManifest:
    def __init__(self, path: Path) -> None:
        self.path = path
        document: dict[str, Any] = json.loads(path.read_text("utf-8"))
        if document.get("schema_version") != 3:
            raise ManifestError("unsupported fixture manifest schema")
        self.fixtures = tuple(Fixture(**item) for item in document["fixtures"])
        paths = [item.path for item in self.fixtures]
        if len(paths) != len(set(paths)):
            raise ManifestError("fixture paths must be unique")
        for item in self.fixtures:
            if _kind(item.path) != item.kind:
                raise ManifestError(f"wrong fixture kind: {item.path}")
            if item.held_out != is_held_out(item.path):
                raise ManifestError(f"unstable held-out assignment: {item.path}")

    @property
    def root(self) -> Path:
        return self.path.parent.parent

    def check(self, root: Path | None = None) -> None:
        """Re-hash disk files and reject missing, changed, and unlisted files."""
        root = root or self.root
        recorded = {item.path: item for item in self.fixtures}
        actual = fixture_paths(root)
        for path in sorted(actual - recorded.keys()):
            raise ManifestError(f"unlisted fixture: {path}; {UPDATE_HINT}")
        for path in sorted(recorded.keys() - actual):
            raise ManifestError(f"missing fixture: {path}; {UPDATE_HINT}")
        for path, item in recorded.items():
            if _digest(root / path) != item.sha256:
                raise ManifestError(f"fixture changed: {path}; {UPDATE_HINT}")

    def refuse_held_out(self, paths: Iterable[str]) -> None:
        """Reject held-out names in an implementer brief or rebuild export."""
        held_out = {item.path for item in self.fixtures if item.held_out}
        for path in paths:
            if path in held_out:
                raise ManifestError(f"held-out fixture disclosed: {path}")

    def public_export(self, paths: Iterable[str]) -> list[str]:
        """Validate and return the rebuild repository's explicit export list."""
        exported = list(paths)
        self.refuse_held_out(exported)
        return exported

    def load(self, *, include_held_out: bool = False) -> list[tuple[Fixture, bytes]]:
        """Load authenticated real files, hiding held-out files by default."""
        self.check()
        return [
            (item, (self.root / item.path).read_bytes())
            for item in self.fixtures
            if include_held_out or not item.held_out
        ]
