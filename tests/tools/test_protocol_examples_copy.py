import subprocess
from pathlib import Path

import pytest

from tools import protocol_examples


def git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def server_repo(path: Path) -> tuple[str, str]:
    path.mkdir()
    git(path, "init", "-b", "main")
    git(path, "config", "user.email", "made-up@example.invalid")
    git(path, "config", "user.name", "Made Up")
    example = path / "docs" / "protocol-examples" / "v1" / "hello.json"
    example.parent.mkdir(parents=True)
    example.write_text('{"type":"hello"}\n', "utf-8")
    git(path, "add", ".")
    git(path, "commit", "-m", "main example")
    main = git(path, "rev-parse", "HEAD")
    git(path, "update-ref", protocol_examples.SERVER_MAIN, main)
    git(path, "switch", "-c", "feature")
    example.write_text('{"type":"hello","feature":true}\n', "utf-8")
    git(path, "commit", "-am", "unmerged example")
    return main, git(path, "rev-parse", "HEAD")


def test_require_server_main_accepts_main_and_refuses_feature(tmp_path: Path) -> None:
    main, feature = server_repo(tmp_path / "server")
    protocol_examples.require_server_main(tmp_path / "server", main)
    with pytest.raises(ValueError, match="not on server main"):
        protocol_examples.require_server_main(tmp_path / "server", feature)


def test_copy_checks_main_before_touching_destination(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _main, feature = server_repo(tmp_path / "server")
    destination = tmp_path / "copy"
    destination.mkdir()
    sentinel = destination / "keep.txt"
    sentinel.write_text("untouched", "utf-8")
    monkeypatch.setattr(protocol_examples, "COPY", destination)
    monkeypatch.setattr(protocol_examples, "MANIFEST", destination / "MANIFEST.txt")

    with pytest.raises(ValueError, match="not on server main"):
        protocol_examples.copy(tmp_path / "server", feature)

    assert sentinel.read_text("utf-8") == "untouched"
