# -*- coding: utf-8 -*-
"""
client.py — клиент LocalSender. Работает на ПК участника (и на хосте тоже).

Что умеет на этапе 1:
  - проверить связь с хостом (health)
  - отправить файл на хост (upload_file)
  - получить список файлов (list_files)
  - скачать файл в папку получения (download_file)

Правила:
  - файл появляется в папке получения ТОЛЬКО после полной загрузки
    и проверки хеша SHA-256; до этого он лежит как *.part и не виден;
  - если хеш не совпал — файл удаляется, ошибка показывается пользователю;
  - одинаковые имена не перезаписываются, а переименовываются;
  - перед скачиванием проверяем свободное место;
  - скачанные файлы НИКОГДА не открываем и не запускаем автоматически.
"""

import hashlib
from pathlib import Path

import httpx

import utils


class LocalSenderClient:
    def __init__(self, base_url: str, timeout: float = 30.0):
        """
        base_url — адрес хоста, например "http://127.0.0.1:8000"
        или "http://26.10.20.30:8000" (IP Radmin VPN хоста).
        """
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    # ------------------------------------------------------------------
    def health(self) -> dict:
        """Проверка связи. Если хост недоступен — бросит исключение."""
        r = httpx.get(f"{self.base_url}/api/health", timeout=5)
        r.raise_for_status()
        return r.json()

    # ------------------------------------------------------------------
    def upload_file(self, file_path: Path, sender: str = "") -> dict:
        """
        Отправляет файл на хост. Возвращает информацию о файле с сервера.
        Файл читается по частям на стороне httpx, в память целиком не грузится.
        """
        file_path = Path(file_path)
        if not file_path.is_file():
            raise FileNotFoundError(f"Файл не найден: {file_path}")

        # Имя для отправки — только имя, без пути
        filename = utils.safe_filename(file_path.name)

        with open(file_path, "rb") as f:
            files = {"file": (filename, f, "application/octet-stream")}
            data = {"sender": sender}
            r = httpx.post(
                f"{self.base_url}/api/files/upload",
                files=files,
                data=data,
                timeout=self.timeout,
            )
        r.raise_for_status()
        return r.json()

    # ------------------------------------------------------------------
    def list_files(self) -> list[dict]:
        r = httpx.get(f"{self.base_url}/api/files", timeout=self.timeout)
        r.raise_for_status()
        return r.json().get("files", [])

    # ------------------------------------------------------------------
    def download_file(self, file_id: int, receive_dir: Path,
                      expected_name: str = "", expected_size: int = 0,
                      expected_sha256: str = "") -> Path:
        """
        Скачивает файл в receive_dir.

        Возвращает путь к сохранённому файлу.
        Если что-то пошло не так (обрыв, хеш не совпал) — бросает исключение,
        а временный файл удаляет. В папке получения полуфабриката не остаётся.
        """
        receive_dir = Path(receive_dir)
        receive_dir.mkdir(parents=True, exist_ok=True)

        # Проверка свободного места, если размер известен
        if expected_size:
            utils.check_free_space(receive_dir, expected_size)

        # Имя файла: берём от сервера, но очищаем от путей
        if not expected_name:
            expected_name = f"file_{file_id}"
        safe_name = utils.safe_filename(expected_name)

        tmp_path = receive_dir / f".download-{safe_name}.part"
        if tmp_path.exists():
            tmp_path.unlink()

        hasher = hashlib.sha256()
        size = 0
        try:
            with httpx.stream(
                "GET",
                f"{self.base_url}/api/files/{file_id}/download",
                timeout=self.timeout,
            ) as response:
                response.raise_for_status()
                with open(tmp_path, "wb") as out:
                    for chunk in response.iter_bytes(chunk_size=1024 * 1024):
                        if chunk:
                            size += len(chunk)
                            hasher.update(chunk)
                            out.write(chunk)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

        # Проверка размера и хеша
        if expected_size and size != expected_size:
            tmp_path.unlink(missing_ok=True)
            raise ValueError(
                f"Размер не совпал: ожидалось {utils.format_size(expected_size)}, "
                f"получено {utils.format_size(size)}. Файл не сохранён."
            )
        if expected_sha256:
            actual = hasher.hexdigest()
            if actual != expected_sha256:
                tmp_path.unlink(missing_ok=True)
                raise ValueError(
                    "Хеш не совпал — файл повредился при передаче. Файл не сохранён."
                )

        # Всё хорошо — перемещаем в папку получения под уникальным именем
        final_path = utils.unique_path(receive_dir, safe_name)
        tmp_path.rename(final_path)
        return final_path
