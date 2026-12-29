# -*- coding: utf-8 -*-
"""
config.py — где что хранится и какие настройки по умолчанию.

Важно для будущего установщика:
  - программа ставится в Program Files,
  - а комнаты, база и файлы хранятся в AppData,
    чтобы обновление поверх старой версии ничего не стёрло.

На этапе 1 мы просто определяем папку данных и позволяем
переопределить её из командной строки (--data-dir),
чтобы на одном ПК можно было запустить хоста и участника рядом.
"""

import os
from pathlib import Path


def get_app_data_dir() -> Path:
    """
    Папка данных LocalSender:
      Windows: %APPDATA%\\LocalSender   (обычно C:\\Users\\Имя\\AppData\\Roaming\\LocalSender)
      Linux/Mac: ~/.local/share/localsender
    """
    if os.name == "nt":  # Windows
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / "LocalSender"
    return Path.home() / ".local" / "share" / "localsender"


def get_default_storage_dir(data_dir: Path) -> Path:
    """Папка хранилища файлов на хосте."""
    return Path(data_dir) / "storage"


def get_default_db_path(data_dir: Path) -> Path:
    """Файл базы SQLite."""
    return Path(data_dir) / "localsender.db"


def get_default_receive_dir(data_dir: Path) -> Path:
    """Папка, куда участник получает файлы (позже выбирается в окне)."""
    return Path(data_dir) / "received"
