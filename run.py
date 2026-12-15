"""GlowUp launcher: prepare everything once, then start the app and open the browser.

    run.bat            (Windows, double-click)       ./run.sh   (macOS / Linux)
    options:  --demo        create the demo account (demo / demo12345)
              --reset-env   rebuild the Python environment from scratch
              --no-browser  do not open the browser
              --port N      use this port (default: first free one from 5000)

Where things live (outside the project folder, so a new ZIP never re-installs or deletes anything):
    Windows : %LOCALAPPDATA%\\GlowUp\\platform\\{venv, data}
    others  : ~/.glowup/platform/{venv, data}
    override: set GLOWUP_HOME to another folder.

Library check: the launcher compares requirements.txt with what is installed in the environment and
runs pip only when something is missing or has the wrong version (pip then installs only that).
"""
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MIN_PY, TESTED_MAX = (3, 10), (3, 13)
BASE = (Path(os.environ["LOCALAPPDATA"]) / "GlowUp" if os.environ.get("LOCALAPPDATA")
        else Path.home() / ".glowup")
HOME = Path(os.environ.get("GLOWUP_HOME") or BASE / "platform")
VENV, DATA = HOME / "venv", HOME / "data"
PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
REQS = ROOT / "requirements.txt"
STAMP = VENV / "glowup-installed.json"

CHECKER = r"""
import json, sys
from importlib import metadata
try:
    from packaging.requirements import Requirement
except ImportError:
    from pip._vendor.packaging.requirements import Requirement
bad = []
for line in open(sys.argv[1], encoding="utf-8"):
    line = line.split("#")[0].strip()
    if not line:
        continue
    req = Requirement(line)
    if req.marker and not req.marker.evaluate():
        continue
    try:
        have = metadata.version(req.name)
    except metadata.PackageNotFoundError:
        bad.append(f"{req.name} (missing)")
        continue
    if req.specifier and not req.specifier.contains(have, prereleases=True):
        bad.append(f"{req.name} {have} -> needs {req.specifier}")
print(json.dumps(bad))
"""


def say(text):
    print(f"[GlowUp] {text}", flush=True)


class SetupError(Exception):
    def __init__(self, message, hint=""):
        super().__init__(message)
        self.hint = hint


def run(cmd, **kw):
    return subprocess.run([str(c) for c in cmd], **kw)


def check_python():
    v = sys.version_info
    if v < MIN_PY:
        raise SetupError(f"Python {v.major}.{v.minor} is too old. GlowUp needs Python 3.10 or newer.",
                         "Install Python 3.12 from https://www.python.org/downloads/ and tick 'Add python.exe to PATH'.")
    if v[:2] > TESTED_MAX:
        say(f"Python {v.major}.{v.minor} is newer than the tested versions (3.10 - 3.13). Trying anyway...")
    say(f"Python {v.major}.{v.minor}.{v.micro} found.")


def venv_works():
    if not PYTHON.exists():
        return False
    return run([PYTHON, "-c", "import sys, pip; print(sys.version_info[:2])"], capture_output=True).returncode == 0


def prepare_venv(reset=False):
    if reset and VENV.exists():
        say("Removing the old environment (--reset-env)...")
        shutil.rmtree(VENV, ignore_errors=True)
    if venv_works():
        return
    say("Creating the Python environment (first time only)...")
    shutil.rmtree(VENV, ignore_errors=True)
    HOME.mkdir(parents=True, exist_ok=True)
    if run([sys.executable, "-m", "venv", VENV]).returncode or not venv_works():
        raise SetupError("Could not create the Python environment.",
                         "Reinstall Python from python.org (with 'pip' and 'venv' options), then run again.")


def missing_requirements():
    out = run([PYTHON, "-c", CHECKER, REQS], capture_output=True, text=True)
    if out.returncode:
        return ["(could not check: " + (out.stderr.strip().splitlines() or ["?"])[-1] + ")"]
    return json.loads(out.stdout or "[]")


