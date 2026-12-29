# -*- coding: utf-8 -*-
"""
main.py — точка входа программы LocalSender.

На этапе 1 это консольная программа (окно появится на этапе 3).
Она умеет:
  - работать хостом:  python main.py --mode host --host 127.0.0.1 --port 8000
  - работать участником: python main.py --mode participant --host 127.0.0.1 --port 8000 ...

Участник в консоли:
  --list                       показать список файлов на хосте
  --send путь_к_файлу          отправить файл (можно несколько раз)
  --download-all               скачать все файлы в папку получения
  --receive-dir папка          куда сохранять (по умолчанию received)

Примеры для проверки на одном ПК (два окна):
  Окно 1 (хост):      python main.py --mode host --host 127.0.0.1 --port 8000 --data-dir ./host_data
  Окно 2 (участник):  python main.py --mode participant --host 127.0.0.1 --port 8000 --receive-dir ./participant_received --list
"""

import argparse
import sys
from pathlib import Path

import utils
from client import LocalSenderClient
from config import get_app_data_dir, get_default_db_path, get_default_receive_dir, get_default_storage_dir


def run_host(args) -> int:
    import uvicorn
    from server import create_app

    data_dir = Path(args.data_dir) if args.data_dir else get_app_data_dir()
    storage_dir = get_default_storage_dir(data_dir)
    db_path = get_default_db_path(data_dir)

    print("=" * 60)
    print("LocalSender — ХОСТ (сервер)")
    print(f"  Адрес:     {args.host}:{args.port}")
    print(f"  Данные:    {data_dir}")
    print(f"  Хранилище: {storage_dir}")
    print("  Остановка: Ctrl+C")
    print("=" * 60)

    app = create_app(storage_dir, db_path)
    uvicorn.run(app, host=args.host, port=args.port)
    return 0


def run_participant(args) -> int:
    base_url = f"http://{args.host}:{args.port}"
    client = LocalSenderClient(base_url)

    print(f"Подключаюсь к хосту {base_url} ...")
    try:
        h = client.health()
        print(f"  OK: {h.get('message', h)}")
    except Exception as e:
        print(f"  НЕТ СВЯЗИ с хостом: {e}")
        print("  Проверьте: запущен ли хост? Правильный ли адрес и порт?")
        print("  На этапе 1 повторные попытки каждые несколько секунд появятся позже (этап 5).")
        return 1

    receive_dir = Path(args.receive_dir) if args.receive_dir else get_default_receive_dir(get_app_data_dir())
    receive_dir.mkdir(parents=True, exist_ok=True)

    # --- Отправка файлов ---
    if args.send:
        for p in args.send:
            path = Path(p)
            print(f"\nОтправляю: {path.name} ({utils.format_size(path.stat().st_size) if path.exists() else '?'})")
            try:
                info = client.upload_file(path, sender=args.name)
                print(f"  Готово! id={info['id']}, хеш={info['sha256'][:12]}...")
            except Exception as e:
                print(f"  ОШИБКА отправки: {e}")
                return 1

    # --- Список файлов ---
    if args.list or args.download_all:
        try:
            files = client.list_files()
        except Exception as e:
            print(f"ОШИБКА получения списка: {e}")
            return 1

        if not files:
            print("\nНа хосте пока нет файлов.")
        else:
            print(f"\nФайлы на хосте ({len(files)}):")
            for f in files:
                who = f" от {f['sender']}" if f.get("sender") else ""
                print(f"  id={f['id']}  {f['name']}  {utils.format_size(f['size'])}{who}")

        # --- Скачивание всех ---
        if args.download_all:
            print(f"\nСкачиваю в: {receive_dir}")
            for f in files:
                print(f"  Скачиваю: {f['name']} ...", end=" ")
                try:
                    saved = client.download_file(
                        file_id=f["id"],
                        receive_dir=receive_dir,
                        expected_name=f["name"],
                        expected_size=f["size"],
                        expected_sha256=f["sha256"],
                    )
                    print(f"OK -> {saved.name}")
                except Exception as e:
                    print(f"ОШИБКА: {e}")
                    return 1
            print("\nВсе файлы скачаны и проверены.")

    if not args.send and not args.list and not args.download_all:
        print("\nНичего не указано. Используйте --list, --send файл или --download-all")
        print("Пример: python main.py --mode participant --host 127.0.0.1 --port 8000 --list")

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="LocalSender")
    parser.add_argument("--mode", choices=["host", "participant"], default="participant",
                        help="host — быть сервером, participant — подключаться к хосту")
    parser.add_argument("--host", default="127.0.0.1",
                        help="Адрес хоста (для participant) или адрес прослушки (для host)")
    parser.add_argument("--port", type=int, default=8000, help="Порт")
    parser.add_argument("--data-dir", default="", help="Папка данных хоста (для проверки на одном ПК)")
    parser.add_argument("--receive-dir", default="", help="Папка получения файлов (для participant)")
    parser.add_argument("--name", default="Участник", help="Ваше имя (отправитель)")
    parser.add_argument("--list", action="store_true", help="Показать список файлов")
    parser.add_argument("--send", nargs="*", default=[], help="Файлы для отправки")
    parser.add_argument("--download-all", action="store_true", help="Скачать все файлы с хоста")
    args = parser.parse_args()

    if args.mode == "host":
        return run_host(args)
    return run_participant(args)


if __name__ == "__main__":
    sys.exit(main())
