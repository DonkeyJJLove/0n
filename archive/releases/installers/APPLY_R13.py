"""Plan or apply the R13 RC1 delta to an existing complete R11/R12 Studio.

Use Python, not powershell.exe -File. No arguments makes a read-only plan.
Close Studio in PyCharm and its native broker before -Apply or rollback.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

import install_upgrade as installer

ROOT = Path(__file__).resolve().parent
# A direct script invocation also works from a source checkout.
_location = Path(__file__).resolve()
for _project in (_location.parent, _location.parents[0]):
    _source = _project / "src"
    if (_source / "lion_studio" / "deployment_bindings.py").is_file():
        if str(_source) not in sys.path:
            sys.path.insert(0, str(_source))
        break
from lion_studio.deployment_bindings import binding

OWNER_SID = binding("owner_sid")


def check_runtime_stopped(target):
    """Observe only. Never terminate a process or alter protection settings."""
    target = Path(target).absolute()
    if os.name == "nt":
        script = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$root = [IO.Path]::GetFullPath($env:LION_R13_TARGET).TrimEnd('\')
$active = @(Get-CimInstance Win32_Process | Where-Object {
    $line = ([string]$_.CommandLine).Replace('\\','\')
    $executable = [string]$_.ExecutablePath
    ($line.IndexOf($root, [StringComparison]::OrdinalIgnoreCase) -ge 0 -or
     $executable.StartsWith($root + '\', [StringComparison]::OrdinalIgnoreCase)) -and
    ($line -match 'run_(?:studio|broker)\.py|-m\s+lion_studio\.(?:server|holomosaic)|lion-polyhedral-studio(?:\.exe)?|holomosaic_browser[\\/]main\.cjs|browser_bridge[\\/]launch_scoped_browser\.py')
} | ForEach-Object { @{ pid = [int]$_.ProcessId; name = [string]$_.Name } })
@{ owner_sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value; active = $active } | ConvertTo-Json -Compress -Depth 4
"""
        result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            env=dict(os.environ, LION_R13_TARGET=str(target)), text=True, encoding="utf-8", errors="replace",
            capture_output=True, timeout=30, check=False)
        if result.returncode:
            raise ValueError("Nie udało się sprawdzić procesów Studio; przerwano przed zapisem.")
        state = json.loads(result.stdout.lstrip("\ufeff"))
        if not OWNER_SID or state.get("owner_sid") != OWNER_SID:
            raise ValueError("Uruchom -Apply w skonfigurowanej sesji właściciela Windows, nie jako SYSTEM.")
        active = state.get("active", [])
        if not isinstance(active, list):
            raise ValueError("Nieprawidłowy wynik obserwacji procesów; przerwano przed zapisem.")
    else:
        active = []
        for entry in Path("/proc").iterdir():
            if not entry.name.isdecimal() or int(entry.name) == os.getpid():
                continue
            try:
                line = (entry / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", errors="replace")
                name = (entry / "comm").read_text().strip()
            except (PermissionError, FileNotFoundError, ProcessLookupError):
                continue
            if str(target) in line and any(part in line for part in
                    ("run_studio.py", "run_broker.py", "-m lion_studio.server", "-m lion_studio.holomosaic",
                     "lion-polyhedral-studio", "holomosaic_browser/main.cjs", "launch_scoped_browser.py")):
                active.append({"pid": int(entry.name), "name": name})
    if active:
        details = ", ".join(f"{item['pid']} ({item['name']})" for item in active)
        raise ValueError("Studio lub broker tego projektu nadal działa. Procesy: " + details +
            ". W PyCharm zatrzymaj run_studio.py przyciskiem Stop i zamknij natywne okno brokera. "
            "Samo zamknięcie karty przeglądarki nie zatrzymuje backendu. Niczego nie zainstalowano.")


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-Target", "--target", default=installer.DEFAULT_TARGET)
    parser.add_argument("-Apply", "--apply", action="store_true")
    parser.add_argument("-RollbackBackup", "--rollback", type=Path)
    args = parser.parse_args(argv)
    try:
        target = Path(args.target).absolute()
        if args.rollback:
            backup = args.rollback.absolute()
            journal = json.loads((backup / "restore.json").read_text(encoding="utf-8"))
            if target.resolve() != Path(journal["target"]).resolve():
                raise ValueError("Kopia nie należy do projektu wskazanego w -Target.")
            if args.apply:
                check_runtime_stopped(target)
            result = installer.rollback(backup, apply=args.apply)
        else:
            # Validate before process probing; PLAN never starts services or writes.
            manifest = json.loads((ROOT / "UPGRADE_MANIFEST.json").read_text(encoding="utf-8"))
            installer.validate_requirements(target, manifest)
            if args.apply:
                check_runtime_stopped(target)
            result = installer.install(target, apply=args.apply)
            if args.apply:
                print("R13 RC1 gotowy do testów. Uruchom run_studio.py w PyCharm i odśwież UI przez Ctrl+F5.")
        return result
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        print("PRZERWANO: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    result = main()
    raise SystemExit(result if isinstance(result, int) else 0)
