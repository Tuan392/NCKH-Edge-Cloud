idf_component_register(
    SRCS "main.cpp"
    INCLUDE_DIRS "."
    REQUIRES driver esp_wifi esp_event nvs_flash esp_netif mqtt json esp_timer lwip
)