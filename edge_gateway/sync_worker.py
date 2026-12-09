
import os
import sqlite3
import time
from pathlib import Path
from datetime import datetime, timezone

from dotenv import load_dotenv
from influxdb_client import InfluxDBClient, Point
from influxdb_client.client.write_api import SYNCHRONOUS

# ==============================
# CONFIGURATION
# ==============================

BASE_DIR = Path(__file__).resolve().parent

# Doc .env nam trong edge_gateway
load_dotenv(BASE_DIR / ".env")

INFLUX_URL = os.getenv("INFLUX_URL")
INFLUX_TOKEN = os.getenv("INFLUX_TOKEN")
INFLUX_ORG = os.getenv("INFLUX_ORG")
INFLUX_BUCKET = os.getenv("INFLUX_BUCKET")

# Dung chung SQLite voi edge_service.py
DB_PATH = BASE_DIR / "edge_buffer.db"

BATCH_SIZE = 50
SYNC_INTERVAL = 5
RETRY_INTERVAL = 5


# ==============================
# CHECK CONFIGURATION
# ==============================

def kiem_tra_cau_hinh():
    config = {
        "INFLUX_URL": INFLUX_URL,
        "INFLUX_TOKEN": INFLUX_TOKEN,
        "INFLUX_ORG": INFLUX_ORG,
        "INFLUX_BUCKET": INFLUX_BUCKET
    }

    missing = [
        key for key, value in config.items()
        if not value
    ]

    if missing:
        raise ValueError(
            "Thieu cau hinh trong .env: "
            + ", ".join(missing)
        )


# ==============================
# TIMESTAMP
# ==============================

def parse_safe_timestamp(ts_str: str) -> datetime:
    try:
        dt = datetime.fromisoformat(
            str(ts_str).replace("Z", "+00:00")
        )

        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)

        return dt

    except (ValueError, TypeError):
        return datetime.now(timezone.utc)


# ==============================
# SQLITE
# ==============================

def lay_ban_ghi_chua_dong_bo():
    with sqlite3.connect(DB_PATH, timeout=30) as conn:
        rows = conn.execute("""
            SELECT event_id, node_id, temperature,
                   humidity, co2_level, timestamp,
                   alert_status, latency_ms
            FROM sensor_logs
            WHERE sync_status = 0
            ORDER BY rowid ASC
            LIMIT ?
        """, (BATCH_SIZE,)).fetchall()

    return rows


def dem_ban_ghi_cho():
    with sqlite3.connect(DB_PATH, timeout=30) as conn:
        count = conn.execute("""
            SELECT COUNT(*)
            FROM sensor_logs
            WHERE sync_status = 0
        """).fetchone()[0]

    return count


def danh_dau_da_dong_bo(event_ids):
    with sqlite3.connect(DB_PATH, timeout=30) as conn:
        conn.executemany("""
            UPDATE sensor_logs
            SET sync_status = 1
            WHERE event_id = ?
        """, [(eid,) for eid in event_ids])


# ==============================
# SYNC TO INFLUXDB CLOUD
# ==============================

def dong_bo_len_cloud(write_api):
    rows = lay_ban_ghi_chua_dong_bo()

    if not rows:
        return False

    points = []
    event_ids = []

    for row in rows:
        eid, node_id, temp, hum, co2, ts, alert, latency = row

        safe_time = parse_safe_timestamp(ts)

        point = (
            Point("lab_environment")
            .tag("node_id", node_id)
            .tag("event_id", eid)
            .tag("alert_status", alert)
            .field("temperature", float(temp))
            .field("humidity", float(hum))
            .field("co2_level", float(co2))
            .field("edge_latency_ms", float(latency or 0))
            .time(safe_time)
        )

        points.append(point)
        event_ids.append(eid)

    start = time.perf_counter()

    # Gui du lieu len Cloud
    write_api.write(
        bucket=INFLUX_BUCKET,
        org=INFLUX_ORG,
        record=points
    )

    elapsed = round(
        (time.perf_counter() - start) * 1000, 2
    )

    # Chi danh dau sau khi ghi Cloud thanh cong
    danh_dau_da_dong_bo(event_ids)

    print(
        f"[SYNC OK] Da dong bo {len(event_ids)} "
        f"ban ghi len Cloud trong {elapsed} ms"
    )

    return True


# ==============================
# MAIN WORKER
# ==============================

def main():
    kiem_tra_cau_hinh()

    if not DB_PATH.exists():
        raise FileNotFoundError(
            f"Khong tim thay SQLite: {DB_PATH}"
        )

    print("=" * 55)
    print("[SYNC WORKER] Continuous Edge-Cloud Synchronization")
    print(f"[DATABASE] {DB_PATH}")
    print(f"[CLOUD] {INFLUX_URL}")
    print(f"[BUCKET] {INFLUX_BUCKET}")
    print(f"[INTERVAL] {SYNC_INTERVAL} seconds")
    print("=" * 55)

    client = InfluxDBClient(
        url=INFLUX_URL,
        token=INFLUX_TOKEN,
        org=INFLUX_ORG,
        timeout=10000
    )

    write_api = client.write_api(
        write_options=SYNCHRONOUS
    )

    try:
        while True:
            try:
                pending = dem_ban_ghi_cho()

                if pending > 0:
                    print(
                        f"[PENDING] {pending} ban ghi dang cho dong bo"
                    )

                    dong_bo_len_cloud(write_api)

                else:
                    print("[IDLE] Khong co du lieu moi")

                time.sleep(SYNC_INTERVAL)

            except KeyboardInterrupt:
                raise

            except Exception as e:
                print(
                    f"[OFFLINE/ERROR] {type(e).__name__}: {e}"
                )
                print(
                    f"[RETRY] Thu lai sau {RETRY_INTERVAL} giay..."
                )

                time.sleep(RETRY_INTERVAL)

    except KeyboardInterrupt:
        print("\n[SYNC WORKER] Dang dung...")

    finally:
        write_api.close()
        client.close()
        print("[SYNC WORKER] Da dong ket noi Cloud.")


if __name__ == "__main__":
    main()
