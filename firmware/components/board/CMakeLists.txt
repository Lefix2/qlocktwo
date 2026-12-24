if(CONFIG_QLOCK_EMULATED)
    set(version emulateur)
else()
    set(version esp32)
endif()
idf_component_register(SRCS ${version}/board.cpp ${version}/network.cpp INCLUDE_DIRS include REQUIRES core
    PRIV_REQUIRES esp_adc esp_driver_gpio esp_driver_i2c esp_driver_pcnt esp_driver_spi esp_driver_uart esp_eth esp_event esp_netif esp_timer esp_wifi nvs_flash)
