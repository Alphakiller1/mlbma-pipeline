"""Sharp-money ledger: collect, grade, report (pipeline/sharp).

    python scripts/sharp_ledger.py collect --root <data dir>
    python scripts/sharp_ledger.py grade   --root <data dir>
    python scripts/sharp_ledger.py report  --root <data dir>
    python scripts/sharp_ledger.py all     --root <data dir>

The data dir is the ``sharp-ledger`` branch's checkout in CI
(.github/workflows/sharp-ledger.yml), never master.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipeline.sharp import gate, ledger  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("collect", "grade", "report", "all"))
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    args.root.mkdir(parents=True, exist_ok=True)
    if args.command in ("collect", "all"):
        print("collect", json.dumps(ledger.collect(args.root)), flush=True)
    if args.command in ("grade", "all"):
        print("grade", json.dumps(ledger.grade(args.root)), flush=True)
    if args.command in ("report", "all"):
        print("report", json.dumps(gate.run(args.root)), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
