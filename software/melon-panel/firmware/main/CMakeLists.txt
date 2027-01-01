idf_component_register(SRCS main.c board.c
                       PRIV_REQUIRES panel_ui lvgl esp_lcd esp_timer esp_driver_i2c esp_driver_spi esp_driver_gpio
                                     esp_driver_ledc esp_driver_usb_serial_jtag)
