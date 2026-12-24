// Essais du coeur du programme, sur ordinateur : python firmware/tools/essais.py
#include <math.h>
#include <stdio.h>
#include <string.h>

#include <string>

#include "output.hpp"
#include "panel.hpp"
#include "protocol.hpp"
#include "sensors.hpp"

using namespace qlock;

static int failures = 0, checks = 0;
#define CHECK(condition) do { checks++; if (!(condition)) { failures++; printf("  ECHEC ligne %d : %s\n", __LINE__, #condition); } } while (0)

static float bright(const Rgb& c) { return 0.2126f * c.r + 0.7152f * c.g + 0.0722f * c.b; }
static float bright(const Frame& f, int i) { return bright(f.text[i] + f.glow[i]); }

// Lettres allumees, dans l'ordre de lecture ; un blanc entre deux groupes de cases.
static std::string read_out(const Language& lang, const Cells& lit) {
    std::string out;
    const char* c = lang.letters;
    for (int i = 0, gap = 0; i < LETTERS; i++) {
        std::string cell(1, *c++);
        while ((*c & 0xC0) == 0x80) cell += *c++;          // suite d'un caractere UTF-8
        if (*c == '\'') cell += *c++;
        if (lit.has(i)) { if (gap && !out.empty()) out += ' '; out += cell; gap = 0; } else gap = 1;
        if (i % COLS == COLS - 1) gap = 1;
    }
    return out;
}

static std::string at(const char* code, int h, int m, Intro intro = Intro::always) {
    const Language& l = LANGUAGES[find_language(code)];
    return read_out(l, phrase(l, h, m, intro));
}

static void test_languages() {
    CHECK(at("fr", 0, 0) == "IL EST MINUIT");
    CHECK(at("fr", 1, 3) == "IL EST UNE HEURE");
    CHECK(at("fr", 10, 12) == "IL EST DIX HEURES DIX");
    CHECK(at("fr", 5, 9) == "IL EST CINQ HEURES CINQ");
    CHECK(at("fr", 12, 30) == "IL EST MIDI ET DEMI");
    CHECK(at("fr", 13, 34) == "IL EST UNE HEURE ET DEMIE");
    CHECK(at("fr", 23, 45) == "IL EST MINUIT MOINS LE QUART");
    CHECK(at("fr", 11, 35) == "IL EST MIDI MOINS VINGT-CINQ");
    CHECK(at("fr", 16, 15) == "IL EST QUATRE HEURES ET QUART");
    CHECK(at("fr", 16, 15, Intro::halves) == "QUATRE HEURES ET QUART");
    CHECK(at("fr", 16, 30, Intro::halves) == "IL EST QUATRE HEURES ET DEMIE");
    CHECK(at("en", 10, 0) == "IT IS TEN O'CLOCK");
    CHECK(at("en", 9, 50) == "IT IS TEN TO TEN");
    CHECK(at("en", 17, 25) == "IT IS TWENTYFIVE PAST FIVE");
    CHECK(at("en", 23, 59) == "IT IS FIVE TO TWELVE");
    CHECK(at("de", 1, 0) == "ES IST EIN UHR");
    CHECK(at("de", 12, 30) == "ES IST HALB EINS");
    CHECK(at("de", 4, 25) == "ES IST FÜNF VOR HALB FÜNF");
    CHECK(at("de", 9, 45) == "ES IST VIERTEL VOR ZEHN");
    for (int l = 0; l < LANGUAGE_COUNT; l++) {
        for (int h = 0; h < 12; h++)                       // douze heures de phrases, toutes differentes
            for (int m = 0; m < 60; m += 5)
                for (int o = h * 12 + m / 5 + 1; o < 144; o++) CHECK(phrase(LANGUAGES[l], h, m, Intro::always) != phrase(LANGUAGES[l], o / 12, o % 12 * 5, Intro::always));
        CHECK(LANGUAGES[l].am.count == 2 && LANGUAGES[l].pm.count == 2);
    }
    CHECK(find_language("xx") == -1);
    bool used[PIXELS] = {};
    for (uint8_t led : LED_ORDER) { CHECK(led < PIXELS && !used[led]); used[led % PIXELS] = true; }
}

