"""Run mutation plants alone and print reproducible Markdown receipts.

The configuration is a TOML file containing one ``[[plant]]`` table per
mutation.  This tool deliberately uses only the Python standard library so the
same file can be copied unchanged between Polyglotic repositories.
"""

from __future__ import annotations

import argparse
import os
import re
import shlex
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

DEFAULT_TIMEOUT_SECONDS = 600
MIN_TIMEOUT_SECONDS = 60
MAX_TIMEOUT_SECONDS = 1800
RED_LINE_LIMIT = 200


@dataclass(frozen=True)
class Plant:
    """One source mutation and the tests expected to detect it."""

    name: str
    file: str
    find: str
    replace: str
    tests: tuple[str, ...]


@dataclass(frozen=True)
class Receipt:
    """The evidence collected for one plant."""

    plant: str
    file: str
    command: str
    exit_code: str
    first_red_line: str
    verdict: str


def _timeout_from_environment() -> int:
    raw = os.environ.get("PLANT_TIMEOUT_SECONDS")
    if raw is None:
        return DEFAULT_TIMEOUT_SECONDS
    try:
        timeout = int(raw)
    except ValueError as error:
        raise ValueError("PLANT_TIMEOUT_SECONDS must be an integer") from error
    if not MIN_TIMEOUT_SECONDS <= timeout <= MAX_TIMEOUT_SECONDS:
        raise ValueError(
            f"PLANT_TIMEOUT_SECONDS must be in "
            f"[{MIN_TIMEOUT_SECONDS}, {MAX_TIMEOUT_SECONDS}]"
        )
    return timeout


def _positive_seconds(value: str) -> int:
    try:
        seconds = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be an integer") from error
    if seconds <= 0 or seconds > MAX_TIMEOUT_SECONDS:
        raise argparse.ArgumentTypeError(
            f"must be between 1 and {MAX_TIMEOUT_SECONDS} seconds"
        )
    return seconds


def _read_plants(config: Path) -> list[Plant]:
    data = tomllib.loads(config.read_text(encoding="utf-8"))
    tables = data.get("plant")
    if not isinstance(tables, list) or not tables:
        raise ValueError("configuration must contain at least one [[plant]] table")
    plants: list[Plant] = []
    for index, table in enumerate(tables, start=1):
        if not isinstance(table, dict):
            raise TypeError(f"plant {index} must be a table")
        required = ("name", "file", "find", "replace", "tests")
        missing = [key for key in required if key not in table]
        if missing:
            raise ValueError(f"plant {index} is missing {', '.join(missing)}")
        name, file, find, replace, tests = (table[key] for key in required)
        if not all(isinstance(value, str) for value in (name, file, find, replace)):
            raise ValueError(f"plant {index} text fields must be strings")
        if (
            not isinstance(tests, list)
            or not tests
            or not all(isinstance(node, str) and node for node in tests)
        ):
            raise ValueError(f"plant {index} tests must be a non-empty string list")
        plants.append(Plant(name, file, find, replace, tuple(tests)))
    return plants


def _pytest_command(nodes: Sequence[str]) -> list[str]:
    return [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-x",
        "-p",
        "no:cacheprovider",
        "--tb=line",
        *nodes,
    ]


def _run(command: list[str], timeout: int) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    # A new, empty prefix prevents each run from reading bytecode that predates
    # its source mutation, including unchecked-hash bytecode.
    with tempfile.TemporaryDirectory(prefix="plants-pycache-") as cache:
        environment["PYTHONPYCACHEPREFIX"] = cache
        return subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=environment,
            timeout=timeout,
        )


def _first_red_line(output: str) -> str:
    lines = output.splitlines()
    failure_line = re.compile(r"^.+:\d+(?::\d+)?: .+")
    for line in lines:
        if failure_line.match(line):
            return line[:RED_LINE_LIMIT]
    for prefix in ("E   ", "FAILED", "ERROR"):
        for line in lines:
            if line.startswith(prefix):
                return line[:RED_LINE_LIMIT]
    return "—"


def _diagnostic_line(output: str) -> str:
    red_line = _first_red_line(output)
    if red_line != "—":
        return red_line
    return next((line[:RED_LINE_LIMIT] for line in output.splitlines() if line), "—")


