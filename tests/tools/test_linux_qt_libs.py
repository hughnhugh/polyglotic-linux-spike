"""Offline checks for the Linux runner's APT setup."""

import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    shutil.which("apt-config") is None, reason="needs Linux APT"
)
SCRIPT = Path(__file__).resolve().parents[2] / "tools" / "linux_qt_libs.sh"


@pytest.fixture
def apt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Use real apt-config with test sources and record the package commands."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    commands = {
        "apt-get": """
printf '%s\\n' "$@" >"$APT_TEST_DIR/${!#}.args"
all_sources=
for option in "$@"; do
  case "$option" in
    Dir::Etc::SourceList=*) all_sources+=$(cat "${option#*=}")$'\\n' ;;
    Dir::Etc::SourceParts=*) all_sources+=$(cat "${option#*=}"/* 2>/dev/null || true)$'\\n' ;;
  esac
done
printf '%s\\n' "$all_sources" >>"$APT_TEST_DIR/apt-get-sources.log"
phase=${!#}
source_summary=${all_sources//$'\\n'/ }
printf 'enter|%s|%s\\n' "$phase" "$source_summary" >>"$APT_TEST_DIR/apt-get-phases.log"
if [[ ${APT_TEST_SLOW:-} == both || ( ${APT_TEST_SLOW:-} == first && $all_sources == *mirror.example.org* ) ]]; then
  sleep 5
elif [[ ${APT_TEST_SLOW:-} == system && $all_sources != *http://archive.ubuntu.com* ]]; then
  sleep 1.2
fi
printf 'complete|%s|%s\\n' "$phase" "$source_summary" >>"$APT_TEST_DIR/apt-get-phases.log"
if [[ ${!#} != update ]]; then
  touch mock.deb
  exit
fi
printf '%s' "$all_sources"
if [[ $all_sources == *packages.example.org* || $all_sources == *ppa.launchpadcontent.net* ]]; then
  exit 100
fi
[[ ${APT_TEST_FAIL_OFFICIAL:-} != 1 ]] || exit 100
""",
        "apt-cache": """
printf '%s\\n' "$@" >"$APT_TEST_DIR/cache.args"
echo fonts-wqy-microhei
""",
        "dpkg-query": "exit 1\n",
        "dpkg-deb": "exit 0\n",
    }
    for name, body in commands.items():
        command = bin_dir / name
        command.write_text(
            "#!/usr/bin/env bash\nset -euo pipefail\n" + body, encoding="utf-8"
        )
        command.chmod(0o755)
    parts = tmp_path / "sources.list.d"
    parts.mkdir()
    config = tmp_path / "apt.conf"
    config.write_text(
        f'Dir::Etc::SourceList "{tmp_path / "sources.list"}";\n'
        f'Dir::Etc::SourceParts "{parts}";\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("APT_CONFIG", str(config))
    monkeypatch.setenv("APT_TEST_DIR", str(tmp_path))
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.delenv("POLYGLOTIC_APT_MIRROR", raising=False)
    monkeypatch.delenv("POLYGLOTIC_APT_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("POLYGLOTIC_APT_WALL_SECONDS", raising=False)
    return tmp_path


def test_mirror_preserves_source_metadata_and_reaches_all_apt_commands(
    apt: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    legacy = "deb [arch=amd64] http://archive.ubuntu.com/ubuntu/ noble main\n"
    deb822 = (
        "Types: deb\n"
        "URIs: https://security.ubuntu.com/ubuntu/ http://gb.archive.ubuntu.com/ubuntu\n"
        "Suites: noble-security noble-updates\n"
        "Components: main universe\n"
        "Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg\n"
    )
    third_party = "deb https://packages.example.org/ubuntu noble main\n"
    (apt / "sources.list").write_text(legacy, encoding="utf-8")
    (apt / "sources.list.d" / "ubuntu.sources").write_text(deb822, encoding="utf-8")
    (apt / "sources.list.d" / "vendor.list").write_text(third_party, encoding="utf-8")
    mirror = "https://mirror.example.org/pub/ubuntu"
    monkeypatch.setenv("POLYGLOTIC_APT_MIRROR", mirror + "/")

    run = subprocess.run(
        ["bash", str(SCRIPT), str(apt / "qt-libs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )

    assert legacy.replace("http://archive.ubuntu.com/ubuntu/", mirror) in run.stderr
    assert (
        deb822.replace(
            "https://security.ubuntu.com/ubuntu/ http://gb.archive.ubuntu.com/ubuntu",
            f"{mirror} {mirror}",
        )
        in run.stderr
    )
    assert third_party not in run.stderr
    assert (apt / "sources.list").read_text(encoding="utf-8") == legacy
    assert (apt / "sources.list.d" / "ubuntu.sources").read_text(
        encoding="utf-8"
    ) == deb822
    assert "QT_QPA_PLATFORM=offscreen" in run.stdout

    update_args = (apt / "update.args").read_text(encoding="utf-8").splitlines()
    source_opts = {arg for arg in update_args if arg.startswith("Dir::Etc::Source")}
    assert len(source_opts) == 2
    expected = source_opts | {
        "Acquire::http::Timeout=20",
        "Acquire::https::Timeout=20",
        "Acquire::Retries=3",
    }
    for log in ("update.args", "cache.args", "fonts-wqy-microhei.args"):
        contents = (apt / log).read_text(encoding="utf-8").splitlines()
        assert expected.issubset(contents)


@pytest.mark.parametrize("mirror", [None, "https://mirror.example.org/pub/ubuntu"])
def test_a_third_party_source_cannot_fail_the_update(
    apt: Path, monkeypatch: pytest.MonkeyPatch, mirror: str | None
) -> None:
    legacy = "deb [arch=amd64] http://archive.ubuntu.com/ubuntu/ noble main\n"
    deb822 = (
        "Types: deb\n"
        "URIs: https://security.ubuntu.com/ubuntu/\n"
        " https://packages.example.org/ubuntu\n"
        "Suites: noble-security noble-updates\n"
        "Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg\n"
    )
    third_party_first = (
        "Types: deb\n"
        "URIs: https://ppa.launchpadcontent.net/vendor/stable/ubuntu\n"
        " http://gb.archive.ubuntu.com/ubuntu\n"
        "Suites: noble\n"
        "Components: main universe\n"
        "Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg\n"
    )
    mixed_legacy = (
        legacy
        + "deb [signed-by=/tmp/vendor.gpg] https://packages.example.org/ubuntu noble main\n"
    )
    (apt / "sources.list").write_text(mixed_legacy, encoding="utf-8")
    (apt / "sources.list.d" / "ubuntu.sources").write_text(deb822, encoding="utf-8")
    (apt / "sources.list.d" / "mixed.sources").write_text(
        third_party_first, encoding="utf-8"
    )
    if mirror:
        monkeypatch.setenv("POLYGLOTIC_APT_MIRROR", mirror + "/")

    run = subprocess.run(
        ["bash", str(SCRIPT), str(apt / "qt-libs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )

    expected_uri = mirror or "http://archive.ubuntu.com/ubuntu/"
    assert f"deb [arch=amd64] {expected_uri} noble main" in run.stderr
    assert "Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg" in run.stderr
    assert "Components: main universe" in run.stderr
    assert "packages.example.org" not in run.stderr
    assert "ppa.launchpadcontent.net" not in run.stderr
    assert (apt / "sources.list").read_text(encoding="utf-8") == mixed_legacy
    assert (apt / "sources.list.d" / "ubuntu.sources").read_text(
        encoding="utf-8"
    ) == deb822
    assert "QT_QPA_PLATFORM=offscreen" in run.stdout

    update_args = (apt / "update.args").read_text(encoding="utf-8").splitlines()
    source_opts = {arg for arg in update_args if arg.startswith("Dir::Etc::Source")}
    assert len(source_opts) == 2
    expected = source_opts | {
        "Acquire::http::Timeout=20",
        "Acquire::https::Timeout=20",
        "Acquire::Retries=3",
    }
    for log in ("update.args", "cache.args", "fonts-wqy-microhei.args"):
        assert expected.issubset((apt / log).read_text(encoding="utf-8").splitlines())
        assert not any(
            host in (apt / log).read_text(encoding="utf-8")
            for host in ("packages.example.org", "ppa.launchpadcontent.net")
        )


def test_update_failure_stops_before_download_with_the_system_sources(
    apt: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("POLYGLOTIC_APT_TIMEOUT_SECONDS", "1")
    (apt / "sources.list").write_text(
        "deb http://archive.ubuntu.com/ubuntu/ noble main\n", encoding="utf-8"
    )
    monkeypatch.setenv("APT_TEST_FAIL_OFFICIAL", "1")

    run = subprocess.run(
        ["bash", str(SCRIPT), str(apt / "qt-libs")],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )

    assert run.returncode == 1
    assert not run.stdout
    assert (
        "Qt libraries: both mirrors failed within 150 s each "
        "(image sources, archive.ubuntu.com)"
    ) in run.stderr
    calls = (apt / "apt-get-sources.log").read_text(encoding="utf-8")
    assert calls.count("http://archive.ubuntu.com/ubuntu") == 2
    args = (apt / "update.args").read_text(encoding="utf-8").splitlines()
    assert "Acquire::http::Timeout=1" in args
    assert "Acquire::https::Timeout=1" in args
    assert "APT::Update::Error-Mode=any" in args
    assert sum(arg.startswith("Dir::Etc::Source") for arg in args) == 2
    assert not (apt / "cache.args").exists()


def test_system_sources_timeout_retries_against_archive(
    apt: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (apt / "sources.list").write_text(
        "deb http://gb.archive.ubuntu.com/ubuntu/ noble main\n", encoding="utf-8"
    )
    monkeypatch.setenv("POLYGLOTIC_APT_WALL_SECONDS", "2")
    monkeypatch.setenv("APT_TEST_SLOW", "system")

    run = subprocess.run(
        ["bash", str(SCRIPT), str(apt / "qt-libs")],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert run.returncode == 0
    phases = (apt / "apt-get-phases.log").read_text(encoding="utf-8").splitlines()
    primary = "deb http://gb.archive.ubuntu.com/ubuntu/ noble main"
    fallback = "deb http://archive.ubuntu.com/ubuntu noble main"
    assert [line.split("|", 2)[:2] for line in phases] == [
        ["enter", "update"],
        ["complete", "update"],
        ["enter", "fonts-wqy-microhei"],
        ["enter", "update"],
        ["complete", "update"],
        ["enter", "fonts-wqy-microhei"],
        ["complete", "fonts-wqy-microhei"],
    ]
    assert primary in phases[0]
    assert primary in phases[1]
    assert primary in phases[2]
    assert all(fallback in line for line in phases[3:])
    assert "QT_QPA_PLATFORM=offscreen" in run.stdout


def test_a_slow_first_mirror_falls_back_to_the_archive(
    apt: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (apt / "sources.list").write_text(
        "deb http://archive.ubuntu.com/ubuntu/ noble main\n", encoding="utf-8"
    )
    monkeypatch.setenv("POLYGLOTIC_APT_MIRROR", "https://mirror.example.org/ubuntu")
    monkeypatch.setenv("POLYGLOTIC_APT_WALL_SECONDS", "2")
    monkeypatch.setenv("APT_TEST_SLOW", "first")

    started = time.monotonic()
    run = subprocess.run(
        ["bash", str(SCRIPT), str(apt / "qt-libs")],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert run.returncode == 0
    assert time.monotonic() - started < 7
    calls = (apt / "apt-get-sources.log").read_text(encoding="utf-8")
    assert "https://mirror.example.org/ubuntu" in calls
    assert "http://archive.ubuntu.com/ubuntu" in calls
    assert "QT_QPA_PLATFORM=offscreen" in run.stdout


def test_both_mirrors_slow_fails_by_name_within_the_caps(
    apt: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (apt / "sources.list").write_text(
        "deb http://archive.ubuntu.com/ubuntu/ noble main\n", encoding="utf-8"
    )
    monkeypatch.setenv("POLYGLOTIC_APT_MIRROR", "https://mirror.example.org/ubuntu")
    monkeypatch.setenv("POLYGLOTIC_APT_WALL_SECONDS", "2")
    monkeypatch.setenv("APT_TEST_SLOW", "both")

    started = time.monotonic()
    run = subprocess.run(
        ["bash", str(SCRIPT), str(apt / "qt-libs")],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert run.returncode == 1
    assert time.monotonic() - started < 7
    assert (
        "Qt libraries: both mirrors failed within 2 s each "
        "(https://mirror.example.org/ubuntu, archive.ubuntu.com)"
    ) in run.stderr
