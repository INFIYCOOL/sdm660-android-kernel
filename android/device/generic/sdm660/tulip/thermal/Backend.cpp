// SPDX-License-Identifier: Apache-2.0
#include "Backend.h"

#include <dirent.h>
#include <fcntl.h>
#include <limits.h>
#include <stdlib.h>
#include <unistd.h>

#include <algorithm>
#include <cerrno>
#include <charconv>
#include <cstring>
#include <limits>
#include <map>
#include <utility>

namespace tulip::thermal {
namespace {

bool fail(std::string* error, const std::string& message) {
    *error = message;
    return false;
}

bool numbered(const std::string& name, const std::string& prefix) {
    return name.size() > prefix.size() && name.compare(0, prefix.size(), prefix) == 0 &&
           std::all_of(name.begin() + prefix.size(), name.end(),
                       [](char c) { return c >= '0' && c <= '9'; });
}

bool entries(const std::string& path, std::vector<std::string>* names, std::string* error) {
    DIR* dir = opendir(path.c_str());
    if (!dir) return fail(error, path + ": " + std::strerror(errno));
    errno = 0;
    while (auto* entry = readdir(dir)) {
        const std::string name(entry->d_name);
        if (name != "." && name != "..") names->push_back(name);
        errno = 0;
    }
    const int saved = errno;
    closedir(dir);
    if (saved) return fail(error, path + ": " + std::strerror(saved));
    std::sort(names->begin(), names->end());
    return true;
}

bool text(const std::string& path, std::string* value, std::string* error) {
    int fd = TEMP_FAILURE_RETRY(open(path.c_str(), O_RDONLY | O_CLOEXEC | O_NOFOLLOW));
    if (fd < 0) return fail(error, path + ": " + std::strerror(errno));
    char buffer[256];
    const auto size = TEMP_FAILURE_RETRY(read(fd, buffer, sizeof(buffer)));
    const int saved = errno;
    close(fd);
    if (size < 0) return fail(error, path + ": " + std::strerror(saved));
    if (size == 0 || size == sizeof(buffer)) return fail(error, path + ": invalid length");
    value->assign(buffer, static_cast<size_t>(size));
    while (!value->empty() && (value->back() == '\n' || value->back() == '\r')) value->pop_back();
    if (value->empty() || value->find('\0') != std::string::npos)
        return fail(error, path + ": invalid text");
    return true;
}

bool integer(const std::string& path, int64_t* value, std::string* error) {
    std::string input;
    if (!text(path, &input, error)) return false;
    const auto parsed = std::from_chars(input.data(), input.data() + input.size(), *value);
    if (parsed.ec != std::errc() || parsed.ptr != input.data() + input.size())
        return fail(error, path + ": invalid integer");
    return true;
}

bool sameTarget(const std::string& left, const std::string& right, std::string* error) {
    char resolvedLeft[PATH_MAX], resolvedRight[PATH_MAX];
    if (!realpath(left.c_str(), resolvedLeft)) return fail(error, left + ": " + std::strerror(errno));
    if (!realpath(right.c_str(), resolvedRight)) return fail(error, right + ": " + std::strerror(errno));
    if (std::strcmp(resolvedLeft, resolvedRight) != 0)
        return fail(error, left + ": GPU cooling binding changed");
    return true;
}

// These names are shared by both supplied Tulip panel DTBs. Numeric sysfs
// indices are deliberately not part of the device contract.
const std::map<std::string, SensorType> kSensors = {
        {"aoss-thermal", SensorType::Unknown},
        {"cpu0-thermal", SensorType::Cpu},
        {"cpu1-thermal", SensorType::Cpu},
        {"cpu2-thermal", SensorType::Cpu},
        {"cpu3-thermal", SensorType::Cpu},
        {"cpuss0-thermal", SensorType::Cpu},
        {"cpuss1-thermal", SensorType::Cpu},
        {"gpu-thermal", SensorType::Gpu},
        {"pm660-thermal", SensorType::Unknown},
        {"pm660l-thermal", SensorType::Unknown},
        {"pwr-cluster-thermal", SensorType::Cpu},
};

}  // namespace

Backend::Backend(std::string root) : root_(std::move(root)) {}

bool Backend::initialize(std::string* error) {
    initialized_ = false;
    zones_.clear();
    coolers_.clear();
    thresholds_.clear();
    gpuBinding_.clear();
    gpuPath_.clear();
    std::vector<std::string> names;
    if (!entries(root_, &names, error)) return false;
    std::map<std::string, Zone> zones;
    for (const auto& name : names) {
        if (!numbered(name, "thermal_zone")) continue;
        const std::string path = root_ + "/" + name;
        std::string type;
        if (!text(path + "/type", &type, error)) return false;
        const auto expected = kSensors.find(type);
        if (expected == kSensors.end()) continue;
        if (zones.count(type)) return fail(error, "duplicate thermal zone: " + type);
        std::vector<std::string> attributes;
        if (!entries(path, &attributes, error)) return false;
        int64_t critical = 0, hysteresis = 0;
        bool found = false;
        std::vector<Zone::Trip> trips;
        for (const auto& attr : attributes) {
            const std::string suffix = "_type";
            if (attr.size() <= suffix.size() ||
                attr.compare(attr.size() - suffix.size(), suffix.size(), suffix) != 0) continue;
            const std::string trip = attr.substr(0, attr.size() - suffix.size());
            if (!numbered(trip, "trip_point_")) continue;
            std::string tripType;
            if (!text(path + "/" + attr, &tripType, error)) return false;
            int64_t temperature, tripHysteresis;
            if (!integer(path + "/" + trip + "_temp", &temperature, error) ||
                !integer(path + "/" + trip + "_hyst", &tripHysteresis, error)) return false;
            if (temperature <= 0 || temperature > 300000 || tripHysteresis < 0 || tripHysteresis >= temperature)
                return fail(error, type + ": invalid trip");
            trips.push_back({trip, tripType, temperature, tripHysteresis});
            if (tripType != "critical") continue;
            if (found) return fail(error, type + ": multiple critical trips");
            critical = temperature;
            hysteresis = tripHysteresis;
            found = true;
        }
        if (!found && type != "aoss-thermal" && type != "cpuss0-thermal" && type != "cpuss1-thermal")
            return fail(error, type + ": missing required critical trip");
        if (trips.empty()) return fail(error, type + ": no thermal trips");
        zones.emplace(type, Zone{path, type, expected->second, critical, hysteresis, false, trips});
    }
    for (const auto& [name, kind] : kSensors) {
        const auto found = zones.find(name);
        if (found == zones.end()) return fail(error, "missing thermal zone: " + name);
        zones_.push_back(found->second);
        Threshold threshold{name, kind, {}};
        threshold.hot.fill(std::numeric_limits<float>::quiet_NaN());
        if (found->second.critical != 0)
            threshold.hot[6] = static_cast<float>(found->second.critical) / 1000.0f;
        thresholds_.push_back(threshold);
    }
    for (const auto& name : names) {
        if (!numbered(name, "cooling_device")) continue;
        const std::string path = root_ + "/" + name;
        std::string type;
        if (!text(path + "/type", &type, error)) return false;
        CoolingType kind;
        if (numbered(type, "cpufreq-cpu")) kind = CoolingType::Cpu;
        else if (type == "devfreq-5000000.gpu") kind = CoolingType::Gpu;
        else continue;
        if (std::any_of(coolers_.begin(), coolers_.end(),
                        [&](const auto& cooler) { return cooler.name == type; }))
            return fail(error, "duplicate cooling device: " + type);
        int64_t maximum;
        if (!integer(path + "/max_state", &maximum, error)) return false;
        if (maximum <= 0) return fail(error, type + ": invalid maximum cooling state");
        coolers_.push_back(Cooler{path, type, kind, maximum});
    }
    if (std::none_of(coolers_.begin(), coolers_.end(),
                     [](const auto& cooler) { return cooler.type == CoolingType::Gpu; }))
        return fail(error, "missing GPU cooling device: devfreq-5000000.gpu");
    const auto gpu = std::find_if(coolers_.begin(), coolers_.end(),
                                  [](const auto& cooler) { return cooler.type == CoolingType::Gpu; });
    gpuPath_ = gpu->path;
    const std::string gpuZone = zones.at("gpu-thermal").path;
    std::vector<std::string> gpuAttributes;
    if (!entries(gpuZone, &gpuAttributes, error)) return false;
    for (const auto& attribute : gpuAttributes) {
        if (!numbered(attribute, "cdev")) continue;
        std::string ignored;
        if (!sameTarget(gpuZone + "/" + attribute, gpuPath_, &ignored)) continue;
        if (!gpuBinding_.empty()) return fail(error, "duplicate GPU cooling binding");
        gpuBinding_ = gpuZone + "/" + attribute;
    }
    if (gpuBinding_.empty()) return fail(error, "missing gpu-thermal cooling binding");
    int64_t trip;
    if (!integer(gpuBinding_ + "_trip_point", &trip, error)) return false;
    const auto& gpuTrips = zones.at("gpu-thermal").trips;
    const auto passive = std::find_if(gpuTrips.begin(), gpuTrips.end(),
            [&](const auto& item) { return item.prefix == "trip_point_" + std::to_string(trip); });
    if (passive == gpuTrips.end() || passive->type != "passive" || trip != 0)
        return fail(error, "GPU cooling is not bound to its passive trip 0");
    std::sort(coolers_.begin(), coolers_.end(),
              [](const auto& left, const auto& right) { return left.name < right.name; });
    initialized_ = true;
    Snapshot initial;
    if (!read(&initial, error)) {
        initialized_ = false;
        return false;
    }
    return true;
}

bool Backend::read(Snapshot* result, std::string* error) {
    if (!initialized_) return fail(error, "thermal backend is not initialized");
    Snapshot next;
    std::vector<bool> shutdown;
    for (const auto& zone : zones_) {
        std::string type;
        int64_t value;
        if (!text(zone.path + "/type", &type, error) ||
            !integer(zone.path + "/temp", &value, error)) return false;
        if (type != zone.name) return fail(error, zone.path + ": thermal identity changed");
        for (const auto& trip : zone.trips) {
            const std::string prefix = zone.path + "/" + trip.prefix;
            std::string tripType;
            int64_t temperature, hysteresis;
            if (!text(prefix + "_type", &tripType, error) ||
                !integer(prefix + "_temp", &temperature, error) ||
                !integer(prefix + "_hyst", &hysteresis, error)) return false;
            if (tripType != trip.type || temperature != trip.temperature || hysteresis != trip.hysteresis)
                return fail(error, zone.name + ": thermal trip metadata changed");
        }
        // Reject sentinel/error integers instead of turning them into a reading.
        if (value < -273150 || value > 300000)
            return fail(error, zone.name + ": temperature outside physical range");
        const bool critical = zone.critical != 0 && (value >= zone.critical ||
                              (zone.shutdown && value >= zone.critical - zone.hysteresis));
        shutdown.push_back(critical);
        next.temperatures.push_back(Temperature{zone.name, zone.type,
                static_cast<float>(value) / 1000.0f,
                critical ? Severity::Shutdown : Severity::None});
    }
    if (!readCooling(&next.cooling, error)) return false;
    // Commit hysteresis only after every read succeeds. A partial read never
    // replaces the caller's output or changes the state used by the next sample.
    for (size_t i = 0; i < zones_.size(); ++i) zones_[i].shutdown = shutdown[i];
    *result = std::move(next);
    return true;
}

bool Backend::readCooling(std::vector<CoolingDevice>* result, std::string* error) {
    if (!initialized_) return fail(error, "thermal backend is not initialized");
    if (!sameTarget(gpuBinding_, gpuPath_, error)) return false;
    int64_t trip;
    if (!integer(gpuBinding_ + "_trip_point", &trip, error)) return false;
    if (trip != 0) return fail(error, "GPU cooling trip binding changed");
    std::vector<CoolingDevice> next;
    for (const auto& cooler : coolers_) {
        std::string type;
        int64_t state, maximum;
        if (!text(cooler.path + "/type", &type, error) ||
            !integer(cooler.path + "/cur_state", &state, error) ||
            !integer(cooler.path + "/max_state", &maximum, error)) return false;
        if (type != cooler.name || maximum != cooler.maximum || state < 0 || state > maximum)
            return fail(error, cooler.path + ": invalid cooling identity or state");
        next.push_back(CoolingDevice{cooler.name, cooler.type, state});
    }
    *result = std::move(next);
    return true;
}

}  // namespace tulip::thermal