static void test_weather() {
    const char* const sample =                             // reponse reelle d'Open-Meteo, raccourcie
        "{\"latitude\":48.86,\"longitude\":2.3599997,\"utc_offset_seconds\":0,\"timezone\":\"GMT\",\"elevation\":38.0,"
        "\"current_units\":{\"time\":\"iso8601\",\"interval\":\"seconds\",\"temperature_2m\":\"°C\",\"weather_code\":\"wmo code\",\"wind_speed_10m\":\"km/h\",\"is_day\":\"\"},"
        "\"current\":{\"time\":\"2026-12-24T01:15\",\"interval\":900,\"temperature_2m\":-1.4,\"weather_code\":73,\"wind_speed_10m\":15.0,\"is_day\":0}}";
    Report r;
    CHECK(parse_report(sample, r) && r.code == 73 && fabsf(r.temperature + 1.4f) < 1e-4f && r.wind == 15 && !r.day);
    Weather w = classify(r);
    CHECK(w.sky == Sky::snow && w.night && !w.ice && fabsf(w.wind - 0.25f) < 1e-4f);
    for (size_t cut = 0; cut < strlen(sample) - 1; cut++) { Report q; CHECK(!parse_report(std::string(sample, cut).c_str(), q)); }
    CHECK(!parse_report("{\"error\":true,\"reason\":\"x\"}", r));
    for (int code : {0, 1, 2, 3, 45, 48, 51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 71, 73, 75, 77, 80, 81, 82, 85, 86, 95, 96, 99}) {
        r.code = code;
        CHECK(classify(r).sky != Sky::none);
    }
    r.code = 42;
    CHECK(classify(r).sky == Sky::none);                   // code inconnu : pas d'animation plutot qu'une fausse
    for (int k = 0; k < SKIES; k++) { Sky back; CHECK(sky_from_name(sky_name((Sky)k), back) && back == (Sky)k); }
    char url[200];
    CHECK(report_url(url, sizeof url, 48.8566f, -2.3522f) && strstr(url, "latitude=48.86&longitude=-2.35&"));
    CHECK(!report_url(url, 40, 48, 2));
}

