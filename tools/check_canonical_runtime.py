"""Observe the existing Node stack, or explicitly prepare known configurations."""
from pathlib import Path
import argparse
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from lion_studio.canonical_runtime import observe_existing_stack, prepare_existing_stack


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=ROOT / "workspace")
    parser.add_argument("--prepare", action="store_true", help="Plan recognized local configuration migration; no service or SaaS send")
    parser.add_argument("--apply", action="store_true", help="Apply the recognized configuration migration; requires --prepare")
    options = parser.parse_args(argv)
    if options.apply and not options.prepare:
        parser.error("--apply requires --prepare")
    preparation = prepare_existing_stack(options.workspace, ROOT, apply=options.apply) if options.prepare else None
    observation = observe_existing_stack(options.workspace, ROOT)
    print(json.dumps({"schema": "lion.canonical-runtime-check/v1", "preparation": preparation,
        "observation": observation, "services_started": False, "external_send_count": 0},
        ensure_ascii=False, indent=2))
    return 0 if observation["status"] == "READY" and (preparation is None or preparation["status"] not in {"BLOCKED", "PARTIAL_BLOCKED"}) else 2


if __name__ == "__main__":
    raise SystemExit(main())
