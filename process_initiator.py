import time
import datetime
from competitors_finder import (
    create_database_catering,
    create_database_product_shop
)
from traffic_infr import create_database_traffic
import threading

import os


def is_file_outdated(filepath, max_days_old):
    if not os.path.exists(filepath):
        return True
    mtime = os.path.getmtime(filepath)
    last_update = datetime.datetime.fromtimestamp(mtime)
    age = datetime.datetime.now() - last_update
    return age.days >= max_days_old

def update_all_osm_data():
    print("СТАРТ ОБНОВЛЕНИЯ ВСЕХ БАЗ OSM")
    print("="*60)
    print("общепит.")
    try:
        create_database_catering()
    except Exception as e:
        print(f"Ошибка: {e}")

    print("Пауза 5 min")
    time.sleep(300)
    print("продуктовые")
    try:
        create_database_product_shop()
    except Exception as e:
        print(f"Ошибка: {e}")

    print("Пауза 5 min")
    time.sleep(300)
    print("инфраструктура")
    try:
        create_database_traffic()
    except Exception as e:
        print(f"Ошибка: {e}")

    print("=" * 60)
    print("ВСЕ БАЗЫ УСПЕШНО ОБНОВЛЕНЫ")
    print("=" * 60)


def start_osm_update_periodically():


    def update_job():
        while True:
            need_catering = is_file_outdated('competitors_catering.db', 16)
            need_shops = is_file_outdated('competitors_product_shops.db', 16)
            need_traffic = is_file_outdated('traffic_infrastructure.db', 16)

            if need_catering or need_shops or need_traffic:
                print("Есть устаревшие файлы. Запускаю обновление...")
                update_all_osm_data()
            else:
                print("Все файлы обновлялись недавно. skip:D.")
            print("Следующая проверка через 15 дней")
            time.sleep(15 * 24 * 3600)


    thread = threading.Thread(target=update_job, daemon=True)
    thread.start()

if not os.environ.get('WERKZEUG_RUN_MAIN'):
    start_osm_update_periodically()