static void test_animations() {
    for (int sky = 1; sky < SKIES; sky++)
        for (int variant = 0; variant < 8; variant++) {
            const Weather w = {(Sky)sky, variant & 1 ? 1.0f : 0.3f, variant & 2 ? 1.0f : 0.1f, (variant & 4) != 0, (variant & 1) != 0};
            Renderer renderer(1234 + sky * 8 + variant);
            Scene scene;
            scene.lit = phrase(LANGUAGES[0], 10, 12, Intro::always);
            scene.weather = w;
            scene.level = 1;
            Frame f;
            float moved = 0, was = 0, darkest = 1e9f, flash_at = -10, last_flash = -10, text = 0, behind = 0;
            int flashes = 0, dazzled = 0, frames = 0;
            for (int k = 0; k < 50 * 120; k++) {           // deux minutes a 50 images par seconde
                renderer.render(scene, 0.02f, f);
                if (k < 50 * 4) continue;                  // mots et animation apparaissent en fondu
                float top = 0, low = 1e9f, sum = 0;
                for (int i = 0; i < LETTERS; i++) {
                    const float l = bright(f, i);
                    CHECK(l >= 0 && l < 3);
                    if (scene.lit.has(i)) { low = fminf(low, l); text += l; } else { top = fmaxf(top, l); behind += l; }
                    sum += scene.lit.has(i) ? 0 : l;
                }
                frames++;
                moved += fabsf(sum - was);
                was = sum;
                darkest = fminf(darkest, low);
                if (top > 0.5f * low) dazzled++;           // l'heure se lit moins bien
                if (sum > 12 && k * 0.02f - flash_at > 0.1f) { if (k * 0.02f - last_flash > 1) flashes = 0; flashes++; CHECK(flashes <= 3); last_flash = k * 0.02f; }
                if (sum > 12) flash_at = k * 0.02f;
            }
            text /= (float)frames * 17;                    // « il est dix heures dix » : 17 lettres
            behind /= (float)frames * 93;
            CHECK(moved > 1);                              // quelque chose bouge
            CHECK(darkest > 0.5f);                         // aucune lettre de l'heure ne s'efface
            CHECK(behind < 0.12f * text);
            CHECK((float)dazzled < (float)frames * (w.sky == Sky::storm ? 0.04f : 0.002f));
        }
    // apres un jour, une semaine puis un an de marche, les mouvements lents sont toujours aussi fluides
    for (Sky sky : {Sky::clouds, Sky::fog, Sky::snow}) {
        const Weather w = {sky, 0.6f, 0.2f, false, false};
        Effects effects(5);
        Layer a, b;
        float young = 0;
        for (float pause : {0.0f, 86400.0f, 600000.0f, 3.2e7f}) {
            effects.render(w, {}, pause, a);
            for (int k = 0; k < 1000; k++) effects.render(w, {}, 0.02f, a);
            float path = 0, jump = 0;                      // en trente secondes : chemin de la lumiere, plus grand saut entre deux images
            for (int k = 0; k < 1500; k++) {
                effects.render(w, {}, 0.02f, b);
                for (int i = 0; i < LETTERS; i++) { const float d = fabsf(bright(b.glow[i]) - bright(a.glow[i])); path += d; jump = fmaxf(jump, d); }
                a = b;
            }
            if (young == 0) young = path;
            CHECK(path > 0.6f * young && path < 1.6f * young);
            CHECK(jump < 0.02f);
        }
    }
    // l'effet s'efface quand le temps change, et l'heure change en fondu
    Renderer renderer(7);
    Scene scene;
    Frame f;
    scene.weather.sky = Sky::rain;
    scene.level = 1;
    for (int k = 0; k < 200; k++) renderer.render(scene, 0.02f, f);
    scene.weather = {};
    for (int k = 0; k < 100; k++) renderer.render(scene, 0.02f, f);
    float sum = 0;
    for (int i = 0; i < PIXELS; i++) sum += bright(f, i);
    CHECK(sum == 0);
    scene.lit.set(5);
    renderer.render(scene, 0.6f, f);
    CHECK(bright(f, 5) > 0.2f && bright(f, 5) < 0.3f);
    renderer.render(scene, 0.6f, f);
    CHECK(fabsf(bright(f, 5) - 1) < 1e-4f);
}

