import math
from typing import List, Dict, Any, Optional
import time
import json
from datetime import datetime, timedelta
from datetime import date
import threading
from competitors_finder import  count_competitors_in_radius_product_shop,count_competitors_in_radius_catering
import requests


MAXIMUM_PROPERTIES = 8000
CACHE_FILE = 'general_database_premises.json'
CACHE_EXPIRY_DAYS = 7
UPDATE_INTERVAL_HOURS = 1
LIM = 50 #change on 1000 in prod
exist_ids = []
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


#здесь будет запрос в ads api ПО МОСКВЕ, коммерческие помещения, цена, тип должен быть указан отдельно сдам продам, оба нужны, адрес, и используем сразу save to cache с api сразу. Нужно название цена
def get_ads_api():
    token = 'e8607e611e53d128bfdb2978a5a4fd7c'
    properties = []
    today = datetime.now()
    two_days_ago = today - timedelta(days=35)
    fl = True
    while fl:

        response = requests.get(f'https://ads-api.ru/main/api?user=crazypelmen666@gmail.com&token={token}&format=json&date1={two_days_ago.strftime("%Y-%m-%d")}+17:00:00&date2={today.strftime("%Y-%m-%d")}+{today.strftime("%H:%M:%S")}&city=Москва&withcoords=1&nedvigimost_type=1,2&category_id=7', timeout=60)
        raw_data = response.json()

        # Проверяем успешность ответа
        if raw_data.get('status') != 'ok':
            print(f"API вернул ошибку: {raw_data.get('status')}")
            return []


        items = raw_data.get('data', [])
        print(f"Получено сырых объектов {len(items)}")

        if (len(items) < LIM):
            if (len(items) == 0):
                print("len(items) = 0, end cycle.")
                break
            fl = False
        last_item = items[-1]
        last_item_date = last_item.get('time','')
        if not last_item_date:
            print('data not exist')
            break
        try:
            last_date = datetime.strptime(last_item_date, '%Y-%m-%d %H:%M:%S')
            today = last_date
            if two_days_ago >= today:
                print("protect from cycle.")
                break
        except:

            try:
                last_date = datetime.strptime(last_item_date.split()[0], '%Y-%m-%d')
                today = last_date
            except:
                print("Не могу открыть дату, останавливаюсь")
                break

        print("пауза 6 сек.....")
        time.sleep(6)




        for item in items:
            is_actual = item.get('is_actual', '')
            item_id = str(item.get('id', ''))
            if str(is_actual) == "0":
                print("причина ликвидации: неактуальность.")
                continue
            if item_id in exist_ids:
                print("причина ликвидации: дубликат.")
                continue
            exist_ids.append(item_id)

            try:

                coords = item.get('coords', {})
                lat = float(coords.get('lat', 0)) if coords.get('lat') else 0
                lng = float(coords.get('lng', 0)) if coords.get('lng') else 0

                if lat == 0 or lng == 0:
                    continue


                deal_type = item.get('nedvigimost_type', '')


                price = float(item.get('price', 0))



                area = 0

                params = item.get('params', {})
                if 'Общая площадь' in params:
                    try:
                        area = float(str(params['Общая площадь']).replace(',', '.'))
                    except:
                        pass

                if area == 0 and 'param_4922' in item:
                    try:
                        area = float(str(item['param_4922']).replace(',', '.'))
                    except:
                        pass

                if area == 0 and 'param_2313' in item:
                    try:
                        area = float(str(item['param_2313']).replace(',', '.'))
                    except:
                        pass


                floor = 0
                if 'Этаж' in params:
                    try:
                        floor = int(params['Этаж'])
                    except:
                        pass
                if floor == 0 and 'param_2113' in item:
                    try:
                        floor = int(item['param_2113'])
                    except:
                        pass
                if floor == 0 and 'param_2315' in item:
                    try:
                        floor = int(item['param_2315'])
                    except:
                        pass


                rooms = 0
                if 'Количество комнат' in params:
                    try:
                        rooms = int(params['Количество комнат'])
                    except:
                        pass
                if rooms == 0 and 'param_1945' in item:
                    try:
                        rooms = int(item['param_1945'])
                    except:
                        pass


                address = item.get('address', '')
                city = item.get('city', 'Москва')


                prop = {
                    'id': str(item.get('id', '')),
                    'avitoid': item.get('avitoid', ''),
                    'latitude': lat,
                    'longitude': lng,
                    'address': address,
                    'city': city,
                    'region': item.get('region', ''),
                    'price': price,
                    'area': area,
                    'rooms': rooms,
                    'floor': floor,
                    'deal_type': deal_type,
                    'property_type': 'коммерческое',
                    'currency': item.get('price_metric', '₽'),
                    'period': 'месяц',
                    'source': item.get('source', ''),
                    'url': item.get('url', ''),
                    'title': item.get('title', ''),
                    'description': item.get('description', ''),
                    'images': item.get('images', []),
                    'params': params,
                    'metro': item.get('metro', ''),
                    'person_type': item.get('person_type', ''),
                    'time_source_created': item.get('time_source_created', ''),
                    'km_do_metro': item.get('km_do_metro', 0),
                    'score': 0
                }


                if 'Посуточно' in str(item.get('param_2016', '')):
                    prop['period'] = 'сутки'


                if deal_type == 'Продам':
                    prop['period'] = 'навсегда'


                if prop['area'] <= 0:
                    continue

                properties.append(prop)
                if (len(properties) > MAXIMUM_PROPERTIES):
                    print("maximum был превышен. остановка. ")
                    return properties

            except Exception as e:
                print(f"Ошибка обработки объекта: {e}")
                continue

        print(f" Преобразовано {len(properties)} объектов")
    return properties




