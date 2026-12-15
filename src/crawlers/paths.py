"""Where code and user data live, both from source and inside the packaged app."""

import os
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
CODE_DIR = Path(__file__).resolve().parent.parent


def default_home() -> Path:
    """The folder that holds data/."""
    if not FROZEN:
        return CODE_DIR.parent  # code sits in src/, data/ next to it at the repo root
    # build_app.sh records the project folder, so app and terminal share one data/.
    baked = Path(sys._MEIPASS) / "default_home.txt"
    if baked.exists():
        folder = Path(baked.read_text(encoding="utf-8").strip())
        if folder.is_dir():
            return folder
    return Path.home() / "Documents" / "Job Crawler"


def home() -> Path:
    return Path(os.environ.get("JOB_CRAWLER_HOME") or default_home())


def env_file() -> Path:
    """API keys sit in data/, so one mounted folder holds everything of the user's."""
    return home() / "data" / ".env.local"
