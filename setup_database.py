#!/usr/bin/env python3
"""
Database initialization and sample data population script for Multi-Agent RAG Customer Support System.
This script creates the database schema and populates it with sample travel data.
"""

import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

# Resolve paths from this file so setup works from any current working directory.
PROJECT_ROOT = Path(__file__).resolve().parent
db_path = PROJECT_ROOT / "customer_support_chat/data/travel2.sqlite"

HOTEL_DESCRIPTIONS = {
    "北京中轴雅居酒店": (
        "定位亲民实用，整体风格简洁安静，适合预算有限的亲子家庭和历史文化游客。"
        "提供基础住宿、家庭房、早餐及常用公共服务。位于北京中轴线主题区域，便于安排故宫、景山公园、天坛等历史景点行程。"
        "周边公共交通选择较多，适合作为城市步行与地铁游览的住宿据点。"
    ),
    "北京燕云商务酒店": (
        "定位舒适高效，采用稳重简洁的商务风格，适合商务出行、情侣及希望兼顾文化游览的旅客。"
        "配备舒适客房、早餐、无线网络和基础商务服务。前往故宫、北海公园、天坛等北京历史文化景点较为方便。"
        "城市道路和地铁交通便利，周边生活配套相对成熟，环境兼具城市活力与传统文化氛围。"
    ),
    "北京御景华庭酒店": (
        "定位高端雅致，注重传统文化元素与现代舒适感，适合家庭游客、商务旅客及重视住宿品质的客人。"
        "可提供品质客房、餐饮、健身休闲和礼宾等常规服务。便于规划故宫、景山公园、北海公园等历史景点游览。"
        "城市交通网络完善，酒店环境较为安静，适合在繁华城市中享受舒适的休息体验。"
    ),
    "上海海派轻居酒店": (
        "定位亲民轻松，融入简洁的海派城市风格，适合年轻游客、亲子家庭和预算有限的短途旅行者。"
        "提供整洁客房、无线网络、早餐及基础生活服务。适合作为游览外滩、豫园、上海博物馆等城市文化景点的住宿选择。"
        "周边公共交通较方便，便于连接历史街区、滨江区域和商业生活圈，整体氛围便利而有都市感。"
    ),
    "上海浦江商务酒店": (
        "定位舒适实用，整体采用稳重现代的商务风格，适合商务旅客、情侣及希望兼顾观光的游客。"
        "提供舒适客房、早餐、无线网络和基础商务设施。前往外滩、陆家嘴、豫园等上海代表性景点较为便利。"
        "公共交通和城市道路条件较好，周边商业与餐饮选择丰富，兼具都市便利和浦江城市景观氛围。"
    ),
    "上海云端华庭酒店": (
        "定位高端精致，强调现代都市感与舒适体验，适合商务人士、家庭游客和重视服务品质的旅客。"
        "可提供品质客房、餐饮、健身休闲及礼宾等常规设施。便于安排外滩、陆家嘴、上海博物馆等城市地标游览。"
        "城市交通网络发达，周边环境开阔且生活配套完善，适合体验上海的现代建筑与滨水风貌。"
    ),
    "广州花城轻居酒店": (
        "定位亲民舒适，风格轻松简洁，适合预算有限的年轻游客、亲子家庭和城市短途旅行者。"
        "提供基础客房、早餐、无线网络及常用生活服务。适合作为游览广州塔、珠江沿岸、陈家祠等景点的住宿据点。"
        "公共交通选择较多，周边餐饮便利，环境兼具岭南生活气息与现代城市活力。"
    ),
    "广州珠江商务酒店": (
        "定位实用舒适，采用简洁稳重的商务风格，适合商务出行、情侣及希望游览珠江沿线的旅客。"
        "配备舒适客房、早餐、无线网络和基础商务服务。前往珠江夜游区域、广州塔、沙面和陈家祠等景点较为方便。"
        "城市道路与公共交通较便利，周边商业餐饮成熟，能够兼顾工作效率和城市观光。"
    ),
    "广州岭南华庭酒店": (
        "定位高端雅致，融合岭南文化意象与现代酒店舒适感，适合家庭游客、商务旅客及品质型旅行者。"
        "可提供品质客房、餐饮、健身休闲及礼宾等常规设施。适合安排陈家祠、沙面、广州塔和珠江沿岸等文化与城市景观行程。"
        "交通连接较完善，环境兼具传统街区韵味与现代都市便利。"
    ),
    "深圳鹏城轻居酒店": (
        "定位亲民便捷，整体风格年轻简洁，适合预算有限的年轻游客、亲子家庭和短途商务旅客。"
        "提供基础客房、早餐、无线网络及常用生活服务。可作为游览莲花山公园、深圳博物馆、世界之窗等城市景点的住宿选择。"
        "公共交通较方便，周边商业配套丰富，环境体现深圳开放、快节奏的城市特色。"
    ),
    "深圳湾商务酒店": (
        "定位舒适高效，采用现代简约的商务风格，适合商务出行、情侣及希望兼顾休闲观光的旅客。"
        "提供舒适客房、早餐、无线网络和基础商务设施。便于前往深圳湾公园、人才公园、欢乐海岸等滨水与休闲景点。"
        "城市道路和地铁交通便利，周边办公、商业及餐饮设施完善，环境现代且开阔。"
    ),
    "深圳云海华庭酒店": (
        "定位高端舒适，突出都市景观与现代雅致风格，适合家庭游客、商务旅客和重视住宿品质的客人。"
        "可提供品质客房、餐饮、健身休闲及礼宾等常规服务。适合规划深圳湾公园、人才公园、莲花山公园等城市景观行程。"
        "交通网络较完善，周边环境整洁开阔，兼具滨海城市气息与现代都市便利。"
    ),
    "成都锦里轻居酒店": (
        "定位亲民休闲，风格简洁并带有川西生活气息，适合预算有限的亲子家庭、年轻游客和美食旅行者。"
        "提供基础客房、早餐、无线网络及常用生活服务。适合作为游览锦里、武侯祠、宽窄巷子等历史文化景点的住宿据点。"
        "公共交通和步行游览较方便，周边餐饮丰富，整体环境悠闲且具有成都特色。"
    ),
    "成都蜀都商务酒店": (
        "定位舒适实用，采用稳重简洁的商务风格，适合商务旅客、情侣及希望深入体验成都文化的游客。"
        "提供舒适客房、早餐、无线网络和基础商务服务。前往宽窄巷子、武侯祠、杜甫草堂等景点较为便利。"
        "城市公共交通条件较好，周边餐饮和生活配套成熟，环境保有成都从容舒缓的城市气质。"
    ),
    "成都天府华庭酒店": (
        "定位高端雅致，融合现代舒适感与天府文化氛围，适合家庭游客、商务人士及品质型旅行者。"
        "可提供品质客房、餐饮、健身休闲及礼宾等常规设施。适合安排武侯祠、杜甫草堂、宽窄巷子等文化景点游览。"
        "交通连接较完善，周边环境相对舒适，便于在城市观光、美食体验和休息之间取得平衡。"
    ),
    "西安长安轻居酒店": (
        "定位亲民实用，风格简洁安静，适合预算有限的亲子家庭、学生游客和历史文化旅行者。"
        "提供基础客房、早餐、无线网络及常用生活服务。适合作为游览西安城墙、钟鼓楼、大雁塔等历史景点的住宿选择。"
        "公共交通较方便，周边餐饮生活配套完善，环境兼具古城文化氛围与现代便利。"
    ),
    "西安古城商务酒店": (
        "定位舒适高效，采用稳重现代的商务风格，适合商务出行、情侣及希望深度游览古城的旅客。"
        "提供舒适客房、早餐、无线网络和基础商务设施。前往西安城墙、钟楼、回民街、大雁塔等景点较为方便。"
        "城市道路和公共交通连接较好，周边生活便利，环境体现历史古城与现代城市并存的特色。"
    ),
    "西安盛唐华庭酒店": (
        "定位高端雅致，融入盛唐文化意象与现代舒适设计，适合家庭游客、商务旅客及重视品质体验的客人。"
        "可提供品质客房、餐饮、健身休闲及礼宾等常规设施。适合安排大雁塔、陕西历史博物馆、西安城墙等历史文化行程。"
        "交通网络较完善，周边文化景观浓厚，环境兼具古都气韵与现代服务便利。"
    ),
    "杭州西子轻居酒店": (
        "定位亲民轻松，风格简洁自然，适合预算有限的亲子家庭、年轻游客和喜欢湖景与城市漫游的旅客。"
        "提供基础客房、早餐、无线网络及常用生活服务。适合作为游览西湖、河坊街、灵隐寺等景点的住宿据点。"
        "公共交通和步行游览较方便，周边餐饮生活配套丰富，环境清雅并带有江南城市特色。"
    ),
    "杭州湖滨商务酒店": (
        "定位舒适实用，采用现代简约的商务风格，适合商务旅客、情侣及希望兼顾西湖观光的游客。"
        "提供舒适客房、早餐、无线网络和基础商务服务。前往西湖、湖滨步行街、河坊街等景点较为便利。"
        "公共交通条件较好，周边商业餐饮成熟，环境兼具湖滨休闲氛围与城市便利。"
    ),
    "杭州烟雨华庭酒店": (
        "定位高端雅致，注重江南意境与现代舒适感，适合家庭游客、情侣、商务人士及品质型旅行者。"
        "可提供品质客房、餐饮、健身休闲及礼宾等常规设施。适合安排西湖、灵隐寺、西溪湿地等自然与文化景点行程。"
        "交通连接较完善，周边环境相对安静，整体氛围体现杭州的湖山景致与江南韵味。"
    ),
    "重庆山城轻居酒店": (
        "定位亲民便捷，风格简洁活泼，适合预算有限的年轻游客、亲子家庭和喜欢城市探索的旅行者。"
        "提供基础客房、早餐、无线网络及常用生活服务。适合作为游览解放碑、洪崖洞、长江索道等城市景点的住宿选择。"
        "公共交通选择丰富，但山城道路有起伏，周边环境具有重庆独特的立体街巷与烟火气息。"
    ),
    "重庆两江商务酒店": (
        "定位舒适高效，采用现代简约的商务风格，适合商务旅客、情侣及希望体验两江城市景观的游客。"
        "提供舒适客房、早餐、无线网络和基础商务设施。便于前往解放碑、洪崖洞、长江与嘉陵江沿岸等景点。"
        "城市道路、轨道交通和公共交通较便利，周边餐饮丰富，环境兼具江景城市感与山城特色。"
    ),
    "重庆云崖华庭酒店": (
        "定位高端雅致，突出山城景观与现代舒适体验，适合家庭游客、商务人士及重视住宿品质的旅客。"
        "可提供品质客房、餐饮、健身休闲及礼宾等常规设施。适合规划洪崖洞、长江索道、解放碑及两江沿岸等观光行程。"
        "交通连接较完善，周边环境具有山城层次感和城市夜景氛围，适合休闲与观光结合的旅行。"
    ),
}

