#include "sensors.hpp"

namespace qlock {
namespace {

// RV-3032-C7, manuel d'application 1.3
constexpr uint8_t HUNDREDTHS = 0x00, SECONDS = 0x01, STATUS = 0x0D, TEMP_LSB = 0x0E, CONTROL1 = 0x10, EE_COMMAND = 0x3F, PMU = 0xC0;
constexpr uint8_t VLF = 1 << 0, PORF = 1 << 1, EEBUSY = 1 << 2, EERD = 1 << 2, EE_UPDATE = 0x11;
// Bascule sur la pile sous 2 V (LSM), sortie d'horloge coupee, chargeur coupe : une CR1220 ne se recharge pas (§ 8.2).
constexpr uint8_t PMU_WANTED = 0x60;

// VEML7700, fiche 84286
constexpr uint8_t ALS_CONF = 0x00, ALS_DATA = 0x04;

int bcd(uint8_t v) { return (v >> 4) * 10 + (v & 15); }
uint8_t to_bcd(int v) { return (uint8_t)(v / 10 << 4 | v % 10); }

int64_t days_from_civil(int y, int m, int d) {             // jours depuis le 1er janvier 1970, calendrier gregorien
    y -= m <= 2;
    const int64_t era = (y >= 0 ? y : y - 399) / 400;
    const int yoe = (int)(y - era * 400), doy = (153 * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1;
    return era * 146097 + yoe * 365 + yoe / 4 - yoe / 100 + doy - 719468;
}

}  // namespace

int64_t epoch_from_civil(int year, int month, int day, int hour, int minute, int second) {
    return ((days_from_civil(year, month, day) * 24 + hour) * 60 + minute) * 60 + second;
}

bool ClockChip::begin() {
    uint8_t v;
    present_ = false;
    const auto idle = [&] {                                // la memoire de reglages est lue par la puce a la mise sous tension
        for (int k = 0; k < 20; k++) {
            if (!bus_.read(TEMP_LSB, &v, 1)) return false;
            if (!(v & EEBUSY)) return true;
            bus_.sleep_ms(10);
        }
        return false;
    };
    if (!idle() || !bus_.read(PMU, &v, 1)) return false;
    present_ = true;
    if (v == PMU_WANTED) return true;                      // deja regle : la memoire ne s'ecrit qu'une fois
    const uint8_t hold = EERD, release = 0, wanted = PMU_WANTED, update = EE_UPDATE;
    bool ok = bus_.write(CONTROL1, &hold, 1) && idle() && bus_.write(PMU, &wanted, 1) && bus_.write(EE_COMMAND, &update, 1);
    bus_.sleep_ms(50);
    ok = ok && idle();
    return bus_.write(CONTROL1, &release, 1) && ok;
}

bool ClockChip::read(int64_t& epoch_ms) {
    uint8_t status, t[8];
    if (!bus_.read(STATUS, &status, 1) || status & (VLF | PORF) || !bus_.read(HUNDREDTHS, t, sizeof t)) return false;
    const int s = bcd(t[1] & 0x7F), min = bcd(t[2] & 0x7F), h = bcd(t[3] & 0x3F), d = bcd(t[5] & 0x3F), m = bcd(t[6] & 0x1F), y = 2000 + bcd(t[7]);
    if (s > 59 || min > 59 || h > 23 || d < 1 || d > 31 || m < 1 || m > 12 || y < 2025) return false;
    epoch_ms = epoch_from_civil(y, m, d, h, min, s) * 1000 + bcd(t[0]) * 10;
    return true;
}

bool ClockChip::set(int64_t epoch_s) {
    const int64_t days = epoch_s / 86400;
    const int rest = (int)(epoch_s % 86400);
    // calendrier civil a partir du nombre de jours, annees comptees depuis mars
    const int64_t z = days + 719468, era = z / 146097;
    const int doe = (int)(z - era * 146097), yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    const int doy = doe - (365 * yoe + yoe / 4 - yoe / 100), mp = (5 * doy + 2) / 153, month = mp < 10 ? mp + 3 : mp - 9;
    const int year = (int)(yoe + era * 400) + (month <= 2), day = doy - (153 * mp + 2) / 5 + 1;
    if (epoch_s < 0 || year < 2025 || year > 2099) return false;
    const uint8_t t[7] = {to_bcd(rest % 60), to_bcd(rest / 60 % 60), to_bcd(rest / 3600), (uint8_t)((days + 4) % 7),
                          to_bcd(day), to_bcd(month), to_bcd(year - 2000)};
    const uint8_t clear = 0;
    return bus_.write(SECONDS, t, sizeof t) && bus_.write(STATUS, &clear, 1);
}

bool LightSensor::configure(bool bright) {
    // penombre : gain 2, 400 ms, 0,0084 lx par point ; jour : gain 1/4, 100 ms, 0,2688 lx par point
    const uint16_t conf = bright ? 3 << 11 | 0 << 6 : 1 << 11 | 2 << 6;
    const uint8_t data[2] = {(uint8_t)conf, (uint8_t)(conf >> 8)};
    bright_ = bright;
    fresh_ = false;
    return present_ = bus_.write(ALS_CONF, data, 2);
}

bool LightSensor::read(float& lux) {
    uint8_t d[2];
    if (!present_ || !bus_.read(ALS_DATA, d, 2)) return false;
    if (!fresh_) { fresh_ = true; return false; }          // premiere mesure apres un changement de gamme : encore l'ancienne
    lux = (float)(d[0] | d[1] << 8) * (bright_ ? 0.2688f : 0.0084f);
    if (!bright_ && lux > 100) configure(true);            // au-dela de 100 lx, les gains 1 et 2 ne sont plus lineaires
    else if (bright_ && lux < 60) configure(false);
    return true;
}

}  // namespace qlock
