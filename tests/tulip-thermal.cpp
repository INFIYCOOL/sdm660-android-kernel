// SPDX-License-Identifier: Apache-2.0
// Host integration tests against real temporary files, with no Android headers.
#include "Backend.h"

#include <sys/inotify.h>
#include <unistd.h>

#include <algorithm>
#include <array>
#include <cerrno>
#include <cmath>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iostream>
#include <iterator>
#include <map>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace fs = std::filesystem;
using namespace tulip::thermal;

namespace {
void require(bool ok, const std::string& message) {
    if (!ok) throw std::runtime_error(message);
}

// An explicit device catalog, independent of the backend's discovery order.
struct Sensor {
    const char* name;
    SensorType type;
    int index;
    int milliCelsius;
    int critical;
    int hysteresis;
};
constexpr std::array<Sensor, 11> sensors = {{
        {"cpu3-thermal", SensorType::Cpu, 2, 41234, 110000, 1000},
        {"pm660l-thermal", SensorType::Unknown, 101, -12500, 125000, 2000},
        {"gpu-thermal", SensorType::Gpu, 0, 39750, 110000, 1000},
        {"cpuss1-thermal", SensorType::Cpu, 73, 44000, 0, 0},
        {"aoss-thermal", SensorType::Unknown, 10, 0, 0, 0},
        {"cpu0-thermal", SensorType::Cpu, 99, 37001, 110000, 1000},
        {"pwr-cluster-thermal", SensorType::Cpu, 8, 45555, 110000, 1000},
        {"cpu2-thermal", SensorType::Cpu, 21, -1, 110000, 1000},
        {"pm660-thermal", SensorType::Unknown, 3, 29500, 125000, 2000},
        {"cpuss0-thermal", SensorType::Cpu, 4, 43000, 0, 0},
        {"cpu1-thermal", SensorType::Cpu, 11, 38500, 110000, 1000},
}};

void put(const fs::path& path, const std::string& value) {
    std::ofstream stream(path, std::ios::binary | std::ios::trunc);
    stream.write(value.data(), static_cast<std::streamsize>(value.size()));
    stream.close();
    require(!stream.fail(), "cannot write fixture: " + path.string());
}

struct Fixture {
    fs::path root;
    Fixture() {
        const char* temp = std::getenv("TMPDIR");
        std::string pattern = std::string(temp ? temp : "/tmp/opencode") +
                              "/tulip-thermal-fixture.XXXXXX";
        std::vector<char> buffer(pattern.begin(), pattern.end());
        buffer.push_back('\0');
        char* made = mkdtemp(buffer.data());
        require(made != nullptr, "mkdtemp failed");
        root = made;
        for (const auto& sensor : sensors) {
            auto path = zone(sensor.name);
            fs::create_directory(path);
            put(path / "type", std::string(sensor.name) + "\n");
            put(path / "temp", std::to_string(sensor.milliCelsius) + "\n");
            // Exact trip kinds, values and ordering from both audited Tulip DTBs.
            const bool gpu = sensor.type == SensorType::Gpu;
            const bool pmic = std::string_view(sensor.name).substr(0, 2) == "pm";
            put(path / "trip_point_0_type", sensor.critical == 0 ? "hot\n" : "passive\n");
            const int firstTrip = sensor.critical == 0 ?
                    (std::string_view(sensor.name) == "aoss-thermal" ? 105000 : 125000) :
                    (gpu ? 85000 : pmic ? 95000 : 70000);
            put(path / "trip_point_0_temp", std::to_string(firstTrip) + "\n");
            put(path / "trip_point_0_hyst", pmic ? "2000\n" : "1000\n");
            if (gpu) {
                put(path / "trip_point_1_type", "hot\n");
                put(path / "trip_point_1_temp", "90000\n");
                put(path / "trip_point_1_hyst", "1000\n");
            }
            if (sensor.critical != 0) {
                const std::string trip = gpu ? "trip_point_2" : "trip_point_1";
                put(path / (trip + "_type"), "critical\n");
                put(path / (trip + "_temp"), std::to_string(sensor.critical) + "\n");
                put(path / (trip + "_hyst"), std::to_string(sensor.hysteresis) + "\n");
            }
        }
        cooler(39, "cpufreq-cpu4", 0, 7);
        cooler(2, "devfreq-5000000.gpu", 2, 5);
        cooler(100, "cpufreq-cpu0", 3, 9);
        fs::create_directory_symlink("../cooling_device2", zone("gpu-thermal") / "cdev0");
        put(zone("gpu-thermal") / "cdev0_trip_point", "0\n");
        // Unrelated real and similarly named entries must not become sensors.
        fs::create_directory(root / "thermal_zone500");
        put(root / "thermal_zone500/type", "battery-optional\n");
        fs::create_directory(root / "thermal_zoneoops");
        fs::create_directory(root / "cooling_devicebad");
        cooler(8, "cpufreq-cpubogus", 1, 2);
        cooler(9, "unrelated-fan", 1, 2);
    }
    ~Fixture() {
        std::error_code ignored;
        fs::remove_all(root, ignored);
    }
    Fixture(const Fixture&) = delete;
    Fixture& operator=(const Fixture&) = delete;
    fs::path zone(const std::string& name) const {
        for (const auto& sensor : sensors)
            if (name == sensor.name)
                return root / ("thermal_zone" + std::to_string(sensor.index));
        throw std::runtime_error("unknown fixture sensor: " + name);
    }
    void cooler(int index, const std::string& type, int state, int maximum) {
        const auto path = root / ("cooling_device" + std::to_string(index));
        fs::create_directory(path);
        put(path / "type", type + "\n");
        put(path / "cur_state", std::to_string(state) + "\n");
        put(path / "max_state", std::to_string(maximum) + "\n");
    }
    void temperature(const std::string& name, int value) {
        put(zone(name) / "temp", std::to_string(value) + "\n");
    }
};

Snapshot sample(Backend& backend) {
    Snapshot result;
    std::string error;
    const bool ok = backend.read(&result, &error);
    require(ok, "read failed: " + error);
    return result;
}

void initialize(Backend& backend) {
    std::string error;
    const bool ok = backend.initialize(&error);
    require(ok, "initialize failed: " + error);
}

const Temperature& temperature(const Snapshot& sample, std::string_view name) {
    for (const auto& value : sample.temperatures)
        if (value.name == name) return value;
    throw std::runtime_error("missing temperature: " + std::string(name));
}

bool equal(const Snapshot& a, const Snapshot& b) {
    if (a.temperatures.size() != b.temperatures.size() || a.cooling.size() != b.cooling.size())
        return false;
    for (size_t i = 0; i < a.temperatures.size(); ++i) {
        const auto& x = a.temperatures[i];
        const auto& y = b.temperatures[i];
        if (x.name != y.name || x.type != y.type || x.celsius != y.celsius ||
            x.severity != y.severity) return false;
    }
    for (size_t i = 0; i < a.cooling.size(); ++i) {
        const auto& x = a.cooling[i];
        const auto& y = b.cooling[i];
        if (x.name != y.name || x.type != y.type || x.state != y.state) return false;
    }
    return true;
}

void rejectedRead(Backend& backend, Snapshot& output, const std::string& context) {
    const Snapshot before = output;
    std::string error;
    require(!backend.read(&output, &error), context + ": unexpectedly accepted");
    require(!error.empty(), context + ": missing diagnostic");
    require(equal(before, output), context + ": changed caller output on failure");
}

void rejectedInitialize(Fixture& fixture, const std::string& context) {
    Backend backend(fixture.root.string());
    std::string error;
    require(!backend.initialize(&error), context + ": unexpectedly initialized");
    require(!error.empty(), context + ": missing diagnostic");
    Snapshot output{{{"caller-owned", SensorType::Gpu, 12.5f, Severity::Shutdown}},
                    {{"caller-owned-cooler", CoolingType::Cpu, 17}}};
    rejectedRead(backend, output, context + " after failed initialize");
}

void catalogAndUnits() {
    Fixture fixture;
    Backend backend(fixture.root.string());
    initialize(backend);
    const auto result = sample(backend);
    require(result.temperatures.size() == 11, "must expose exactly eleven named zones");
    require(backend.thresholds().size() == 11, "threshold catalog size");
    for (const auto& sensor : sensors) {
        const auto& value = temperature(result, sensor.name);
        require(value.type == sensor.type, std::string(sensor.name) + ": Android sensor type");
        require(std::fabs(value.celsius - sensor.milliCelsius / 1000.0f) < 0.0001f,
                std::string(sensor.name) + ": signed millidegrees to Celsius");
        require(value.severity == Severity::None, "normal readings must not report throttling");
        const auto& thresholds = backend.thresholds();
        const auto it = std::find_if(thresholds.begin(), thresholds.end(), [&](const auto& t) {
            return t.name == sensor.name;
        });
        require(it != thresholds.end() && it->type == sensor.type, "threshold identity");
        for (size_t i = 0; i < 6; ++i)
            require(std::isnan(it->hot[i]), "unsupported thresholds must be NaN");
        if (sensor.critical != 0)
            require(it->hot[6] == sensor.critical / 1000.0f, "critical trip Celsius threshold");
        else
            require(std::isnan(it->hot[6]), "hot-only zone has no shutdown threshold");
    }
    // Sysfs class entries are directory symlinks on real Linux systems.
    fs::rename(fixture.zone("gpu-thermal"), fixture.root / "gpu-device");
    fs::create_directory_symlink("gpu-device", fixture.zone("gpu-thermal"));
    Backend linked(fixture.root.string());
    initialize(linked);
    require(equal(result, sample(linked)), "class directory symlink must preserve discovery");
}

void hysteresisBoundaries() {
    Fixture fixture;
    Backend backend(fixture.root.string());
    initialize(backend);
    for (const auto& sensor : sensors) {
        if (sensor.critical == 0) {
            fixture.temperature(sensor.name, 150000);
            require(temperature(sample(backend), sensor.name).severity != Severity::Shutdown,
                    "hot-only zone must not invent a shutdown threshold");
            fixture.temperature(sensor.name, sensor.milliCelsius);
            continue;
        }
        const std::vector<std::pair<int, Severity>> sequence = {
                {sensor.critical - 1, Severity::None},
                {sensor.critical, Severity::Shutdown},
                {sensor.critical - 1, Severity::Shutdown},
                {sensor.critical - sensor.hysteresis, Severity::Shutdown},
                {sensor.critical - sensor.hysteresis - 1, Severity::None},
                {sensor.critical - sensor.hysteresis, Severity::None},
                {sensor.critical + 1, Severity::Shutdown},
        };
        for (const auto& [raw, expected] : sequence) {
            fixture.temperature(sensor.name, raw);
            const auto result = sample(backend);
            require(temperature(result, sensor.name).severity == expected,
                    std::string(sensor.name) + ": hysteresis at " + std::to_string(raw));
        }
        fixture.temperature(sensor.name, sensor.milliCelsius);
        sample(backend);
    }
    // Initialization reads the live value and must latch an already critical zone.
    fixture.temperature("cpu0-thermal", 110000);
    Backend hot(fixture.root.string());
    initialize(hot);
    fixture.temperature("cpu0-thermal", 109000);
    require(temperature(sample(hot), "cpu0-thermal").severity == Severity::Shutdown,
            "initial hot sample did not latch");
}

void discoveryFailures() {
    for (const auto& sensor : sensors) {
        Fixture fixture;
        fs::remove_all(fixture.zone(sensor.name));
        rejectedInitialize(fixture, std::string("missing ") + sensor.name);
    }
    {
        Fixture fixture;
        fs::create_directory(fixture.root / "thermal_zone999");
        put(fixture.root / "thermal_zone999/type", "gpu-thermal\n");
        rejectedInitialize(fixture, "duplicate zone identity");
    }
    {
        Fixture fixture;
        fixture.cooler(999, "cpufreq-cpu0", 0, 9);
        rejectedInitialize(fixture, "duplicate cooling identity");
    }
    {
        Fixture fixture;
        fixture.cooler(999, "devfreq-5000000.gpu", 0, 5);
        rejectedInitialize(fixture, "duplicate GPU cooling identity");
    }
    {
        Fixture fixture;
        fs::remove_all(fixture.root / "cooling_device2");
        rejectedInitialize(fixture, "physical GPU cooler is required");
    }
    for (const auto& obsolete : {"5000000.gpu", "devfreq-5000000.gpu-extra"}) {
        Fixture fixture;
        put(fixture.root / "cooling_device2/type", obsolete);
        rejectedInitialize(fixture, "GPU identity must match exact driver type");
    }
    {
        Fixture fixture;
        fs::remove_all(fixture.root / "cooling_device39");
        fs::remove_all(fixture.root / "cooling_device100");
        fixture.cooler(700, "thermal-cpufreq-0", 1, 9);
        Backend backend(fixture.root.string());
        initialize(backend);
        const auto result = sample(backend);
        require(result.cooling.size() == 1 && result.cooling[0].type == CoolingType::Gpu,
                "CPU coolers are optional; obsolete CPU names must be ignored");
    }
    {
        Fixture fixture;
        const auto pending = fixture.root / "pmic-pending";
        fs::rename(fixture.zone("pm660-thermal"), pending);
        Backend backend(fixture.root.string());
        std::string error;
        require(!backend.initialize(&error) && !error.empty(), "PMIC probe delay must fail readiness");
        fs::rename(pending, fixture.zone("pm660-thermal"));
        initialize(backend);
        require(sample(backend).temperatures.size() == 11, "PMIC probe readiness retry");
    }
    {
        Fixture fixture;
        fs::remove_all(fixture.root);
        rejectedInitialize(fixture, "missing thermal root");
    }
}

void tripFailures() {
    const std::vector<std::pair<std::string, std::string>> cases = {
            {"trip_point_1_temp", "0\n"}, {"trip_point_1_temp", "-1\n"},
            {"trip_point_1_temp", "300001\n"},
            {"trip_point_1_temp", "9223372036854775808\n"},
            {"trip_point_1_temp", "110000junk\n"},
            {"trip_point_1_hyst", "-1\n"}, {"trip_point_1_hyst", "110000\n"},
            {"trip_point_1_hyst", "110001\n"}, {"trip_point_1_hyst", "\n"},
            {"trip_point_1_type", "passive\n"},
    };
    for (const auto& [attr, value] : cases) {
        Fixture fixture;
        put(fixture.zone("cpu0-thermal") / attr, value);
        rejectedInitialize(fixture, "invalid critical trip " + attr + "=" + value);
    }
    for (const auto& attr : {"trip_point_1_type", "trip_point_1_temp", "trip_point_1_hyst"}) {
        Fixture fixture;
        fs::remove(fixture.zone("cpu0-thermal") / attr);
        rejectedInitialize(fixture, std::string("missing critical attribute ") + attr);
    }
    for (const auto& sensor : sensors) {
        if (sensor.critical == 0) continue;
        Fixture fixture;
        fs::remove(fixture.zone(sensor.name) /
                   (sensor.type == SensorType::Gpu ? "trip_point_2_type" : "trip_point_1_type"));
        rejectedInitialize(fixture, std::string(sensor.name) + ": critical trip is required");
    }
    {
        Fixture fixture;
        put(fixture.zone("cpu0-thermal") / "trip_point_12_type", "critical\n");
        put(fixture.zone("cpu0-thermal") / "trip_point_12_temp", "99000\n");
        put(fixture.zone("cpu0-thermal") / "trip_point_12_hyst", "1000\n");
        rejectedInitialize(fixture, "ambiguous critical trips");
    }
    {
        Fixture fixture;
        put(fixture.zone("cpu0-thermal") / "trip_point_1_hyst", "0\n");
        Backend backend(fixture.root.string());
        initialize(backend);
        fixture.temperature("cpu0-thermal", 110000);
        require(temperature(sample(backend), "cpu0-thermal").severity == Severity::Shutdown,
                "zero hysteresis critical boundary");
        fixture.temperature("cpu0-thermal", 109999);
        require(temperature(sample(backend), "cpu0-thermal").severity == Severity::None,
                "zero hysteresis release");
    }
}

void invalidTemperatureReads() {
    Fixture fixture;
    Backend backend(fixture.root.string());
    initialize(backend);
    Snapshot output = sample(backend);
    const auto path = fixture.zone("gpu-thermal") / "temp";
    const std::vector<std::string> invalid = {
            "garbage\n", "42000junk\n", "42.5\n", " 42000\n", "42000 \n", "+42000\n",
            "9223372036854775808\n", "-9223372036854775809\n", "2147483647\n",
            "-2147483648\n", "-274000\n", "-273151\n", "300001\n", "", "\n",
            std::string("42000\0junk\n", 11), std::string(256, '1'), std::string(4096, '9'),
    };
    for (const auto& value : invalid) {
        put(path, value);
        rejectedRead(backend, output, "bad temperature (length " + std::to_string(value.size()) + ")");
        rejectedInitialize(fixture, "bad initial temperature");
    }
    fs::remove(path);
    rejectedRead(backend, output, "missing temperature attribute");
    rejectedInitialize(fixture, "missing initial temperature");
    fs::create_directory(path);
    rejectedRead(backend, output, "temperature read error (directory)");
    fs::remove(path);
    for (int value : {-273150, -12501, -1, 0, 300000}) {
        fixture.temperature("gpu-thermal", value);
        const auto actual = sample(backend);
        require(std::fabs(temperature(actual, "gpu-thermal").celsius - value / 1000.0f) < 0.0001f,
                "valid signed temperature boundary");
    }
}

void coolingDevices() {
    Fixture fixture;
    Backend backend(fixture.root.string());
    initialize(backend);
    auto output = sample(backend);
    require(output.cooling.size() == 3, "real CPU/GPU cooling names must be selected");
    const std::map<std::string, std::pair<CoolingType, int64_t>> expected = {
            {"cpufreq-cpu0", {CoolingType::Cpu, 3}},
            {"cpufreq-cpu4", {CoolingType::Cpu, 0}},
            {"devfreq-5000000.gpu", {CoolingType::Gpu, 2}},
    };
    for (const auto& value : output.cooling) {
        const auto it = expected.find(value.name);
        require(it != expected.end() && value.type == it->second.first &&
                        value.state == it->second.second,
                "cooler must report actual cur_state and type");
    }
    for (const auto& item : std::vector<std::pair<int, int>>{{39, 7}, {2, 5}, {100, 9}}) {
        const int index = item.first;
        const int maximum = item.second;
        const auto path = fixture.root / ("cooling_device" + std::to_string(index));
        const std::vector<std::string> invalid = {
                "-1\n", "junk\n", "9223372036854775808\n", "", "\n",
                std::string("2\0\n", 3), std::string(256, '1'),
        };
        for (const auto& value : invalid) {
            put(path / "cur_state", value);
            rejectedRead(backend, output, "invalid cooling state");
            rejectedInitialize(fixture, "invalid initial cooling state");
        }
        put(path / "cur_state", std::to_string(maximum + 1));
        rejectedRead(backend, output, "cooling state above max");
        fs::remove(path / "cur_state");
        rejectedRead(backend, output, "missing cooling state");
        for (int valid : {0, maximum}) {
            put(path / "cur_state", std::to_string(valid));
            output = sample(backend);
            const auto found = std::find_if(output.cooling.begin(), output.cooling.end(),
                    [&](const auto& cooler) {
                        return cooler.name == (index == 2 ? "devfreq-5000000.gpu" :
                                               index == 39 ? "cpufreq-cpu4" : "cpufreq-cpu0");
                    });
            require(found != output.cooling.end() && found->state == valid,
                    "cooling state endpoint");
        }
        put(path / "max_state", std::to_string(maximum + 1));
        rejectedRead(backend, output, "maximum changed after discovery");
        put(path / "max_state", "invalid\n");
        rejectedRead(backend, output, "malformed live maximum");
        fs::remove(path / "max_state");
        rejectedRead(backend, output, "missing live maximum");
        put(path / "max_state", std::to_string(maximum));
        put(path / "type", "replaced-device\n");
        rejectedRead(backend, output, "cooling identity changed");
        put(path / "type", index == 2 ? "devfreq-5000000.gpu\n" :
                            index == 39 ? "cpufreq-cpu4\n" : "cpufreq-cpu0\n");
    }
    for (const auto& value : {"0\n", "-1\n", "garbage\n", "9223372036854775808\n", ""}) {
        Fixture bad;
        put(bad.root / "cooling_device2/max_state", value);
        rejectedInitialize(bad, "invalid initial maximum cooling state");
    }
}

void failedTransactionPreservesHysteresis() {
    // cpu0 sorts before the failure locations; its tentative severity must not commit.
    for (int failure = 0; failure < 3; ++failure) {
        Fixture fixture;
        Backend backend(fixture.root.string());
        initialize(backend);
        Snapshot output = sample(backend);
        const auto bad = failure == 1 ? fixture.root / "cooling_device39/cur_state" :
                fixture.zone("pwr-cluster-thermal") /
                        (failure == 2 ? "trip_point_1_hyst" : "temp");
        const std::string restored = failure == 1 ? "0\n" : failure == 2 ? "1000\n" : "45555\n";
        fixture.temperature("cpu0-thermal", 110000);
        put(bad, failure == 2 ? "1001\n" : "invalid\n");
        rejectedRead(backend, output, "failure must not latch tentative shutdown");
        put(bad, restored);
        fixture.temperature("cpu0-thermal", 109500);
        output = sample(backend);
        require(temperature(output, "cpu0-thermal").severity == Severity::None,
                "failed high sample altered hysteresis");
        fixture.temperature("cpu0-thermal", 110000);
        output = sample(backend);
        require(temperature(output, "cpu0-thermal").severity == Severity::Shutdown,
                "successful high sample did not latch");
        fixture.temperature("cpu0-thermal", 108999);
        put(bad, failure == 2 ? "1001\n" : "invalid\n");
        rejectedRead(backend, output, "failure must not release latched shutdown");
        put(bad, restored);
        fixture.temperature("cpu0-thermal", 109000);
        output = sample(backend);
        require(temperature(output, "cpu0-thermal").severity == Severity::Shutdown,
                "failed low sample cleared hysteresis");
    }
}

void immutableTripMetadata() {
    Fixture fixture;
    Backend backend(fixture.root.string());
    initialize(backend);
    auto output = sample(backend);
    const auto thresholds = backend.thresholds();
    // Exercise every kind of real trip, including hot-only zones and GPU hot/passive.
    for (const auto& sensor : sensors) {
        const int tripCount = sensor.type == SensorType::Gpu ? 3 : sensor.critical == 0 ? 1 : 2;
        for (int i = 0; i < tripCount; ++i) {
            for (const auto& suffix : {"_type", "_temp", "_hyst"}) {
                const auto path = fixture.zone(sensor.name) /
                        ("trip_point_" + std::to_string(i) + suffix);
                std::ifstream input(path, std::ios::binary);
                const std::string saved(std::istreambuf_iterator<char>(input), {});
                input.close();
                std::string changed;
                if (std::string_view(suffix) == "_type")
                    changed = saved == "hot\n" ? "passive\n" : "hot\n";
                else
                    changed = std::to_string(std::stoi(saved) + 1) + "\n";
                put(path, changed);
                rejectedRead(backend, output, "changed trip metadata " + path.string());
                fs::remove(path);
                rejectedRead(backend, output, "missing trip metadata " + path.string());
                put(path, std::string("1000\0\n", 6));
                rejectedRead(backend, output, "NUL trip metadata " + path.string());
                put(path, saved);
                require(equal(output, sample(backend)), "restoring metadata must restore reads");
            }
        }
    }
    const auto& current = backend.thresholds();
    require(current.size() == thresholds.size(), "threshold membership changed");
    for (size_t i = 0; i < thresholds.size(); ++i) {
        require(current[i].name == thresholds[i].name && current[i].type == thresholds[i].type,
                "threshold identity changed");
        for (size_t j = 0; j < 7; ++j)
            require(current[i].hot[j] == thresholds[i].hot[j] ||
                            (std::isnan(current[i].hot[j]) && std::isnan(thresholds[i].hot[j])),
                    "cached threshold changed on metadata failures");
    }
    for (const auto& zone : {"aoss-thermal", "gpu-thermal", "pm660-thermal"}) {
        for (const auto& suffix : {"_temp", "_hyst"}) {
            Fixture bad;
            fs::remove(bad.zone(zone) / (std::string("trip_point_0") + suffix));
            rejectedInitialize(bad, "missing hot/passive trip metadata at startup");
        }
    }
}

void independentCoolingReads() {
    Fixture fixture;
    Backend backend(fixture.root.string());
    std::vector<CoolingDevice> output{{"caller-owned", CoolingType::Gpu, 88}};
    std::string error;
    require(!backend.readCooling(&output, &error) && !error.empty(), "uninitialized cooling read");
    require(output.size() == 1 && output[0].name == "caller-owned" && output[0].state == 88,
            "uninitialized cooling read changed output");
    initialize(backend);
    const auto initial = sample(backend);
    require(backend.readCooling(&output, &error), "independent cooling read failed");
    require(equal(Snapshot{{}, output}, Snapshot{{}, initial.cooling}), "cooling getters disagree");
    // A failed thermal sample must not block the independent raw cooler API.
    auto full = initial;
    fixture.temperature("cpu0-thermal", 110000);
    put(fixture.zone("gpu-thermal") / "temp", "invalid\n");
    rejectedRead(backend, full, "zone failure before independent cooling read");
    put(fixture.root / "cooling_device2/cur_state", "5\n");
    require(backend.readCooling(&output, &error), "temperature failure blocked raw cooling");
    const auto gpu = std::find_if(output.begin(), output.end(), [](const auto& cooler) {
        return cooler.name == "devfreq-5000000.gpu";
    });
    require(gpu != output.end() && gpu->state == 5, "cooling API returned stale active GPU state");
    fixture.temperature("gpu-thermal", 39750);
    fixture.temperature("cpu0-thermal", 109500);
    require(temperature(sample(backend), "cpu0-thermal").severity == Severity::None,
            "independent cooling read committed tentative thermal hysteresis");
    for (const auto& attr : {"type", "cur_state", "max_state"}) {
        const auto path = fixture.root / "cooling_device2" / attr;
        const std::string restored = std::string_view(attr) == "type" ?
                "devfreq-5000000.gpu\n" : "5\n";
        put(path, "invalid\n");
        const Snapshot before{{}, output};
        error.clear();
        require(!backend.readCooling(&output, &error) && !error.empty(), "invalid cooling API read");
        require(equal(before, Snapshot{{}, output}), "cooling failure partially replaced output");
        fs::remove(path);
        error.clear();
        require(!backend.readCooling(&output, &error) && !error.empty(), "missing cooling API read");
        require(equal(before, Snapshot{{}, output}), "missing cooler attribute changed output");
        put(path, restored);
    }
}

void gpuCoolingBinding() {
    for (int failure = 0; failure < 5; ++failure) {
        Fixture fixture;
        Backend backend(fixture.root.string());
        initialize(backend);
        auto output = sample(backend);
        auto cooling = output.cooling;
        const Snapshot before{{}, cooling};
        const auto link = fixture.zone("gpu-thermal") / "cdev0";
        const auto trip = fixture.zone("gpu-thermal") / "cdev0_trip_point";
        switch (failure) {
            case 0:
                fs::remove(link);
                break;
            case 1:
                fs::remove(link);
                fs::create_directory_symlink("../cooling_device39", link);
                break;
            case 2:
                put(trip, "1\n");
                break;
            case 3:
                fs::remove(trip);
                break;
            case 4:
                put(trip, "invalid\n");
                break;
        }
        rejectedInitialize(fixture, "invalid GPU passive-trip cooling binding");
        rejectedRead(backend, output, "changed GPU passive-trip cooling binding");
        std::string error;
        require(!backend.readCooling(&cooling, &error) && !error.empty(),
                "cooling API accepted changed GPU binding");
        require(equal(before, Snapshot{{}, cooling}), "GPU binding failure changed cooling output");
    }
}

void identityAndSymlinks() {
    {
        Fixture fixture;
        Backend backend(fixture.root.string());
        initialize(backend);
        auto output = sample(backend);
        for (const auto& value : {std::string("cpu1-thermal\n"), std::string(""),
                                  std::string("cpu0-thermal\0\n", 14), std::string(300, 'x')}) {
            put(fixture.zone("cpu0-thermal") / "type", value);
            rejectedRead(backend, output, "changed or invalid zone identity");
        }
        fs::remove(fixture.zone("cpu0-thermal") / "type");
        rejectedRead(backend, output, "missing zone identity");
    }
    // Only attribute symlinks are forbidden; class directory links are tested above.
    for (const auto& relative : {
                 "thermal_zone99/type", "thermal_zone99/temp",
                 "thermal_zone99/trip_point_1_type", "thermal_zone99/trip_point_1_temp",
                 "thermal_zone99/trip_point_1_hyst", "cooling_device2/type",
                 "cooling_device2/cur_state", "cooling_device2/max_state"}) {
        Fixture fixture;
        Backend backend(fixture.root.string());
        initialize(backend);
        auto output = sample(backend);
        const auto path = fixture.root / relative;
        const auto target = fixture.root / "attribute-target";
        fs::rename(path, target);
        fs::create_symlink(target, path);
        rejectedInitialize(fixture, std::string("symlink attribute ") + relative);
        rejectedRead(backend, output, std::string("live symlink attribute ") + relative);
    }
}

// inotify observes writes even if the writer restores the original bytes.
std::map<std::string, std::string> manifest(const fs::path& root) {
    std::map<std::string, std::string> result;
    for (const auto& entry : fs::recursive_directory_iterator(root)) {
        if (!entry.is_regular_file()) continue;
        std::ifstream input(entry.path(), std::ios::binary);
        result.emplace(entry.path().lexically_relative(root).string(),
                       std::string(std::istreambuf_iterator<char>(input), {}));
    }
    return result;
}

void noSysfsWrites() {
    Fixture fixture;
    const auto before = manifest(fixture.root);
    const int fd = inotify_init1(IN_CLOEXEC | IN_NONBLOCK);
    require(fd >= 0, "inotify_init1");
    struct Close {
        int fd;
        ~Close() { close(fd); }
    } closeFd{fd};
    constexpr uint32_t mask = IN_MODIFY | IN_ATTRIB | IN_CLOSE_WRITE | IN_CREATE |
                              IN_DELETE | IN_MOVED_FROM | IN_MOVED_TO | IN_DELETE_SELF;
    require(inotify_add_watch(fd, fixture.root.c_str(), mask) >= 0, "watch thermal root");
    for (const auto& entry : fs::recursive_directory_iterator(fixture.root))
        require(inotify_add_watch(fd, entry.path().c_str(), mask) >= 0, "watch fixture attribute");
    Backend backend(fixture.root.string());
    initialize(backend);
    for (int i = 0; i < 5; ++i) sample(backend);
    std::vector<CoolingDevice> cooling;
    std::string error;
    require(backend.readCooling(&cooling, &error), "read-only independent cooling read");
    require(before == manifest(fixture.root), "backend changed sysfs attribute contents");
    alignas(inotify_event) char events[4096];
    const auto count = read(fd, events, sizeof(events));
    require(count == -1 && errno == EAGAIN, "backend generated filesystem write activity");
}
}  // namespace

