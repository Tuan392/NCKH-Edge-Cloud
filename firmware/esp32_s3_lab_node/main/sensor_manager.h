#ifndef SENSOR_MANAGER_H
#define SENSOR_MANAGER_H

#include <cmath>
#include <cstdint>
#include "driver/gpio.h"
#include "esp_rom_sys.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "config.h"

// Giữ nguyên tên trường gốc AirGradient để ánh xạ sang Edge
struct AirGradientData {
    float atmp;   // Nhiệt độ (°C) -> temperature
    float rhum;   // Độ ẩm (%) -> humidity
    float rco2;   // CO2 (ppm) -> co2_level
    bool valid;
};

class SensorManager {
private:
    static constexpr const char* TAG = "SENSOR_MGR";
    static constexpr int WINDOW_SIZE = 3; // Cửa sổ trượt 3 mẫu lọc nhiễu (AgValue)

    float tempBuf[WINDOW_SIZE] = {0};
    float humBuf[WINDOW_SIZE]  = {0};
    int sampleCount = 0;
    int bufIndex    = 0;
    int errorStreak = 0;
    portMUX_TYPE dhtMux = portMUX_INITIALIZER_UNLOCKED;

    int waitForLevel(int expectedLevel, int timeoutUs) {
        int elapsed = 0;
        while (gpio_get_level(DHT_GPIO) != expectedLevel) {
            if (elapsed >= timeoutUs) return -1;
            esp_rom_delay_us(1);
            elapsed++;
        }
        return elapsed;
    }

    // Đọc giao thức 1-wire DHT22 chuẩn thời gian thực trên ESP-IDF
    bool readRawDHT22(float& temperature, float& humidity) {
        uint8_t data[5] = {0};

       // Tín hiệu khởi động giao tiếp chuẩn 2ms từ ESP32-S3
            gpio_set_level(DHT_GPIO, 0);
            esp_rom_delay_us(2000);
            gpio_set_level(DHT_GPIO, 1);
            esp_rom_delay_us(30);

        portENTER_CRITICAL(&dhtMux);
        

        // Chờ phản hồi 80us LOW + 80us HIGH từ DHT22
        if (waitForLevel(0, 100) < 0 ||
            waitForLevel(1, 100) < 0 ||
            waitForLevel(0, 100) < 0) {
            portEXIT_CRITICAL(&dhtMux);
            return false;
        }

        // Đọc lần lượt 40 bit dữ liệu
        for (int i = 0; i < 40; i++) {
            if (waitForLevel(1, 80) < 0) {
                portEXIT_CRITICAL(&dhtMux);
                return false;
            }
            int highDuration = waitForLevel(0, 120);
            if (highDuration < 0) {
                portEXIT_CRITICAL(&dhtMux);
                return false;
            }
            data[i / 8] <<= 1;
            if (highDuration > 40) {
                data[i / 8] |= 1;
            }
        }

        portEXIT_CRITICAL(&dhtMux);

        // Kiểm tra checksum
        uint8_t checksum = (data[0] + data[1] + data[2] + data[3]) & 0xFF;
        if (checksum != data[4]) {
            return false;
        }

        humidity = (((data[0] & 0x7F) << 8) | data[1]) * 0.1f;
        temperature = (((data[2] & 0x7F) << 8) | data[3]) * 0.1f;
        if (data[2] & 0x80) {
            temperature = -temperature;
        }
        return true;
    }

    float computeAverage(const float* buf) const {
        int count = (sampleCount < WINDOW_SIZE) ? sampleCount : WINDOW_SIZE;
        if (count == 0) return NAN;
        float sum = 0.0f;
        for (int i = 0; i < count; i++) sum += buf[i];
        return sum / count;
    }

    // Chờ sẵn cho cảm biến CO2 MH-Z19C
    float readCO2Placeholder() const {
        return 450.0f;
    }

public:
    void begin() {
        gpio_config_t io_conf = {};
        io_conf.pin_bit_mask = (1ULL << DHT_GPIO);
        io_conf.mode = GPIO_MODE_INPUT_OUTPUT_OD;
        io_conf.pull_up_en = GPIO_PULLUP_ENABLE;
        io_conf.pull_down_en = GPIO_PULLDOWN_DISABLE;
        io_conf.intr_type = GPIO_INTR_DISABLE;
        gpio_config(&io_conf);
        gpio_set_level(DHT_GPIO, 1);
    }

    void sample() {
        float t = 0.0f, h = 0.0f;
        if (!readRawDHT22(t, h) || t < -20.0f || t > 80.0f || h < 0.0f || h > 100.0f) {
            errorStreak++;
            ESP_LOGW(TAG, "Loi doc DHT22 (lan %d) - kiem tra day GPIO 6", errorStreak);
            return;
        }

        errorStreak = 0;
        tempBuf[bufIndex] = t;
        humBuf[bufIndex]  = h;
        bufIndex = (bufIndex + 1) % WINDOW_SIZE;
        if (sampleCount < WINDOW_SIZE) sampleCount++;
    }

    AirGradientData getFilteredData() const {
        AirGradientData out = {0.0f, 0.0f, 0.0f, false};
        if (sampleCount == 0 || errorStreak >= 5) {
            return out;
        }
        out.atmp  = std::round(computeAverage(tempBuf) * 100.0f) / 100.0f;
        out.rhum  = std::round(computeAverage(humBuf) * 100.0f) / 100.0f;
        out.rco2  = readCO2Placeholder();
        out.valid = true;
        return out;
    }
};

#endif