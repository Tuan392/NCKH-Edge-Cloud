import json
import sqlite3
import time
from collections import deque
import paho.mqtt.client as mqtt

MQTT_BROKER = "localhost"
MQTT_PORT = 1883
MQTT_TOPIC = "lab/+/sensors"
DB_PATH = "edge_buffer.db"

T_MAX = 30.0
H_MAX = 75.0
CO2_THRESHOLD = 1000.0

bo_loc_nhiet = deque(maxlen=3)
bo_loc_am = deque(maxlen=3)
bo_loc_co2 = deque(maxlen=3)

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
    conn.commit()
    conn.close()

def luu_ban_ghi(data, alert_status, latency_ms):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("""
        INSERT OR IGNORE INTO sensor_logs
        (event_id, node_id, temperature, humidity, co2_level, timestamp, alert_status, latency_ms, sync_status)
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
    print(f"[EDGE] Da ket noi MQTT Broker (code={reason_code})")
    client.subscribe(MQTT_TOPIC)

def on_message(client, userdata, msg):
    t_nhan = time.perf_counter()
    try:
        data = json.loads(msg.payload.decode("utf-8"))
        bo_loc_nhiet.append(float(data["temperature"]))
        bo_loc_am.append(float(data["humidity"]))
        bo_loc_co2.append(float(data["co2_level"]))

        nhiet_tb = sum(bo_loc_nhiet) / len(bo_loc_nhiet)
        am_tb = sum(bo_loc_am) / len(bo_loc_am)
        co2_tb = sum(bo_loc_co2) / len(bo_loc_co2)

        ly_do = []
        if nhiet_tb > T_MAX:
            ly_do.append(f"Nhiet do={nhiet_tb:.1f}C")
        if am_tb > H_MAX:
            ly_do.append(f"Do am={am_tb:.1f}%")
        if co2_tb > CO2_THRESHOLD:
            ly_do.append(f"CO2/Khi={co2_tb:.0f}ppm")

        alert_status = "Bat thuong" if ly_do else "Binh thuong"
        latency_ms = round((time.perf_counter() - t_nhan) * 1000, 3)

        luu_ban_ghi(data, alert_status, latency_ms)

        if alert_status == "Bat thuong":
            print(f"[CANH BAO CUC BO] {data['node_id']} | {', '.join(ly_do)} | Tre xu ly: {latency_ms} ms")
        else:
            print(f"[OK] {data['node_id']} | T={data['temperature']}C H={data['humidity']}% CO2={data['co2_level']}ppm | Luu SQLite (sync=0)")
    except Exception as e:
        print(f"[LOI] Khong xu ly duoc goi tin: {e}")

if __name__ == "__main__":
    khoi_tao_db()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(MQTT_BROKER, MQTT_PORT, 60)
    print("[EDGE] Dang lang nghe du lieu cam bien...")
    client.loop_forever()