int main() {
    const std::vector<std::pair<const char*, std::function<void()>>> tests = {
            {"eleven named zones, scrambled indices, signed Celsius, class links", catalogAndUnits},
            {"critical and hysteresis boundary transitions", hysteresisBoundaries},
            {"missing zones, duplicate identities, required GPU and optional CPUs", discoveryFailures},
            {"critical trip discovery, invalid trips and zero hysteresis", tripFailures},
            {"malformed, overflow, sentinel, empty, NUL, long and missing temperatures", invalidTemperatureReads},
            {"CPU/GPU cooling names, current states, max and identity changes", coolingDevices},
            {"failed zone/cooling/metadata transactions preserve output and hysteresis", failedTransactionPreservesHysteresis},
            {"immutable critical, hot and passive trip metadata", immutableTripMetadata},
            {"independent cooling reads, errors, atomic output and hysteresis", independentCoolingReads},
            {"physical GPU cooling binding and passive trip identity", gpuCoolingBinding},
            {"zone identity changes and attribute symlink rejection", identityAndSymlinks},
            {"read-only sysfs contents and inotify write observation", noSysfsWrites},
    };
    size_t passed = 0;
    for (const auto& [name, run] : tests) {
        try {
            run();
            ++passed;
            std::cout << "PASS " << name << '\n';
        } catch (const std::exception& error) {
            std::cerr << "FAIL " << name << ": " << error.what() << '\n';
            return 1;
        }
    }
    std::cout << "PASS " << passed << " thermal backend test groups\n";
}