def init_database():
    """Initialize the database with schema and sample data."""
    
    # Ensure the data directory exists
    db_path.parent.mkdir(parents=True, exist_ok=True)
    
    # Remove existing database file if it exists
    if db_path.exists():
        db_path.unlink()
        print(f"Removed existing database: {db_path}")
    
    # Connect to database (this will create it)
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    print(f"Creating database: {db_path}")
    
    try:
        # Read and execute schema from SQL file
        with open("init_database.sql", "r", encoding="utf-8") as f:
            schema_sql = f.read()
        
        # Execute schema creation
        cursor.executescript(schema_sql)
        print("✓ Database schema created successfully")
        
        # Add sample data
        populate_sample_data(cursor)
        
        # Commit all changes
        conn.commit()
        print("✓ Database initialized successfully")
        
    except Exception as e:
        print(f"✗ Error initializing database: {e}")
        conn.rollback()
        raise
    finally:
        conn.close()

def populate_sample_data(cursor):
    """Populate a synthetic Chinese travel dataset for repeatable evaluation."""

    # Flights intentionally use EV-prefixed fictional numbers. Four flights are
    # generated for each of the next seven calendar days; they are evaluation
    # fixtures, not real-time schedules or purchasable inventory.
    base_date = (datetime.now() + timedelta(days=1)).replace(
        hour=8, minute=0, second=0, microsecond=0
    )
    route_specs = [
        ("PEK", "SHA", 135),
        ("SHA", "HGH", 75),
        ("HGH", "CAN", 130),
        ("CAN", "SZX", 70),
        ("SZX", "CKG", 135),
        ("CKG", "TFU", 80),
        ("TFU", "XIY", 90),
        ("XIY", "PEK", 125),
        ("SHA", "PEK", 140),
        ("HGH", "SHA", 75),
        ("CAN", "HGH", 125),
        ("SZX", "CAN", 70),
        ("CKG", "SZX", 125),
        ("TFU", "CKG", 80),
        ("XIY", "TFU", 95),
        ("PEK", "XIY", 130),
    ]
    aircraft_codes = ["A320", "B737", "A321", "C919"]
    flights_data = []
    for day_offset in range(7):
        for daily_index in range(4):
            route_index = (day_offset * 4 + daily_index) % len(route_specs)
            departure_airport, arrival_airport, duration_minutes = route_specs[route_index]
            departure = base_date + timedelta(days=day_offset, hours=daily_index * 3)
            arrival = departure + timedelta(minutes=duration_minutes)
            flight_id = day_offset * 4 + daily_index + 1
            flights_data.append(
                (
                    flight_id,
                    f"EV{flight_id:04d}",
                    departure_airport,
                    arrival_airport,
                    departure.isoformat(sep=" "),
                    arrival.isoformat(sep=" "),
                    None,
                    None,
                    "Scheduled",
                    aircraft_codes[daily_index],
                )
            )
    
    cursor.executemany("""
        INSERT INTO flights (flight_id, flight_no, departure_airport, arrival_airport, 
                           scheduled_departure, scheduled_arrival, actual_departure, actual_arrival, 
                           status, aircraft_code)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, flights_data)
    
    # Sample tickets reference flights inside the generated seven-day window.
    tickets_data = [
        ("TKT001", "BOOK001", "5102 899977"),
        ("TKT002", "BOOK002", "5102 899977"),
        ("TKT003", "BOOK003", "1234 567890"),
        ("TKT004", "BOOK004", "9876 543210"),
    ]
    
    cursor.executemany("""
        INSERT INTO tickets (ticket_no, book_ref, passenger_id)
        VALUES (?, ?, ?)
    """, tickets_data)
    
    # Sample ticket_flights data
    ticket_flights_data = [
        ("TKT001", 1, "Economy"),
        ("TKT002", 10, "Business"),
        ("TKT003", 21, "Economy"),
        ("TKT004", 28, "First"),
    ]
    
    cursor.executemany("""
        INSERT INTO ticket_flights (ticket_no, flight_id, fare_conditions)
        VALUES (?, ?, ?)
    """, ticket_flights_data)
    
    # Sample boarding passes data
    boarding_passes_data = [
        ("TKT001", 1, "12A"),
        ("TKT002", 10, "3C"),
        ("TKT003", 21, "25F"),
        ("TKT004", 28, "1A"),
    ]
    
    cursor.executemany("""
        INSERT INTO boarding_passes (ticket_no, flight_id, seat_no)
        VALUES (?, ?, ?)
    """, boarding_passes_data)
    
    # Three fictional hotels per city cover budget, mid-tier and luxury queries.
    # room_capacity is the initial number of rooms remaining for booking.
    hotel_catalog = [
        ("北京中轴雅居酒店", "北京", "Budget", 10),
        ("北京燕云商务酒店", "北京", "Mid-tier", 12),
        ("北京御景华庭酒店", "北京", "Luxury", 15),
        ("上海海派轻居酒店", "上海", "Budget", 8),
        ("上海浦江商务酒店", "上海", "Mid-tier", 11),
        ("上海云端华庭酒店", "上海", "Luxury", 14),
        ("广州花城轻居酒店", "广州", "Budget", 9),
        ("广州珠江商务酒店", "广州", "Mid-tier", 13),
        ("广州岭南华庭酒店", "广州", "Luxury", 15),
        ("深圳鹏城轻居酒店", "深圳", "Budget", 10),
        ("深圳湾商务酒店", "深圳", "Mid-tier", 12),
        ("深圳云海华庭酒店", "深圳", "Luxury", 14),
        ("成都锦里轻居酒店", "成都", "Budget", 8),
        ("成都蜀都商务酒店", "成都", "Mid-tier", 11),
        ("成都天府华庭酒店", "成都", "Luxury", 15),
        ("西安长安轻居酒店", "西安", "Budget", 9),
        ("西安古城商务酒店", "西安", "Mid-tier", 12),
        ("西安盛唐华庭酒店", "西安", "Luxury", 14),
        ("杭州西子轻居酒店", "杭州", "Budget", 10),
        ("杭州湖滨商务酒店", "杭州", "Mid-tier", 13),
        ("杭州烟雨华庭酒店", "杭州", "Luxury", 15),
        ("重庆山城轻居酒店", "重庆", "Budget", 8),
        ("重庆两江商务酒店", "重庆", "Mid-tier", 12),
        ("重庆云崖华庭酒店", "重庆", "Luxury", 14),
    ]
    hotels_data = []
    for index, (name, location, price_tier, room_capacity) in enumerate(hotel_catalog):
        checkin_date = (base_date + timedelta(days=index % 7)).strftime("%Y-%m-%d")
        checkout_date = (base_date + timedelta(days=index % 7 + 2)).strftime("%Y-%m-%d")
        hotels_data.append(
            (
                name,
                location,
                price_tier,
                HOTEL_DESCRIPTIONS[name],
                room_capacity,
                checkin_date,
                checkout_date,
                0,
            )
        )
    
    cursor.executemany("""
        INSERT INTO hotels
            (name, location, price_tier, description, room_capacity,
             checkin_date, checkout_date, booked)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, hotels_data)

    # Keep the auxiliary car-rental domain aligned with the same Chinese cities.
    car_rentals_data = [
        ("北京便捷租车", "北京", "Budget", base_date.strftime("%Y-%m-%d"), (base_date + timedelta(days=3)).strftime("%Y-%m-%d"), 0),
        ("上海城市租车", "上海", "Mid-tier", base_date.strftime("%Y-%m-%d"), (base_date + timedelta(days=3)).strftime("%Y-%m-%d"), 0),
        ("广州花城租车", "广州", "Mid-tier", base_date.strftime("%Y-%m-%d"), (base_date + timedelta(days=3)).strftime("%Y-%m-%d"), 0),
        ("深圳鹏城租车", "深圳", "Luxury", base_date.strftime("%Y-%m-%d"), (base_date + timedelta(days=3)).strftime("%Y-%m-%d"), 0),
        ("成都天府租车", "成都", "Budget", base_date.strftime("%Y-%m-%d"), (base_date + timedelta(days=3)).strftime("%Y-%m-%d"), 0),
        ("西安长安租车", "西安", "Mid-tier", base_date.strftime("%Y-%m-%d"), (base_date + timedelta(days=3)).strftime("%Y-%m-%d"), 0),
        ("杭州西湖租车", "杭州", "Luxury", base_date.strftime("%Y-%m-%d"), (base_date + timedelta(days=3)).strftime("%Y-%m-%d"), 0),
        ("重庆山城租车", "重庆", "Budget", base_date.strftime("%Y-%m-%d"), (base_date + timedelta(days=3)).strftime("%Y-%m-%d"), 0),
    ]
    
    cursor.executemany("""
        INSERT INTO car_rentals (name, location, price_tier, start_date, end_date, booked)
        VALUES (?, ?, ?, ?, ?, ?)
    """, car_rentals_data)
    
    # The database keeps concise attraction records; detailed RAG prose lives in
    # faq_documents/china_city_attractions.md.
    trip_recommendations_data = [
        ("故宫博物院", "北京", "历史,宫殿,博物馆,亲子", "明清皇家宫殿建筑群，适合历史文化与古建筑主题游览，建议预留半天并提前确认实名预约要求。", 0),
        ("八达岭长城", "北京", "长城,历史,徒步,摄影", "北京代表性长城游览区，可按体力选择步行或辅助交通，往返市区和游览通常需要大半天。", 0),
        ("颐和园", "北京", "园林,湖泊,古建筑,休闲", "以昆明湖和万寿山为核心的皇家园林，适合园林审美、散步和亲子游览，建议安排半天。", 0),
        ("外滩", "上海", "城市景观,建筑,夜景,摄影", "黄浦江西岸的城市景观带，可观赏历史建筑群与浦东天际线，适合步行和夜景摄影。", 0),
        ("上海迪士尼度假区", "上海", "主题乐园,亲子,娱乐,度假", "大型主题乐园与度假区，适合亲子和娱乐主题行程，游玩前应通过官方渠道确认票务、预约与项目运营安排。", 0),
        ("豫园", "上海", "园林,老城厢,建筑,美食", "上海老城厢中的江南古典园林，可与周边历史街区组合游览，适合建筑、美食和城市文化主题。", 0),
        ("广州塔", "广州", "地标,城市景观,夜景,摄影", "珠江沿岸的广州城市地标，适合观景与夜景体验，高峰时段建议提前确认入场和天气条件。", 0),
        ("陈家祠", "广州", "岭南建筑,历史,雕刻,民俗", "集中展现岭南传统建筑装饰和民间工艺，适合建筑、历史与非遗主题游览。", 0),
        ("长隆旅游度假区", "广州", "主题乐园,动物,亲子,度假", "包含多种主题娱乐与动物观赏项目，适合亲子和多日休闲行程，各园区规则和开放情况应提前核对。", 0),
        ("世界之窗", "深圳", "主题公园,微缩景观,演出,亲子", "以世界地标微缩景观和主题演出为特色，适合家庭和轻松观光，夜间活动安排需以当天公告为准。", 0),
        ("深圳湾公园", "深圳", "滨海,骑行,日落,休闲", "贯穿深圳湾沿岸的开放式滨海空间，适合散步、骑行、观鸟和日落景观。", 0),
        ("仙湖植物园", "深圳", "植物园,自然,科普,徒步", "兼具植物保育、科普与山林景观，园区范围较大，适合自然观察和轻徒步并需提前规划接驳。", 0),
        ("成都大熊猫繁育研究基地", "成都", "大熊猫,动物,亲子,科普", "以大熊猫保护和科普展示闻名，动物活跃度受天气和时段影响，通常建议较早到访。", 0),
        ("武侯祠", "成都", "三国,历史,园林,文化", "以三国文化为核心的人文景区，可与锦里片区组合游览，适合历史文化爱好者。", 0),
        ("都江堰", "成都", "水利工程,世界遗产,历史,自然", "延续至今的古代水利工程，兼具工程史与山水景观价值，从成都市区出发适合一日游。", 0),
        ("秦始皇帝陵博物院", "西安", "兵马俑,考古,历史,博物馆", "以兵马俑坑等考古遗址展示为核心，是了解秦代历史的重要目的地，建议预留半天以上。", 0),
        ("西安城墙", "西安", "城墙,历史,骑行,夜景", "保存较完整的古代城市防御体系，可步行或按现场规则骑行，适合观察古城格局。", 0),
        ("大雁塔", "西安", "唐代,佛教,古建筑,文化", "唐代长安文化地标，可结合周边广场与街区游览，适合历史、建筑和夜景主题。", 0),
        ("西湖", "杭州", "湖泊,园林,步行,世界遗产", "杭州代表性湖泊文化景观，沿湖分布多处人文与自然节点，可步行、骑行或乘船组合游览。", 0),
        ("灵隐寺", "杭州", "寺院,历史,山林,文化", "位于山林环境中的历史寺院景区，适合宗教建筑和安静步行体验，节假日应预留交通时间。", 0),
        ("西溪国家湿地公园", "杭州", "湿地,生态,乘船,亲子", "以河港、池塘和湿地生态为特色，可选择步行与水上线路，适合自然观察和亲子活动。", 0),
        ("洪崖洞", "重庆", "山城,夜景,建筑,摄影", "依山临江的立体街区景观，夜间辨识度较高，热门时段应注意步行流线与返程交通。", 0),
        ("重庆动物园", "重庆", "动物,大熊猫,亲子,科普", "城市动物园与亲子科普目的地，可观察多类动物，具体展区开放和动物状态应以园方当日信息为准。", 0),
        ("武隆喀斯特旅游区", "重庆", "喀斯特,自然,峡谷,徒步", "以天然石桥、洞穴和峡谷地貌著称，距重庆中心城区较远，适合安排一日或多日自然景观行程。", 0),
    ]
    
    cursor.executemany("""
        INSERT INTO trip_recommendations (name, location, keywords, details, booked)
        VALUES (?, ?, ?, ?, ?)
    """, trip_recommendations_data)
    
    print("✓ Sample data populated successfully")
    print(f"  - {len(flights_data)} flights")
    print(f"  - {len(tickets_data)} tickets")
    print(f"  - {len(ticket_flights_data)} ticket-flight associations")
    print(f"  - {len(boarding_passes_data)} boarding passes")
    print(f"  - {len(hotels_data)} hotels")
    print(f"  - {len(car_rentals_data)} car rentals")
    print(f"  - {len(trip_recommendations_data)} trip recommendations")

