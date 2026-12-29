# -*- coding: utf-8 -*-
"""
server.py — сервер LocalSender на FastAPI. Работает на ПК хоста.

Что умеет на этапе 1:
  GET    /api/health                  — проверка, что сервер жив
  POST   /api/files/upload            — принять файл, сохранить в хранилище, записать в базу
  GET    /api/files                   — список файлов
  GET    /api/files/{id}/download     — скачать файл
  DELETE /api/files/{id}              — удалить файл из хранилища хоста
  GET    /api/storage                 — сколько места занимает хранилище

Правила безопасности и надёжности (уже на этапе 1):
  - файл сначала пишется во временный файл *.part,
    и только после полной загрузки и подсчёта хеша
    перемещается в хранилище — полуфабрикат никогда не виден участникам;
  - имя файла очищается от ../ и путей (см. utils.safe_filename);
  - одинаковые имена не перезаписываются, а переименовываются;
  - перед приёмом проверяем свободное место на диске;
  - сервер слушает ТОЛЬКО указанный адрес (по умолчанию 127.0.0.1 для проверки,
    на настоящем хосте укажите IP Radmin VPN, например 26.10.20.30).

Комнаты и пароли появятся на этапе 2 — тогда добавим проверку доступа.
"""

import argparse
import hashlib
import shutil
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

import db as database
import utils
from config import get_app_data_dir, get_default_db_path, get_default_storage_dir


def create_app(storage_dir: Path, db_path: Path) -> FastAPI:
    """Создаёт приложение FastAPI. Так удобнее тестировать и запускать два сервера рядом."""
    storage_dir = Path(storage_dir)
    storage_dir.mkdir(parents=True, exist_ok=True)
    database.init_db(db_path)

    app = FastAPI(title="LocalSender", version="0.1.0 (этап 1)")

    # ------------------------------------------------------------------
    @app.get("/api/health")
    def health():
        return {"status": "ok", "message": "LocalSender работает"}

    # ------------------------------------------------------------------
    @app.post("/api/files/upload")
    async def upload_file(file: UploadFile = File(...), sender: str = Form(default="")):
        # 1) Безопасное имя
        try:
            name = utils.safe_filename(file.filename or "")
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

        # 2) Проверка свободного места, если клиент прислал размер.
        #    Дополнительно место проверяется во время записи (см. цикл ниже).
        try:
            if file.size is not None:
                utils.check_free_space(storage_dir, file.size)
        except OSError as e:
            raise HTTPException(status_code=507, detail=str(e))

        # 3) Пишем во временный файл и считаем хеш по ходу.
        #    В имени временного файла — случайный кусочек, чтобы две
        #    одновременные загрузки одноимённого файла не мешали друг другу.
        tmp_path = storage_dir / f".upload-{uuid.uuid4().hex[:8]}-{name}.part"
        # Если такой временный файл уже есть (прерванная загрузка) — удалим
        if tmp_path.exists():
            tmp_path.unlink()

        hasher = hashlib.sha256()
        size = 0
        try:
            with open(tmp_path, "wb") as out:
                while True:
                    chunk = await file.read(1024 * 1024)  # 1 МБ
                    if not chunk:
                        break
                    size += len(chunk)
                    hasher.update(chunk)
                    out.write(chunk)
                    # Периодически проверяем, не закончилось ли место
                    if size % (10 * 1024 * 1024) == 0:
                        utils.check_free_space(storage_dir, 0)
        except OSError as e:
            tmp_path.unlink(missing_ok=True)
            raise HTTPException(status_code=507, detail=str(e))
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

        sha256 = hasher.hexdigest()

        # 4) Только теперь, когда файл полностью загружен и хеш посчитан,
        #    перемещаем его в хранилище под уникальным именем.
        final_path = utils.unique_path(storage_dir, name)
        shutil.move(str(tmp_path), str(final_path))

        # 5) Записываем в базу
        file_id = database.add_file(
            db_path=db_path,
            name=name,
            storage_name=final_path.name,
            size=size,
            sha256=sha256,
            sender=sender or "",
        )

        return {
            "id": file_id,
            "name": name,
            "storage_name": final_path.name,
            "size": size,
            "sha256": sha256,
            "sender": sender or "",
        }

    # ------------------------------------------------------------------
    @app.get("/api/files")
    def list_files():
        return {"files": database.list_files(db_path)}

    # ------------------------------------------------------------------
    @app.get("/api/files/{file_id}/download")
    def download_file(file_id: int):
        record = database.get_file(db_path, file_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Файл не найден")

        # storage_name из базы тоже очищаем — защита на случай подмены в базе
        try:
            storage_name = utils.safe_filename(record["storage_name"])
        except ValueError:
            raise HTTPException(status_code=400, detail="Некорректное имя файла в базе")

        path = storage_dir / storage_name
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Файл отсутствует в хранилище")

        return FileResponse(
            path=str(path),
            filename=record["name"],
            media_type="application/octet-stream",
        )

    # ------------------------------------------------------------------
    @app.delete("/api/files/{file_id}")
    def delete_file(file_id: int):
        record = database.get_file(db_path, file_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Файл не найден")
        try:
            storage_name = utils.safe_filename(record["storage_name"])
        except ValueError:
            raise HTTPException(status_code=400, detail="Некорректное имя файла в базе")
        path = storage_dir / storage_name
        if path.is_file():
            path.unlink()
        database.delete_file_record(db_path, file_id)
        return {"status": "deleted", "id": file_id}

    # ------------------------------------------------------------------
    @app.get("/api/storage")
    def storage_info():
        files = database.list_files(db_path)
        used = sum(f["size"] for f in files)
        try:
            free = utils.free_bytes(storage_dir)
        except OSError:
            free = 0
        return {
            "files_count": len(files),
            "used_bytes": used,
            "free_bytes": free,
            "used_human": utils.format_size(used),
            "free_human": utils.format_size(free),
        }

    return app


def main():
    parser = argparse.ArgumentParser(description="LocalSender — сервер (хост)")
    parser.add_argument("--host", default="127.0.0.1",
                        help="Адрес, на котором слушает сервер. "
                             "Для проверки: 127.0.0.1. На хосте: IP Radmin VPN, например 26.10.20.30")
    parser.add_argument("--port", type=int, default=8000, help="Порт сервера")
    parser.add_argument("--data-dir", default="",
                        help="Папка данных (база + хранилище). По умолчанию — AppData/LocalSender")
    args = parser.parse_args()

    data_dir = Path(args.data_dir) if args.data_dir else get_app_data_dir()
    storage_dir = get_default_storage_dir(data_dir)
    db_path = get_default_db_path(data_dir)

    print("=" * 60)
    print("LocalSender — сервер (хост)")
    print(f"  Адрес:    {args.host}:{args.port}")
    print(f"  Данные:   {data_dir}")
    print(f"  Хранилище:{storage_dir}")
    print(f"  База:     {db_path}")
    print("  Остановка: Ctrl+C")
    print("=" * 60)

    app = create_app(storage_dir, db_path)

    import uvicorn
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
