"""Gate growth of already-large Python source files."""

import argparse
import json
from collections.abc import Sequence
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = PROJECT_ROOT / "src"
BASELINE = PROJECT_ROOT / "tools/size_baseline.json"
RAISES = PROJECT_ROOT / "tools/size_raises.json"
# Files above 800 lines are costly to understand and are candidates for splitting.
LARGE_FILE_LINES = 800
# A 50-line total allowance avoids noise while preventing indefinite growth.
ALLOWED_GROWTH_LINES = 50
TOP_FILE_COUNT = 10


def source_sizes(source_root: Path | None = None) -> dict[str, int]:
    """Return line counts for every Python source file, relative to the project."""
    source_root = source_root or SOURCE_ROOT
    return {
        p.relative_to(PROJECT_ROOT).as_posix(): len(
            p.read_text(encoding="utf-8").splitlines()
        )
        for p in sorted(source_root.rglob("*.py"))
    }


def read_baseline(path: Path | None = None) -> dict[str, int]:
    return json.loads((path or BASELINE).read_text(encoding="utf-8"))


def write_json(value: object, path: Path) -> None:
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def warnings(sizes: dict[str, int], baseline: dict[str, int]) -> list[str]:
    messages = []
    for name, lines in sorted(sizes.items()):
        ceiling = baseline.get(name)
        if ceiling is None and lines > LARGE_FILE_LINES:
            messages.append(
                f"{name}: baseline missing, size now {lines}; move code out (see polyglotic-hq 763's SPLIT-PLAN), or record a raise"
            )
        elif (
            ceiling is not None
            and lines > LARGE_FILE_LINES
            and lines > ceiling + ALLOWED_GROWTH_LINES
        ):
            messages.append(
                f"{name}: baseline {ceiling}, size now {lines}; move code out (see polyglotic-hq 763's SPLIT-PLAN), or record a raise"
            )
    return messages


def print_report(sizes: dict[str, int], baseline: dict[str, int]) -> None:
    for message in warnings(sizes, baseline):
        print(f"::error file={message.split(':', 1)[0]}::{message}")
    print(f"Top {min(TOP_FILE_COUNT, len(sizes))} Python source files by size:")
    for name, lines in sorted(sizes.items(), key=lambda item: (-item[1], item[0]))[
        :TOP_FILE_COUNT
    ]:
        print(f"{lines:>6}  {name}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--update", action="store_true", help="lower ceilings to current sizes"
    )
    parser.add_argument(
        "--raise",
        dest="raised_file",
        metavar="FILE",
        help="raise FILE's ceiling to its current size",
    )
    parser.add_argument("--reason", help="reviewable reason for --raise")
    args = parser.parse_args(argv)
    if args.raised_file and not args.reason:
        parser.error("--raise requires a non-empty --reason")
    if args.reason and not args.raised_file:
        parser.error("--reason requires --raise")
    sizes, baseline = source_sizes(), read_baseline()
    if args.update:
        baseline = {
            name: min(lines, baseline.get(name, lines)) for name, lines in sizes.items()
        }
        write_json(baseline, BASELINE)
        print(
            f"Lowered {BASELINE.relative_to(PROJECT_ROOT)} where source files shrank."
        )
    if args.raised_file:
        if args.raised_file not in sizes:
            parser.error(f"unknown source file: {args.raised_file}")
        baseline[args.raised_file] = sizes[args.raised_file]
        write_json(baseline, BASELINE)
        raises = json.loads(RAISES.read_text("utf-8")) if RAISES.exists() else []
        raises.append(
            {
                "date": date.today().isoformat(),
                "file": args.raised_file,
                "new_ceiling": sizes[args.raised_file],
                "reason": args.reason,
            }
        )
        write_json(raises, RAISES)
        print(
            f"Raised {args.raised_file} to {sizes[args.raised_file]} lines: {args.reason}"
        )
    print_report(sizes, baseline)
    return bool(warnings(sizes, baseline))


if __name__ == "__main__":
    raise SystemExit(main())
