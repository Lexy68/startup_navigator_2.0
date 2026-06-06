import requests
import os.path
import sqlite3
import time
import math
import threading

class CompetitorAnalyther:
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
                    headers={'User-Agent': 'CompetitorAnalyzer/2.0 (Educational Project)'}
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
        """Конвертирует радиус в ограничивающий прямоугольник (bbox)"""
        #преобразование градусов в километры примерно
        lat_offset = radius_km / 111.0
        lon_offset = radius_km / (111.0 * math.cos(math.radians(lat)))

        min_lat = lat - lat_offset
        max_lat = lat + lat_offset
        min_lon = lon - lon_offset
        max_lon = lon + lon_offset

        return f"{min_lat},{min_lon},{max_lat},{max_lon}"

    def find_cmp(self, bus_type: str, city: str = "Москва"):

        moscow_lat = 55.7558
        moscow_lon = 37.6176



        radius_km = 35
        bbox = self._get_bounding_box(moscow_lat, moscow_lon, radius_km)

        amen_map = {
            "кафе": ["cafe", "coffee_shop", "fast_food", "restaurant", "bar"],
        }

        amens = amen_map.get(bus_type, [bus_type])
        all_results = []
        seen_names = set()

        print(f"\nПоиск в городе: {city}")
        print(f"Область поиска (bbox): {bbox}")
        print("=" * 50)

        for amenity in amens:
            # Используем bbox вместо around, это работает быстрее и стабильнее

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

                    # Фильтруем безымянные и дубликаты
                    if not name or name in seen_names:
                        continue

                    # Получаем координаты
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

                    # Мягкий лимит, чтобы не перегружать память и БД
                    if len(all_results) >= 6000:
                        print(f"  Достигнут лимит в 6000 заведений, остановка.")
                        break

                print(f"   Добавлено уникальных: {added_in_batch} (Всего сейчас: {len(all_results)})")


                if amenity != amens[-1]:
                    time.sleep(3)

            except Exception as e:
                print(f"  Не удалось обработать тип '{amenity}': {e}")
                continue

        print(f"\n Итог: Найдено {len(all_results)}заведений в радиусе {radius_km}км от центра.")
        return all_results


def create_database():
    """Создание базы данных comp"""
    print("=" * 60)
    print(" Создание базы данных конкурентов")
    print("=" * 60)

    analyzer = CompetitorAnalyther()
    competitors = analyzer.find_cmp("кафе")

    if not competitors:
        print("\n Не удалось найти заведения.")
        print("Проверьте интернет или попробуйте другой сервер (см. код __init__).")
        return False

    print(f"\nСохраняем {len(competitors)} заведений в базу данных...")

    conn = sqlite3.connect('competitors.db')
    cursor = conn.cursor()

    # Удаляем старье
    cursor.execute('DROP TABLE IF EXISTS Competitors')


    cursor.execute('''
    CREATE TABLE Competitors (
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
                'INSERT INTO Competitors (name, lat, lon, type) VALUES (?, ?, ?, ?)',
                (comp['name'], comp['lat'], comp['lon'], comp.get('type', ''))
            )
            added += 1
            if added % 100 == 0:
                print(f"  Прогресс: {added}/{len(competitors)}...")
        except sqlite3.IntegrityError:
            # Пропускаем дубликаты
            continue

    conn.commit()
    conn.close()

    print(f"\n База данных 'competitors.db' успешно создана!")
    print(f" Добавлено {added} заведений.")
    return True


def get_all_competitors(limit=10):
    """Получение конкурентов из базы"""
    if not os.path.exists('competitors.db'):
        print(" База данных не найдена. Запустите создание.")
        return []

    conn = sqlite3.connect('competitors.db')
    cursor = conn.cursor()
    cursor.execute('SELECT name, lat, lon, type FROM Competitors LIMIT ?', (limit,))
    competitors = cursor.fetchall()
    conn.close()
    return competitors


if __name__ == "__main__":
    print(" Запуск анализатора конкурентов..")

    if create_database():
        print("\n" + "=" * 60)
        print(" ПРИМЕРЫ КОНКУРЕНТОВ (первые 10):")
        print("=" * 60)

        competitors = get_all_competitors(10)
        for i, (name, lat, lon, comp_type) in enumerate(competitors, 1):

            icon = "" if comp_type in ["cafe", "coffee_shop"] else "🍔" if comp_type == "fast_food" else "🍽️"
            print(f"{i}. {icon} {name}")
            print(f"    Координаты: {lat:.6f}, {lon:.6f}")
            print()


    else:
        print("\nНе удалось создать базу данных.")




def get_competitors_in_radius(lat, lon, radius_m=500):
    """
    Возвращает конкурентов в радиусе
    """
    import sqlite3
    import math

    conn = sqlite3.connect('competitors.db')
    cursor = conn.cursor()

    # Получаем всех конкурентов
    cursor.execute('SELECT name, lat, lon, type FROM Competitors')
    all_competitors = cursor.fetchall()
    conn.close()

    # Фильтруем по расстоянию
    competitors_in_radius = []
    for name, clat, clon, ctype in all_competitors:
        # Рассчитываем расстояние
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


def count_competitors_in_radius(lat, lon, radius_m=500):
    """Возвращает количество конкурентов в радиусе"""
    return len(get_competitors_in_radius(lat, lon, radius_m))


def update_competitors_periodically():
    """Обновляет базу конкурентов раз в 5 дней"""
    import time
    import threading

    def update_job():
        while True:
            print("\nПЛАНОВОЕ ОБНОВЛЕНИЕ КОНКУРЕНТОВ")
            create_database()
            print(" Следующее обновление через 5 дней")
            time.sleep(5 * 24 * 3600)

    thread = threading.Thread(target=update_job, daemon=True)
    thread.start()
    print(" Фоновое обновление конкурентов запущено (раз в 5 дней)")
# Автозапуск при импорте
import os

if not os.environ.get('WERKZEUG_RUN_MAIN'):
    update_competitors_periodically()