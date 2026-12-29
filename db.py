# -*- coding: utf-8 -*-
"""
db.py — база данных SQLite.

На этапе 1 в базе хранится только список файлов на хосте:
  id, имя, размер, хеш, кто отправил, когда, имя файла в хранилище.

Комнаты, пароли и участники появятся на этапе 2 — тогда добавим
таблицы rooms и users. Пока не усложняем.

SQLite — это один файл на диске, никакая отдельная программа
для базы не нужна. Работаем через стандартную библиотеку sqlite3.
"""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def _connect(db_path: Path) -> sqlite3.Connection:
    """Открывает соединение с базой. Создаёт папку, если её нет."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row  # строки можно читать по имени колонки
    conn.execute("PRAGMA journal_mode=WAL;")  # надёжнее при сбоях
    return conn


def init_db(db_path: Path) -> None:
    """Создаёт таблицы, если их ещё нет. Можно вызывать при каждом запуске."""
    conn = _connect(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS files (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                name         TEXT NOT NULL,          -- исходное имя файла
                storage_name TEXT NOT NULL UNIQUE,   -- имя файла в папке хранилища
                size         INTEGER NOT NULL,       -- размер в байтах
                sha256       TEXT NOT NULL,          -- хеш для проверки целостности
                sender       TEXT NOT NULL DEFAULT '', -- имя отправителя
                created_at   TEXT NOT NULL           -- дата/время в ISO-формате
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def add_file(db_path: Path, name: str, storage_name: str, size: int,
             sha256: str, sender: str) -> int:
    """Добавляет запись о файле. Возвращает id файла."""
    created_at = datetime.now(timezone.utc).isoformat()
    conn = _connect(db_path)
    try:
        cur = conn.execute(
            "INSERT INTO files (name, storage_name, size, sha256, sender, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (name, storage_name, size, sha256, sender, created_at),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def list_files(db_path: Path) -> list[dict]:
    """Все файлы, новые сверху."""
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT id, name, storage_name, size, sha256, sender, created_at "
            "FROM files ORDER BY id DESC"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_file(db_path: Path, file_id: int) -> dict | None:
    """Один файл по id или None, если такого нет."""
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT id, name, storage_name, size, sha256, sender, created_at "
            "FROM files WHERE id = ?",
            (file_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def delete_file_record(db_path: Path, file_id: int) -> bool:
    """Удаляет запись о файле (сам файл на диске удаляет сервер)."""
    conn = _connect(db_path)
    try:
        cur = conn.execute("DELETE FROM files WHERE id = ?", (file_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()
