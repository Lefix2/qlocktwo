// Reglages gardes en memoire flash, sous la forme meme ou le telephone les lit.
#pragma once
#include "settings.hpp"

namespace store {

void begin();
void load(qlock::Settings& settings);
void save(const qlock::Settings& settings);

}  // namespace store