def load_data(force_reload=False):
    """Загружает данные из кеша или отправляет post в ads api"""
    if not force_reload:
        cache_data = load_from_cache()
        if cache_data:
            print(f"Загружено из кеша: {len(cache_data)} объектов")
            return cache_data

    print("Запрос в ADS API")
    properties = get_ads_api()

    if properties:
        save_to_cache(properties)
        print(f" Сохранено в кеш: {len(properties)} объектов")
    else:
        print(" Не удалось отправить запрос")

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
        print(f"Ошибка загрузки кеша: {e}")
        return None


def update_data_periodically():

    global properties_cache, last_update_time

    while True:
        try:

            print(f" ОБНОВЛЕНИЕ ДАННЫХ")
            print(f" Время: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            

            new_data = get_ads_api()
            if new_data:
                with update_lock:
                    properties_cache = new_data
                    last_update_time = datetime.now()
                    save_to_cache(new_data)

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

        print(" Кеш не найден, POST ads api sending...")
        print("запрос в api адс")
        properties_cache = get_ads_api()
        if properties_cache:
            last_update_time = datetime.now()
            save_to_cache(properties_cache)
            print(f"\n  ЗАГРУЗКА ЗАВЕРШЕНА!")
            print(f" Объектов в базе: {len(properties_cache)}")
        else:
            print(" Не удалось отправить запрос")
            properties_cache = []
    #типо принудительное обновление для loc algo
    '''print("запрос в api адс")
    properties_cache = get_ads_api()
    '''
    if properties_cache:
        last_update_time = datetime.now()
        save_to_cache(properties_cache)
        print(f"\n  ЗАГРУЗКА ЗАВЕРШЕНА!")
        print(f" Объектов в базе: {len(properties_cache)}")
    else:
        print(" Не удалось отправить запрос")
        properties_cache = []


    #update_thread = threading.Thread(target=update_data_periodically, daemon=True)
    #update_thread.start()
    #print("\nАВТООБНОВЛЕНИЕ ДАННЫХ ЗАПУЩЕНО (КАЖДЫЙ ЧАС)\n")


def get_current_data():

    global properties_cache
    with update_lock:
        if not properties_cache:
            properties_cache = load_data()
        return properties_cache.copy() if properties_cache else []


def force_update_data():
    """ручное"""
    global properties_cache, last_update_time

    print(" ПРИНУДИТЕЛЬНОЕ ОБНОВЛЕНИЕ...")

    with update_lock:
        new_data = get_ads_api()
        if new_data:

            properties_cache = new_data
            last_update_time = datetime.now()
            save_to_cache(new_data)
            return new_data

    return None



def estimate_competitors(lat: float, lon: float,bus_type:str, radius: int = 500)-> int:
    """Считает реальных конкурентов из базы OSM в радиусе"""
    try:
        if bus_type == "cafe":
            competitors_count = count_competitors_in_radius_catering(lat, lon, radius)
            if competitors_count == 0:
                return 3
            return max(1, min(70, competitors_count))
        if bus_type == "food_shop":
            competitors_count = count_competitors_in_radius_product_shop(lat, lon, radius)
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

def is_suitable_for(prop):
    area = prop.get('area',0)
    floor = prop.get('floor',0)

    if "торгово-офис" not in prop.get('title','') and ('офис' in prop.get('title','')  or 'офисное' in prop.get('title','') or 'склад' in prop.get('title','')  or 'склад' in prop.get('title','') or prop.get('param_4872','') == 'Складское помещение' or prop.get('param_4869','') == 'Офисное помещение' or prop.get('param_4869','') == 'Гостиница' or 'офис' in str(prop.get('params', {}).get('Вид объекта', '')) or 'Офис' in str(prop.get('params', {}).get('Вид объекта', '')) or 'склад' in str(prop.get('params', {}).get('Вид объекта', '')) or 'Склад' in str(prop.get('params', {}).get('Вид объекта', '')) or 'производство' in prop.get('title','') or 'Производство' in prop.get('title','')):
        print("подозрение на офис, склад и прочее.")
        return None
    if area >= 50 and area<=700 and (floor == 1 or floor == 0 or floor == 2):
        print("для всего подходит.")
        return 'catering and product shop'
    if area >= 40 and area <= 700 and (floor == 1 or floor == 2 or floor == 0 or floor == 3):
        print("только общепит.")
        return 'catering'
    if area >= 50 and (floor == 1 or floor == 0 or floor == 2):
        print("только прод магазины")
        return "product shop"

#ручная функция, не предназначенная для реальной работы. Поиск осуществляется в app.py таким же образом
'''
def search_nearby(lat: float, lng: float, bus_type: str, radius: int = 1000, limit: int = 20):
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
                if bus_type == "food_shop":
                    if is_suitable_for(prop_copy) == 'catering':
                        break
                if bus_type == "cafe":
                    if is_suitable_for(prop_copy) == 'product shop':
                        break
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



    for i, prop in enumerate(nearby[:limit]):
        price = prop.get('price', 0)
        currency = prop.get('currency', 'RUB')
        period = prop.get('period', 'день')
        area = prop.get('area', 0)
        score = prop.get('score', 0)



        print(f"    {prop['distance']:.0f}м |  {score}")
        print(f"    {price:,.0f} {currency}/{period}")
        if area > 0:
            print(f"    {area}м² • {price / area:,.0f} руб/м²")
        print(f"    {prop['traffic']} трафик |  {prop['competitors']} конкурентов")

    return nearby[:limit]
'''
'''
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
'''


import os

if not os.environ.get('WERKZEUG_RUN_MAIN'):
    start_auto_update()