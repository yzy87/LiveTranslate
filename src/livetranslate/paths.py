"""程式資料夾位置：%LOCALAPPDATA%\\LiveTranslate（可用 LIVETRANSLATE_HOME 覆寫）。"""
import os
from pathlib import Path


def app_dir() -> Path:
    override = os.environ.get("LIVETRANSLATE_HOME")
    if override:
        d = Path(override)
    else:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        d = Path(base) / "LiveTranslate"
    d.mkdir(parents=True, exist_ok=True)
    return d


def models_dir() -> Path:
    d = app_dir() / "models"
    d.mkdir(parents=True, exist_ok=True)
    return d


def logs_dir() -> Path:
    d = app_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d