def _escape(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ")


def _table(receipts: Sequence[Receipt]) -> str:
    lines = [
        "| Plant | File | Command | Exit | First red line | Verdict |",
        "|---|---|---|---:|---|---|",
    ]
    for receipt in receipts:
        cells = (
            receipt.plant,
            receipt.file,
            receipt.command,
            receipt.exit_code,
            receipt.first_red_line,
            receipt.verdict,
        )
        lines.append("| " + " | ".join(_escape(cell) for cell in cells) + " |")
    return "\n".join(lines) + "\n"


def _write_output(text: str, output: Path | None) -> None:
    print(text, end="")
    if output is not None:
        output.write_text(text, encoding="utf-8")


def _plant_receipt(root: Path, plant: Plant, timeout: int) -> tuple[Receipt, bool]:
    command = _pytest_command(plant.tests)
    display_command = shlex.join(command)
    candidate = Path(plant.file)
    try:
        if candidate.is_absolute():
            raise ValueError
        path = (root / candidate).resolve()
        path.relative_to(root.resolve())
    except (OSError, ValueError):
        return Receipt(
            plant.name,
            plant.file,
            display_command,
            "error",
            "plant file must stay inside the checkout",
            "error",
        ), False
    try:
        original = path.read_bytes()
    except OSError as error:
        return Receipt(
            plant.name, plant.file, display_command, "error", str(error), "error"
        ), False
    find = plant.find.encode()
    count = original.count(find)
    if count != 1:
        message = f"find text occurs {count} times (expected exactly once)"
        return Receipt(
            plant.name, plant.file, display_command, "error", message, "error"
        ), False

    restore_ok = True
    try:
        path.write_bytes(original.replace(find, plant.replace.encode(), 1))
        try:
            result = _run(command, timeout)
        except subprocess.TimeoutExpired:
            receipt = Receipt(
                plant.name, plant.file, display_command, "timeout", "—", "timeout"
            )
        else:
            output = result.stdout + result.stderr
            if result.returncode == 0:
                verdict = "GREEN (plant missed)"
            elif result.returncode == 1:
                verdict = "red"
            else:
                verdict = "error"
            receipt = Receipt(
                plant.name,
                plant.file,
                display_command,
                str(result.returncode),
                _first_red_line(output)
                if verdict != "error"
                else _diagnostic_line(output),
                verdict,
            )
    except OSError as error:
        receipt = Receipt(
            plant.name, plant.file, display_command, "error", str(error), "error"
        )
    finally:
        try:
            path.write_bytes(original)
            restore_ok = path.read_bytes() == original
        except OSError:
            restore_ok = False
    if not restore_ok:
        receipt = Receipt(
            plant.name,
            plant.file,
            display_command,
            "error",
            "file did not restore byte for byte",
            "error",
        )
    return receipt, restore_ok


def main(argv: Sequence[str] | None = None) -> int:
    """Run the configured plants and return the receipt status."""

    try:
        environment_timeout = _timeout_from_environment()
    except ValueError as error:
        print(f"plants: error: {error}", file=sys.stderr)
        return 2
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument(
        "--timeout", type=_positive_seconds, default=environment_timeout
    )
    args = parser.parse_args(argv)
    try:
        plants = _read_plants(args.config)
    except (OSError, tomllib.TOMLDecodeError, TypeError, ValueError) as error:
        print(f"plants: error: {error}", file=sys.stderr)
        return 2

    root = Path.cwd()
    nodes = list(dict.fromkeys(node for plant in plants for node in plant.tests))
    control_command = _pytest_command(nodes)
    try:
        control = _run(control_command, args.timeout)
    except subprocess.TimeoutExpired:
        print("control timed out; no plants were applied")
        return 2
    if control.returncode != 0:
        print("control failed; no plants were applied")
        print(control.stdout + control.stderr, end="")
        return 2

    receipts: list[Receipt] = []
    restore_failed = False
    for plant in plants:
        receipt, restored = _plant_receipt(root, plant, args.timeout)
        receipts.append(receipt)
        restore_failed |= not restored
    _write_output(_table(receipts), args.out)
    if restore_failed or any(row.verdict in {"error", "timeout"} for row in receipts):
        return 2
    if any(row.verdict == "GREEN (plant missed)" for row in receipts):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
