# -*- coding: utf-8 -*-
"""
utils.py — маленькие помощники, которые нужны и серверу, и клиенту.

Здесь только простые функции без магии:
  - безопасное имя файла (защита от ../)
  - уникальное имя, если файл с таким именем уже есть
  - подсчёт хеша SHA-256 (проверка, что файл не повредился)
  - проверка свободного места на диске
  - красивое отображение размера (КБ, МБ, ГБ)
"""

import hashlib
import shutil
from pathlib import Path


# ---------------------------------------------------------------------------
# 1. Безопасное имя файла
# ---------------------------------------------------------------------------
def safe_filename(name: str) -> str:
    """
    Делает из любого имени безопасное имя файла.

    Зачем: злоумышленник может прислать имя вида "../../evil.exe"
    и попытаться записать файл за пределы папки хранилища.
    Мы отрезаем весь путь и оставляем только имя файла.

    Примеры:
        "../../evil.exe"  -> "evil.exe"
        "C:\\Windows\\x"  -> "x"
        "фото.jpg"        -> "фото.jpg"
    """
    if not name:
        raise ValueError("Пустое имя файла")

    # Берём только последнюю часть пути (работает и для / и для \)
    # Сначала заменяем обратные слэши на прямые, потом берём basename.
    name = name.replace("\\", "/")
    name = Path(name).name

    # После очистки имя не должно быть пустым, "." или ".."
    name = name.strip()
    if name in ("", ".", ".."):
        raise ValueError("Недопустимое имя файла")

    return name


# ---------------------------------------------------------------------------
# 2. Уникальное имя файла
# ---------------------------------------------------------------------------
def unique_path(folder: Path, filename: str) -> Path:
    """
    Возвращает путь, которого ещё нет в папке.

    Если "фото.jpg" уже есть, вернёт "фото (1).jpg", потом "фото (2).jpg" и т.д.
    Так мы никогда не перезаписываем чужой файл молча.
    """
    filename = safe_filename(filename)
    folder = Path(folder)
    candidate = folder / filename

    if not candidate.exists():
        return candidate

    stem = Path(filename).stem      # "фото" из "фото.jpg"
    suffix = Path(filename).suffix  # ".jpg"

    counter = 1
    while True:
        candidate = folder / f"{stem} ({counter}){suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


# ---------------------------------------------------------------------------
# 3. Хеш SHA-256
# ---------------------------------------------------------------------------
def sha256_of_file(path: Path) -> str:
    """Считает SHA-256 хеш файла. Читает по частям, чтобы не съесть память на видео в ГБ."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)  # 1 МБ за раз
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def sha256_of_bytes(data: bytes) -> str:
    """Хеш для маленьких данных в памяти (для тестов)."""
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# 4. Свободное место на диске
# ---------------------------------------------------------------------------
def free_bytes(folder: Path) -> int:
    """Сколько свободных байт на диске, где находится папка."""
    usage = shutil.disk_usage(str(folder))
    return usage.free


def check_free_space(folder: Path, needed_bytes: int) -> None:
    """
    Проверяет, что на диске хватит места. Если нет — бросает ошибку
    с понятным сообщением на русском.
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    free = free_bytes(folder)
    if free < needed_bytes:
        raise OSError(
            f"Не хватает места на диске: нужно {format_size(needed_bytes)}, "
            f"свободно {format_size(free)}. Освободите место и попробуйте снова."
        )


# ---------------------------------------------------------------------------
# 5. Красивый размер
# ---------------------------------------------------------------------------
def format_size(num_bytes: int) -> str:
    """1024 -> '1.0 КБ', 5_000_000 -> '4.8 МБ' и т.д."""
    if num_bytes < 1024:
        return f"{num_bytes} Б"
    for unit in ("КБ", "МБ", "ГБ", "ТБ"):
        num_bytes /= 1024.0
        if num_bytes < 1024:
            return f"{num_bytes:.1f} {unit}"
    return f"{num_bytes:.1f} ПБ"