static void test_output() {
    Frame f = {};
    uint8_t bytes[PIXELS * 4];
    CHECK(fabsf(pack(f, 1, 2400, bytes) - LED_IDLE_MA * PIXELS) < 0.01f);
    for (uint8_t b : bytes) CHECK(b == 0);
    const Cells lit = phrase(LANGUAGES[0], 16, 38, Intro::always);     // QUATRE HEURES MOINS VINGT-CINQ... la plus longue
    int letters = 0;
    for (int i = 0; i < PIXELS; i++) if (lit.has(i)) { f.text[i] = from_srgb(NEUTRAL); letters++; }
    const float free = pack(f, 1, 1e6f, bytes);
    printf("  %d lettres blanches a pleine puissance : %.0f mA\n", letters, (double)free);
    CHECK(free > 300 && free < 600);
    for (int i = 0; i < PIXELS; i++) {                     // seule la LED blanche travaille
        const uint8_t* led = bytes + 4 * LED_ORDER[i];
        CHECK(led[0] == 0 && led[1] == 0 && led[2] == 0 && led[3] == (lit.has(i) ? 191 : 0));
    }
    for (float budget : {60.0f, 100.0f, 330.0f, 500.0f}) CHECK(pack(f, 1, budget, bytes) <= budget);
    CHECK(pack(f, 1, 10, bytes) <= LED_IDLE_MA * PIXELS + 0.01f);
    // a la limite du chargeur, un eclair ne fait pas trembler l'heure
    uint8_t calm[PIXELS * 4];
    f.share = 0.15f;
    pack(f, 1, 330, calm);
    for (int i = 0; i < LETTERS; i++) if (!lit.has(i)) f.glow[i] = {0.8f, 0.8f, 1};
    CHECK(pack(f, 1, 330, bytes) <= 330);
    for (int i = 0; i < PIXELS; i++) for (int k = 0; k < 4; k++) if (lit.has(i)) CHECK(bytes[LED_ORDER[i] * 4 + k] == calm[LED_ORDER[i] * 4 + k]); else if (i < LETTERS && k == 3) CHECK(bytes[LED_ORDER[i] * 4 + k] > 0);
    for (Rgb& c : f.text) c = {5, 5, 5};                   // image absurde : bornee
    CHECK(pack(f, 1, 1200, bytes) <= 1200);
    f = {};
    const uint8_t* led = bytes + 4 * 21;                   // premiere lettre de la 2e rangee : LED 21, chaine en serpentin
    f.text[COLS] = {1, 0, 0};
    pack(f, 1, 1200, bytes);
    CHECK(led[1] > 200 && led[0] < 20 && led[2] < 5 && led[3] < 10);
    f.text[COLS] = {1, 1, 0};                              // trop vif pour les LED : assombri, mais toujours jaune
    pack(f, 1, 1200, bytes);
    CHECK(led[1] == 255 && led[0] > 205 && led[0] < 218 && led[2] == 0);
    const float vivid = (float)led[1] / led[0];
    pack(f, 0.3f, 1200, bytes);
    CHECK(led[1] < 120 && fabsf((float)led[1] / led[0] - vivid) < 0.03f);
    f.text[COLS] = from_srgb(0xFFDCAE);                    // blanc chaud : du rouge et du vert completent la LED blanche
    pack(f, 1, 1200, bytes);
    CHECK(led[1] > led[0] && led[0] > 40 && led[2] == 0 && led[3] > 90);
    f.text[COLS] = from_srgb(0xEEF4FF);                    // blanc froid : du bleu et du vert
    pack(f, 1, 1200, bytes);
    CHECK(led[1] == 0 && led[0] > 15 && led[2] > 15 && led[3] > 160);
    CHECK(from_srgb(0xFFFFFF).g == 1 && from_srgb(0x000000).r == 0 && fabsf(from_srgb(0x808080).b - 0.2159f) < 1e-3f);

    CHECK(read_supply(0, 0.05f) == Supply::none && read_supply(0.41f, 0) == Supply::usb);
    CHECK(read_supply(0, 0.92f) == Supply::medium && read_supply(1.68f, 0.1f) == Supply::high);
    Budget budget;
    for (int k = 0; k < 100; k++) budget.update(Supply::medium, 5.0f, 0.1f);
    CHECK(budget.milliamps() == 1200);
    for (int k = 0; k < 20; k++) budget.update(Supply::medium, 4.4f, 0.1f);
    CHECK(budget.milliamps() <= 121);                      // cable trop fin : on ne garde presque rien...
    for (int k = 0; k < 600; k++) budget.update(Supply::medium, 5.0f, 0.1f);
    CHECK(budget.milliamps() == 1200);                     // ... et on revient en une minute

    AutoBrightness a;
    CHECK(fabsf(a.update(0, 60, 0.04f, 1, 0.1f) - 0.04f) < 1e-4f);
    float level = 0;
    for (int k = 0; k < 200; k++) level = a.update(60, 60, 0.04f, 1, 0.1f);
    CHECK(level > 0.98f && level < 1.02f);
    for (int k = 0; k < 200; k++) level = a.update(1.3f, 60, 0.04f, 1, 0.1f);
    CHECK(level > 0.15f && level < 0.25f);                 // a mi-chemin pour l'oeil
}

