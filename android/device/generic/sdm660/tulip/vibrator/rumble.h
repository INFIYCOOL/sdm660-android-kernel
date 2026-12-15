#pragma once

#include <stdint.h>

namespace tulip {
class Rumble {
  public:
    Rumble() = default;
    Rumble(const Rumble&) = delete;
    Rumble& operator=(const Rumble&) = delete;
    ~Rumble() { stop(); }
    bool start(uint32_t milliseconds);
    bool stop();

  private:
    int fd = -1;
    int id = -1;
    bool play(int value);
};
}  // namespace tulip
