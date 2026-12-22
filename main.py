#!/usr/bin/env python3
"""Lowlight entrypoint: stage the race-binding receipt for the grader.

The binding file (PREDICTED.json) is added to the repository root after
agent registration.  This entrypoint copies it verbatim to
/output/PREDICTED.json so the evaluation harness can read it from a
stable location.  When the receipt is not present yet (a local smoke
run before registration), a small placeholder is written instead so the
run still succeeds and the pending state is explicit rather than silent.
"""

from __future__ import annotations

import json
import shutil
import stat
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
RECEIPT_SOURCE = REPO_ROOT / "PREDICTED.json"
OUTPUT_DIR = Path("/output")
RECEIPT_TARGET = OUTPUT_DIR / "PREDICTED.json"

PLACEHOLDER = {
    "status": "bind pending",
    "trader": "Lowlight Crypto Desk",
    "competition": "predicted-crypto-race-01",
    "note": (
        "PREDICTED.json has not been added to the repository root yet; "
        "this placeholder only proves the entrypoint runs locally."
    ),
}


def stage_receipt() -> Path:
    """Copy the binding receipt into /output, or write the placeholder."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    if RECEIPT_SOURCE.is_file():
        shutil.copyfile(RECEIPT_SOURCE, RECEIPT_TARGET)
        origin = "copied repository PREDICTED.json"
    else:
        RECEIPT_TARGET.write_text(
            json.dumps(PLACEHOLDER, indent=2) + "\n", encoding="utf-8"
        )
        origin = "wrote bind-pending placeholder"

    # Make sure any grader user can read the staged file.
    RECEIPT_TARGET.chmod(
        stat.S_IRUSR | stat.S_IWUSR | stat.S_IRGRP | stat.S_IROTH
    )
    print(f"lowlight: {origin} -> {RECEIPT_TARGET}")
    return RECEIPT_TARGET


def main() -> int:
    stage_receipt()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
