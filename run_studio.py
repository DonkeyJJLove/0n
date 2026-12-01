"""0!n · Polyhedral Studio — local launcher.

Run this file in PyCharm or: python run_studio.py

Credits: 0!n · Polyhedral Studio (project attribution only).
"""
from contextlib import closing
import errno
from http.client import HTTPConnection, HTTPException
import json
from pathlib import Path
import sys
import time
import webbrowser

ROOT = Path(__file__).resolve().parent
PORT = 18765
sys.path.insert(0, str(ROOT / "src"))


def same_studio(root, port):
    """Match only Studio's normal local project and its default database."""
    def read_json(path):
        with closing(HTTPConnection("127.0.0.1", port, timeout=1.5)) as client:
            client.request("GET", path)
            with client.getresponse() as response:
                if (response.status != 200 or
                        response.headers.get_content_type() != "application/json" or
                        not response.getheader("Server", "").startswith("LION-Studio/")):
                    return {}
                limit = 2 * 1024 * 1024
                data = response.read(limit + 1)
                if len(data) > limit:
                    return {}
                value = json.loads(data)
                return value if isinstance(value, dict) else {}

    try:
        health = read_json("/api/health")
        if health.get("ok") is not True or health.get("mode") != "LOCAL_DESIGN":
            return False
        workspace = read_json("/api/registry/workspace")
        return (workspace.get("schema") == "lion.studio-workspace/v1"
                and isinstance(workspace.get("root"), str)
                and Path(workspace["root"]) == root
                and isinstance(workspace.get("database"), str)
                and Path(workspace["database"]) == root / "workspace" / "studio.sqlite3")
    except (OSError, HTTPException, ValueError, RecursionError):
        return False


def launch(args):
    from lion_studio.server import main

    if args or not same_studio(ROOT, PORT):
        try:
            return main(["--port", str(PORT), *args])
        except SystemExit as error:
            # Another launcher may have acquired the port after our first GET.
            cause = error.__context__
            if (args or not isinstance(cause, OSError)
                    or (cause.errno != errno.EADDRINUSE and getattr(cause, "winerror", None) != 10048)
                    or not same_studio(ROOT, PORT)):
                raise
    url = f"http://127.0.0.1:{PORT}/"
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    print(f"Studio jest już uruchomione. {url}", flush=True)
    try:
        opened = webbrowser.open(url)
    except (OSError, webbrowser.Error):
        opened = False
    if not opened:
        print(f"Otwórz adres w przeglądarce: {url}", flush=True)


if __name__ == "__main__":
    start = time.monotonic()
    try:
        launch(sys.argv[1:])
    except KeyboardInterrupt:
        elapsed = time.monotonic() - start
        print(f"duration_seconds={elapsed:.6f} outcome=INTERRUPTED")
        raise
    except SystemExit as e:
        elapsed = time.monotonic() - start
        outcome = "SUCCESS" if e.code in (None, 0) else "FAILED"
        print(f"duration_seconds={elapsed:.6f} outcome={outcome}")
        raise
    except Exception:
        elapsed = time.monotonic() - start
        print(f"duration_seconds={elapsed:.6f} outcome=FAILED")
        raise
    else:
        elapsed = time.monotonic() - start
        print(f"duration_seconds={elapsed:.6f} outcome=SUCCESS")
