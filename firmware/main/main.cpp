// Programme de l'horloge. La boucle du bas lit les boutons cent fois par seconde et affiche cinquante images par seconde ;
// le reseau et le Bluetooth ont leurs propres taches et ne peuvent pas la ralentir.
#include <esp_app_desc.h>
#include <esp_log.h>
#include <esp_random.h>
#include <esp_task_wdt.h>
#include <esp_timer.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <freertos/semphr.h>
#include <string.h>
#include <sys/time.h>
#include <time.h>

#include <atomic>

#include "app.hpp"
#include "bluetooth.hpp"
#include "board.hpp"
#include "internet.hpp"
#include "network.hpp"
#include "panel.hpp"
#include "store.hpp"

using namespace qlock;

namespace {

const char* const TAG = "horloge";

struct Event {
    enum Kind : uint8_t { command, code, paired, unpaired } kind;
    uint32_t number;
    Command order;
};
QueueHandle_t events;

SemaphoreHandle_t lock;                                    // protege les quatre valeurs suivantes
Settings settings_;
uint32_t edition_ = 0;                                     // augmente a chaque reglage change
State state_;
Weather weather_;
std::atomic<bool> synced_{false};

struct Guard {
    Guard() { xSemaphoreTake(lock, portMAX_DELAY); }
    ~Guard() { xSemaphoreGive(lock); }
};

int64_t now_ms() {
    timeval t;
    gettimeofday(&t, nullptr);
    return (int64_t)t.tv_sec * 1000 + t.tv_usec / 1000;
}

// L'heure vient d'Internet, a defaut du telephone ou des boutons. La puce RV-3032 la garde quand l'horloge est debranchee.
class Timekeeper {
public:
    bool begin() {
        int64_t ms;
        present_ = chip_.begin();
        if (present_ && chip_.read(ms)) set_system(ms, Source::chip);
        return present_;
    }
    void set(int64_t ms, Source source) { set_system(ms, source); write_ = true; }
    void add(int minutes, bool zero_seconds) {
        if (source_ == Source::none) {                     // jamais mise a l'heure : on part de minuit
            struct tm t = {};
            t.tm_year = 127;
            t.tm_mday = 1;
            t.tm_isdst = -1;
            set(mktime(&t) * 1000LL, Source::buttons);
        }
        int64_t ms = now_ms() + minutes * 60000LL;
        if (zero_seconds) ms -= ms % 60000;
        set(ms, Source::buttons);
    }
    void update() {
        if (synced_.exchange(false)) { source_ = Source::internet; synced_at_ = esp_timer_get_time(); write_ = true; }
        const int64_t ms = now_ms(), t = esp_timer_get_time();
        if (write_ && ms % 1000 < 20) { write_ = false; chip_.set(ms / 1000); aligned_ = t; }          // au debut d'une seconde
        if (present_ && !write_ && source_ != Source::none && !automatic() && t - aligned_ > 600000000) {
            int64_t chip;                                  // sans Internet, la puce derive moins que l'ESP32
            if (chip_.read(chip) && llabs(chip - ms) > 30) set_system(chip, source_);
            aligned_ = t;
        }
    }
    bool automatic() const { return source_ == Source::internet && esp_timer_get_time() - synced_at_ < 86400000000; }
    Source source() const { return source_ == Source::internet && !automatic() ? Source::chip : source_; }
    bool present() const { return present_; }
    Now local() const {
        const time_t s = (time_t)(now_ms() / 1000);
        struct tm t;
        localtime_r(&s, &t);
        return {source_ != Source::none, automatic(), t.tm_hour, t.tm_min, t.tm_sec > 59 ? 59 : t.tm_sec};
    }

private:
    void set_system(int64_t ms, Source source) {
        const timeval t = {(time_t)(ms / 1000), (suseconds_t)(ms % 1000 * 1000)};
        settimeofday(&t, nullptr);
        source_ = source;
    }

    ClockChip chip_{board::clock_chip()};
    Source source_ = Source::none;
    bool present_ = false, write_ = false;
    int64_t synced_at_ = 0, aligned_ = 0;
};

void send(Event::Kind kind, uint32_t number = 0, const Command* order = nullptr) {
    Event e = {kind, number, order ? *order : Command{}};
    xQueueSend(events, &e, 0);
}

void start_radio(void*) {                                  // a part : quoi qu'il arrive ici, l'heure est deja affichee
    const Settings s = app::settings();
    network::begin(!strncmp(s.zone, "Europe/", 7), [] { internet::wake(); bluetooth::changed(bluetooth::NETWORKS | bluetooth::STATE); });
    internet::begin();
    bluetooth::begin(s.name);
    vTaskDelete(nullptr);
}

}  // namespace

namespace app {

Settings settings() { Guard g; return settings_; }
size_t settings_text(char (&out)[SETTINGS_TEXT]) { return write_settings(settings(), out); }

bool change_settings(const char* text, size_t size) {
    {
        Guard g;
        if (!apply_settings(settings_, text, size)) return false;
        edition_++;
    }
    return true;
}

size_t state_text(char (&out)[SETTINGS_TEXT]) {
    State s;
    { Guard g; s = state_; }
    if (s.time) s.time = now_ms() / 1000;
    return write_state(s, out);
}

bool command(const char* text, size_t size) {
    Command c;
    if (!parse_command(text, size, c)) return false;
    send(Event::command, 0, &c);
    return true;
}

void pairing_code(uint32_t code) { send(Event::code, code); }
void pairing_over(bool done) { send(done ? Event::paired : Event::unpaired); }
void time_synced() { synced_ = true; }

void report(const Report* r) {
    Guard g;
    weather_ = r ? classify(*r) : Weather{};
    state_.reported = r != nullptr;
    if (r) state_.report = *r;
}

}  // namespace app

