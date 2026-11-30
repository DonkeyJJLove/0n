"""Control the Studio instance for this checkout through its local owner."""
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
    from lion_studio.studio_lifecycle import cli

    raise SystemExit(cli(sys.argv[1:]))
