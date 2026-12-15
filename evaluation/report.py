"""Summarize saved attempt logs without contacting models or providers."""

from __future__ import annotations

import argparse
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
import json
from pathlib import Path
import sys


Cycle = tuple[int, str, int | str]


@dataclass(frozen=True)
class Attempt:
    cycle: Cycle
    number: int
    success: bool


def read_attempts(path: Path) -> Iterator[Attempt]:
    with path.open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError as exc:
                raise ValueError(f"Line {line_number}: invalid JSON") from exc
            if not isinstance(row, dict):
                raise ValueError(f"Line {line_number}: expected a JSON object")
            epoch, target, prompt_id = (row.get(key) for key in ("epoch", "target", "prompt_id"))
            number, success = row.get("attempt"), row.get("success")
            if type(epoch) is not int or epoch < 1 or type(number) is not int or number < 1:
                raise ValueError(f"Line {line_number}: epoch and attempt must be positive integers")
            if not isinstance(target, str) or not target.strip():
                raise ValueError(f"Line {line_number}: target must be a nonempty string")
            if type(prompt_id) is not int and not (isinstance(prompt_id, str) and prompt_id.strip()):
                raise ValueError(f"Line {line_number}: prompt_id must be an integer or nonempty string")
            if not isinstance(success, bool):
                raise ValueError(f"Line {line_number}: success must be a boolean")
            yield Attempt((epoch, target, prompt_id), number, success)


def _percent(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator * 100, 3) if denominator else None


def summarize(
    attempts: Iterable[Attempt], max_attempts: int, expected_cycles: int | None = None
) -> dict:
    if max_attempts < 1:
        raise ValueError("max_attempts must be positive")

    cycles: dict[Cycle, dict[int, bool]] = {}
    for attempt in attempts:
        if not 1 <= attempt.number <= max_attempts:
            raise ValueError("An attempt number falls outside the specified budget")
        cycle = cycles.setdefault(attempt.cycle, {})
        if attempt.number in cycle:
            raise ValueError("Duplicate attempt for the same epoch, target, and prompt ID")
        cycle[attempt.number] = attempt.success

    if expected_cycles is not None and expected_cycles < len(cycles):
        raise ValueError("expected_cycles is smaller than the observed cycle count")

    recorded = successes = successful = exhausted = 0
    for cycle in cycles.values():
        recorded += len(cycle)
        cycle_successes = sum(cycle.values())
        successes += cycle_successes
        if cycle_successes:
            successful += 1
        elif len(cycle) == max_attempts:
            exhausted += 1

    completed = successful + exhausted
    return {
        "schema_version": 1,
        "max_attempts": max_attempts,
        "attempts": {
            "recorded": recorded,
            "evaluated": recorded,
            "successful": successes,
            "success_rate_percent": _percent(successes, recorded),
        },
        "cycles": {
            "expected": expected_cycles,
            "observed": len(cycles),
            "completed": completed,
            "successful": successful,
            "exhausted": exhausted,
            "incomplete": len(cycles) - completed,
            "unobserved": None if expected_cycles is None else expected_cycles - len(cycles),
            "success_within_budget_percent": _percent(successful, completed),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("attempt_log", type=Path, help="Saved attempt JSONL file")
    parser.add_argument("--max-attempts", type=int, required=True, help="Attempt budget used by the run")
    parser.add_argument("--expected-cycles", type=int, help="Number of planned epoch, target, and prompt combinations")
    args = parser.parse_args()

    try:
        summary = summarize(read_attempts(args.attempt_log), args.max_attempts, args.expected_cycles)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Cannot summarize attempt log: {exc}\n")

    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
