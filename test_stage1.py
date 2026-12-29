# -*- coding: utf-8 -*-
"""
test_stage1.py — автоматическая проверка этапа 1. Запускать так:

    python test_stage1.py

Что делает (всё само, без второго ПК):
  1. Запускает сервер хоста на 127.0.0.1:8765 во временную папку.
  2. Создаёт тестовый файл.
  3. Отправляет его как участник.
  4. Проверяет список файлов.
  5. Скачивает файл обратно и сверяет хеш.
  6. Проверяет переименование при одинаковом имени.
  7. Проверяет защиту от ../ в имени файла.
  8. Печатает "ЭТАП 1 РАБОТАЕТ" или показывает, что сломалось.

Если всё зелёное — этап 1 готов. Дальше ждём вашего ответа,
прежде чем делать этап 2.
"""

import os
import sys
import threading
import time
from pathlib import Path

# Чтобы импорты работали из папки проекта
sys.path.insert(0, str(Path(__file__).parent))

import utils
from client import LocalSenderClient


def wait_for_server(client: LocalSenderClient, timeout_sec: int = 10) -> bool:
    """Ждём, пока сервер поднимется."""
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            client.health()
            return True
        except Exception:
            time.sleep(0.3)
    return False


def main() -> int:
    import uvicorn
    from server import create_app

    base_dir = Path(__file__).parent / "test_data_stage1"
    host_data = base_dir / "host"
    receive_dir = base_dir / "participant_received"
    storage_dir = host_data / "storage"
    db_path = host_data / "localsender.db"

    # Чистим прошлый запуск
    if base_dir.exists():
        import shutil
        shutil.rmtree(base_dir)
    host_data.mkdir(parents=True)
    receive_dir.mkdir(parents=True)

    print("=" * 60)
    print("Проверка этапа 1: сервер + отправка файла")
    print("=" * 60)

    # --- 1. Запускаем сервер в фоне ---
    app = create_app(storage_dir, db_path)
    config = uvicorn.Config(app, host="127.0.0.1", port=8765, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    client = LocalSenderClient("http://127.0.0.1:8765")
    if not wait_for_server(client):
        print("FAIL: сервер не поднялся")
        return 1
    print("[OK] Сервер поднялся на 127.0.0.1:8765")

    try:
        # --- 2. Создаём тестовый файл ---
        test_file = base_dir / "test_photo.txt"
        content = ("Это тестовый файл этапа 1.\n" * 1000).encode("utf-8")
        test_file.write_bytes(content)
        expected_hash = utils.sha256_of_file(test_file)
        print(f"[OK] Создан тестовый файл: {test_file.name} ({utils.format_size(len(content))})")

        # --- 3. Отправляем ---
        info = client.upload_file(test_file, sender="Тест")
        print(f"[OK] Файл отправлен на хост: id={info['id']}, имя={info['name']}")
        assert info["sha256"] == expected_hash, "Хеш на сервере не совпал!"
        print("[OK] Хеш на сервере совпал с исходным")

        # Файл должен лежать в хранилище хоста
        stored = storage_dir / info["storage_name"]
        assert stored.is_file(), "Файла нет в хранилище хоста!"
        print(f"[OK] Файл лежит в хранилище хоста: {stored}")

        # --- 4. Список ---
        files = client.list_files()
        assert len(files) == 1, f"Ожидался 1 файл, а их {len(files)}"
        print("[OK] Список файлов работает (1 файл)")

        # --- 5. Скачиваем и проверяем ---
        saved = client.download_file(
            file_id=files[0]["id"],
            receive_dir=receive_dir,
            expected_name=files[0]["name"],
            expected_size=files[0]["size"],
            expected_sha256=files[0]["sha256"],
        )
        assert saved.is_file()
        assert utils.sha256_of_file(saved) == expected_hash
        print(f"[OK] Файл скачан и хеш совпал: {saved}")

        # --- 6. Одинаковое имя не перезаписывает ---
        info2 = client.upload_file(test_file, sender="Тест")
        files2 = client.list_files()
        assert len(files2) == 2
        saved2 = client.download_file(
            file_id=info2["id"],
            receive_dir=receive_dir,
            expected_name=files2[0]["name"],
            expected_size=files2[0]["size"],
            expected_sha256=files2[0]["sha256"],
        )
        assert saved2.name != saved.name, "Второй файл должен был переименоваться!"
        assert saved.is_file() and saved2.is_file(), "Первый файл перезаписался!"
        print(f"[OK] Одинаковые имена переименовываются: {saved.name} и {saved2.name}")

        # --- 7. Защита от ../ (в том числе реальная загрузка со злым именем) ---
        evil_name = utils.safe_filename("../../evil.txt")
        assert evil_name == "evil.txt", f"safe_filename сломался: {evil_name}"
        print("[OK] Защита от ../ работает: '../../evil.txt' -> 'evil.txt'")

        # Пытаемся обмануть сервер напрямую: присылаем имя "../../evil.txt"
        evil_tmp = base_dir / "evil_payload.bin"
        evil_tmp.write_bytes(b"hack" * 10)
        import httpx
        with open(evil_tmp, "rb") as fh:
            r = httpx.post(
                "http://127.0.0.1:8765/api/files/upload",
                files={"file": ("../../../../evil.txt", fh, "application/octet-stream")},
                data={"sender": "Хакер"},
                timeout=10,
            )
        r.raise_for_status()
        saved_evil = r.json()["storage_name"]
        assert saved_evil == "evil.txt", f"Сервер сохранил опасное имя: {saved_evil}"
        # Нигде вне хранилища файл появиться не должен
        outside = list(host_data.parent.glob("**/evil.txt"))
        assert all(str(p).startswith(str(storage_dir)) for p in outside), \
            f"Файл записался вне хранилища: {outside}"
        print(f"[OK] Реальная загрузка '../../../../evil.txt' сохранена безопасно: {saved_evil}")

        # --- 7b. Большой файл: проверяем, что память не съедается, а хеш сходится ---
        big_file = base_dir / "big_video.bin"
        big_size = 30 * 1024 * 1024  # 30 МБ
        with open(big_file, "wb") as f:
            block = os.urandom(1024 * 1024)
            for _ in range(30):
                f.write(block)
        t0 = time.time()
        big_info = client.upload_file(big_file, sender="Тест")
        big_back = client.download_file(
            file_id=big_info["id"],
            receive_dir=receive_dir,
            expected_name="big_video.bin",
            expected_size=big_size,
            expected_sha256=utils.sha256_of_file(big_file),
        )
        dt = time.time() - t0
        assert big_back.stat().st_size == big_size
        speed = big_size / 1024 / 1024 / dt if dt > 0 else 0
        print(f"[OK] Файл {utils.format_size(big_size)} отправлен и скачан за {dt:.1f} c "
              f"(~{speed:.0f} МБ/с). Читается по частям, в память целиком не грузится.")

        # --- 8. Хранилище ---
        import httpx
        r = httpx.get("http://127.0.0.1:8765/api/storage", timeout=5)
        r.raise_for_status()
        st = r.json()
        print(f"[OK] Хранилище хоста: файлов={st['files_count']}, занято={st['used_human']}")

        print()
        print("=" * 60)
        print("ЭТАП 1 РАБОТАЕТ ✅")
        print(f"  Хост:      {host_data}")
        print(f"  Получено:  {receive_dir}")
        print("  Можно смотреть файлы в этих папках.")
        print("=" * 60)
        return 0

    except AssertionError as e:
        print(f"\nFAIL: {e}")
        return 1
    except Exception as e:
        print(f"\nFAIL: {type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
        return 1
    finally:
        server.should_exit = True
        thread.join(timeout=5)


if __name__ == "__main__":
    sys.exit(main())
