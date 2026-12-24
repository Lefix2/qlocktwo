// Carte principale, revision 2 : broches relevees sur le schema (pcb/main).
#include "board.hpp"

#include <driver/gpio.h>
#include <driver/i2c_master.h>
#include <driver/pulse_cnt.h>
#include <driver/spi_master.h>
#include <esp_adc/adc_cali_scheme.h>
#include <esp_adc/adc_oneshot.h>
#include <esp_heap_caps.h>
#include <esp_log.h>
#include <string.h>

#include <initializer_list>

#include "panel.hpp"

namespace board {
namespace {

constexpr gpio_num_t LED_DATA = GPIO_NUM_1, LED_RETURN = GPIO_NUM_40, LED_POWER = GPIO_NUM_8, PILOT = GPIO_NUM_38;
constexpr gpio_num_t SDA = GPIO_NUM_47, SCL = GPIO_NUM_48;
constexpr struct { gpio_num_t pin; uint8_t button; } BUTTONS[] = {
    {GPIO_NUM_6, qlock::LIGHT}, {GPIO_NUM_5, qlock::ONE}, {GPIO_NUM_4, qlock::FIVE}, {GPIO_NUM_2, qlock::SIXTY}};
constexpr adc_channel_t CC1 = ADC_CHANNEL_8, CC2 = ADC_CHANNEL_9, BUS_5V = ADC_CHANNEL_6;      // IO9, IO10, IO7

// SKC6812RGBW : chaque bit occupe un octet du bus SPI a 6,15 MHz, soit 1,3 us, dont 0,33 us a l'etat haut pour un zero et
// 0,81 us pour un un. L'image part d'un bloc par DMA : ni le Wi-Fi ni une interruption ne peuvent la deformer.
constexpr int SPI_HZ = 80000000 / 13, BITS = 32;           // vert, rouge, bleu, blanc
constexpr uint8_t ZERO = 0b11000000, ONE = 0b11111000;
constexpr size_t LEAD = 4, RESET = 200;                    // silence avant l'image, puis 260 us pour qu'elle s'affiche
constexpr size_t LED_BYTES = LEAD + (qlock::PIXELS + 1) * BITS + RESET;        // une LED de trop : ses 32 bits ressortent en IO40

spi_device_handle_t spi;
spi_transaction_t image = {};
uint8_t* wire;
pcnt_unit_handle_t pulses;
bool powered = false, sending = false, whole = false;

adc_oneshot_unit_handle_t adc;
adc_cali_handle_t calibration;

class Chip final : public qlock::Bus {
public:
    void begin(i2c_master_bus_handle_t bus, uint16_t address) {
        i2c_device_config_t c = {};
        c.device_address = address;
        c.scl_speed_hz = 100000;
        ESP_ERROR_CHECK(i2c_master_bus_add_device(bus, &c, &device_));
    }
    bool read(uint8_t reg, uint8_t* data, int size) override { return i2c_master_transmit_receive(device_, &reg, 1, data, (size_t)size, 50) == ESP_OK; }
    bool write(uint8_t reg, const uint8_t* data, int size) override {
        uint8_t message[16] = {reg};
        if (size >= (int)sizeof message) return false;
        memcpy(message + 1, data, (size_t)size);
        return i2c_master_transmit(device_, message, (size_t)size + 1, 50) == ESP_OK;
    }
    void sleep_ms(int ms) override { vTaskDelay(pdMS_TO_TICKS(ms)); }

private:
    i2c_master_dev_handle_t device_ = nullptr;
} clock_, light_;

float volts(adc_channel_t channel) {
    int sum = 0, raw = 0, mv = 0;
    for (int k = 0; k < 8; k++) sum += adc_oneshot_read(adc, channel, &raw) == ESP_OK ? raw : 0;
    return calibration && adc_cali_raw_to_voltage(calibration, sum / 8, &mv) == ESP_OK ? (float)mv / 1000 : (float)sum / 8 * 3.1f / 4095;
}

void finish() {                                            // attend la fin de l'image precedente et compte ce qui en est ressorti
    if (!sending) return;
    spi_transaction_t* done;
    ESP_ERROR_CHECK(spi_device_get_trans_result(spi, &done, portMAX_DELAY));
    sending = false;
    int count = 0;
    pcnt_unit_get_count(pulses, &count);
    pcnt_unit_clear_count(pulses);
    whole = count == BITS;
}

void begin_leds() {
    gpio_set_level(LED_POWER, 0);
    gpio_set_direction(LED_POWER, GPIO_MODE_OUTPUT);
    spi_bus_config_t bus = {};
    bus.mosi_io_num = LED_DATA;
    bus.miso_io_num = bus.sclk_io_num = bus.quadwp_io_num = bus.quadhd_io_num = -1;
    bus.data4_io_num = bus.data5_io_num = bus.data6_io_num = bus.data7_io_num = -1;
    bus.max_transfer_sz = LED_BYTES;                       // data_io_default_level = 0 : ligne basse au repos
    ESP_ERROR_CHECK(spi_bus_initialize(SPI2_HOST, &bus, SPI_DMA_CH_AUTO));
    spi_device_interface_config_t device = {};
    device.clock_speed_hz = SPI_HZ;
    device.spics_io_num = -1;
    device.queue_size = 1;
    ESP_ERROR_CHECK(spi_bus_add_device(SPI2_HOST, &device, &spi));
    gpio_set_drive_capability(LED_DATA, GPIO_DRIVE_CAP_0); // la piste vers le tampon est longue : fronts doux
    wire = (uint8_t*)heap_caps_calloc(1, LED_BYTES, MALLOC_CAP_DMA);
    assert(wire);
    image.tx_buffer = wire;
    image.length = LED_BYTES * 8;

    pcnt_unit_config_t unit = {};
    unit.low_limit = -1;
    unit.high_limit = 32767;
    ESP_ERROR_CHECK(pcnt_new_unit(&unit, &pulses));
    pcnt_chan_config_t channel = {};
    channel.edge_gpio_num = LED_RETURN;
    channel.level_gpio_num = -1;
    pcnt_channel_handle_t edges;
    ESP_ERROR_CHECK(pcnt_new_channel(pulses, &channel, &edges));
    pcnt_channel_set_edge_action(edges, PCNT_CHANNEL_EDGE_ACTION_INCREASE, PCNT_CHANNEL_EDGE_ACTION_HOLD);
    gpio_set_pull_mode(LED_RETURN, GPIO_FLOATING);         // le pont diviseur suffit
    pcnt_unit_enable(pulses);
    pcnt_unit_clear_count(pulses);
    pcnt_unit_start(pulses);
}

}  // namespace

void begin() {
    begin_leds();
    gpio_set_direction(PILOT, GPIO_MODE_OUTPUT);
    for (const auto& b : BUTTONS) gpio_set_direction(b.pin, GPIO_MODE_INPUT);      // resistances de rappel sur la carte

    i2c_master_bus_config_t bus = {};
    bus.i2c_port = -1;
    bus.sda_io_num = SDA;
    bus.scl_io_num = SCL;
    bus.clk_source = I2C_CLK_SRC_DEFAULT;
    bus.glitch_ignore_cnt = 7;
    i2c_master_bus_handle_t i2c;
    ESP_ERROR_CHECK(i2c_new_master_bus(&bus, &i2c));
    clock_.begin(i2c, 0x51);
    light_.begin(i2c, 0x10);

    adc_oneshot_unit_init_cfg_t unit = {};
    unit.unit_id = ADC_UNIT_1;
    ESP_ERROR_CHECK(adc_oneshot_new_unit(&unit, &adc));
    adc_oneshot_chan_cfg_t channel = {ADC_ATTEN_DB_12, ADC_BITWIDTH_DEFAULT};
    for (adc_channel_t c : {CC1, CC2, BUS_5V}) adc_oneshot_config_channel(adc, c, &channel);
    adc_cali_curve_fitting_config_t cali = {};
    cali.unit_id = ADC_UNIT_1;
    cali.atten = ADC_ATTEN_DB_12;
    cali.bitwidth = ADC_BITWIDTH_DEFAULT;
    if (adc_cali_create_scheme_curve_fitting(&cali, &calibration) != ESP_OK) calibration = nullptr;
}

uint8_t buttons() {
    uint8_t down = 0;
    for (const auto& b : BUTTONS) down |= gpio_get_level(b.pin) ? 0 : b.button;
    return down;
}

Power power() { return {volts(CC1), volts(CC2), volts(BUS_5V) * 2}; }

qlock::Bus& clock_chip() { return clock_; }
qlock::Bus& light_sensor() { return light_; }

void leds(const uint8_t (&bytes)[qlock::PIXELS * 4]) {
    if (!powered) {
        gpio_set_level(LED_POWER, 1);
        vTaskDelay(pdMS_TO_TICKS(10));                     // montee du 5 V avant tout signal
        powered = true;
    }
    finish();
    uint8_t* w = wire + LEAD;
    for (uint8_t byte : bytes)
        for (int bit = 7; bit >= 0; bit--) *w++ = byte >> bit & 1 ? ONE : ZERO;
    memset(w, ZERO, BITS);                                 // la LED de trop, noire
    ESP_ERROR_CHECK(spi_device_queue_trans(spi, &image, portMAX_DELAY));
    sending = true;
}

void leds_off() {
    if (!powered) return;
    finish();
    gpio_set_level(LED_POWER, 0);
    powered = false;
}

bool chain() { return whole; }
void pilot(bool on) { gpio_set_level(PILOT, on); }

}  // namespace board
