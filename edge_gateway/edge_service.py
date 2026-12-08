
import json
import sqlite3
import time
from collections import deque, defaultdict

import paho.mqtt.client as mqtt

MQTT_BROKER = "localhost"
MQTT_PORT = 1883
MQTT_TOPIC = "lab/+/sensors"
DB_PATH = "edge_buffer.db"

T_MAX = 30.0
H_MAX = 75.0
CO2_THRESHOLD = 1000.0

# Bộ lọc riêng cho từng thiết bị
device_filters = defaultdict(lambda: {
    "temperature": deque(maxlen=3),
    "humidity": deque(maxlen=3),
    "co2": deque(maxlen=3)
})

def khoi_tao_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS sensor_logs (
            event_id TEXT PRIMARY KEY,
            node_id TEXT,
            temperature REAL,
            humidity REAL,
            co2_level REAL,
            timestamp TEXT,
            alert_status TEXT,
            latency_ms REAL,
            sync_status INTEGER DEFAULT 0
        )
    """)

    # Bảng đăng ký thiết bị tự động
    cur.execute("""
        CREATE TABLE IF NOT EXISTS devices (
            node_id TEXT PRIMARY KEY,
            first_seen TEXT DEFAULT CURRENT_TIMESTAMP,
            last_seen TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.commit()
    conn.close()


def dang_ky_thiet_bi(node_id):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute("""
        INSERT INTO devices (node_id)
        VALUES (?)
        ON CONFLICT(node_id)
        DO UPDATE SET last_seen = CURRENT_TIMESTAMP
    """, (node_id,))

    conn.commit()
    conn.close()


def luu_ban_ghi(data, alert_status, latency_ms):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute("""
        INSERT OR IGNORE INTO sensor_logs
        (event_id, node_id, temperature, humidity, co2_level,
         timestamp, alert_status, latency_ms, sync_status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
    """, (
        data["event_id"],
        data["node_id"],
        data["temperature"],
        data["humidity"],
        data["co2_level"],
        data["timestamp"],
        alert_status,
        latency_ms
    ))

    conn.commit()
    conn.close()


def on_connect(client, userdata, flags, reason_code, properties):
    print(f"[EDGE] MQTT connected (code={reason_code})")
    client.subscribe(MQTT_TOPIC)


def on_message(client, userdata, msg):
    t_nhan = time.perf_counter()

    try:
        data = json.loads(msg.payload.decode("utf-8"))

        node_id = str(data["node_id"]).strip()

        if not node_id:
            raise ValueError("node_id rong")

        # Kiểm tra topic có khớp node_id trong payload
        expected_topic = f"lab/{node_id}/sensors"
        if msg.topic != expected_topic:
            raise ValueError("MQTT topic khong khop node_id")

        nhiet = float(data["temperature"])
        am = float(data["humidity"])
        co2 = float(data["co2_level"])

        if "event_id" not in data or "timestamp" not in data:
            raise ValueError("Thieu event_id hoac timestamp")

        # Tự đăng ký thiết bị mới
        dang_ky_thiet_bi(node_id)

        # Lọc riêng từng thiết bị
        filters = device_filters[node_id]
        filters["temperature"].append(nhiet)
        filters["humidity"].append(am)
        filters["co2"].append(co2)

        nhiet_tb = sum(filters["temperature"]) / len(filters["temperature"])
        am_tb = sum(filters["humidity"]) / len(filters["humidity"])
        co2_tb = sum(filters["co2"]) / len(filters["co2"])

        ly_do = []

        if nhiet_tb > T_MAX:
            ly_do.append(f"Nhiet do={nhiet_tb:.1f}C")

        if am_tb > H_MAX:
            ly_do.append(f"Do am={am_tb:.1f}%")

        if co2_tb > CO2_THRESHOLD:
            ly_do.append(f"CO2={co2_tb:.0f}ppm")

        alert_status = "Bat thuong" if ly_do else "Binh thuong"

        latency_ms = round(
            (time.perf_counter() - t_nhan) * 1000, 3
        )

        luu_ban_ghi(data, alert_status, latency_ms)

        if alert_status == "Bat thuong":
            print(
                f"[CANH BAO] {node_id} | "
                f"{', '.join(ly_do)} | {latency_ms} ms"
            )
        else:
            print(
                f"[OK] {node_id} | "
                f"T={nhiet}C H={am}% CO2={co2}ppm"
            )

    except Exception as e:
        print(f"[LOI] Khong xu ly duoc goi tin: {e}")


if __name__ == "__main__":
    khoi_tao_db()

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.on_connect = on_connect
    client.on_message = on_message

    client.connect(MQTT_BROKER, MQTT_PORT, 60)

    print("[EDGE] Dang lang nghe du lieu tu tat ca thiet bi...")
    client.loop_forever()
 