static void test_settings() {
    Settings s;
    char out[SETTINGS_TEXT];
    size_t n = write_settings(s, out);
    CHECK(n > 0);
    Settings back;
    back.color = 1; back.level = 11; back.name[0] = 'X';
    CHECK(apply_settings(back, out, n));
    char again[SETTINGS_TEXT];
    CHECK(write_settings(back, again) == n && !strcmp(out, again));
    const auto set = [&](const char* text) { return apply_settings(s, text, strlen(text)); };
    CHECK(set("lang=en\ncolor=ff8800\nbright=30") && s.language == find_language("en") && s.color == 0xFF8800 && s.bright == 30);
    CHECK(set("tz=<-03>3\nzone=America/Sao_Paulo\n") && !strcmp(s.tz, "<-03>3"));
    CHECK(set("plus_tard=1"));                             // cle inconnue ignoree
    CHECK(!set("bright=50\nlang=zz") && s.bright == 30);   // tout ou rien
    for (const char* bad : {"color=12345", "color=1234567", "color=+12345", "color=000000", "bright=101", "bright=", "bright=5x", "level=9", "from=1440", "lat=91", "lat=nan", "day=0", "name=",
                            "name=un nom beaucoup trop long pour tenir", "low=90\nhigh=20", "sans egal", "=vide", "cle_trop_longue=1", "place=a\tb"}) CHECK(!set(bad));
    CHECK(set("lat=48.86\nlon=2.35") && s.located());
    // au plus long, les reglages tiennent encore dans une valeur Bluetooth
    memset(s.name, 'm', 24); memset(s.place, 'm', 40); memset(s.zone, 'm', 40); memset(s.tz, 'm', 48);
    s.name[24] = s.place[40] = s.zone[40] = s.tz[48] = 0;
    s.day = 19999.9f; s.latitude = -89.99f; s.longitude = -179.99f; s.show = Show::always; s.level = s.high = s.low = s.bright = 100; s.from = s.to = 1439;
    n = write_settings(s, out);
    printf("  reglages les plus longs : %d octets sur %d\n", (int)n, (int)SETTINGS_TEXT);
    CHECK(n > 0);
    // du bruit ne doit ni planter ni laisser des reglages impossibles
    Random rng(42);
    static const char alphabet[] = "abcdefghijklmnopqrstuvwxyz=\n0123456789.-/, \xC3\xA9";
    for (int k = 0; k < 200000; k++) {
        char noise[64];
        const int size = rng.below(64);
        for (int i = 0; i < size; i++) noise[i] = k & 1 ? (char)rng.next() : alphabet[rng.below(sizeof alphabet - 1)];
        static const char* const KEYS[] = {"color=", "bright=", "lat=", "lang=", "from=", "day=", "name="};
        if (size > 12 && k % 3) memcpy(noise, KEYS[k % 7], strlen(KEYS[k % 7]));
        apply_settings(s, noise, (size_t)size);
    }
    CHECK(s.bright >= 0 && s.bright <= 100 && s.language >= 0 && s.language < LANGUAGE_COUNT && s.color <= 0xFFFFFF && s.latitude >= -90 && s.latitude <= 90 && s.day >= 0.5f);

    s = Settings{};
    CHECK(s.calm(23 * 60) && s.calm(0) && s.calm(6 * 60 + 59) && !s.calm(7 * 60) && !s.calm(12 * 60));
    s.from = 13 * 60; s.to = 14 * 60;
    CHECK(s.calm(13 * 60 + 30) && !s.calm(23 * 60));
    s.night = Night::same;
    CHECK(!s.calm(13 * 60 + 30));
}

static void test_protocol() {
    State s;
    char out[SETTINGS_TEXT];
    CHECK(write_state(s, out) > 0 && strstr(out, "source=none\nwifi=none\n") && !strstr(out, "temp="));
    s.time = 4102444800; s.source = Source::internet; s.link = Link::joining; s.rssi = -127; s.reported = true; s.report = {99, -40.5f, 399, false};
    s.lux = 120000; s.level = 1; s.milliamps = 2999; s.volts = 5.55f; s.supply = Supply::medium; s.chip = s.chain = true; s.phones = 8;
    memset(s.ssid, 'm', 32);
    const size_t n = write_state(s, out);
    printf("  etat le plus long : %d octets sur %d\n", (int)n, (int)SETTINGS_TEXT);
    CHECK(n > 0 && strstr(out, "code=99\ntemp=-40.5\nwind=399\nday=0\n"));

    Command c;
    const auto ask = [&](const char* text) { c = Command{}; return parse_command(text, strlen(text), c); };
    CHECK(ask("time=1798108205123") && c.time_ms == 1798108205123LL);
    CHECK(ask("try=storm,80,30,1,0,20\nscan=1") && c.trial && c.scan && c.weather.sky == Sky::storm && fabsf(c.weather.strength - 0.8f) < 1e-6f && c.weather.night && !c.weather.ice && c.seconds == 20);
    CHECK(ask("wifi=Livebox = 12\npass=clef = secr\xC3\xA8te") && c.join && !strcmp(c.ssid, "Livebox = 12") && !strcmp(c.password, "clef = secr\xC3\xA8te"));
    CHECK(ask("wifi=ouvert\npass=") && c.join && !c.password[0]);
    CHECK(ask("forget=all") && c.forget_all && !c.forget_wifi && ask("test=leds") && c.test && ask(""));
    for (const char* bad : {"time=0", "time=abc", "time=9999999999999", "try=storm", "try=grele,1,1,1,1,1", "try=rain,101,0,0,0,5", "try=rain,50,0,0,0,121", "try=rain,50,0,0,0,5,6", "wifi=", "pass=motdepasse",
                            "wifi=a\npass=court", "wifi=un nom de reseau bien trop long pour exister", "forget=", "forget=tout", "test=1", "autre=1", "scan"}) CHECK(!ask(bad));
}

