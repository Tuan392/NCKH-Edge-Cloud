import os
import sqlite3
import time
from datetime import datetime, timezone
from dotenv import load_dotenv
from influxdb_client import InfluxDBClient, Point
from influxdb_client.client.write_api import SYNCHRONOUS

load_dotenv()

INFLUX_URL = os.getenv("INFLUX_URL")
INFLUX_TOKEN = os.getenv("INFLUX_TOKEN")
INFLUX_ORG = os.getenv("INFLUX_ORG")
INFLUX_BUCKET = os.getenv("INFLUX_BUCKET")
DB_PATH = "edge_buffer.db"
BATCH_SIZE = 50
SYNC_INTERVAL = 5


def parse_safe_timestamp(ts_str: str) -> datetime:
    """Chuyển đổi chuỗi ISO timestamp; nếu ESP32 gửi dạng uptime_xxx thì dùng giờ UTC hiện tại."""
    try:
        return datetime.fromisoformat(str(ts_str).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return datetime.now(timezone.utc)


def lay_ban_ghi_chua_dong_bo(limit=BATCH_SIZE):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("""
        SELECT event_id, node_id, temperature, humidity, co2_level, timestamp, alert_status, latency_ms
        FROM sensor_logs
        WHERE sync_status = 0
        ORDER BY rowid ASC
        LIMIT ?
    """, (limit,))
    rows = cur.fetchall()
    conn.close()
    return rows


def danh_dau_da_dong_bo(event_ids):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.executemany(
        "UPDATE sensor_logs SET sync_status = 1 WHERE event_id = ?",
        [(eid,) for eid in event_ids]
    )
    conn.commit()
    conn.close()


def dong_bo_len_cloud(write_api):
    rows = lay_ban_ghi_chua_dong_bo()
    if not rows:
        return

    points = []
    event_ids = []
    for row in rows:
        eid, node_id, temp, hum, co2, ts, alert_status, latency_ms = row
        safe_time = parse_safe_timestamp(ts)
        p = (
            Point("lab_environment")
            .tag("node_id", node_id)
            .tag("alert_status", alert_status)
            .field("temperature", float(temp))
            .field("humidity", float(hum))
            .field("co2_level", float(co2))
            .field("edge_latency_ms", float(latency_ms))
            .time(safe_time)
        )
        points.append(p)
        event_ids.append(eid)

    t_bat_dau = time.perf_counter()
    try:
        write_api.write(bucket=INFLUX_BUCKET, org=INFLUX_ORG, record=points)
        thoi_gian_ms = round((time.perf_counter() - t_bat_dau) * 1000, 2)
        danh_dau_da_dong_bo(event_ids)
        print(f"[SYNC OK] Da dong bo {len(event_ids)} ban ghi len Cloud trong {thoi_gian_ms} ms")
    except Exception as e:
        print(f"[OFFLINE] Chua the ket noi Cloud ({type(e).__name__}: {e}) -> Giu lai {len(event_ids)} ban ghi trong SQLite")


if __name__ == "__main__":
    client = InfluxDBClient(url=INFLUX_URL, token=INFLUX_TOKEN, org=INFLUX_ORG, timeout=10_000)
    write_api = client.write_api(write_options=SYNCHRONOUS)
    print(f"[SYNC WORKER] Bat dau theo doi {DB_PATH} -> Bucket '{INFLUX_BUCKET}'...")

    try:
        while True:
            dong_bo_len_cloud(write_api)
            time.sleep(SYNC_INTERVAL)
    except KeyboardInterrupt:
        print("\n[SYNC WORKER] Da dung bo dong bo.")
        client.close()