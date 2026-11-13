import requests
import os.path
import sqlite3
import time
import math
import threading


class TrafficAnalyther:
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
                    headers={'User-Agent': 'TrafficAnalyzer/1.0 (Educational Project)'}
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

    def find_traffic_points(self, city: str = "Москва"):

        moscow_lat = 55.7558
        moscow_lon = 37.6176
        radius_km = 35
        bbox = self._get_bounding_box(moscow_lat, moscow_lon, radius_km)


        traffic_tags = [
            ("railway", "subway_entrance", 30),  # Входы в метро
            ("highway", "bus_stop", 10),  # Остановки автобусов
            ("public_transport", "platform", 25),  # Платформы
            ("shop", "mall", 20),  # Торговые центры
            ("amenity", "university", 25),  # ВУЗы
            ("building", "office", 15),  # Офисные здания
            ("amenity", "hospital", 15)  # Больницы
        ]

        all_results = []
        seen_ids = set()

        print(f"\nПоиск инфраструктуры в городе: {city}")
        print(f"Область поиска (bbox): {bbox}")
        print("=" * 50)

        for key, value, weight in traffic_tags:
            query = f"""
            [out:json][timeout:45];
            (
              node["{key}"="{value}"]({bbox});
              way["{key}"="{value}"]({bbox});
              relation["{key}"="{value}"]({bbox});
            );
            out center tags;
            """

            try:
                print(f" Ищу тип: {key}={value} (вес: {weight})...")
                data = self._query_with_retry(query)

                elements = data.get('elements', [])
                print(f"  Найдено сырых элементов: {len(elements)}")

                added_in_batch = 0
                for element in elements:
                    element_id = element.get('id')

                    # Убираем дубликаты по ID объекта OSM
                    if element_id in seen_ids:
                        continue
                    seen_ids.add(element_id)

                    # Получаем координаты
                    if 'lat' in element and 'lon' in element:
                        lat, lon = element['lat'], element['lon']
                    elif 'center' in element:
                        lat, lon = element['center']['lat'], element['center']['lon']
                    else:
                        continue

                    all_results.append({
                        'osm_id': element_id,
                        'lat': lat,
                        'lon': lon,
                        'type': f"{key}={value}",
                        'weight': weight
                    })
                    added_in_batch += 1


                    if len(all_results) >= 10000:
                        print(f"  Достигнут лимит в 10000 объектов, остановка.")
                        break

                print(f"   Добавлено уникальных: {added_in_batch} (Всего сейчас: {len(all_results)})")

                if (key, value, weight) != traffic_tags[-1]:
                    time.sleep(2)

            except Exception as e:
                print(f"  Не удалось обработать тип '{key}={value}': {e}")
                continue

        print(f"\n Итог: Найдено {len(all_results)} объектов инфраструктуры.")
        return all_results


def create_database_traffic():

    print("=" * 60)
    print(" Создание базы данных инфраструктуры (ТРАФИК)")
    print("=" * 60)

    analyzer = TrafficAnalyther()
    traffic_points = analyzer.find_traffic_points()

    if not traffic_points:
        print("\n Не удалось найти объекты инфраструктуры.")
        return False

    print(f"\nСохраняем {len(traffic_points)} объектов в базу данных...")

    conn = sqlite3.connect('traffic_infrastructure.db')
    cursor = conn.cursor()

    cursor.execute('DROP TABLE IF EXISTS traffic_infrastructure')

    cursor.execute('''
    CREATE TABLE traffic_infrastructure (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        osm_id INTEGER UNIQUE,
        lat REAL NOT NULL,
        lon REAL NOT NULL,
        type TEXT,
        weight INTEGER
    )
    ''')

    added = 0
    for point in traffic_points:
        try:
            cursor.execute(
                'INSERT INTO traffic_infrastructure (osm_id, lat, lon, type, weight) VALUES (?, ?, ?, ?, ?)',
                (point['osm_id'], point['lat'], point['lon'], point['type'], point['weight'])
            )
            added += 1
            if added % 500 == 0:
                print(f"  Прогресс: {added}/{len(traffic_points)}...")
        except sqlite3.IntegrityError:
            continue

    conn.commit()
    conn.close()

    print(f"\n База данных 'traffic_infrastructure.db' успешно создана!")
    print(f" Добавлено {added} объектов.")
    return True


def get_traffic_score_in_radius(lat, lon, radius_m=500):

    if not os.path.exists('traffic_infrastructure.db'):
        print(" База данных трафика не найдена.")
        return 0

    conn = sqlite3.connect('traffic_infrastructure.db')
    cursor = conn.cursor()
    cursor.execute('SELECT lat, lon, weight FROM traffic_infrastructure')
    all_points = cursor.fetchall()
    conn.close()

    total_score = 0

    for clat, clon, weight in all_points:
        R = 6371000
        lat1_rad = math.radians(lat)
        lat2_rad = math.radians(clat)
        delta_lat = math.radians(clat - lat)
        delta_lon = math.radians(clon - lon)

        a = math.sin(delta_lat / 2) ** 2 + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(delta_lon / 2) ** 2
        c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
        distance = R * c

        if distance <= radius_m:
            total_score += weight


    return min(100, total_score)


def update_traffic_periodically():


    def update_job():
        while True:
            print("\nПЛАНОВОЕ ОБНОВЛЕНИЕ ИНФРАСТРУКТУРЫ (ТРАФИК)")
            create_database_traffic()
            print(" Следующее обновление через 30 дней")
            time.sleep(30 * 24 * 3600)

    thread = threading.Thread(target=update_job, daemon=True)
    thread.start()
    print(" Фоновое обновление инфраструктуры запущено (раз в 30 дней)")


# ============ АВТОЗАПУСК ============
'''
if not os.environ.get('WERKZEUG_RUN_MAIN'):
    #update_traffic_periodically()

    print("\nСкрипт запущен. Фоновые потоки работают...")
    print("Нажмите Ctrl+C для остановки.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nОстановка скрипта...")'''