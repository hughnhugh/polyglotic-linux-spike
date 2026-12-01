import json
from pathlib import Path

import pytest

from tools import size_ratchet


def tree(tmp_path: Path, monkeypatch, lines: int = 900) -> tuple[Path, Path]:
    source = tmp_path / "src"
    source.mkdir()
    (source / "large.py").write_text("line\n" * lines, encoding="utf-8")
    baseline = tmp_path / "baseline.json"
    baseline.write_text('{"src/large.py": 900}\n', encoding="utf-8")
    monkeypatch.setattr(size_ratchet, "SOURCE_ROOT", source)
    monkeypatch.setattr(size_ratchet, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(size_ratchet, "BASELINE", baseline)
    monkeypatch.setattr(size_ratchet, "RAISES", tmp_path / "raises.json")
    return source / "large.py", baseline


def test_growth_past_total_slack_fails_with_way_out(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    file, _ = tree(tmp_path, monkeypatch, 951)
    assert size_ratchet.main([]) == 1
    assert (
        "baseline 900, size now 951; move code out (see polyglotic-hq 763's SPLIT-PLAN), or record a raise"
        in capsys.readouterr().out
    )
    assert file.exists()


def test_update_only_lowers_ceiling(tmp_path: Path, monkeypatch) -> None:
    file, baseline = tree(tmp_path, monkeypatch, 850)
    assert size_ratchet.main(["--update"]) == 0
    assert json.loads(baseline.read_text())["src/large.py"] == 850
    file.write_text("line\n" * 880, encoding="utf-8")
    assert size_ratchet.main(["--update"]) == 0
    assert json.loads(baseline.read_text())["src/large.py"] == 850


def test_raise_with_reason_records_visible_entry_and_passes(
    tmp_path: Path, monkeypatch
) -> None:
    _, baseline = tree(tmp_path, monkeypatch, 951)
    assert (
        size_ratchet.main(
            ["--raise", "src/large.py", "--reason", "temporary migration seam"]
        )
        == 0
    )
    assert json.loads(baseline.read_text())["src/large.py"] == 951
    assert json.loads((tmp_path / "raises.json").read_text())[0].keys() == {
        "date",
        "file",
        "new_ceiling",
        "reason",
    }


def test_raise_without_reason_is_refused(tmp_path: Path, monkeypatch) -> None:
    tree(tmp_path, monkeypatch, 951)
    with pytest.raises(SystemExit):
        size_ratchet.main(["--raise", "src/large.py"])
