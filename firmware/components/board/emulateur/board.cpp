// Carte simulee, pour essayer le programme entier dans QEMU. Le port serie remplace le monde exterieur :
//   b 12          boutons enfonces (somme de qlock::Button)
//   l 35.5        lumiere sur le mur, en lux
//   p 0.92 0 4.9  tensions CC1, CC2 et +5 V
//   f             derniere image envoyee : « IMAGE sous_tension vert rouge bleu blanc... » dans l'ordre de la chaine
//   m             memoire libre, puis marge de pile de chaque tache, en octets
//   r             redemarrage
#include "board.hpp"

#include <driver/uart.h>
#include <driver/uart_vfs.h>
#include <esp_attr.h>
#include <esp_heap_caps.h>
#include <esp_rtc_time.h>
#include <esp_system.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include <initializer_list>

namespace board {
namespace {

volatile uint8_t down = 0;
volatile float lux = 20;
Power supply = {0.92f, 0, 5.0f};
uint8_t image[qlock::PIXELS * 4];
bool lit = false;

// L'horloge temps reel garde l'heure pendant un redemarrage, comme la vraie sur sa pile.
constexpr uint32_t MAGIC = 0x51524332;
RTC_NOINIT_ATTR uint32_t magic;
RTC_NOINIT_ATTR int64_t offset_s;

class FakeClock final : public qlock::Bus {
public:
    bool read(uint8_t reg, uint8_t* data, int size) override {
        const bool set = magic == MAGIC;
        const int64_t ms = (int64_t)(esp_rtc_get_time_us() / 1000) + (set ? offset_s : 0);
        const time_t s = (time_t)(ms / 1000);
        struct tm t;
        gmtime_r(&s, &t);
        const auto bcd = [](int v) { return (uint8_t)(v / 10 << 4 | v % 10); };
        uint8_t all[16] = {bcd((int)(ms / 10 % 100)), bcd(t.tm_sec), bcd(t.tm_min), bcd(t.tm_hour), (uint8_t)t.tm_wday, bcd(t.tm_mday), bcd(t.tm_mon + 1), bcd(t.tm_year % 100)};
        all[0x0D] = set ? 0 : 2;
        for (int k = 0; k < size; k++) data[k] = reg + k < 16 ? all[reg + k] : reg == 0xC0 ? pmu_ : 0;
        return true;
    }
    bool write(uint8_t reg, const uint8_t* d, int size) override {
        const auto dec = [](uint8_t v) { return (v >> 4) * 10 + (v & 15); };
        if (reg == 0xC0) pmu_ = d[0];
        if (reg == 1 && size == 7) {
            offset_s = qlock::epoch_from_civil(2000 + dec(d[6]), dec(d[5]), dec(d[4]), dec(d[2]), dec(d[1]), dec(d[0])) * 1000 - (int64_t)(esp_rtc_get_time_us() / 1000);
            magic = MAGIC;
        }
        return true;
    }
    void sleep_ms(int ms) override { vTaskDelay(pdMS_TO_TICKS(ms)); }

private:
    uint8_t pmu_ = 0;
} clock_;

class FakeLight final : public qlock::Bus {
public:
    bool read(uint8_t, uint8_t* data, int) override {
        const float counts = lux / ((conf_ >> 11 & 3) == 1 ? 0.0084f : 0.2688f);
        const uint16_t v = counts > 65535 ? 65535 : (uint16_t)counts;
        data[0] = (uint8_t)v;
        data[1] = (uint8_t)(v >> 8);
        return true;
    }
    bool write(uint8_t, const uint8_t* d, int) override { conf_ = (uint16_t)(d[0] | d[1] << 8); return true; }
    void sleep_ms(int) override {}

private:
    uint16_t conf_ = 0;
} light_;

void console(void*) {
    char line[80];
    for (;;) {
        if (!fgets(line, sizeof line, stdin)) { vTaskDelay(pdMS_TO_TICKS(20)); continue; }
        float a = 0, b = 0, c = 0;
        const int n = sscanf(line + 1, "%f %f %f", &a, &b, &c);
        switch (line[0]) {
            case 'b': down = (uint8_t)a; break;
            case 'l': lux = a; break;
            case 'p': if (n == 3) supply = {a, b, c}; break;
            case 'm':
                printf("MEMOIRE %u %u", (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL), (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL));
                for (const char* name : {"main", "nimble_host", "internet", "sys_evt", "esp_timer", "tiT"})
                    if (const TaskHandle_t t = xTaskGetHandle(name)) printf(" %s=%u", name, (unsigned)uxTaskGetStackHighWaterMark(t));
                printf("\n");
                break;
            case 'r': esp_restart();
            case 'f': {
                static char text[2 * sizeof image + 1];
                for (int i = 0; i < (int)sizeof image; i++) snprintf(text + 2 * i, 3, "%02x", image[i]);
                printf("IMAGE %d %s\n", lit, text);
            }
        }
        fflush(stdout);
    }
}

}  // namespace

void begin() {
    ESP_ERROR_CHECK(uart_driver_install(UART_NUM_0, 1024, 0, 0, nullptr, 0));
    uart_vfs_dev_use_driver(UART_NUM_0);
    xTaskCreate(console, "console", 4096, nullptr, 3, nullptr);
}

uint8_t buttons() { return down; }
Power power() { return supply; }
qlock::Bus& clock_chip() { return clock_; }
qlock::Bus& light_sensor() { return light_; }
void leds(const uint8_t (&bytes)[qlock::PIXELS * 4]) { memcpy(image, bytes, sizeof image); lit = true; }
void leds_off() { memset(image, 0, sizeof image); lit = false; }
bool chain() { return lit; }
void pilot(bool) {}

}  // namespace board
