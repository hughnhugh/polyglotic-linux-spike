"""`tools/public_copy_checks.py`'s plan and summary, on synthetic times: the
public copy's machines finish together, every test runs once, and the job
summary names the slowest files.  New tests for 1785 go here, not in
`test_public_copy_checks.py`."""

from collections import Counter
from pathlib import Path
from typing import Any

from tools import public_copy_checks as checks

BIG = 3
"""Where the long file sits: the slot that loaded one machine most (1.21x
the mean) when only files over a whole share were cut."""


def _suite(
    root: Path, big: float
) -> tuple[dict[str, float], dict[str, list[list[Any]]]]:
    """40 files of 10 s, but one of `big` seconds with 20 known tests."""
    times: dict[str, float] = {}
    nodes: dict[str, list[list[Any]]] = {}
    for index in range(40):
        name = f"tests/test_{index:02d}.py"
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text("x", encoding="utf-8")
        if index == BIG:
            times[name] = big
            nodes[name] = [[f"{name}::t{k:02d}", big / 20] for k in range(20)]
        else:
            times[name] = 10.0
    return times, nodes


def _plan(
    root: Path, big: float
) -> tuple[checks.Plan, dict[str, float], dict[str, Any]]:
    times, nodes = _suite(root, big)
    plan = checks.make_plan(
        root, checks.SHARDS * checks.PROCESSES, times, checks.PROCESSES, nodes
    )
    return plan, times, nodes


def _ran(arguments: list[str], nodes: dict[str, list[list[Any]]]) -> list[str]:
    """What one slice runs: a file's known tests less its deselected ones, or
    the file itself when its tests aren't known."""
    deselected = {
        arguments[i + 1] for i, arg in enumerate(arguments) if arg == "--deselect"
    }
    files = [
        arg
        for i, arg in enumerate(arguments)
        if arg != "--deselect" and (i == 0 or arguments[i - 1] != "--deselect")
    ]
    ran: list[str] = []
    for name in files:
        known = [nid for nid, _ in nodes.get(name, [])]
        ran += [nid for nid in known if nid not in deselected] if known else [name]
    return ran


def _seconds(arguments: list[str], times: dict[str, float], nodes: Any) -> float:
    known = {nid: seconds for tests in nodes.values() for nid, seconds in tests}
    return sum(known.get(item, times.get(item, 0.0)) for item in _ran(arguments, nodes))


def test_no_machine_gets_more_than_1_2_times_the_mean(tmp_path: Path) -> None:
    # 38 s is 0.8 of a share (428 s over 9 slices)
    plan, times, nodes = _plan(tmp_path, 38.0)
    assert len(plan.shards) == checks.SHARDS
    machines = [
        max(_seconds(arguments, times, nodes) for arguments in machine)
        for machine in plan.shards
    ]
    mean = sum(machines) / len(machines)
    assert max(machines) <= 1.2 * mean, machines


def test_every_test_runs_exactly_once_after_a_split(tmp_path: Path) -> None:
    # 60 s is over a whole share, so it is cut before and after 1785-10
    plan, times, nodes = _plan(tmp_path, 60.0)
    big = f"tests/test_{BIG:02d}.py"
    slices = [arguments for machine in plan.shards for arguments in machine]
    assert sum(big in arguments for arguments in slices) >= 2  # it was cut
    ran = Counter(item for arguments in slices for item in _ran(arguments, nodes))
    every = [nid for nid, _ in nodes[big]] + [name for name in times if name != big]
    assert sorted(ran) == sorted(every)
    assert set(ran.values()) == {1}
