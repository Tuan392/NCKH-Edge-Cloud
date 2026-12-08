#ifndef CONFIG_H
#define CONFIG_H

#include "driver/gpio.h"

// 1. Thông số mạng Wi-Fi 2.4GHz & Edge Gateway (đã điền theo ipconfig của bạn)
#define WIFI_SSID               "kinggu"
#define WIFI_PASS               "toiyeuvn"
#define MQTT_BROKER_URI         "mqtt://192.168.1.6:1883"

// 2. Định danh Node & Topic khớp với edge_service.py (lab/+/sensors)
#define NODE_ID                 "esp32_lab306_01"
#define MQTT_TOPIC              "lab/esp32_lab306_01/sensors"

// 3. Chân cắm phần cứng ESP32-S3
#define DHT_GPIO                GPIO_NUM_6   // Chân DATA của DHT22 nối GPIO 6
#define STATUS_LED_GPIO         GPIO_NUM_2   // Đèn LED cảnh báo cục bộ GPIO 2

// 4. Chu kỳ lập lịch không chặn (kế thừa AgSchedule.cpp - đơn vị ms)
#define SENSOR_READ_INTERVAL_MS     2000ULL  // Đọc DHT22 mỗi 2 giây
#define MQTT_PUBLISH_INTERVAL_MS    5000ULL  // Gửi lên Edge mỗi 5 giây
#define WIFI_RETRY_INTERVAL_MS      10000ULL // Thử nối lại Wi-Fi mỗi 10s (AgWiFiConnector)

// 5. Ngưỡng cảnh báo cục bộ (edge_service.py & thang CO2 AirGradient)
#define TEMP_WARN_THRESHOLD     30.0f
#define HUM_WARN_THRESHOLD      75.0f
#define CO2_RED_PPM             1000.0f

#endif