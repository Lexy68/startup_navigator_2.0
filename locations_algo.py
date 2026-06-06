import xml.etree.ElementTree as ET
import math
from typing import List, Dict, Any, Optional
import time
import json
import os
from datetime import datetime, timedelta
import threading
import competitors_finder
import requests


XML_URL = "https://static.sutochno.ru/doc/files/xml/yrl_searchapp.xml"
XML_FILE = 'sutochno_raw.xml'
CACHE_FILE = 'sutochno_cache.json'
CACHE_EXPIRY_DAYS = 7
UPDATE_INTERVAL_HOURS = 6
MAX_OBJECTS = 150000


properties_cache = []
last_update_time = None
update_lock = threading.Lock()
update_thread_started = False


def haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """ расстояние между двумя точками в м"""
    R = 6371000
    lat1_rad = math.radians(lat1)
    lat2_rad = math.radians(lat2)
    delta_lat = math.radians(lat2 - lat1)
    delta_lon = math.radians(lon2 - lon1)

    a = math.sin(delta_lat / 2) ** 2 + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(delta_lon / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c


def is_suitable_for_catering(prop: Dict[str, Any]) -> bool:

    area = prop.get('area', 0)
    if area < 30:
        return False

    property_type = prop.get('property_type', '').lower()
    suitable_types = ['коммерческое', 'нежилое', 'торговое', 'офисное']

    if property_type and property_type not in suitable_types:
        return False

    floor = prop.get('floor', 0)
    if floor > 3 and floor != 0:
        return False

    if prop.get('price', 0) <= 0:
        return False

    return True


def download_xml():


    print(f"Скачиваю XML...")

    try:
        # ВРЕМЕННЫЙ ФАЙЛ
        temp_file = XML_FILE + '.download'

        # Удаляем старый временный файл если есть
        if os.path.exists(temp_file):
            try:
                os.remove(temp_file)
            except:
                pass

        # СКАЧИВАЕМ ВО ВРЕМЕННЫЙ ФАЙЛ
        response = requests.get(XML_URL, stream=True, timeout=3600)
        response.raise_for_status()

        total_size = int(response.headers.get('content-length', 0))
        if total_size > 0:
            size_gb = total_size / (1024 ** 3)
            print(f" Размер: {size_gb:.2f} ГБ")

        with open(temp_file, 'wb') as f:
            downloaded = 0
            last_percent = 0
            start_time = time.time()

            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    f.write(chunk)
                    downloaded += len(chunk)

                    if total_size > 0:
                        percent = (downloaded / total_size) * 100

                        if int(percent) > last_percent:
                            last_percent = int(percent)
                            if last_percent % 10 == 0:
                                elapsed = time.time() - start_time
                                if elapsed > 0:
                                    speed_mb = downloaded / (1024 * 1024) / elapsed
                                    remaining = (total_size - downloaded) / (
                                                1024 * 1024) / speed_mb if speed_mb > 0 else 0
                                    print(
                                        f" Прогресс: {percent:.1f}% | Скорость: {speed_mb:.1f} МБ/с | Осталось: {remaining / 60:.1f} мин")

        elapsed_total = time.time() - start_time
        print(f" XML скачан во временный файл за {elapsed_total / 60:.1f} минут")

        # ПРОВЕРЯЕМ РАЗМЕР
        file_size = os.path.getsize(temp_file) / (1024 ** 3)
        if file_size < 1.0:
            print(f" Файл слишком маленький ({file_size:.2f} ГБ)")
            os.remove(temp_file)
            return False

        # УДАЛЯЕМ СТАРЫЙ XML
        for attempt in range(5):
            try:
                if os.path.exists(XML_FILE):
                    os.remove(XML_FILE)
                    print(f" Старый XML удален")
                break
            except Exception as e:
                if attempt < 4:
                    print(f"Не могу удалить старый XML, попытка {attempt + 1}/5...")
                    time.sleep(2)
                else:
                    print(f" Не удалось удалить старый XML: {e}")
                    os.remove(temp_file)
                    return False

        # ПЕРЕИМЕНОВЫВАЕМ ВРЕМЕННЫЙ В ОСНОВНОЙ
        os.rename(temp_file, XML_FILE)
        print(f"Новый XML сохранен ({file_size:.2f} ГБ)")

        return True

    except Exception as e:
        print(f" Ошибка скачивания: {e}")
        return False


def parse_offer_element(elem) -> Optional[Dict[str, Any]]:
    """
    Парсит один offer элемент
    """
    prop = {}

    # ID
    prop['id'] = elem.get('internal-id', '')

    # Убираем пространство имен из тегов
    def get_text(tag_name):
        for child in elem:
            clean_tag = child.tag.split('}')[-1]
            if clean_tag == tag_name and child.text:
                return child.text.strip()
        return None

    # Тип и категория
    prop['type'] = get_text('type') or 'аренда'
    prop['property_type'] = get_text('property-type') or 'жилая'
    prop['category'] = get_text('category') or 'flat'

    # Ищем location
    location = None
    for child in elem:
        clean_tag = child.tag.split('}')[-1]
        if clean_tag == 'location':
            location = child
            break

    if location is not None:
        # координаты из loc
        lat, lng = None, None
        addr = None
        city = None
        region = None

        for sub in location:
            clean_sub = sub.tag.split('}')[-1]
            if clean_sub == 'latitude' and sub.text:
                try:
                    lat = float(sub.text)
                except:
                    pass
            elif clean_sub == 'longitude' and sub.text:
                try:
                    lng = float(sub.text)
                except:
                    pass
            elif clean_sub == 'address' and sub.text:
                addr = sub.text.strip()
            elif clean_sub == 'locality-name' and sub.text:
                city = sub.text.strip()
            elif clean_sub == 'region' and sub.text:
                region = sub.text.strip()

        if lat is not None and lng is not None:
            prop['latitude'] = lat
            prop['longitude'] = lng
            if addr:
                prop['address'] = addr
            if city:
                prop['city'] = city
            if region:
                prop['region'] = region
        else:
            return None
    else:
        return None

    # Цена
    price_elem = None
    for child in elem:
        clean_tag = child.tag.split('}')[-1]
        if clean_tag == 'price':
            price_elem = child
            break

    if price_elem is not None:
        for sub in price_elem:
            clean_sub = sub.tag.split('}')[-1]
            if clean_sub == 'value' and sub.text:
                try:
                    prop['price'] = float(sub.text)
                except:
                    pass
            elif clean_sub == 'currency' and sub.text:
                prop['currency'] = sub.text
            elif clean_sub == 'period' and sub.text:
                prop['period'] = sub.text

    # Площадь
    area_elem = None
    for child in elem:
        clean_tag = child.tag.split('}')[-1]
        if clean_tag == 'area':
            area_elem = child
            break

    if area_elem is not None:
        for sub in area_elem:
            clean_sub = sub.tag.split('}')[-1]
            if clean_sub == 'value' and sub.text:
                try:
                    prop['area'] = float(sub.text)
                except:
                    pass


    rooms = get_text('rooms')
    if rooms:
        try:
            prop['rooms'] = int(rooms)
        except:
            prop['rooms'] = 1


    floor = get_text('floor')
    if floor:
        try:
            prop['floor'] = int(floor)
        except:
            pass


    floors_total = get_text('floors-total')
    if floors_total:
        try:
            prop['floors_total'] = int(floors_total)
        except:
            pass


    renovation = get_text('renovation')
    if renovation:
        prop['renovation'] = renovation


    images = []
    for child in elem:
        clean_tag = child.tag.split('}')[-1]
        if clean_tag == 'image' and child.text:
            images.append(child.text)
            if len(images) >= 3:
                break
    if images:
        prop['images'] = images


    if prop.get('price', 0) > 0 and prop.get('area', 0) > 0:
        return prop
    return None


def parse_large_xml_streaming(max_objects: int = None):

    print(f" Читаем файл: {XML_FILE}")

    if not os.path.exists(XML_FILE):
        print(f"Файл {XML_FILE} не найден!")
        return []

    file_size = os.path.getsize(XML_FILE) / (1024 * 1024 * 1024)
    print(f" Размер файла: {file_size:.2f} ГБ")

    properties = []
    total = 0
    valid = 0
    start_time = time.time()

    try:
        for event, elem in ET.iterparse(XML_FILE, events=('end',)):

            if elem.tag.endswith('offer'):
                total += 1

                try:
                    prop = parse_offer_element(elem)
                    if prop:
                        valid += 1
                        properties.append(prop)

                    if total % 10000 == 0:
                        elapsed = time.time() - start_time
                        speed = total / elapsed if elapsed > 0 else 0
                        print(f"  {total:,} объектов, {valid:,} валидных ({speed:.0f} об/сек)")

                    if max_objects and len(properties) >= max_objects:
                        print(f"Достигнут лимит в {max_objects} объектов")
                        break

                except Exception as e:
                    pass

                elem.clear()

        elapsed = time.time() - start_time
        print(f"\nПарсинг завершен за {elapsed:.1f} сек")
        print(f"Всего: {total:,}, валидных: {valid:,}")

        return properties

    except Exception as e:
        print(f"Ошибка парсинга: {e}")
        return properties


def load_data(force_reload=False, max_objects: int = None):
    """Загружает данные из кеша или парсит ксмл"""
    if not force_reload:
        cache_data = load_from_cache()
        if cache_data:
            print(f"Загружено из кеша: {len(cache_data)} объектов")
            return cache_data

    print(" Парсинг XML...")
    properties = parse_large_xml_streaming(max_objects)

    if properties:
        save_to_cache(properties)
        print(f" Сохранено в кеш: {len(properties)} объектов")
    else:
        print(" Не удалось загрузить")

    return properties


def save_to_cache(data: List[Dict[str, Any]]):
    try:
        cache_entry = {
            'timestamp': datetime.now().isoformat(),
            'data': data
        }
        with open(CACHE_FILE, 'w', encoding='utf-8') as f:
            json.dump(cache_entry, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f" Ошибка сохранения кеша: {e}")


def load_from_cache() -> Optional[List[Dict[str, Any]]]:
    try:
        if not os.path.exists(CACHE_FILE):
            return None

        with open(CACHE_FILE, 'r', encoding='utf-8') as f:
            cache_entry = json.load(f)

        cache_time = datetime.fromisoformat(cache_entry['timestamp'])
        age = datetime.now() - cache_time

        print(f" Кеш от: {cache_time.strftime('%Y-%m-%d %H:%M:%S')}")

        if age > timedelta(days=CACHE_EXPIRY_DAYS):
            print(" Кеш устарел")
            return None

        return cache_entry['data']

    except Exception as e:
        print(f"⚠ Ошибка загрузки кеша: {e}")
        return None


def update_data_periodically():

    global properties_cache, last_update_time

    while True:
        try:

            print(f" ОБНОВЛЕНИЕ ДАННЫХ")
            print(f" Время: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

            #СКАЧИВАЕМ ВО ВРЕМЕННЫЙ
            if download_xml():
                print(f"\n Парсинг нового XML.")

                with update_lock:
                    # ПАРСИМ НОВЫЙ
                    new_data = parse_large_xml_streaming(max_objects=MAX_OBJECTS)

                    if new_data and len(new_data) > 0:
                        #ОБНОВЛЯЕМ КЕШ
                        properties_cache = new_data
                        last_update_time = datetime.now()
                        save_to_cache(new_data)
                        print(f"\n ОБНОВЛЕНИЕ ЗАВЕРШЕНО")
                        print(f" Объектов в базе: {len(properties_cache)}")
                    else:
                        print(f"\n Не удалось распарсить XML (0 объектов)")
            else:
                print(f"\n Не удалось скачать XML, пропускаю обновление")

            print(f"\n Следующее обновление через {UPDATE_INTERVAL_HOURS} час(ов)")
            print(f"{'=' * 60}\n")


            time.sleep(UPDATE_INTERVAL_HOURS * 3600)

        except Exception as e:
            print(f" Ошибка при обновлении: {e}")
            time.sleep(300)


def start_auto_update():

    global properties_cache, last_update_time, update_thread_started

    if update_thread_started:
        return

    update_thread_started = True


    print(" ПЕРВИЧНЫЙ ЗАПУСК")
    print("=" * 60)

    # ПРОВЕРЯЕМ ЕСТЬ ЛИ КЕШ
    cache_data = load_from_cache()
    if cache_data:
        print(f" Найден кеш: {len(cache_data)} объектов")
        properties_cache = cache_data
        last_update_time = datetime.now()
        print(f" Загружено {len(properties_cache)} объектов из кеша")
    else:

        print(" Кеш не найден, скачиваю XML...")


        if download_xml():
            print(" Парсинг скачанного XML...")
            properties_cache = parse_large_xml_streaming(max_objects=MAX_OBJECTS)

            if properties_cache:
                last_update_time = datetime.now()
                save_to_cache(properties_cache)
                print(f"\n  ЗАГРУЗКА ЗАВЕРШЕНА!")
                print(f" Объектов в базе: {len(properties_cache)}")
            else:
                print(" Не удалось распарсить XML")
                properties_cache = []
        else:
            print(" Не удалось скачать XML")
            properties_cache = []


    update_thread = threading.Thread(target=update_data_periodically, daemon=True)
    update_thread.start()
    print("\nАВТООБНОВЛЕНИЕ ДАННЫХ ЗАПУЩЕНО (КАЖДЫЙ ЧАС)\n")


def get_current_data():

    global properties_cache
    with update_lock:
        if not properties_cache:
            properties_cache = load_data(max_objects=MAX_OBJECTS)
        return properties_cache.copy() if properties_cache else []


def force_update_data():
    """ручное"""
    global properties_cache, last_update_time

    print(" ПРИНУДИТЕЛЬНОЕ ОБНОВЛЕНИЕ...")

    with update_lock:
        if download_xml():
            new_data = parse_large_xml_streaming(max_objects=MAX_OBJECTS)
            if new_data:
                properties_cache = new_data
                last_update_time = datetime.now()
                save_to_cache(new_data)
                return new_data

    return None


def calculate_location_score(distance: float, radius: int) -> float:
    distance_factor = max(0, 1 - (distance / radius))
    base_score = 70 + 20 * distance_factor

    final_score = base_score
    return max(0, min(100, round(final_score, 1)))


def estimate_competitors(lat: float, lon: float, radius: int = 500) -> int:
    """Считает реальных конкурентов из базы OSM в радиусе"""
    try:
        competitors_count = competitors_finder.count_competitors_in_radius(lat, lon, radius)
        if competitors_count == 0:
            return 3
        return max(1, min(70, competitors_count))
    except Exception as e:
        print(f"Ошибка получения конкурентов: {e}")
        return 3


def estimate_traffic(competitors: int) -> str:
    """Оценка трафика на основе количества конкурентов"""
    if competitors <= 5:
        return "низкий"
    elif competitors <= 13:
        return "средний"
    elif competitors <= 20:
        return "высокий"
    else:
        return "очень высокий"


def search_nearby(lat: float, lng: float, radius: int = 1000, limit: int = 20):
    print("\n" + "=" * 60)
    print(f" ПОИСК В РАДИУСЕ {radius}м")
    print("=" * 60)
    print(f" Координаты: {lat:.6f}, {lng:.6f}")

    start_time = time.time()
    properties = get_current_data()

    if not properties:
        print(" Нет данных для поиска")
        return []

    print(f"Всего объектов: {len(properties)}")

    nearby = []
    for prop in properties:
        try:
            if 'latitude' not in prop or 'longitude' not in prop:
                continue

            distance = haversine_distance(lat, lng, prop['latitude'], prop['longitude'])
            if distance <= radius:
                prop_copy = prop.copy()
                prop_copy['distance'] = distance


                competitors_count = estimate_competitors(prop_copy['latitude'], prop_copy['longitude'], 500)
                prop_copy['competitors'] = competitors_count
                prop_copy['score'] = calculate_location_score(distance, radius)
                prop_copy['traffic'] = estimate_traffic(competitors_count)

                nearby.append(prop_copy)
        except Exception as e:
            continue

    nearby.sort(key=lambda x: x['distance'])

    search_time = time.time() - start_time
    print(f"\n Найдено: {len(nearby)} объектов за {search_time:.2f} сек")

    catering_count = sum(1 for p in nearby if is_suitable_for_catering(p))
    print(f" Подходят для общепита: {catering_count}")

    for i, prop in enumerate(nearby[:limit]):
        price = prop.get('price', 0)
        currency = prop.get('currency', 'RUB')
        period = prop.get('period', 'день')
        area = prop.get('area', 0)
        score = prop.get('score', 0)
        is_catering = "✓" if is_suitable_for_catering(prop) else " "

        print(f"\n{i + 1}. [{is_catering}] {prop.get('address', 'Нет адреса')}")
        print(f"    {prop['distance']:.0f}м |  {score}")
        print(f"    {price:,.0f} {currency}/{period}")
        if area > 0:
            print(f"   📐 {area}м² • {price / area:,.0f} руб/м²")
        print(f"    {prop['traffic']} трафик | ⚔️ {prop['competitors']} конкурентов")

    return nearby[:limit]

def format_for_api(locations: List[Dict[str, Any]], search_center: tuple = None) -> List[Dict[str, Any]]:
    formatted = []

    for i, loc in enumerate(locations):
        try:
            address = loc.get('address', 'Неизвестный адрес')
            city = loc.get('city', '')

            if city and city not in address:
                name = f"Помещение в {city}"
            else:
                address_parts = address.split(',')
                if len(address_parts) > 1:
                    name = address_parts[1].strip()[:30]
                else:
                    name = f"Локация #{i + 1}"

            traffic = loc.get('traffic', 'средний')

            formatted.append({
                'id': i + 1,
                'name': name,
                'address': address,
                'price': int(loc.get('price', 150000)),
                'area': float(loc.get('area', 50)),
                'score': loc.get('score', 70),
                'lat': loc.get('latitude', 0),
                'lng': loc.get('longitude', 0),
                'traffic': traffic,
                'competitors': loc.get('competitors', 3),
                'distance': round(loc.get('distance', 0))
            })
        except Exception as e:
            print(f"Ошибка форматирования {e}")
            continue

    formatted.sort(key=lambda x: x['score'], reverse=True)
    return formatted



import os

if not os.environ.get('WERKZEUG_RUN_MAIN'):
    start_auto_update()