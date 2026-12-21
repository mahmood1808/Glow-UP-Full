"""Prepare the iPhone app's resources (run by the GitHub workflow on a Mac, needs internet).

  ios/GlowUp/Engine/pyodide/     Python for WebAssembly + numpy, pandas, sqlite3, hashlib, markupsafe
  ios/GlowUp/Engine/wheels/      Flask and its pure-Python dependencies
  ios/GlowUp/Engine/glowup_app.zip   the GlowUp code (same files as the Android build) + glowup_ios.py
  ios/GlowUp/Engine/manifest.json    what engine.js loads
  ios/GlowUp/Site/static/        CSS, JS and photos, served straight from the app

Usage: python tools/ios_bundle.py [--pyodide 0.29.3]
"""
import argparse
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE = ROOT / "ios" / "GlowUp" / "Engine"
SITE = ROOT / "ios" / "GlowUp" / "Site"
NEED = ["numpy", "pandas", "sqlite3", "hashlib", "markupsafe"]
WHEELS = ["flask==3.0.3", "werkzeug==3.0.6", "jinja2==3.1.4", "itsdangerous==2.2.0", "click==8.1.7", "blinker==1.8.2"]
SKIP_PARTS = {"__pycache__", "tools", "data_sources", "tests"}
SKIP_SUFFIX = {".pyc", ".pkl", ".joblib", ".ipynb"}


def norm(name):
    return name.lower().replace("_", "-")


def pyodide(version):
    out = ENGINE / "pyodide"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    url = f"https://github.com/pyodide/pyodide/releases/download/{version}/pyodide-{version}.tar.bz2"
    with tempfile.TemporaryDirectory() as tmp:
        tar = Path(tmp) / "pyodide.tar.bz2"
        print("download", url, flush=True)
        urllib.request.urlretrieve(url, tar)
        with tarfile.open(tar) as t:
            t.extractall(tmp)
        src = Path(tmp) / "pyodide"
        lock = json.loads((src / "pyodide-lock.json").read_text())
        packages = {norm(k): v for k, v in lock["packages"].items()}
        package_files = {v["file_name"] for v in packages.values()}
        want, todo = set(), [norm(n) for n in NEED]
        while todo:
            name = todo.pop()
            if name in want:
                continue
            if name not in packages:
                sys.exit(f"Pyodide {version} has no package {name!r}")
            want.add(name)
            todo += [norm(d) for d in packages[name].get("depends", [])]
        for f in src.iterdir():
            if f.is_file() and (f.name not in package_files or any(packages[n]["file_name"] == f.name for n in want)):
                if f.suffix in (".map",) or f.name.endswith(".d.ts") or f.name.endswith(".html"):
                    continue
                shutil.copy2(f, out / f.name)
    print("pyodide packages:", sorted(want))
    return sorted(want)


def wheels():
    out = ENGINE / "wheels"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    subprocess.check_call([sys.executable, "-m", "pip", "download", "--no-deps", "--only-binary=:all:",
                           "--python-version", "3.12", "--platform", "any", "-d", str(out), *WHEELS])
    return sorted(p.name for p in out.glob("*.whl"))


def app_zip():
    target = ENGINE / "glowup_app.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for f in (ROOT / "app").rglob("*"):
            rel = f.relative_to(ROOT)
            if f.is_file() and not (SKIP_PARTS & set(rel.parts)) and f.suffix not in SKIP_SUFFIX:
                z.write(f, rel.as_posix())
        z.write(ENGINE / "glowup_ios.py", "glowup_ios.py")
    print("app zip", round(target.stat().st_size / 1e6, 1), "MB")
    return target.name


def static():
    out = SITE / "static"
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(ROOT / "app" / "static", out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pyodide", default="0.29.3")
    a = ap.parse_args()
    manifest = {"pyodide": a.pyodide, "pyodide_packages": pyodide(a.pyodide), "wheels": wheels(),
                "app_zip": app_zip()}
    (ENGINE / "manifest.json").write_text(json.dumps(manifest, indent=1))
    static()
    print(json.dumps(manifest, indent=1))


if __name__ == "__main__":
    main()
