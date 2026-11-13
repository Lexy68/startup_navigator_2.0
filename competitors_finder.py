import requests
import os.path
import sqlite3
import time
import math
import threading



class CompetitorAnalytherCatering:


    def __init__(self):
        self.url = "https://overpass.kumi.systems/api/interpreter"
        self.session = requests.Session()
        self.session.timeout = 120

    def _query_with_retry(self, query, retries=3):
        for attempt in range(retries):
            try:
                print(f"  Попытка {attempt + 1}...")
                response = self.session.post(
                    self.url,
                    data={'data': query},
                    headers={'User-Agent': 'CompetitorAnalyzerCatering/2.0 (Educational Project)'}
                )

                if response.status_code == 504:
                    print(f"  Ошибка 504 Gateway Timeout. Повтор через {2 ** attempt} сек...")
                    time.sleep(2 ** attempt)
                    continue

                response.raise_for_status()
                return response.json()

            except requests.exceptions.Timeout:
                print(f"  Таймаут соединения. Повтор через {2 ** attempt} сек...")
                time.sleep(2 ** attempt)
            except requests.exceptions.RequestException as e:
                print(f"  Ошибка запроса: {e}")
                if attempt == retries - 1:
                    raise
                time.sleep(2 ** attempt)

        raise Exception("Не удалось выполнить запрос после нескольких попыток")

    def _get_bounding_box(self, lat, lon, radius_km):
        lat_offset = radius_km / 111.0
        lon_offset = radius_km / (111.0 * math.cos(math.radians(lat)))

        min_lat = lat - lat_offset
        max_lat = lat + lat_offset
        min_lon = lon - lon_offset
        max_lon = lon + lon_offset

        return f"{min_lat},{min_lon},{max_lat},{max_lon}"

    def find_cmp(self, bus_type: str = "кафе", city: str = "Москва"):
        moscow_lat = 55.7558
        moscow_lon = 37.6176
        radius_km = 35
        bbox = self._get_bounding_box(moscow_lat, moscow_lon, radius_km)

        amen_map = {
            "кафе": ["cafe", "fast_food", "restaurant", "bar"],
        }

        amens = amen_map.get(bus_type, [bus_type])
        all_results = []
        seen_names = set()

        print(f"\nПоиск в городе: {city}")
        print(f"Область поиска (bbox): {bbox}")
        print("=" * 50)

        for amenity in amens:
            query = f"""
            [out:json][timeout:45];
            (
              node["amenity"="{amenity}"]({bbox});
              way["amenity"="{amenity}"]({bbox});
              relation["amenity"="{amenity}"]({bbox});
            );
            out center;
            """

            try:
                print(f" Ищу тип: {amenity}...")
                data = self._query_with_retry(query)

                elements = data.get('elements', [])
                print(f"  Найдено сырых элементов: {len(elements)}")

                added_in_batch = 0
                for element in elements:
                    tags = element.get('tags', {})
                    name = tags.get('name', '')

                    if not name or name in seen_names:
                        continue

                    if 'lat' in element and 'lon' in element:
                        lat, lon = element['lat'], element['lon']
                    elif 'center' in element:
                        lat, lon = element['center']['lat'], element['center']['lon']
                    else:
                        continue

                    seen_names.add(name)
                    all_results.append({
                        'name': name,
                        'lat': lat,
                        'lon': lon,
                        'type': amenity
                    })
                    added_in_batch += 1

                    if len(all_results) >= 6000:
                        print(f"  Достигнут лимит в 6000 заведений, остановка.")
                        break

                print(f"   Добавлено уникальных: {added_in_batch} (Всего сейчас: {len(all_results)})")

                if amenity != amens[-1]:
                    time.sleep(3)

            except Exception as e:
                print(f"  Не удалось обработать тип '{amenity}': {e}")
                continue

        print(f"\n Итог: Найдено {len(all_results)} заведений в радиусе {radius_km}км от центра.")
        return all_results


