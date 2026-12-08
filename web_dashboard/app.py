
import os
import json
import csv
import io
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv
from influxdb_client import InfluxDBClient


# =========================
# 1. ĐƯỜNG DẪN VÀ CẤU HÌNH
# =========================

BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent

ENV_FILE = PROJECT_DIR / "edge_gateway" / ".env"
load_dotenv(ENV_FILE)

INFLUX_URL = os.getenv("INFLUX_URL")
INFLUX_TOKEN = os.getenv("INFLUX_TOKEN")
INFLUX_ORG = os.getenv("INFLUX_ORG")
INFLUX_BUCKET = os.getenv("INFLUX_BUCKET", "lab_monitoring")

DEVICES_FILE = BASE_DIR / "devices.json"
CONFIG_FILE = BASE_DIR / "config.json"

# Khởi tạo InfluxDB nếu đã có đủ cấu hình
client = None
query_api = None

if INFLUX_URL and INFLUX_TOKEN and INFLUX_ORG:
    client = InfluxDBClient(
        url=INFLUX_URL,
        token=INFLUX_TOKEN,
        org=INFLUX_ORG
    )
    query_api = client.query_api()


# =========================
# 2. KHỞI TẠO FASTAPI
# =========================

app = FastAPI(title="Multi-Device Edge-Cloud Manager")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"]
)


# =========================
# 3. HÀM ĐỌC VÀ GHI JSON
# =========================

def load_json(path, default):
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return default


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# =========================
# 4. MODEL DỮ LIỆU
# =========================

class ThresholdConfig(BaseModel):
    temp_max: float
    hum_max: float
    co2_max: float


class DeviceRegister(BaseModel):
    node_id: str
    display_name: str
    location: str = ""


# =========================
# 5. DASHBOARD
# =========================

@app.get("/", response_class=HTMLResponse)
def serve_dashboard():
    index_file = BASE_DIR / "index.html"

    if not index_file.exists():
        raise HTTPException(
            status_code=404,
            detail="Không tìm thấy web_dashboard/index.html"
        )

    return HTMLResponse(
        content=index_file.read_text(encoding="utf-8")
    )

# =========================
# 6. QUẢN LÝ CẤU HÌNH
# =========================

@app.get("/api/config")
def get_config():
    return load_json(
        CONFIG_FILE,
        {
            "temp_max": 30.0,
            "hum_max": 75.0,
            "co2_max": 1000.0
        }
    )


@app.post("/api/config")
def update_config(cfg: ThresholdConfig):
    data = cfg.model_dump()
    save_json(CONFIG_FILE, data)

    return {
        "status": "updated",
        "config": data
    }


# =========================
# 7. QUẢN LÝ THIẾT BỊ
# =========================

@app.get("/api/devices")
def get_devices():
    # Lấy thông tin tên và vị trí đã đăng ký thủ công
    devices = load_json(DEVICES_FILE, {})

    if query_api is None:
        return devices

    # Tìm các node_id đã gửi dữ liệu lên InfluxDB
    flux_query = f'''
    from(bucket: "{INFLUX_BUCKET}")
      |> range(start: -30d)
      |> filter(fn: (r) => r._measurement == "lab_environment")
      |> keep(columns: ["node_id"])
      |> group()
      |> distinct(column: "node_id")
    '''

    try:
        tables = query_api.query(flux_query, org=INFLUX_ORG)

        for table in tables:
            for record in table.records:
                node_id = record.values.get("node_id")

                if not node_id:
                    node_id = record.get_value()

                if node_id:
                    node_id = str(node_id)

                    if node_id not in devices:
                        devices[node_id] = {
                            "display_name": node_id,
                            "location": ""
                        }

    except Exception as e:
        print(f"[DEVICE DISCOVERY ERROR] {e}")

    return devices


@app.post("/api/devices")
def register_device(dev: DeviceRegister):
    devices = load_json(DEVICES_FILE, {})

    devices[dev.node_id.strip()] = {
        "display_name": dev.display_name.strip(),
        "location": dev.location.strip()
    }

    save_json(DEVICES_FILE, devices)

    return {
        "status": "registered",
        "devices": devices
    }


@app.delete("/api/devices/{node_id}")
def delete_device(node_id: str):
    devices = load_json(DEVICES_FILE, {})

    if node_id in devices:
        del devices[node_id]
        save_json(DEVICES_FILE, devices)

    return {
        "status": "deleted",
        "devices": devices
    }


# =========================
# 8. TRUY VẤN LỊCH SỬ
# =========================

@app.get("/api/history")
def get_history(minutes: int = 30, node_id: str = "ALL"):

    if query_api is None:
        raise HTTPException(
            status_code=503,
            detail="InfluxDB chưa được cấu hình. Kiểm tra file edge_gateway/.env"
        )

    if minutes <= 0:
        raise HTTPException(
            status_code=400,
            detail="minutes phải lớn hơn 0"
        )

    node_filter = (
        f'|> filter(fn: (r) => r.node_id == "{node_id}")'
        if node_id != "ALL"
        else ""
    )

    flux_query = f'''
    from(bucket: "{INFLUX_BUCKET}")
      |> range(start: -{minutes}m)
      |> filter(fn: (r) => r._measurement == "lab_environment")
      {node_filter}
      |> pivot(
          rowKey: ["_time"],
          columnKey: ["_field"],
          valueColumn: "_value"
      )
      |> sort(columns: ["_time"], desc: false)
    '''

    try:
        tables = query_api.query(
            flux_query,
            org=INFLUX_ORG
        )
    except Exception as e:
        raise HTTPException(
            status_code=502,
            detail=f"Lỗi truy vấn InfluxDB: {str(e)}"
        )

    devices = load_json(DEVICES_FILE, {})
    records = []

    for table in tables:
        for row in table.records:
            nid = row.values.get("node_id", "unknown")
            dev_info = devices.get(nid, {})

            display_name = dev_info.get("display_name", nid)

            records.append({
                "time": row.get_time().strftime("%H:%M:%S"),
                "full_time": row.get_time().isoformat(),
                "node_id": nid,
                "device_name": display_name,
                "alert_status": row.values.get(
                    "alert_status", "NORMAL"
                ),
                "temperature": round(
                    float(row.values.get("temperature") or 0), 2
                ),
                "humidity": round(
                    float(row.values.get("humidity") or 0), 2
                ),
                "co2_level": round(
                    float(row.values.get("co2_level") or 0), 1
                ),
                "edge_latency_ms": round(
                    float(row.values.get("edge_latency_ms") or 0), 3
                )
            })

    return records


# =========================
# 9. XUẤT BÁO CÁO CSV
# =========================

@app.get("/api/export-csv")
def export_csv(minutes: int = 60, node_id: str = "ALL"):

    data = get_history(minutes, node_id)

    output = io.StringIO()

    writer = csv.DictWriter(
        output,
        fieldnames=[
            "full_time",
            "node_id",
            "device_name",
            "temperature",
            "humidity",
            "co2_level",
            "edge_latency_ms",
            "alert_status"
        ]
    )

    writer.writeheader()
    writer.writerows(data)

    output.seek(0)

    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={
            "Content-Disposition":
            f"attachment; filename=cloud_report_{node_id}_{minutes}m.csv"
        }
    )
