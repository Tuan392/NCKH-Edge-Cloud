#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "nvs_flash.h"
#include "esp_timer.h"
#include "esp_log.h"
#include "driver/gpio.h"
#include "config.h"
#include "sensor_manager.h"
#include "network_mqtt.h"

static const char* TAG = "LAB_NODE";

static void initStatusLed() {
    gpio_config_t io_conf = {};
    io_conf.pin_bit_mask = (1ULL << STATUS_LED_GPIO);
    io_conf.mode = GPIO_MODE_OUTPUT;
    gpio_config(&io_conf);
    gpio_set_level(STATUS_LED_GPIO, 0);
}

// Máy trạng thái LED cảnh báo cục bộ (kế thừa AgStateMachine.cpp)
static void updateLocalAlertState(const AirGradientData& data) {
    if (!data.valid) {
        gpio_set_level(STATUS_LED_GPIO, 0);
        return;
    }
    bool isAlert = (data.atmp > TEMP_WARN_THRESHOLD) ||
                   (data.rhum > HUM_WARN_THRESHOLD)  ||
                   (data.rco2 > CO2_RED_PPM);
    gpio_set_level(STATUS_LED_GPIO, isAlert ? 1 : 0);
}

extern "C" void app_main(void) {
    esp_err_t ret = nvs_flash_init();
    if (ret == ESP_ERR_NVS_NO_FREE_PAGES || ret == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        ret = nvs_flash_init();
    }
    ESP_ERROR_CHECK(ret);

    initStatusLed();
    ESP_LOGI(TAG, "=== KHOI DONG NUT CAM BIEN ESP32-S3 (ESP-IDF v5.5.5) ===");

    static SensorManager sensorMgr;
    static NetworkManager netMgr;

    sensorMgr.begin();
    netMgr.begin();

    uint64_t lastSensorReadMs  = 0;
    uint64_t lastMqttPublishMs = 0;

    while (true) {
        uint64_t nowMs = esp_timer_get_time() / 1000ULL;

        // Tác vụ 1: Duy trì kết nối mạng không chặn
        netMgr.handle(nowMs);

        // Tác vụ 2: Lịch đọc & lọc nhiễu cảm biến (AgSchedule pattern)
        if (nowMs - lastSensorReadMs >= SENSOR_READ_INTERVAL_MS) {
            lastSensorReadMs = nowMs;
            sensorMgr.sample();
            AirGradientData current = sensorMgr.getFilteredData();
            updateLocalAlertState(current);
        }

        // Tác vụ 3: Lịch đẩy bản tin MQTT về Edge Gateway
        if (nowMs - lastMqttPublishMs >= MQTT_PUBLISH_INTERVAL_MS) {
            lastMqttPublishMs = nowMs;
            AirGradientData filtered = sensorMgr.getFilteredData();
            if (filtered.valid) {
                netMgr.publishTelemetry(filtered);
            }
        }

        vTaskDelay(pdMS_TO_TICKS(50));
    }
}