def create_database_catering():
    """Создание базы данных конкурентов для общепита"""
    print("=" * 60)
    print(" Создание базы данных конкурентов (ОБЩЕПИТ)")
    print("=" * 60)

    analyzer = CompetitorAnalytherCatering()
    competitors = analyzer.find_cmp("кафе")

    if not competitors:
        print("\n Не удалось найти заведения.")
        return False

    print(f"\nСохраняем {len(competitors)} заведений в базу данных...")

    conn = sqlite3.connect('competitors_catering.db')
    cursor = conn.cursor()

    cursor.execute('DROP TABLE IF EXISTS competitors_catering')

    cursor.execute('''
    CREATE TABLE competitors_catering (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        lat REAL NOT NULL,
        lon REAL NOT NULL,
        type TEXT
    )
    ''')

    added = 0
    for comp in competitors:
        try:
            cursor.execute(
                'INSERT INTO competitors_catering (name, lat, lon, type) VALUES (?, ?, ?, ?)',
                (comp['name'], comp['lat'], comp['lon'], comp.get('type', ''))
            )
            added += 1
            if added % 100 == 0:
                print(f"  Прогресс: {added}/{len(competitors)}...")
        except sqlite3.IntegrityError:
            continue

    conn.commit()
    conn.close()

    print(f"\n База данных 'competitors_catering.db' успешно создана!")
    print(f" Добавлено {added} заведений.")
    return True


def get_all_competitors_catering(limit=10):
    """Получение конкурентов из базы общепита"""
    if not os.path.exists('competitors_catering.db'):
        print(" База данных не найдена. Запустите создание.")
        return []

    conn = sqlite3.connect('competitors_catering.db')
    cursor = conn.cursor()
    cursor.execute('SELECT name, lat, lon, type FROM competitors_catering LIMIT ?', (limit,))
    competitors = cursor.fetchall()
    conn.close()
    return competitors


def get_competitors_in_radius_catering(lat, lon, radius_m=500):
    """Возвращает конкурентов (общепит) в радиусе"""
    if not os.path.exists('competitors_catering.db'):
        return []

    conn = sqlite3.connect('competitors_catering.db')
    cursor = conn.cursor()
    cursor.execute('SELECT name, lat, lon, type FROM competitors_catering')
    all_competitors = cursor.fetchall()
    conn.close()

    competitors_in_radius = []
    for name, clat, clon, ctype in all_competitors:
        R = 6371000
        lat1_rad = math.radians(lat)
        lat2_rad = math.radians(clat)
        delta_lat = math.radians(clat - lat)
        delta_lon = math.radians(clon - lon)

        a = math.sin(delta_lat / 2) ** 2 + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(delta_lon / 2) ** 2
        c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
        distance = R * c

        if distance <= radius_m:
            competitors_in_radius.append({
                'name': name,
                'distance': round(distance),
                'type': ctype
            })

    return competitors_in_radius


def count_competitors_in_radius_catering(lat, lon, radius_m=500):
    """Возвращает количество конкурентов (общепит) в радиусе"""
    return len(get_competitors_in_radius_catering(lat, lon, radius_m))


def update_competitors_catering_periodically():
    """Обновляет базу конкурентов (общепит) раз в 5 дней"""

    def update_job():
        while True:
            print("\nПЛАНОВОЕ ОБНОВЛЕНИЕ КОНКУРЕНТОВ (ОБЩЕПИТ)")
            create_database_catering()
            print(" Следующее обновление через 5 дней")
            time.sleep(5 * 24 * 3600)

    thread = threading.Thread(target=update_job, daemon=True)
    thread.start()
    print(" Фоновое обновление конкурентов запущено (раз в 5 дней)")




