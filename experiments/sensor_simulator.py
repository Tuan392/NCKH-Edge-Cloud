import json
import random
import time
import uuid
from datetime import datetime, timezone
import paho.mqtt.client as mqtt

MQTT_BROKER = "localhost"
MQTT_PORT = 1883
NODE_ID = "esp32_lab306_01"
MQTT_TOPIC = f"lab/{NODE_ID}/sensors"

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
client.connect(MQTT_BROKER, MQTT_PORT, 60)

dem = 0
print(f"[SIMULATOR] Bat dau gia lap {NODE_ID} gui len {MQTT_TOPIC}...")

while True:
    dem += 1
    dot_bat_thuong = (dem % 6 in (4, 5, 0))

    payload = {
        "event_id": str(uuid.uuid4()),
        "node_id": NODE_ID,
        "temperature": round(random.uniform(32.0, 36.0) if dot_bat_thuong else random.uniform(25.0, 27.5), 2),
        "humidity": round(random.uniform(55.0, 68.0), 2),
        "co2_level": round(random.uniform(1150.0, 1400.0) if dot_bat_thuong else random.uniform(450.0, 650.0), 1),
        "timestamp": datetime.now(timezone.utc).isoformat()
    }

    client.publish(MQTT_TOPIC, json.dumps(payload), qos=1)
    print(f"[GUI #{dem}] T={payload['temperature']}C | H={payload['humidity']}% | CO2={payload['co2_level']}ppm")
    time.sleep(2)