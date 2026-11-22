from flask import Flask, render_template, request, jsonify
import sqlite3
import locations_algo
import threading
import traffic_infr
import process_initiator
app = Flask(__name__)

data_lock = threading.Lock()
cached_locations = []


def init_db():
    conn = sqlite3.connect('database_search.db')
    c = conn.cursor()
    c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='searches'")
    table_exists = c.fetchone()
    if table_exists:
        c.execute("PRAGMA table_info(searches)")
        columns = [column[1] for column in c.fetchall()]
        if 'area' not in columns or 'max_price' not in columns or 'min_score' not in columns:
            print("Обновление структуры базы данных...")
            c.execute('DROP TABLE IF EXISTS searches')
            create_new_table(c)
    else:
        create_new_table(c)
    conn.commit()
    conn.close()


def create_new_table(c):
    c.execute('''CREATE TABLE searches
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  latitude REAL,
                  longitude REAL,
                  radius INTEGER,
                  business_type TEXT,
                  area INTEGER,
                  max_price INTEGER,
                  min_score INTEGER,
                  timestamp DATETIME DEFAULT CURRENT_TIMESTAMP)''')
    print("Таблица searches создана успешно")


init_db()


@app.route('/')
def home():
    return render_template('home.html')


@app.route('/index')
def index():
    return render_template('index.html')