class CompetitorAnalytherProductShop:

    def __init__(self):
        self.url = "https://overpass.private.coffee/api/interpreter"
        self.session = requests.Session()
        self.session.timeout = 120

    def _query_with_retry(self, query, retries=3):
        for attempt in range(retries):
            try:
                print(f"  Попытка {attempt + 1}...")
                response = self.session.post(
                    self.url,
                    data={'data': query},
                    headers={'User-Agent': 'CompetitorAnalyzerProductShop/2.0 (Educational Project)'}
                )

                if response.status_code == 504:
                    print(f"  Ошибка 504 Gateway Timeout. Повтор через {2 ** attempt} сек...")
                    time.sleep(2 ** attempt)
                    continue

                response.raise_for_status()
                return response.json()

            except requests.exceptions.Timeout:
                print(f"  Таймаут соединения. Повтор через {2 ** attempt} сек...")
                time.sleep(2 ** attempt)
            except requests.exceptions.RequestException as e:
                print(f"  Ошибка запроса: {e}")
                if attempt == retries - 1:
                    raise
                time.sleep(2 ** attempt)

        raise Exception("Не удалось выполнить запрос после нескольких попыток")

    def _get_bounding_box(self, lat, lon, radius_km):
        lat_offset = radius_km / 111.0
        lon_offset = radius_km / (111.0 * math.cos(math.radians(lat)))

        min_lat = lat - lat_offset
        max_lat = lat + lat_offset
        min_lon = lon - lon_offset
        max_lon = lon + lon_offset

        return f"{min_lat},{min_lon},{max_lat},{max_lon}"

    def find_cmp(self, bus_type: str = "продукты", city: str = "Москва"):
        moscow_lat = 55.7558
        moscow_lon = 37.6176
        radius_km = 35
        bbox = self._get_bounding_box(moscow_lat, moscow_lon, radius_km)

        amen_map = {
            "продукты": ["supermarket", "grocery", "convenience", "food store", "minimarket", "food hall"],
        }

        amens = amen_map.get(bus_type, [bus_type])
        all_results = []
        seen_names = set()

        print(f"\nПоиск в городе: {city}")
        print(f"Область поиска (bbox): {bbox}")
        print("=" * 50)

        for amenity in amens:
            query = f"""
            [out:json][timeout:45];
            (
              node["shop"="{amenity}"]({bbox});
              way["shop"="{amenity}"]({bbox});
              relation["shop"="{amenity}"]({bbox});
            );
            out center;
            """

            try:
                print(f" Ищу тип: {amenity}...")
                data = self._query_with_retry(query)

                elements = data.get('elements', [])
                print(f"  Найдено сырых элементов: {len(elements)}")

                added_in_batch = 0
                for element in elements:
                    tags = element.get('tags', {})
                    name = tags.get('name', '')

                    if not name or name in seen_names:
                        continue

                    if 'lat' in element and 'lon' in element:
                        lat, lon = element['lat'], element['lon']
                    elif 'center' in element:
                        lat, lon = element['center']['lat'], element['center']['lon']
                    else:
                        continue

                    seen_names.add(name)
                    all_results.append({
                        'name': name,
                        'lat': lat,
                        'lon': lon,
                        'type': amenity
                    })
                    added_in_batch += 1

                    if len(all_results) >= 6000:
                        print(f"  Достигнут лимит в 6000 магазинов, остановка.")
                        break

                print(f"   Добавлено уникальных: {added_in_batch} (Всего сейчас: {len(all_results)})")

                if amenity != amens[-1]:
                    time.sleep(3)

            except Exception as e:
                print(f"  Не удалось обработать тип '{amenity}': {e}")
                continue

        print(f"\n Итог: Найдено {len(all_results)} магазинов в радиусе {radius_km}км от центра.")
        return all_results