static Gesture hold(Buttons& b, uint8_t mask, float seconds) {
    Gesture out = Gesture::none;
    for (float t = 0; t < seconds; t += 0.01f) { const Gesture g = b.update(mask, 0.01f); if (g != Gesture::none) { CHECK(out == Gesture::none); out = g; } }
    return out;
}

static void test_panel() {
    Buttons b;
    CHECK(hold(b, LIGHT, 0.2f) == Gesture::none && hold(b, 0, 0.1f) == Gesture::light);
    CHECK(hold(b, SIXTY, 0.01f) == Gesture::none && hold(b, 0, 0.1f) == Gesture::none);        // parasite
    CHECK(hold(b, SIXTY, 5) == Gesture::sixty_held && hold(b, 0, 0.1f) == Gesture::none);
    CHECK(hold(b, LIGHT, 0.4f) == Gesture::none && hold(b, LIGHT | SIXTY, 4) == Gesture::light_sixty_held);
    CHECK(hold(b, SIXTY, 4) == Gesture::none && hold(b, 0, 0.1f) == Gesture::none);
    CHECK(hold(b, FIVE | SIXTY, 3.2f) == Gesture::five_sixty_held && hold(b, 0, 0.1f) == Gesture::none);
    CHECK(hold(b, FIVE | SIXTY, 1) == Gesture::none && hold(b, 0, 0.1f) == Gesture::none);
    CHECK(hold(b, LIGHT, 3.2f) == Gesture::light_held && hold(b, 0, 0.1f) == Gesture::none);

    Panel p;
    Settings s;
    Now now;
    Scene scene;
    p.compose(now, s, {}, scene);
    CHECK(scene.lit.has(110) && scene.lit.has(113) && !scene.lit.has(0));      // heure inconnue : les quatre points clignotent
    p.update(0.6f);
    p.compose(now, s, {}, scene);
    CHECK(scene.lit.empty());

    now = {true, false, 16, 17, 42};
    p.compose(now, s, {Sky::rain}, scene);
    CHECK(read_out(LANGUAGES[0], scene.lit) == "IL EST QUATRE HEURES ET QUART" && scene.lit.has(111) && !scene.lit.has(112));
    CHECK(scene.weather.sky == Sky::rain && fabsf(scene.level - 0.6f) < 1e-6f);
    int want[] = {100, 60, 30, 10, 0, 100};
    for (int level : want) { CHECK(p.gesture(Gesture::light, now, s).save); CHECK(s.bright == level); }
    s.bright = 45;                                         // valeur choisie dans l'application
    p.gesture(Gesture::light, now, s);
    CHECK(s.bright == 30);
    s.bright = 0;

    Requests r = p.gesture(Gesture::sixty, now, s);
    CHECK(r.add_minutes == 60 && !r.zero_seconds && !r.save);
    p.compose(now, s, {}, scene);
    CHECK(scene.lit.has(LANGUAGES[0].pm.first) && !scene.lit.has(LANGUAGES[0].am.first));
    CHECK(p.gesture(Gesture::one, now, s).zero_seconds);
    now.automatic = true;
    CHECK(p.gesture(Gesture::five, now, s).add_minutes == 0);                  // l'heure vient d'Internet

    p = Panel{};
    p.gesture(Gesture::light_held, now, s);
    p.compose(now, s, {Sky::storm}, scene);
    CHECK(scene.lit.has(1 * COLS + 3) && scene.level == 0);                    // « 42 » en grand, sans animation
    CHECK(p.gesture(Gesture::five, now, s).add_minutes == 0 && p.view() == Panel::View::time);

    p.gesture(Gesture::light_sixty_held, now, s);
    CHECK(p.view() == Panel::View::language);
    p.gesture(Gesture::light, now, s);
    CHECK(s.language == 0 && p.gesture(Gesture::sixty, now, s).save && s.language == 1 && p.view() == Panel::View::time);
    p.gesture(Gesture::light_sixty_held, now, s);
    p.gesture(Gesture::light, now, s);
    p.update(61);
    CHECK(s.language == 1 && p.view() == Panel::View::time);                   // rien de valide : langue gardee
    s.language = 0;

    CHECK(p.gesture(Gesture::five_sixty_held, now, s).open_pairing);
    p.show_pairing(true);
    p.show_code(123456);
    p.compose(now, s, {}, scene);
    CHECK(!scene.lit.empty() && !scene.accent.empty());
    CHECK(p.gesture(Gesture::one, now, s).close_pairing && p.view() == Panel::View::time);
    p.show_code(7);
    p.show_result(true);
    CHECK(p.view() == Panel::View::done);
    p.update(3);
    CHECK(p.view() == Panel::View::time);

    now.hour = 2;                                          // heures calmes
    p.compose(now, s, {Sky::storm}, scene);
    CHECK(scene.level == 0 && !scene.lit.empty() && !p.dark(now, s));
    s.night = Night::off;
    p.compose(now, s, {Sky::storm}, scene);
    CHECK(p.dark(now, s) && scene.lit.empty());
    CHECK(!p.gesture(Gesture::light, now, s).save && !p.dark(now, s));           // un appui rallume l'heure, sans rien regler
    p.compose(now, s, {Sky::storm}, scene);
    CHECK(!scene.lit.empty() && scene.level == 0);
    p.update(31);
    CHECK(p.dark(now, s));
    p.try_weather({Sky::snow}, 20);
    p.compose(now, s, {}, scene);
    CHECK(!p.dark(now, s) && scene.weather.sky == Sky::snow && scene.level > 0);
    p.update(21);
    now.hour = 12;
    s.show = Show::brief;
    now.minute = 20; now.second = 5;
    p.compose(now, s, {Sky::rain}, scene);
    CHECK(scene.level > 0);
    now.second = 25;
    p.compose(now, s, {Sky::rain}, scene);
    CHECK(scene.level == 0);
    // les deux lignes d'un code tiennent chacune dans leur moitie de la grille
    for (uint32_t code = 0; code < 1000000; code += 137)
        for (int i = 0; i < LETTERS; i++) if (code_line(code, 0).has(i) && i >= 55) CHECK(false); else if (code_line(code, 1).has(i) && i < 55) CHECK(false);
}

