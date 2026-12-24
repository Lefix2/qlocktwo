idf_component_register(SRCS main.cpp bluetooth.cpp internet.cpp store.cpp INCLUDE_DIRS .
    PRIV_REQUIRES board bt esp_app_format esp_http_client esp_netif esp_timer mbedtls nvs_flash)
