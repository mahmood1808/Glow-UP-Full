"""GlowUp configuration.

Values come from (highest priority first):
  1. real environment variables
  2. a `.env` file in the project root (KEY=VALUE lines, optional)
  3. the defaults below

The launcher (run.py) points GLOWUP_DATA at a folder OUTSIDE the project, so a new copy of
the project never touches the database. Running `flask` directly keeps data in ./instance.
"""
import os
import secrets
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # the project folder (contains run.py)
APP_DIR = Path(__file__).resolve().parent
VERSION = "1.0.0"


def _load_dotenv(path=ROOT / ".env"):
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()


def data_dir():
    path = Path(os.environ.get("GLOWUP_DATA") or ROOT / "instance")
    path.mkdir(parents=True, exist_ok=True)
    return path


def secret_key(folder):
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    key_file = folder / "secret_key"
    if not key_file.exists():
        key_file.write_text(secrets.token_hex(32))
    return key_file.read_text().strip()


class Config:
    def __init__(self):
        folder = data_dir()
        self.DATA_DIR = str(folder)
        self.DATABASE = os.environ.get("GLOWUP_DB") or str(folder / "glowup.db")
        self.SECRET_KEY = secret_key(folder)
        self.PERMANENT_SESSION_LIFETIME = timedelta(days=30)
        self.SESSION_COOKIE_SAMESITE = "Lax"
        self.SESSION_COOKIE_HTTPONLY = True
        self.MAX_CONTENT_LENGTH = 20 * 1024 * 1024
        self.JSON_AS_ASCII = False
        self.BACKUP_DAYS = int(os.environ.get("GLOWUP_BACKUP_DAYS", 7))
        self.VERSION = VERSION
        # optional features of the original projects
        self.ANDROID = bool(os.environ.get("GLOWUP_ANDROID"))
        # phone build: every request must carry the token the app set in the WebView (blocks other apps on
        # the phone from talking to the local server)
        self.APP_TOKEN = os.environ.get("GLOWUP_APP_TOKEN", "")
        self.STEPS_FILE = str(folder / "phone_steps.json")
        self.TESTING = False

    def as_dict(self):
        return {k: v for k, v in vars(self).items() if k.isupper()}