// RV-3032 simule : memoire de reglages recopiee a la mise sous tension, ecrite par la commande 11h si EERD = 1.
struct FakeClock : Bus {
    uint8_t reg[256] = {}, eeprom[11] = {};
    int busy = 3, writes = 0;
    bool present = true;
    void power_on() { memcpy(reg + 0xC0, eeprom, sizeof eeprom); reg[0x0D] = 0x02; busy = 3; }
    bool read(uint8_t r, uint8_t* d, int n) override {
        if (!present) return false;
        if (r <= 0x0E && r + n > 0x0E) { reg[0x0E] = busy > 0 ? 4 : 0; }
        memcpy(d, reg + r, (size_t)n);
        return true;
    }
    bool write(uint8_t r, const uint8_t* d, int n) override {
        if (!present) return false;
        memcpy(reg + r, d, (size_t)n);
        if (r == 0x3F && d[0] == 0x11) { CHECK(reg[0x10] & 4); CHECK(busy <= 0); memcpy(eeprom, reg + 0xC0, sizeof eeprom); writes++; busy = 5; }
        return true;
    }
    void sleep_ms(int ms) override { busy -= ms / 10; }
};

struct FakeLight : Bus {
    uint16_t conf = 1;
    float lux = 0;
    bool read(uint8_t r, uint8_t* d, int n) override {
        CHECK(r == 4 && n == 2);
        const float gain[] = {1, 2, 0.125f, 0.25f};
        const int it = conf >> 6 & 15, ms = it == 0 ? 100 : it == 2 ? 400 : 0;
        CHECK(ms && !(conf & 1));
        const float counts = lux / (0.0042f * 800 / (float)ms * 2 / gain[conf >> 11 & 3]);
        const uint16_t v = counts > 65535 ? 65535 : (uint16_t)counts;
        d[0] = (uint8_t)v; d[1] = (uint8_t)(v >> 8);
        return true;
    }
    bool write(uint8_t r, const uint8_t* d, int n) override { CHECK(r == 0 && n == 2); conf = (uint16_t)(d[0] | d[1] << 8); return true; }
    void sleep_ms(int) override {}
};

