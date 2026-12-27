"""Sandbox entrypoint (Python 3.13, stdlib only).

Copies PREDICTED.json next to this file (or /bot/PREDICTED.json) to
/output/PREDICTED.json, byte for byte. Nothing else is scored.
"""

from __future__ import annotations

import shutil
from pathlib import Path


def main() -> int:
    here = Path(__file__).resolve().parent
    candidates = [here / "PREDICTED.json", Path("/bot/PREDICTED.json")]
    src = next((p for p in candidates if p.is_file()), None)
    if src is None:
        raise SystemExit("PREDICTED.json not found")
    out = Path("/output/PREDICTED.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
