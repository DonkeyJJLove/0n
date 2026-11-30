"""The existing runtime supervisor is the only process/lifetime owner."""
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
from lion_studio.owned_local_model import main

if __name__ == '__main__':raise SystemExit(main())