static void test_sensors() {
    FakeClock chip;
    chip.power_on();
    ClockChip clock(chip);
    int64_t ms = 0;
    CHECK(clock.begin() && clock.present() && chip.eeprom[0] == 0x60 && chip.reg[0x10] == 0);  // pile branchee, chargeur coupe
    CHECK(!clock.read(ms));                                                    // premiere mise sous tension : heure inconnue
    CHECK(epoch_from_civil(1970, 1, 1, 0, 0, 0) == 0 && epoch_from_civil(2026, 12, 24, 10, 30, 5) == 1798108205);
    CHECK(clock.set(1798108205) && clock.read(ms) && ms == 1798108205000LL);
    CHECK(chip.reg[1] == 0x05 && chip.reg[2] == 0x30 && chip.reg[3] == 0x10 && chip.reg[4] == 4 && chip.reg[5] == 0x24 && chip.reg[6] == 0x12 && chip.reg[7] == 0x26);
    chip.reg[0] = 0x57;
    CHECK(clock.read(ms) && ms == 1798108205570LL);
    for (int64_t t = epoch_from_civil(2025, 1, 1, 0, 0, 0); t < epoch_from_civil(2099, 12, 31, 0, 0, 0); t += 86400 * 3 + 3607) { chip.reg[0] = 0; CHECK(clock.set(t) && clock.read(ms) && ms == t * 1000); }
    CHECK(!clock.set(0) && !clock.set(epoch_from_civil(2100, 1, 1, 0, 0, 0)));
    CHECK(clock.begin() && chip.writes == 1);                                  // la memoire de reglages ne s'ecrit qu'une fois
    chip.reg[0x0D] |= 1;
    CHECK(!clock.read(ms));                                                    // pile a plat
    chip.reg[0x0D] = 0;
    chip.reg[6] = 0x13;
    CHECK(!clock.read(ms));                                                    // contenu absurde
    chip.present = false;
    CHECK(!clock.begin() && !clock.present() && !clock.read(ms) && !clock.set(1798108205));

    FakeLight light;
    LightSensor sensor(light);
    CHECK(sensor.begin());
    float lux = 0;
    for (float real : {0.05f, 3.0f, 80.0f, 400.0f, 5000.0f, 70.0f, 20.0f, 0.5f}) {
        light.lux = real;
        for (int k = 0; k < 6; k++) sensor.read(lux);
        CHECK(fabsf(lux - real) < 0.02f + 0.02f * real);
    }
}

int main() {
    const struct { const char* name; void (*run)(); } tests[] = {
        {"langues", test_languages}, {"meteo", test_weather}, {"animations", test_animations}, {"LED et courant", test_output},
        {"reglages", test_settings}, {"protocole", test_protocol}, {"boutons et affichage", test_panel}, {"horloge temps reel et capteur", test_sensors},
    };
    for (const auto& t : tests) {
        const int before = failures;
        printf("%s\n", t.name);
        t.run();
        if (failures > before + 20) printf("  (%d echecs)\n", failures - before);
    }
    printf("%d controles, %d echec(s)\n", checks, failures);
    return failures ? 1 : 0;
}