def create_database_product_shop():
    """Создание базы данных конкурентов для продуктовых магазинов"""
    print("=" * 60)
    print(" Создание базы данных конкурентов (ПРОДУКТОВЫЕ МАГАЗИНЫ)")
    print("=" * 60)

    analyzer = CompetitorAnalytherProductShop()
    competitors = analyzer.find_cmp("продукты")

    if not competitors:
        print("\n Не удалось найти магазины.")
        return False

    print(f"\nСохраняем {len(competitors)} магазинов в базу данных...")

    conn = sqlite3.connect('competitors_product_shops.db')
    cursor = conn.cursor()

    cursor.execute('DROP TABLE IF EXISTS competitors_product_shops')

    cursor.execute('''
    CREATE TABLE competitors_product_shops (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        lat REAL NOT NULL,
        lon REAL NOT NULL,
        type TEXT
    )
    ''')

    added = 0
    for comp in competitors:
        try:
            cursor.execute(
                'INSERT INTO competitors_product_shops (name, lat, lon, type) VALUES (?, ?, ?, ?)',
                (comp['name'], comp['lat'], comp['lon'], comp.get('type', ''))
            )
            added += 1
            if added % 100 == 0:
                print(f"  Прогресс: {added}/{len(competitors)}...")
        except sqlite3.IntegrityError:
            continue

    conn.commit()
    conn.close()

    print(f"\n База данных 'competitors_product_shops.db' успешно создана!")
    print(f" Добавлено {added} магазинов.")
    return True


def get_all_competitors_product_shop(limit=10):
    """Получение конкурентов из базы продуктовых магазинов"""
    if not os.path.exists('competitors_product_shops.db'):
        print(" База данных не найдена. Запустите создание.")
        return []

    conn = sqlite3.connect('competitors_product_shops.db')
    cursor = conn.cursor()
    cursor.execute('SELECT name, lat, lon, type FROM competitors_product_shops LIMIT ?', (limit,))
    competitors = cursor.fetchall()
    conn.close()
    return competitors


def get_competitors_in_radius_product_shop(lat, lon, radius_m=500):
    """Возвращает конкурентов (продуктовые магазины) в радиусе"""
    if not os.path.exists('competitors_product_shops.db'):
        return []

    conn = sqlite3.connect('competitors_product_shops.db')
    cursor = conn.cursor()
    cursor.execute('SELECT name, lat, lon, type FROM competitors_product_shops')
    all_competitors = cursor.fetchall()
    conn.close()

    competitors_in_radius = []
    for name, clat, clon, ctype in all_competitors:
        R = 6371000
        lat1_rad = math.radians(lat)
        lat2_rad = math.radians(clat)
        delta_lat = math.radians(clat - lat)
        delta_lon = math.radians(clon - lon)

        a = math.sin(delta_lat / 2) ** 2 + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(delta_lon / 2) ** 2
        c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
        distance = R * c

        if distance <= radius_m:
            competitors_in_radius.append({
                'name': name,
                'distance': round(distance),
                'type': ctype
            })

    return competitors_in_radius


def count_competitors_in_radius_product_shop(lat, lon, radius_m=500):
    """Возвращает количество конкурентов (продуктовые магазины) в радиусе"""
    return len(get_competitors_in_radius_product_shop(lat, lon, radius_m))


def update_competitors_product_shop_periodically():
    """Обновляет базу конкурентов (продуктовые магазины) раз в 5 дней"""

    def update_job():
        while True:
            print("\nПЛАНОВОЕ ОБНОВЛЕНИЕ КОНКУРЕНТОВ (ПРОДУКТОВЫЕ МАГАЗИНЫ)")
            create_database_product_shop()
            print(" Следующее обновление через 5 дней")
            time.sleep(5 * 24 * 3600)

    thread = threading.Thread(target=update_job, daemon=True)
    thread.start()
    print(" Фоновое обновление конкурентов (продуктовые магазины) запущено (раз в 5 дней)")


# ============ АВТОЗАПУСК ============
'''
if not os.environ.get('WERKZEUG_RUN_MAIN'):
    #update_competitors_catering_periodically()
    #update_competitors_product_shop_periodically()

    # ===== ВАЖНО: НЕ ДАЁМ СКРИПТУ ЗАВЕРШИТЬСЯ =====
    print("\nСкрипт запущен. Фоновые потоки работают...")
    print("Нажмите Ctrl+C для остановки.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nОстановка скрипта...")
'''