def verify_database():
    """Verify the database was created correctly."""
    if not db_path.exists():
        print("✗ Database file not found!")
        return False
        
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    try:
        # Check if all tables exist
        tables = ["flights", "tickets", "ticket_flights", "boarding_passes", "hotels", "car_rentals", "trip_recommendations"]
        
        for table in tables:
            cursor.execute("SELECT COUNT(*) FROM {}".format(table))
            count = cursor.fetchone()[0]
            print(f"  ✓ Table '{table}': {count} records")
        
        # Test the specific query that was failing
        cursor.execute("""
            SELECT 
                t.ticket_no, t.book_ref,
                f.flight_id, f.flight_no, f.departure_airport, f.arrival_airport, f.scheduled_departure, f.scheduled_arrival,
                bp.seat_no, tf.fare_conditions
            FROM 
                tickets t
                JOIN ticket_flights tf ON t.ticket_no = tf.ticket_no
                JOIN flights f ON tf.flight_id = f.flight_id
                LEFT JOIN boarding_passes bp ON bp.ticket_no = t.ticket_no AND bp.flight_id = f.flight_id
            WHERE 
                t.passenger_id = '5102 899977'
        """)
        
        results = cursor.fetchall()
        print(f"  ✓ Test query successful: {len(results)} ticket(s) found for passenger '5102 899977'")
        
        return True
        
    except Exception as e:
        print(f"  ✗ Database verification failed: {e}")
        return False
    finally:
        conn.close()

if __name__ == "__main__":
    print("Initializing Multi-Agent RAG Customer Support Database...")
    print("=" * 60)
    
    init_database()
    
    print("\nVerifying database...")
    print("=" * 30)
    if verify_database():
        print("\n🎉 Database initialization completed successfully!")
        print(f"Database location: {db_path.absolute()}")
        print("\nYou can now run the customer support chat system:")
        print("poetry run python ./customer_support_chat/app/main.py")
    else:
        print("\n❌ Database initialization failed!")
        exit(1)