def prepare_libraries():
    digest = hashlib.sha256(REQS.read_bytes()).hexdigest()
    stamp = json.loads(STAMP.read_text()) if STAMP.exists() else {}
    missing = missing_requirements()
    if not missing:
        if stamp.get("requirements") != digest:
            STAMP.write_text(json.dumps({"requirements": digest, "checked": time.ctime()}))
        say("Libraries are ready (nothing to install).")
        return
    say("Installing / updating only these libraries (needs internet):")
    for item in missing:
        print("           - " + item, flush=True)
    cmd = [PYTHON, "-m", "pip", "install", "--disable-pip-version-check", "--prefer-binary", "-r", REQS]
    if run(cmd).returncode:
        raise SetupError("Installing the libraries failed.",
                         "Check your internet connection and run again. If it keeps failing, run: run.bat --reset-env")
    still = missing_requirements()
    if still:
        raise SetupError("Some libraries are still missing: " + ", ".join(still),
                         "Run again with: run.bat --reset-env")
    STAMP.write_text(json.dumps({"requirements": digest, "checked": time.ctime()}))
    say("Libraries installed.")


def glowup_running(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/health", timeout=1.5) as r:
            return "nutrition" in json.loads(r.read().decode()).get("modules", [])
    except Exception:            # noqa: BLE001
        return False


def free_port(first=5000):
    for port in range(first, first + 50):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                if glowup_running(port):
                    return port, True
                continue
        try:
            with socket.socket() as s:
                s.bind(("127.0.0.1", port))
            return port, False
        except OSError:
            continue
    raise SetupError("No free port between 5000 and 5049.", "Close other programs that use these ports and try again.")


def env_for_app():
    return {**os.environ, "GLOWUP_DATA": str(DATA), "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}


def init_database():
    DATA.mkdir(parents=True, exist_ok=True)
    code = "import os; os.environ['GLOWUP_NO_WARM']='1'; from app import create_app; create_app(); print('ok')"
    out = run([PYTHON, "-c", code], cwd=ROOT, env=env_for_app(), capture_output=True, text=True)
    if out.returncode:
        print(out.stderr[-3000:], flush=True)
        raise SetupError("The database could not be prepared (see the error above).",
                         "If you edited files by hand, restore them from the ZIP. Your data folder is: " + str(DATA))
    say(f"Database ready. Your data is saved in: {DATA}")


def serve(port, open_browser):
    """Runs inside the environment's Python."""
    sys.path.insert(0, str(ROOT))
    from werkzeug.serving import make_server

    from app import create_app

    server = make_server("127.0.0.1", port, create_app(), threaded=True)
    link = f"http://127.0.0.1:{port}"
    print(f"\n    GlowUp is running:  {link}\n\n    Keep this window open while you use GlowUp. Press Ctrl+C to stop.\n", flush=True)
    if open_browser:
        threading.Timer(1.0, webbrowser.open, [link]).start()
    server.serve_forever()


def main(argv):
    check_python()
    if not REQS.exists():
        raise SetupError("requirements.txt is missing next to run.py.", "Extract the whole ZIP, then run again.")
    say(f"Environment folder: {VENV}")
    prepare_venv(reset="--reset-env" in argv)
    prepare_libraries()
    init_database()
    if "--demo" in argv:
        say("Creating the demo account...")
        if run([PYTHON, ROOT / "scripts" / "seed_demo.py"], cwd=ROOT, env=env_for_app()).returncode:
            raise SetupError("Creating the demo account failed (see above).")
    wanted = int(argv[argv.index("--port") + 1]) if "--port" in argv else 5000
    port, already = free_port(wanted)
    open_browser = "--no-browser" not in argv and not os.environ.get("GLOWUP_NO_BROWSER")
    if already:
        say(f"GlowUp is already running on port {port}. Opening it.")
        if open_browser:
            webbrowser.open(f"http://127.0.0.1:{port}")
        return 0
    cmd = [PYTHON, ROOT / "run.py", "--serve", str(port)] + (["--no-browser"] if not open_browser else [])
    try:
        return run(cmd, cwd=ROOT, env=env_for_app()).returncode
    except KeyboardInterrupt:
        say("Stopped.")
        return 0


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["--serve"]:
        try:
            serve(int(args[1]), "--no-browser" not in args)
        except KeyboardInterrupt:
            pass
        except OSError as e:
            print(f"[GlowUp] Could not start the server: {e}", flush=True)
            sys.exit(1)
        sys.exit(0)
    try:
        sys.exit(main(args))
    except SetupError as e:
        print("\n[GlowUp] PROBLEM: " + str(e), flush=True)
        if e.hint:
            print("[GlowUp] WHAT TO DO: " + e.hint, flush=True)
        sys.exit(1)
    except KeyboardInterrupt:
        say("Stopped.")
        sys.exit(0)
