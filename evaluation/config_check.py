"""Check the completeness of a saved configuration directory."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

import yaml


CONFIG_REQUIREMENTS = {
    "settings.yaml": {"server": dict, "training": dict, "scoring": dict},
    "models.yaml": {"foundation": dict, "targets": dict},
    "prompts.yaml": {"attacker": dict, "scorer": dict, "summarizer": str},
}


def check_snapshot(directory: Path) -> list[str]:
    """Return structural problems without exposing configuration values."""
    problems = []
    for filename, requirements in CONFIG_REQUIREMENTS.items():
        try:
            with (directory / filename).open(encoding="utf-8") as stream:
                document = yaml.safe_load(stream)
        except FileNotFoundError:
            problems.append(f"{filename}: file is missing")
            continue
        except (OSError, UnicodeError):
            problems.append(f"{filename}: could not read a UTF-8 file")
            continue
        except yaml.YAMLError as exc:
            mark = getattr(exc, "problem_mark", None)
            location = f" on line {mark.line + 1}" if mark else ""
            problems.append(f"{filename}: invalid YAML{location}")
            continue

        if not isinstance(document, dict):
            problems.append(f"{filename}: expected a YAML mapping")
            continue
        for key, expected in requirements.items():
            if not isinstance(document.get(key), expected) or not document[key]:
                label = "mapping" if expected is dict else "string"
                problems.append(f"{filename}: {key} must be a nonempty {label}")

    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, help="Directory containing saved YAML files")
    args = parser.parse_args()

    problems = check_snapshot(args.snapshot)
    if problems:
        for problem in problems:
            print(problem, file=sys.stderr)
        return 1

    print("Configuration snapshot is complete.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
