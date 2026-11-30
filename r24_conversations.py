"""Command-line entry point for the local Studio R24 ledger."""
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent / "src" / "lion_studio"))
    from r24_ledger.cli import main

    raise SystemExit(main())
