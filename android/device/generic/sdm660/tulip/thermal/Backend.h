// SPDX-License-Identifier: Apache-2.0
#pragma once

#include <array>
#include <cstdint>
#include <string>
#include <vector>

namespace tulip::thermal {

enum class SensorType { Cpu, Gpu, Unknown };
enum class CoolingType { Cpu, Gpu };
enum class Severity { None = 0, Shutdown = 6 };

struct Temperature {
    std::string name;
    SensorType type;
    float celsius;
    Severity severity;
};

struct Threshold {
    std::string name;
    SensorType type;
    std::array<float, 7> hot;
};

struct CoolingDevice {
    std::string name;
    CoolingType type;
    int64_t state;
};

struct Snapshot {
    std::vector<Temperature> temperatures;
    std::vector<CoolingDevice> cooling;
};

// Read-only Linux thermal ABI. The root argument exists for filesystem fixtures;
// the installed service always uses /sys/class/thermal.
class Backend {
  public:
    explicit Backend(std::string root = "/sys/class/thermal");
    bool initialize(std::string* error);
    bool read(Snapshot* result, std::string* error);
    bool readCooling(std::vector<CoolingDevice>* result, std::string* error);
    const std::vector<Threshold>& thresholds() const { return thresholds_; }

  private:
    struct Zone {
        struct Trip {
            std::string prefix;
            std::string type;
            int64_t temperature;
            int64_t hysteresis;
        };
        std::string path;
        std::string name;
        SensorType type;
        int64_t critical;
        int64_t hysteresis;
        bool shutdown = false;
        std::vector<Trip> trips;
    };
    struct Cooler {
        std::string path;
        std::string name;
        CoolingType type;
        int64_t maximum;
    };
    std::string root_;
    std::vector<Zone> zones_;
    std::vector<Cooler> coolers_;
    std::vector<Threshold> thresholds_;
    std::string gpuBinding_;
    std::string gpuPath_;
    bool initialized_ = false;
};

}  // namespace tulip::thermal
