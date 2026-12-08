#ifndef NETWORK_MQTT_H
#define NETWORK_MQTT_H

#include <cstring>
#include <ctime>
#include <cstdio>
#include "esp_wifi.h"
#include "esp_event.h"
#include "esp_netif.h"
#include "esp_sntp.h"
#include "esp_timer.h"
#include "esp_log.h"
#include "mqtt_client.h"
#include "cJSON.h"
#include "config.h"
#include "sensor_manager.h"

class NetworkManager {
private:
    static constexpr const char* TAG = "NET_MQTT";
    esp_mqtt_client_handle_t mqttClient = nullptr;
    bool wifiConnected   = false;
    bool mqttStarted     = false;
    bool mqttConnected   = false;
    uint64_t lastWifiRetryMs = 0;
    uint32_t eventCounter    = 0;

    static void wifiEventHandler(void* arg, esp_event_base_t base, int32_t id, void* data) {
        auto* self = static_cast<NetworkManager*>(arg);
        if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
            esp_wifi_connect();
        } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
            self->wifiConnected = false;
            ESP_LOGW(TAG, "Mat ket noi Wi-Fi, se thu lai sau 10s...");
        } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
            auto* event = static_cast<ip_event_got_ip_t*>(data);
            self->wifiConnected = true;
            ESP_LOGI(TAG, "Da vao Wi-Fi! IP ESP32: " IPSTR, IP2STR(&event->ip_info.ip));
        }
    }

    static void mqttEventHandler(void* arg, esp_event_base_t base, int32_t id, void* data) {
        auto* self = static_cast<NetworkManager*>(arg);
        switch (static_cast<esp_mqtt_event_id_t>(id)) {
            case MQTT_EVENT_CONNECTED:
                self->mqttConnected = true;
                ESP_LOGI(TAG, "Da ket noi Edge MQTT Broker (%s)", MQTT_BROKER_URI);
                break;
            case MQTT_EVENT_DISCONNECTED:
                self->mqttConnected = false;
                ESP_LOGW(TAG, "Ngat ket noi Edge MQTT Broker");
                break;
            default:
                break;
        }
    }

    void formatISOTimestamp(char* out, size_t len) {
        time_t now = 0;
        struct tm timeinfo = {};
        time(&now);
        localtime_r(&now, &timeinfo);

        if (timeinfo.tm_year >= (2024 - 1900)) {
            strftime(out, len, "%Y-%m-%dT%H:%M:%S+07:00", &timeinfo);
        } else {
            uint64_t sec = esp_timer_get_time() / 1000000ULL;
            snprintf(out, len, "uptime_%llus", sec);
        }
    }

public:
    void begin() {
        ESP_ERROR_CHECK(esp_netif_init());
        ESP_ERROR_CHECK(esp_event_loop_create_default());
        esp_netif_create_default_wifi_sta();

        wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
        ESP_ERROR_CHECK(esp_wifi_init(&cfg));

        ESP_ERROR_CHECK(esp_event_handler_instance_register(
            WIFI_EVENT, ESP_EVENT_ANY_ID, &wifiEventHandler, this, nullptr));
        ESP_ERROR_CHECK(esp_event_handler_instance_register(
            IP_EVENT, IP_EVENT_STA_GOT_IP, &wifiEventHandler, this, nullptr));

        wifi_config_t wifiCfg = {};
        std::strncpy(reinterpret_cast<char*>(wifiCfg.sta.ssid), WIFI_SSID, sizeof(wifiCfg.sta.ssid));
        std::strncpy(reinterpret_cast<char*>(wifiCfg.sta.password), WIFI_PASS, sizeof(wifiCfg.sta.password));

        ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
        ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &wifiCfg));
        ESP_ERROR_CHECK(esp_wifi_start());

        // Đồng bộ giờ Việt Nam UTC+7
        setenv("TZ", "ICT-7", 1);
        tzset();
        esp_sntp_setoperatingmode(ESP_SNTP_OPMODE_POLL);
        esp_sntp_setservername(0, "pool.ntp.org");
        esp_sntp_init();

        esp_mqtt_client_config_t mqttCfg = {};
        mqttCfg.broker.address.uri = MQTT_BROKER_URI;
        mqttCfg.credentials.client_id = NODE_ID;
        mqttClient = esp_mqtt_client_init(&mqttCfg);
        esp_mqtt_client_register_event(
            mqttClient, static_cast<esp_mqtt_event_id_t>(ESP_EVENT_ANY_ID), &mqttEventHandler, this);
    }

    // Cơ chế tự kết nối lại không chặn mỗi 10s (kế thừa AgWiFiConnector.cpp)
    void handle(uint64_t nowMs) {
        if (!wifiConnected) {
            if (nowMs - lastWifiRetryMs >= WIFI_RETRY_INTERVAL_MS) {
                lastWifiRetryMs = nowMs;
                esp_wifi_connect();
            }
            return;
        }
        if (!mqttStarted && mqttClient != nullptr) {
            esp_mqtt_client_start(mqttClient);
            mqttStarted = true;
        }
    }

    bool publishTelemetry(const AirGradientData& agData) {
        if (!mqttConnected || !agData.valid) return false;

        eventCounter++;
        uint64_t nowMs = esp_timer_get_time() / 1000ULL;

        char eventId[64];
        snprintf(eventId, sizeof(eventId), "%s_%llu_%lu",
                 NODE_ID, nowMs, static_cast<unsigned long>(eventCounter));

        char ts[36];
        formatISOTimestamp(ts, sizeof(ts));

        // Ánh xạ schema AirGradient (atmp, rhum, rco2) -> edge_service.py
        cJSON* root = cJSON_CreateObject();
        cJSON_AddStringToObject(root, "node_id", NODE_ID);
        cJSON_AddStringToObject(root, "event_id", eventId);
        cJSON_AddStringToObject(root, "timestamp", ts);
        cJSON_AddNumberToObject(root, "temperature", agData.atmp);
        cJSON_AddNumberToObject(root, "humidity", agData.rhum);
        cJSON_AddNumberToObject(root, "co2_level", agData.rco2);

        char* payload = cJSON_PrintUnformatted(root);
        int msgId = esp_mqtt_client_publish(mqttClient, MQTT_TOPIC, payload, 0, 1, 0);

        if (msgId >= 0) {
            ESP_LOGI(TAG, "[MQTT TX] %s -> %s", MQTT_TOPIC, payload);
        }

        cJSON_free(payload);
        cJSON_Delete(root);
        return msgId >= 0;
    }
};

#endif