// Les deux composants du bus I2C : horloge temps reel RV-3032-C7 et capteur de lumiere VEML7700.
#pragma once
#include <stdint.h>

namespace qlock {

class Bus {                                // un composant I2C, vu par ses registres
public:
    virtual bool read(uint8_t reg, uint8_t* data, int size) = 0;
    virtual bool write(uint8_t reg, const uint8_t* data, int size) = 0;
    virtual void sleep_ms(int ms) = 0;

protected:
    ~Bus() = default;
};

class ClockChip {                          // garde l'heure, en temps universel, sur la pile CR1220
public:
    explicit ClockChip(Bus& bus) : bus_(bus) {}
    bool begin();                          // branche la pile, une fois pour toutes ; faux si la puce ne repond pas
    bool read(int64_t& epoch_ms);          // faux si l'heure a ete perdue
    bool set(int64_t epoch_s);             // la seconde commence a l'ecriture
    bool present() const { return present_; }

private:
    Bus& bus_;
    bool present_ = false;
};

class LightSensor {
public:
    explicit LightSensor(Bus& bus) : bus_(bus) {}
    bool begin() { return configure(false); }
    bool read(float& lux);                 // toutes les 0,5 s au plus ; faux pendant un changement de gamme
    bool present() const { return present_; }

private:
    bool configure(bool bright);
    Bus& bus_;
    bool present_ = false, bright_ = false, fresh_ = false;
};

int64_t epoch_from_civil(int year, int month, int day, int hour, int minute, int second);

}  // namespace qlock
