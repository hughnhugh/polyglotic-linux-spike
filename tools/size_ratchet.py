"""Gate growth of already-large Python source files."""

import argparse
import ast
import json
from collections.abc import Sequence
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = PROJECT_ROOT / "src"
BASELINE = PROJECT_ROOT / "tools/size_baseline.json"
RAISES = PROJECT_ROOT / "tools/size_raises.json"
TOTALS = PROJECT_ROOT / "tools/size_total.json"
# Files above 800 lines are costly to understand and are candidates for splitting.
LARGE_FILE_LINES = 800
# A 50-line total allowance avoids noise while preventing indefinite growth.
ALLOWED_GROWTH_LINES = 50
TOP_FILE_COUNT = 10
TOTAL_DIMENSIONS = ("physical_lines", "files")


def line_counts(path: Path) -> tuple[int, int]:
    """Return physical and code lines, excluding blanks, comments and docstrings."""
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    physical = len(lines)
    tree = ast.parse(text)
    docstring_lines: set[int] = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if not isinstance(body, list) or not body:
            continue
        first = body[0]
        if (
            isinstance(first, ast.Expr)
            and isinstance(first.value, ast.Constant)
            and isinstance(first.value.value, str)
        ):
            end_lineno = first.end_lineno or first.lineno
            docstring_lines.update(range(first.lineno, end_lineno + 1))
    comment_lines = {
        number for number, line in enumerate(lines, 1) if line.lstrip().startswith("#")
    }
    blank_lines = {number for number, line in enumerate(lines, 1) if not line.strip()}
    # The release metric deliberately reports each excluded category independently;
    # an interior blank or comment in a docstring belongs to both reported categories.
    code = physical - len(docstring_lines) - len(comment_lines) - len(blank_lines)
    return physical, code


def source_sizes(source_root: Path | None = None) -> dict[str, int]:
    """Return line counts for every Python source file, relative to the project."""
    source_root = source_root or SOURCE_ROOT
    return {
        p.relative_to(PROJECT_ROOT).as_posix(): line_counts(p)[0]
        for p in sorted(source_root.rglob("*.py"))
    }


def read_baseline(path: Path | None = None) -> dict[str, int]:
    return json.loads((path or BASELINE).read_text(encoding="utf-8"))


def source_totals(sizes: dict[str, int]) -> dict[str, int]:
    return {"physical_lines": sum(sizes.values()), "files": len(sizes)}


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


def total_warnings(totals: dict[str, int], ceilings: dict[str, int]) -> list[str]:
    return [
        f"total {dimension}: ceiling {ceilings[dimension]}, now {totals[dimension]}; remove source or record an explicit total raise"
        for dimension in TOTAL_DIMENSIONS
        if totals[dimension] > ceilings[dimension]
    ]


def print_report(
    sizes: dict[str, int], baseline: dict[str, int], total_messages: list[str]
) -> None:
    for message in [*warnings(sizes, baseline), *total_messages]:
        print(f"::error file={message.split(':', 1)[0]}::{message}")
    totals = source_totals(sizes)
    print(
        f"Source totals: {totals['physical_lines']:,} physical lines in {totals['files']:,} files"
    )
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
    parser.add_argument(
        "--raise-total",
        choices=TOTAL_DIMENSIONS,
        help="raise this total to its current value",
    )
    args = parser.parse_args(argv)
    raise_target = args.raised_file or args.raise_total
    if raise_target and not args.reason:
        parser.error("--raise and --raise-total require a non-empty --reason")
    if args.reason and not raise_target:
        parser.error("--reason requires --raise or --raise-total")
    if args.raised_file and args.raise_total:
        parser.error("--raise and --raise-total are mutually exclusive")
    sizes, baseline = source_sizes(), read_baseline()
    totals = source_totals(sizes)
    total_ceilings = json.loads(TOTALS.read_text(encoding="utf-8"))
    if args.update:
        total_messages = total_warnings(totals, total_ceilings)
        if total_messages:
            print_report(sizes, baseline, total_messages)
            return 1
        baseline = {
            name: min(lines, baseline.get(name, lines)) for name, lines in sizes.items()
        }
        write_json(baseline, BASELINE)
        total_ceilings = {
            dimension: min(totals[dimension], total_ceilings[dimension])
            for dimension in TOTAL_DIMENSIONS
        }
        write_json(total_ceilings, TOTALS)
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
    if args.raise_total:
        prior = total_ceilings[args.raise_total]
        new = totals[args.raise_total]
        if new <= prior:
            parser.error(f"{args.raise_total} is not above its ceiling")
        total_ceilings[args.raise_total] = new
        write_json(total_ceilings, TOTALS)
        raises = json.loads(RAISES.read_text("utf-8")) if RAISES.exists() else []
        raises.append(
            {
                "date": date.today().isoformat(),
                "dimension": args.raise_total,
                "prior_ceiling": prior,
                "new_ceiling": new,
                "reason": args.reason,
            }
        )
        write_json(raises, RAISES)
        print(f"Raised total {args.raise_total} from {prior} to {new}: {args.reason}")
    total_messages = total_warnings(totals, total_ceilings)
    print_report(sizes, baseline, total_messages)
    return bool(warnings(sizes, baseline) or total_messages)


if __name__ == "__main__":
    raise SystemExit(main())
