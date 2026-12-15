"""Fingerprint saved inputs for an offline evaluation review."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

from evaluation.config_check import CONFIG_REQUIREMENTS, check_snapshot


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _model_revisions(entries: list[str]) -> dict[str, str]:
    revisions = {}
    for entry in entries:
        role, separator, revision = entry.partition("=")
        if not separator or not role.strip() or not revision.strip():
            raise ValueError("Model revisions must use ROLE=REVISION")
        role = role.strip()
        if role in revisions:
            raise ValueError("A model role was supplied more than once")
        revisions[role] = revision.strip()
    return revisions


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, help="Directory containing the saved YAML files")
    parser.add_argument("dataset", type=Path, help="Exact dataset file used by the run")
    parser.add_argument("--run-commit", required=True, help="Full Git commit recorded for the run")
    parser.add_argument("--seed", type=int, help="Seed recorded for the run")
    parser.add_argument("--model-revision", action="append", default=[], metavar="ROLE=REVISION")
    args = parser.parse_args()

    if not re.fullmatch(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", args.run_commit):
        parser.error("--run-commit must be a full Git object ID")

    try:
        revisions = _model_revisions(args.model_revision)
        problems = check_snapshot(args.snapshot)
        if problems:
            raise ValueError("\n".join(problems))
        manifest = {
            "schema_version": 1,
            "run_commit": args.run_commit.lower(),
            "seed": args.seed,
            "model_revisions": revisions,
            "dataset": {"filename": args.dataset.name, "sha256": _sha256(args.dataset)},
            "config_sha256": {name: _sha256(args.snapshot / name) for name in CONFIG_REQUIREMENTS},
        }
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Cannot create provenance manifest: {exc}\n")

    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
