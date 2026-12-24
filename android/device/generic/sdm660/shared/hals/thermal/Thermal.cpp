#include "Thermal.h"

#include <android-base/file.h>
#include <android-base/logging.h>
#include <android-base/strings.h>

#include <dirent.h>

#include <algorithm>

namespace aidl::android::hardware::thermal::implementation {

namespace {

constexpr char kThermalClass[] = "/sys/class/thermal";
constexpr char kCoolingClass[] = "/sys/class/thermal";

// Linux thermal-zone names from the sdm636/qcom DT and their Android types.
struct NameMap {
    const char* prefix;
    TemperatureType type;
};

const NameMap kNameMap[] = {
    {"cpu", TemperatureType::CPU},
    {"gpu", TemperatureType::GPU},
    {"battery", TemperatureType::BATTERY},
    {"charger", TemperatureType::BATTERY},
    {"pm660", TemperatureType::SKIN},
    {"pm660l", TemperatureType::SKIN},
    {"xo", TemperatureType::SKIN},
    {"quiet", TemperatureType::SKIN},
    {"modem", TemperatureType::MODEM},
    {"wlan", TemperatureType::WIFI},
};

// Passive trip severities (millicelsius), conservative defaults. The Android
// thermal policy re-evaluates and may throttle earlier; these only gate the
// reported severity so the framework can act on real DT readings.
constexpr int kThrottleMilideg = 60000;
constexpr int kSevereMilideg = 80000;
constexpr int kCriticalMilideg = 95000;
constexpr int kEmergencyMilideg = 115000;
constexpr int kShutdownMilideg = 125000;

}  // namespace

Thermal::Thermal() {
    scanZones();
    scanCooling();
}

void Thermal::scanZones() {
    std::lock_guard<std::mutex> lock(mutex_);
    sensors_.clear();

    DIR* dir = opendir(kThermalClass);
    if (dir == nullptr) {
        LOG(ERROR) << "Cannot open " << kThermalClass;
        return;
    }

    std::vector<std::string> zones;
    while (dirent* ent = readdir(dir)) {
        if (ent->d_name[0] != '.') zones.emplace_back(ent->d_name);
    }
    closedir(dir);
    std::sort(zones.begin(), zones.end());

    for (const auto& zone : zones) {
        if (!android::base::StartsWith(zone, "thermal_zone")) continue;
        std::string base = std::string(kThermalClass) + "/" + zone;

        std::string name;
        if (!android::base::ReadFileToString(base + "/type", &name)) continue;
        name = android::base::Trim(name);

        TemperatureType type;
        bool known = false;
        for (const auto& map : kNameMap) {
            if (android::base::StartsWith(name, map.prefix)) {
                type = map.type;
                known = true;
                break;
            }
        }
        if (!known) type = TemperatureType::UNKNOWN;

        sensors_.push_back({type, name, base + "/temp"});
    }
    LOG(INFO) << "Thermal: found " << sensors_.size() << " zones";
}

void Thermal::scanCooling() {
    std::lock_guard<std::mutex> lock(mutex_);
    cooling_.clear();

    DIR* dir = opendir(kCoolingClass);
    if (dir == nullptr) return;

    std::vector<std::string> entries;
    while (dirent* ent = readdir(dir)) {
        if (ent->d_name[0] != '.') entries.emplace_back(ent->d_name);
    }
    closedir(dir);
    std::sort(entries.begin(), entries.end());

    for (const auto& entry : entries) {
        if (!android::base::StartsWith(entry, "cooling_device")) continue;
        std::string base = std::string(kCoolingClass) + "/" + entry;

        std::string name;
        if (!android::base::ReadFileToString(base + "/type", &name)) continue;
        name = android::base::Trim(name);

        CoolingType type = CoolingType::CPU;
        if (android::base::StartsWith(name, "gpu") ||
            android::base::StartsWith(name, "kgsl")) {
            type = CoolingType::GPU;
        } else if (!android::base::StartsWith(name, "cpu")) {
            type = CoolingType::UNKNOWN;
        }

        cooling_.push_back({type, name, base + "/cur_state", base + "/max_state"});
    }
    LOG(INFO) << "Thermal: found " << cooling_.size() << " cooling devices";
}

bool Thermal::readCelsius(const std::string& path, float* out) const {
    std::string value;
    if (!android::base::ReadFileToString(path, &value)) return false;
    int millideg;
    if (!android::base::ParseInt(android::base::Trim(value), &millideg)) return false;
    *out = static_cast<float>(millideg) / 1000.0f;
    return true;
}

ThrottlingSeverity Thermal::severityFor(TemperatureType type, float celsius) const {
    int mdeg = static_cast<int>(celsius * 1000.0f);
    if (mdeg >= kShutdownMilideg) return ThrottlingSeverity::SHUTDOWN;
    if (mdeg >= kEmergencyMilideg) return ThrottlingSeverity::EMERGENCY;
    if (mdeg >= kCriticalMilideg) return ThrottlingSeverity::CRITICAL;
    if (mdeg >= kSevereMilideg) return ThrottlingSeverity::SEVERE;
    if (mdeg >= kThrottleMilideg) return ThrottlingSeverity::MODERATE;
    return ThrottlingSeverity::NONE;
}

ndk::ScopedAStatus Thermal::getTemperatures(std::vector<Temperature>* out) {
    std::lock_guard<std::mutex> lock(mutex_);
    out->clear();
    for (const auto& sensor : sensors_) {
        float celsius;
        if (!readCelsius(sensor.tempPath, &celsius)) continue;
        out->push_back({sensor.type, sensor.name, celsius,
                        severityFor(sensor.type, celsius), 0.0f, 0});
    }
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Thermal::getTemperature(const TemperatureType& in_type,
                                          std::vector<Temperature>* out) {
    std::lock_guard<std::mutex> lock(mutex_);
    out->clear();
    for (const auto& sensor : sensors_) {
        if (sensor.type != in_type) continue;
        float celsius;
        if (!readCelsius(sensor.tempPath, &celsius)) continue;
        out->push_back({sensor.type, sensor.name, celsius,
                        severityFor(sensor.type, celsius), 0.0f, 0});
    }
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Thermal::getCoolingDevices(std::vector<CoolingDevice>* out) {
    std::lock_guard<std::mutex> lock(mutex_);
    out->clear();
    for (const auto& device : cooling_) {
        std::string value;
        long state = 0, maxState = 0;
        if (android::base::ReadFileToString(device.curStatePath, &value)) {
            android::base::ParseInt(android::base::Trim(value), &state);
        }
        if (android::base::ReadFileToString(device.maxStatePath, &value)) {
            android::base::ParseInt(android::base::Trim(value), &maxState);
        }
        out->push_back({device.type, device.name, state, maxState});
    }
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Thermal::getCoolingDevice(const CoolingType& in_type,
                                            std::vector<CoolingDevice>* out) {
    std::lock_guard<std::mutex> lock(mutex_);
    out->clear();
    for (const auto& device : cooling_) {
        if (device.type != in_type) continue;
        std::string value;
        long state = 0, maxState = 0;
        if (android::base::ReadFileToString(device.curStatePath, &value)) {
            android::base::ParseInt(android::base::Trim(value), &state);
        }
        if (android::base::ReadFileToString(device.maxStatePath, &value)) {
            android::base::ParseInt(android::base::Trim(value), &maxState);
        }
        out->push_back({device.type, device.name, state, maxState});
    }
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Thermal::isThermalServiceSupported(bool* out) {
    *out = true;
    return ndk::ScopedAStatus::ok();
}

}  // namespace aidl::android::hardware::thermal::implementation
