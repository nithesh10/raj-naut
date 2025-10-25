from __future__ import annotations

import argparse
from pathlib import Path
import sys

# Allow running from project root
ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.append(str(SRC))

from reports.interactive_report import generate_interactive_report  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate interactive report for a run directory")
    parser.add_argument("--run-dir", required=True, help="Path to run directory (contains bars.csv, positions.csv, equity_curve.csv)")
    parser.add_argument("--title", default="Interactive Report", help="Title for the report")
    args = parser.parse_args()

    run_dir = Path(args.run_dir)
    if not run_dir.exists():
        raise SystemExit(f"Run directory not found: {run_dir}")

    out = generate_interactive_report(run_dir=run_dir, title=args.title)
    print(out)


if __name__ == "__main__":
    main()