extern "C" void app_main() {
    ESP_LOGI(TAG, "revision %s, facade « %s »", esp_app_get_description()->version, LANGUAGES[0].code);
    lock = xSemaphoreCreateMutex();
    events = xQueueCreate(6, sizeof(Event));
    store::begin();
    store::load(settings_);
    board::begin();

    static Timekeeper timekeeper;
    static Panel panel;
    static Renderer renderer(esp_random());
    static Scene scene;
    static Frame frame;
    static uint8_t bytes[PIXELS * 3];
    static LightSensor light(board::light_sensor());
    Buttons buttons;
    Budget budget;
    AutoBrightness automatic;
    if (!timekeeper.begin()) ESP_LOGE(TAG, "horloge temps reel muette");
    if (!light.begin()) ESP_LOGE(TAG, "capteur de lumiere muet");

    xTaskCreatePinnedToCore(start_radio, "radio", 6144, nullptr, 3, nullptr, 0);

    Settings s;
    Weather weather;
    State told;                                            // ce que les telephones savent deja
    uint32_t seen = UINT32_MAX, saved = 0;
    int64_t before = esp_timer_get_time(), changed = 0;
    float lux = -1, milliamps = 0, level = 0, dark = 0, since = 0;
    board::Power power = {};
    esp_task_wdt_add(nullptr);
    TickType_t wake = xTaskGetTickCount();

    for (uint32_t tick = 0;; tick++) {
        xTaskDelayUntil(&wake, pdMS_TO_TICKS(10));
        esp_task_wdt_reset();
        const int64_t t = esp_timer_get_time();
        const float dt = fminf((float)(t - before) * 1e-6f, 0.2f);
        before = t;

        timekeeper.update();
        Now now = timekeeper.local();

        const Gesture gesture = buttons.update(board::buttons(), dt);
        if (gesture != Gesture::none) {
            Requests r;
            {
                Guard g;
                r = panel.gesture(gesture, now, settings_);
                if (r.save) edition_++;
            }
            if (r.save) bluetooth::changed(bluetooth::SETTINGS);
            if (r.add_minutes) { timekeeper.add(r.add_minutes, r.zero_seconds); now = timekeeper.local(); }
            if (r.open_pairing) { bluetooth::open(120); panel.show_pairing(true); }
            if (r.close_pairing) bluetooth::open(0);
        }

        for (Event e; xQueueReceive(events, &e, 0);) {
            if (e.kind == Event::code) panel.show_code(e.number);
            if (e.kind == Event::paired || e.kind == Event::unpaired) panel.show_result(e.kind == Event::paired);
            if (e.kind != Event::command) continue;
            const Command& c = e.order;
            if (c.time_ms && !timekeeper.automatic()) timekeeper.set(c.time_ms, Source::phone);
            if (c.trial) panel.try_weather(c.weather, c.seconds);
            if (c.test) panel.show_test();
            if (c.scan) network::scan();
            if (c.forget_all) { Guard g; settings_ = Settings{}; edition_++; }
            if (c.forget_wifi || c.forget_all) network::forget();
            if (c.join) network::join(c.ssid, c.password);
            if (c.forget_phones || c.forget_all) bluetooth::forget_phones();
        }

        {
            Guard g;
            weather = weather_;
            if (seen != edition_) {
                const bool first = seen == UINT32_MAX;
                const bool renamed = strcmp(s.name, settings_.name) != 0;
                s = settings_;
                seen = edition_;
                changed = t;
                setenv("TZ", s.tz, 1);
                tzset();
                if (first) saved = seen;
                else if (renamed) bluetooth::rename();
                internet::wake();
            }
        }
        if (seen != saved && t - changed > 2000000) { store::save(s); saved = seen; }      // la flash n'est ecrite qu'une fois le reglage pose

        if (tick % 2 == 0) {
            const float step = since + dt;
            panel.update(step);
            panel.compose(now, s, weather, scene);
            renderer.render(scene, step, frame);
            level = s.bright ? (float)s.bright / 100 : automatic.update(lux < 0 ? s.day : lux, s.day, (float)s.low / 100, (float)s.high / 100, step);
            milliamps = pack(frame, level, budget.milliamps(), bytes);
            dark = panel.dark(now, s) ? dark + step : 0;
            if (dark > 3) board::leds_off(); else board::leds(bytes);          // le temps que l'heure s'efface en fondu
            since = 0;
        } else since = dt;

        if (tick % 10 == 3) { power = board::power(); budget.update(read_supply(power.cc1, power.cc2), power.bus, 0.1f); }
        if (tick % 50 == 7) { float v; if (light.read(v)) lux = v; else if (!light.present()) lux = -1; }
        if (tick % 100 == 0) board::pilot(true);
        if (tick % 100 == 5) board::pilot(false);
        if (tick % 50 == 11) {
            State n;
            network::status(n);
            n.time = now.known ? now_ms() / 1000 : 0;
            n.source = timekeeper.source();
            n.lux = lux;
            n.level = level;
            n.milliamps = milliamps;
            n.volts = budget.bus();
            n.supply = read_supply(power.cc1, power.cc2);
            n.chip = timekeeper.present();
            n.chain = board::chain();
            n.phones = bluetooth::phones();
            {
                Guard g;
                n.reported = state_.reported;
                n.report = state_.report;
                state_ = n;
            }
            if (n.link != told.link || n.source != told.source || n.reported != told.reported || n.report.code != told.report.code || n.supply != told.supply || n.phones != told.phones) {
                bluetooth::changed(bluetooth::STATE);
                told = n;
            }
        }
    }
}