@app.route('/api/get_locations', methods=['POST'])
def get_locations():
    try:
        data = request.json

        lat = float(data.get('lat'))
        lng = float(data.get('lng'))
        radius = int(data.get('radius', 1000))
        area = int(data.get('area', 50))
        max_price = int(data.get('max_price', 100000))
        min_score = int(data.get('min_score', 70))
        bus_type = data.get('business_type','cafe')

        print(f"\n{'=' * 60}")
        print(f"ПОИСК")
        print(f"{'=' * 60}")
        print(f"Координаты: {lat}, {lng}")
        print(f"Радиус: {radius}м")

        global cached_locations
        with data_lock:
            if not cached_locations:
                print("Загрузка данных в кеш...")
                cached_locations = locations_algo.get_current_data()
                print(f"Загружено {len(cached_locations)} объектов")

        if not cached_locations:
            print("Нет данных для поиска")
            return jsonify({'locations': []})

        print(f"Всего объектов в базе: {len(cached_locations)}")

        # ПОИСК В РАДИУСЕ
        nearby = []
        seen_ids = set()
        f = 0
        f2 = 0
        for prop in cached_locations:
            try:
                if 'latitude' not in prop or 'longitude' not in prop:
                    print(f"Пропущен объект без координат: {prop.get('id')}")
                    continue
                prop_id = str(prop.get('id', ''))
                if prop_id in seen_ids:
                    continue
                seen_ids.add(prop_id)

                distance = locations_algo.haversine_distance(lat, lng, prop['latitude'], prop['longitude'])

                if distance <= radius:

                    print(f"Объект в радиусе: {prop.get('address')}, расстояние: {distance:.0f}")
                    f2+=1
                    prop_copy = prop.copy()
                    prop_copy['distance'] = distance
                    if bus_type == "food_shop":
                        if locations_algo.is_suitable_for(prop_copy) == 'catering' or locations_algo.is_suitable_for(prop_copy) == None:
                            f+=1
                            print('-'*60)
                            print("это не тот тип бизнеса!")
                            print(prop.get('url'))
                            print('-' * 60)
                            continue
                    if bus_type == "cafe":
                        if locations_algo.is_suitable_for(prop_copy) == 'product shop' or locations_algo.is_suitable_for(prop_copy) == None:
                            f+=1
                            print('-' * 60)
                            print("это не тот тип бизнеса!")
                            print(prop.get('url'))
                            print('-' * 60)
                            continue
                    # ПОЛУЧАЕМ КОНКУРЕНТОВ ИЗ БАЗЫ OSM
                    try:
                        competitors_count = locations_algo.estimate_competitors(prop_copy['latitude'],
                                                                                prop_copy['longitude'], bus_type,500)
                    except:
                        competitors_count = 5

                    prop_copy['competitors'] = competitors_count
                    try:
                        prop_copy['traffic'] = traffic_infr.get_traffic_score_in_radius(prop_copy.get('latitude'),
                                                                                        prop_copy.get('longitude'))
                    except Exception as e:
                        print(f"Ошибка трафика: {e}")
                        prop_copy['traffic'] = 0
                    traffic_value = prop_copy.get('traffic')

                    price_val = float(prop_copy.get('price') or 0)
                    if price_val == 0 or price_val == '0':
                        price_val = 5000 #заглушка от деления на ноль
                    price_score = min(100,500000/price_val)
                    area_val = float(prop_copy.get('area') or 0)
                    area_score = 0
                    if area_val >= 50 and area_val<=120:
                        area_score = 100
                    if (area_val >= 30 and area_val<50) or (area_val > 120 and area_val <= 300):
                        area_score = 70
                    if (area_val < 30) or (area_val > 300):
                        area_score = 30
                    competition_score = max(0,100-(competitors_count*10))

                    score = traffic_value*0.35+competition_score*0.25+price_score*0.25+area_score*0.15
                    print(f'competition_score = {competition_score}/traffic_value{traffic_value}/price_score{price_score}/area_score{area_score}')
                    print(f'score = {score}')
                    score = max(0, min(100, score))
                    prop_copy['score'] = round(score, 2)



                    nearby.append(prop_copy)
            except Exception as e:
                print(f"ОШИБКА ПРИ ОБРАБОТКЕ ОБЪЕКТА: {e}")
                continue

        print(f"Найдено объектов в радиусе: {len(nearby)}")

        # ФОРМАТИРУЕМ
        formatted_locations = []
        for i, loc in enumerate(nearby[:50]):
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

                price = float(loc.get('price', 150000))


                area_value = float(loc.get('area', 50))

                formatted_locations.append({
                    'id': i + 1,
                    'name': name,
                    'address': address,
                    'price': int(price),
                    'area': area_value,
                    'score': float(loc.get('score', 70)),
                    'lat': float(loc.get('latitude', 0)),
                    'lng': float(loc.get('longitude', 0)),
                    'traffic': loc.get('traffic', 'средний'),
                    'competitors': int(loc.get('competitors', 3)),
                    'distance': int(round(loc.get('distance', 0))),
                    'url' : loc.get('url', ''),
                    'deal_type' : loc.get('deal_type', '')
                })
            except Exception as e:
                continue

        print(f"Отформатировано объектов: {len(formatted_locations)}")

        # ФИЛЬТРУЕМ ПО ПАРАМЕТРАМ
        filtered = []
        for loc in formatted_locations:
            if (loc['price'] <= max_price and
                    loc['area'] >= area and
                    loc['score'] >= min_score):
                filtered.append(loc)

        print(f"После фильтрации: {len(filtered)}")
        print(f'{f} объектов не прошло фильтр.')
        print(f'{(f/f2)*100}% объектов в радиусе не прошло обязательный фильтр.')


        return jsonify({'locations': filtered})

    except Exception as e:
        print(f"ОШИБКА в get_locations: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'locations': [], 'error': str(e)}), 500


@app.route('/api/calculate_score', methods=['POST'])
def calculate_score():
    try:
        data = request.json
        price = float(data.get('price', 0))
        area = float(data.get('area', 0))
        competitors = int(data.get('competitors', 0))
        traffic_value = data.get('traffic')

        score = 70 + (traffic_value * 5) - (competitors * 2) - (price / 5000) + (area / 20)
        score = max(0, min(100, score))
        return jsonify({'score': round(score, 2)})
    except Exception as e:
        return jsonify({'score': 70, 'error': str(e)}), 500


@app.route('/api/stats', methods=['GET'])
def get_stats():
    try:
        conn = sqlite3.connect('database_search.db')
        c = conn.cursor()
        c.execute('SELECT COUNT(*) FROM searches')
        total_searches = c.fetchone()[0] or 0

        try:
            c.execute('''SELECT business_type, COUNT(*) as count 
                         FROM searches 
                         WHERE business_type IS NOT NULL
                         GROUP BY business_type 
                         ORDER BY count DESC 
                         LIMIT 5''')
            popular_types = [{'type': row[0] or 'не указан', 'count': row[1]} for row in c.fetchall()]
        except:
            popular_types = []

        try:
            c.execute('SELECT AVG(radius) FROM searches WHERE radius IS NOT NULL')
            avg_radius = c.fetchone()[0] or 0
        except:
            avg_radius = 0

        conn.close()

        global cached_locations
        with data_lock:
            data_count = len(cached_locations) if cached_locations else 0

        last_update = locations_algo.last_update_time
        last_update_str = last_update.strftime('%Y-%m-%d %H:%M:%S') if last_update else 'Нет данных'

        return jsonify({
            'total_searches': total_searches,
            'popular_types': popular_types,
            'avg_radius': round(avg_radius),
            'data_info': {
                'total_objects': data_count,
                'last_update': last_update_str
            }
        })
    except Exception as e:
        return jsonify({
            'total_searches': 0,
            'popular_types': [],
            'avg_radius': 0,
            'data_info': {
                'total_objects': 0,
                'last_update': 'Ошибка загрузки'
            }
        })


@app.route('/api/force_update', methods=['POST'])
def force_update():
    try:
        global cached_locations
        new_data = locations_algo.force_update_data()
        if new_data:
            with data_lock:
                cached_locations = new_data
            return jsonify({'status': 'success', 'message': f'Обновлено {len(new_data)} объектов'})
        else:
            return jsonify({'status': 'error', 'message': 'Не удалось обновить данные'})
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500


print("Загрузка начальных данных")
with data_lock:
    cached_locations = locations_algo.get_current_data()
    print(f" Загружено {len(cached_locations)} объектов")

if __name__ == '__main__':
    app.run(debug=True, threaded=True)
    #app.run(host="0.0.0.0", debug=True, threaded=True)