// SPDX-License-Identifier: Apache-2.0
// Real service/backend and filesystem fixtures. The Python runner supplies explicit
// host Binder API doubles, or syntax-checks this file against actual generated NDK
// headers with TULIP_REAL_NDK. Host runtime tests do not exercise Binder transport.
#include "Thermal.h"
#ifdef TULIP_REAL_NDK
#include <aidl/android/hardware/thermal/BnThermalChangedCallback.h>
#include <aidl/android/hardware/thermal/BnCoolingDeviceChangedCallback.h>
#endif

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iostream>
#include <mutex>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>
#include <unistd.h>

namespace fs = std::filesystem;
namespace api = aidl::android::hardware::thermal;
using tulip::thermal::Thermal;
using namespace std::chrono_literals;

template <typename T, typename... Args> std::shared_ptr<T> make(Args&&... args) {
#ifdef TULIP_REAL_NDK
    return ndk::SharedRefBase::make<T>(std::forward<Args>(args)...);
#else
    return std::make_shared<T>(std::forward<Args>(args)...);
#endif
}

static void check(bool value, const std::string& what) {
    if (!value) throw std::runtime_error(what);
}
static void ok(const ndk::ScopedAStatus& status) { check(status.isOk(), status.getMessage()); }
static void exception(const ndk::ScopedAStatus& status, int code) {
    check(status.getExceptionCode() == code, "wrong exception: " + std::to_string(status.getExceptionCode()));
    check(std::string(status.getMessage()).size() > 0, "exception lacks message");
}
static void write(const fs::path& path, const std::string& value) {
    // Atomic replacement avoids synthesizing transient truncation during a sample.
    std::ofstream file(path.string() + ".next");
    file << value << '\n';
    file.close();
    check(!file.fail(), "write fixture " + path.string());
    fs::rename(path.string() + ".next", path);
}

template <typename Interface, typename Value> class Recording : public Interface {
  public:
    std::function<ndk::ScopedAStatus(const Value&)> action;
#ifndef TULIP_REAL_NDK
    explicit Recording(const void* identity = nullptr) : identity_(identity ? identity : this) {}
    const void* asBinder() const override { return identity_; }
#endif
    ndk::ScopedAStatus receive(const Value& value) {
        auto status = action ? action(value) : ndk::ScopedAStatus::ok();
        {
            std::lock_guard lock(mutex_);
            events_.push_back(value);
        }
        wake_.notify_all();
        return status;
    }
    bool wait(size_t count, std::chrono::milliseconds duration = 1500ms) {
        std::unique_lock lock(mutex_);
        return wake_.wait_for(lock, duration, [&] { return events_.size() >= count; });
    }
    template <typename Predicate> bool waitMatching(Predicate predicate, size_t count = 1) {
        std::unique_lock lock(mutex_);
        return wake_.wait_for(lock, 1500ms, [&] {
            return static_cast<size_t>(std::count_if(events_.begin(), events_.end(), predicate)) >= count;
        });
    }
    std::vector<Value> events() {
        std::lock_guard lock(mutex_);
        return events_;
    }
  private:
#ifndef TULIP_REAL_NDK
    const void* identity_;
#endif
    std::mutex mutex_;
    std::condition_variable wake_;
    std::vector<Value> events_;
};
#ifdef TULIP_REAL_NDK
using TemperatureCallbackBase = api::BnThermalChangedCallback;
using CoolingCallbackBase = api::BnCoolingDeviceChangedCallback;
#else
using TemperatureCallbackBase = api::IThermalChangedCallback;
using CoolingCallbackBase = api::ICoolingDeviceChangedCallback;
#endif
class TemperatureCallback final : public Recording<TemperatureCallbackBase, api::Temperature> {
  public:
    using Recording::Recording;
    ndk::ScopedAStatus notifyThrottling(const api::Temperature& v) override { return receive(v); }
#ifdef TULIP_REAL_NDK
    ndk::ScopedAStatus notifyThresholdChanged(const api::TemperatureThreshold&) override { return ndk::ScopedAStatus::ok(); }
#endif
};
class CoolingCallback final : public Recording<CoolingCallbackBase, api::CoolingDevice> {
  public:
    using Recording::Recording;
    ndk::ScopedAStatus notifyCoolingDeviceChanged(const api::CoolingDevice& v) override { return receive(v); }
};

struct Fixture {
    static inline fs::path scratch;
    static inline int sequence = 0;
    const std::vector<std::string> names = {"aoss-thermal", "cpu0-thermal", "cpu1-thermal", "cpu2-thermal",
        "cpu3-thermal", "cpuss0-thermal", "cpuss1-thermal", "gpu-thermal", "pm660-thermal",
        "pm660l-thermal", "pwr-cluster-thermal"};
    fs::path root = scratch / ("fixture-" + std::to_string(getpid()) + "-" + std::to_string(sequence++));
    std::shared_ptr<Thermal> service;
    static bool hotOnly(const std::string& name) {
        return name == "aoss-thermal" || name == "cpuss0-thermal" || name == "cpuss1-thermal";
    }
    static float critical(const std::string& name) { return name.starts_with("pm660") ? 125.0f : 110.0f; }
    Fixture(bool initialize = true) {
        for (size_t i = 0; i < names.size(); ++i) {
            const auto path = root / ("thermal_zone" + std::to_string(i));
            fs::create_directories(path);
            write(path / "type", names[i]);
            write(path / "temp", "40000");
            auto trip = [&](int index, const std::string& type, int temperature, int hysteresis) {
                const auto prefix = path / ("trip_point_" + std::to_string(index));
                write(prefix.string() + "_type", type);
                write(prefix.string() + "_temp", std::to_string(temperature));
                write(prefix.string() + "_hyst", std::to_string(hysteresis));
            };
            if (hotOnly(names[i])) trip(0, "hot", names[i] == "aoss-thermal" ? 105000 : 125000, 1000);
            else if (names[i] == "gpu-thermal") {
                trip(0, "passive", 85000, 1000); trip(1, "hot", 90000, 1000); trip(2, "critical", 110000, 1000);
            } else if (names[i].starts_with("pm660")) {
                trip(0, "passive", 95000, 2000); trip(1, "critical", 125000, 2000);
            } else { trip(0, "passive", 70000, 1000); trip(1, "critical", 110000, 1000); }
        }
        for (int i = 0; i < 3; ++i) {
            const auto path = root / ("cooling_device" + std::to_string(i));
            fs::create_directories(path);
            write(path / "type", i == 2 ? "devfreq-5000000.gpu" : "cpufreq-cpu" + std::to_string(i * 4));
            write(path / "cur_state", "0");
            write(path / "max_state", "5");
        }
        fs::create_symlink("../cooling_device2", root / "thermal_zone7/cdev0");
        write(root / "thermal_zone7/cdev0_trip_point", "0");
        service = make<Thermal>(root.string());
        if (initialize) {
            std::string error;
            check(service->initialize(&error), error);
        }
    }
    ~Fixture() { service.reset(); fs::remove_all(root); }
    void hot() { for (size_t i = 0; i < names.size(); ++i) write(root / ("thermal_zone" + std::to_string(i)) / "temp", "130000"); }
    void cool() { for (size_t i = 0; i < names.size(); ++i) write(root / ("thermal_zone" + std::to_string(i)) / "temp", "40000"); }
    void cooling(int state) { for (int i = 0; i < 3; ++i) write(root / ("cooling_device" + std::to_string(i)) / "cur_state", std::to_string(state)); }
};

static void uninitialized() {
    Fixture f(false);
    auto temp = make<TemperatureCallback>();
    auto cdev = make<CoolingCallback>();
    std::vector<api::Temperature> ts(1);
    std::vector<api::CoolingDevice> cs(1);
    std::vector<api::TemperatureThreshold> th(1);
    exception(f.service->getTemperatures(&ts), EX_ILLEGAL_STATE); check(ts.empty(), "uncleared temperatures");
    exception(f.service->getTemperaturesWithType(api::TemperatureType::CPU, &ts), EX_ILLEGAL_STATE);
    exception(f.service->getCoolingDevices(&cs), EX_ILLEGAL_STATE); check(cs.empty(), "uncleared cooling");
    exception(f.service->getCoolingDevicesWithType(api::CoolingType::CPU, &cs), EX_ILLEGAL_STATE);
    exception(f.service->getTemperatureThresholds(&th), EX_ILLEGAL_STATE); check(th.empty(), "uncleared thresholds");
    exception(f.service->getTemperatureThresholdsWithType(api::TemperatureType::CPU, &th), EX_ILLEGAL_STATE);
    exception(f.service->registerThermalChangedCallback(temp), EX_ILLEGAL_STATE);
    exception(f.service->unregisterThermalChangedCallback(temp), EX_ILLEGAL_STATE);
    exception(f.service->registerCoolingDeviceChangedCallbackWithType(cdev, api::CoolingType::CPU), EX_ILLEGAL_STATE);
    exception(f.service->unregisterCoolingDeviceChangedCallback(cdev), EX_ILLEGAL_STATE);
}

static void registrations() {
    Fixture f;
    auto& s = *f.service;
    auto t = make<TemperatureCallback>();
#ifdef TULIP_REAL_NDK
    auto alias = t;
#else
    auto alias = make<TemperatureCallback>(t->asBinder());
#endif
    auto other = make<TemperatureCallback>();
    auto c = make<CoolingCallback>();
#ifdef TULIP_REAL_NDK
    auto ca = c;
#else
    auto ca = make<CoolingCallback>(c->asBinder());
#endif
    exception(s.registerThermalChangedCallback(nullptr), EX_ILLEGAL_ARGUMENT);
    exception(s.registerThermalChangedCallbackWithType(nullptr, api::TemperatureType::CPU), EX_ILLEGAL_ARGUMENT);
    exception(s.unregisterThermalChangedCallback(nullptr), EX_ILLEGAL_ARGUMENT);
    exception(s.unregisterThermalChangedCallback(t), EX_ILLEGAL_ARGUMENT);
    ok(s.registerThermalChangedCallback(t));
    exception(s.registerThermalChangedCallback(t), EX_ILLEGAL_ARGUMENT);
    exception(s.registerThermalChangedCallbackWithType(alias, api::TemperatureType::GPU), EX_ILLEGAL_ARGUMENT);
    ok(s.registerThermalChangedCallbackWithType(other, api::TemperatureType::SKIN));
    ok(s.unregisterThermalChangedCallback(alias));
    exception(s.unregisterThermalChangedCallback(t), EX_ILLEGAL_ARGUMENT);
    ok(s.unregisterThermalChangedCallback(other));
    exception(s.registerCoolingDeviceChangedCallbackWithType(nullptr, api::CoolingType::CPU), EX_ILLEGAL_ARGUMENT);
    exception(s.unregisterCoolingDeviceChangedCallback(nullptr), EX_ILLEGAL_ARGUMENT);
    exception(s.unregisterCoolingDeviceChangedCallback(c), EX_ILLEGAL_ARGUMENT);
    ok(s.registerCoolingDeviceChangedCallbackWithType(c, api::CoolingType::CPU));
    exception(s.registerCoolingDeviceChangedCallbackWithType(ca, api::CoolingType::GPU), EX_ILLEGAL_ARGUMENT);
    ok(s.unregisterCoolingDeviceChangedCallback(ca));
    exception(s.unregisterCoolingDeviceChangedCallback(c), EX_ILLEGAL_ARGUMENT);
}

static void reads_and_thresholds() {
    Fixture f;
    auto& s = *f.service;
    std::vector<api::Temperature> ts;
    std::vector<api::CoolingDevice> cs;
    std::vector<api::TemperatureThreshold> th;
    ok(s.getTemperatures(&ts)); check(ts.size() == 11, "not all 11 sensors");
    for (size_t i = 0; i < ts.size(); ++i) check(ts[i].name == f.names[i] && ts[i].value == 40.0f, "unstable identity or wrong Celsius");
    ok(s.getTemperaturesWithType(api::TemperatureType::CPU, &ts)); check(ts.size() == 7, "CPU count");
    for (const auto& t : ts) check(t.type == api::TemperatureType::CPU, "temperature filter");
    ok(s.getTemperaturesWithType(api::TemperatureType::SKIN, &ts)); check(ts.empty(), "unsupported temperature type");
    ok(s.getCoolingDevices(&cs)); check(cs.size() == 3, "cooler count");
    ok(s.getCoolingDevicesWithType(api::CoolingType::CPU, &cs)); check(cs.size() == 2, "CPU cooler count");
    for (const auto& c : cs) check(c.type == api::CoolingType::CPU, "cooling filter");
    ok(s.getCoolingDevicesWithType(api::CoolingType::FAN, &cs)); check(cs.empty(), "unsupported cooler type");
    ok(s.getTemperatureThresholds(&th)); check(th.size() == 11, "threshold count");
    for (size_t i = 0; i < th.size(); ++i) {
        check(th[i].name == f.names[i], "threshold identity/order");
        check(th[i].hotThrottlingThresholds.size() == 7 && th[i].coldThrottlingThresholds.size() == 7, "threshold cardinality");
        check(Fixture::hotOnly(th[i].name) ? std::isnan(th[i].hotThrottlingThresholds[6]) :
              th[i].hotThrottlingThresholds[6] == Fixture::critical(th[i].name), "wrong critical threshold");
        for (int j = 0; j < 6; ++j) check(std::isnan(th[i].hotThrottlingThresholds[j]), "invented hot threshold");
        for (float v : th[i].coldThrottlingThresholds) check(std::isnan(v), "invented cold threshold");
    }
    f.hot();
    ok(s.getTemperatureThresholdsWithType(api::TemperatureType::CPU, &th)); check(th.size() == 7, "threshold filter/count");
    for (const auto& t : th) check(t.type == api::TemperatureType::CPU &&
        (Fixture::hotOnly(t.name) ? std::isnan(t.hotThrottlingThresholds[6]) : t.hotThrottlingThresholds[6] == 110.0f),
        "static thresholds changed");
    ok(s.getTemperatureThresholdsWithType(api::TemperatureType::SKIN, &th)); check(th.empty(), "unsupported threshold type");
    write(f.root / "thermal_zone0/temp", "broken");
    ts.resize(1); cs.resize(1);
    exception(s.getTemperaturesWithType(api::TemperatureType::CPU, &ts), EX_ILLEGAL_STATE); check(ts.empty(), "partial filtered temperature output");
    ok(s.getCoolingDevicesWithType(api::CoolingType::CPU, &cs)); check(cs.size() == 2, "temperature failure blocked independent cooling read");
    ok(s.getTemperatureThresholds(&th)); check(th.size() == 11, "static thresholds depend on live snapshot");
}

static void forecast() {
    Fixture f;
    float value = 123.0f;
    exception(f.service->forecastSkinTemperature(-1, &value), EX_ILLEGAL_ARGUMENT);
    exception(f.service->forecastSkinTemperature(INT32_MIN, &value), EX_ILLEGAL_ARGUMENT);
    for (int seconds : {0, 1, 60, 61, INT32_MAX}) exception(f.service->forecastSkinTemperature(seconds, &value), EX_UNSUPPORTED_OPERATION);
    check(value == 123.0f, "failed forecast altered output");
}

static void callback_filters_and_unregister() {
    Fixture f;
    auto all = make<TemperatureCallback>();
    auto gpu = make<TemperatureCallback>();
    auto skin = make<TemperatureCallback>();
    auto cpu = make<CoolingCallback>();
    auto fan = make<CoolingCallback>();
    ok(f.service->registerThermalChangedCallback(all));
    ok(f.service->registerThermalChangedCallbackWithType(gpu, api::TemperatureType::GPU));
    ok(f.service->registerThermalChangedCallbackWithType(skin, api::TemperatureType::SKIN));
    ok(f.service->registerCoolingDeviceChangedCallbackWithType(cpu, api::CoolingType::CPU));
    ok(f.service->registerCoolingDeviceChangedCallbackWithType(fan, api::CoolingType::FAN));
    f.hot(); f.cooling(2);
    const auto hot = [](const auto& t) { return t.throttlingStatus == api::ThrottlingSeverity::SHUTDOWN; };
    check(all->waitMatching(hot, 8), "unfiltered callback missing critical sensors");
    check(gpu->waitMatching(hot), "filtered temperature callback absent");
    check(cpu->waitMatching([](const auto& c) { return c.value == 2; }, 2), "filtered cooler callback absent");
    for (const auto& t : gpu->events()) check(t.type == api::TemperatureType::GPU, "callback temperature filter");
    for (const auto& c : cpu->events()) check(c.type == api::CoolingType::CPU, "callback cooler filter");
    check(skin->events().empty() && fan->events().empty(), "unsupported callback types received data");
    ok(f.service->unregisterThermalChangedCallback(gpu));
    ok(f.service->unregisterCoolingDeviceChangedCallback(cpu));
    const auto gt = gpu->events().size(), cc = cpu->events().size();
    f.cool(); f.cooling(3);
    check(!gpu->wait(gt + 1, 600ms), "notification after drained unregister");
    check(!cpu->wait(cc + 1, 300ms), "cooling notification after drained unregister");
}

static void dead_temperature_callback() {
    Fixture f;
    auto dead = make<TemperatureCallback>();
    auto survivor = make<TemperatureCallback>();
    dead->action = [](const auto&) { return ndk::ScopedAStatus::fromExceptionCodeWithMessage(-1, "dead transaction"); };
    ok(f.service->registerThermalChangedCallbackWithType(dead, api::TemperatureType::GPU));
    ok(f.service->registerThermalChangedCallbackWithType(survivor, api::TemperatureType::GPU));
    f.hot();
    check(survivor->waitMatching([](const auto& t) { return t.throttlingStatus == api::ThrottlingSeverity::SHUTDOWN; }),
          "failed callback stopped subsequent delivery");
    exception(f.service->unregisterThermalChangedCallback(dead), EX_ILLEGAL_ARGUMENT);
    const auto count = dead->events().size();
    const auto next = survivor->events().size() + 1;
    f.cool(); check(survivor->wait(next), "second transition missing");
    check(dead->events().size() == count, "failed temperature callback retained");
}

static void dead_cooling_callback() {
    Fixture f;
    auto dead = make<CoolingCallback>();
    auto survivor = make<CoolingCallback>();
    dead->action = [](const auto&) { return ndk::ScopedAStatus::fromExceptionCodeWithMessage(-1, "dead transaction"); };
    ok(f.service->registerCoolingDeviceChangedCallbackWithType(dead, api::CoolingType::GPU));
    ok(f.service->registerCoolingDeviceChangedCallbackWithType(survivor, api::CoolingType::GPU));
    f.cooling(2);
    check(survivor->waitMatching([](const auto& c) { return c.value == 2; }), "failed cooling callback stopped subsequent delivery");
    exception(f.service->unregisterCoolingDeviceChangedCallback(dead), EX_ILLEGAL_ARGUMENT);
    const auto count = dead->events().size();
    const auto next = survivor->events().size() + 1;
    f.cooling(3); check(survivor->wait(next), "second cooling transition missing");
    check(dead->events().size() == count, "failed cooling callback retained");
}

static void reentrant_calls() {
    Fixture f;
    auto callback = make<TemperatureCallback>();
    auto cooling = make<CoolingCallback>();
    auto temporary = make<TemperatureCallback>();
    std::atomic<bool> thermalGood = false, coolingGood = false;
    callback->action = [&](const auto&) {
        std::vector<api::Temperature> ts;
        std::vector<api::TemperatureThreshold> th;
        thermalGood = f.service->getTemperatures(&ts).isOk() &&
            f.service->getTemperatureThresholds(&th).isOk() &&
            f.service->registerThermalChangedCallback(temporary).isOk() &&
            f.service->unregisterThermalChangedCallback(temporary).isOk() &&
            f.service->unregisterThermalChangedCallback(callback).isOk();
        return ndk::ScopedAStatus::ok();
    };
    cooling->action = [&](const auto&) {
        std::vector<api::CoolingDevice> cs;
        coolingGood = f.service->getCoolingDevices(&cs).isOk() &&
            f.service->unregisterCoolingDeviceChangedCallback(cooling).isOk();
        return ndk::ScopedAStatus::ok();
    };
    // Prepare a stable, representable GPU shutdown snapshot before subscribing.
    // Otherwise an initial callback may race these separate fixture writes and
    // correctly reject its reentrant temperature getter during the transition.
    f.hot(); write(f.root / "cooling_device2/cur_state", "2");
    ok(f.service->registerThermalChangedCallbackWithType(callback, api::TemperatureType::GPU));
    ok(f.service->registerCoolingDeviceChangedCallbackWithType(cooling, api::CoolingType::GPU));
    check(callback->wait(1), "reentrant temperature Binder entry deadlocked");
    check(cooling->wait(1), "reentrant cooling Binder entry deadlocked");
    check(thermalGood && coolingGood, "reentrant getters/register/unregister failed");
}

static void temperature_reregistration_survives_old_failure() {
    Fixture f;
    auto callback = make<TemperatureCallback>();
    auto observer = make<TemperatureCallback>();
    std::atomic<bool> replaced = false;
    callback->action = [&](const auto&) {
        replaced = f.service->unregisterThermalChangedCallback(callback).isOk() &&
            f.service->registerThermalChangedCallbackWithType(callback, api::TemperatureType::GPU).isOk();
        return ndk::ScopedAStatus::fromExceptionCodeWithMessage(-1, "old transaction failed after replacement");
    };
    ok(f.service->registerThermalChangedCallbackWithType(callback, api::TemperatureType::GPU));
    ok(f.service->registerThermalChangedCallbackWithType(observer, api::TemperatureType::GPU));
    f.hot(); check(observer->wait(1), "observer absent"); check(replaced, "reentrant replacement failed");
    // Observer is invoked after cleanup of the earlier callback's failed transaction.
    auto status = f.service->registerThermalChangedCallbackWithType(callback, api::TemperatureType::GPU);
    check(status.getExceptionCode() == EX_ILLEGAL_ARGUMENT, "old failed transaction erased newer temperature subscription");
}

static void cooling_reregistration_survives_old_failure() {
    Fixture f;
    auto callback = make<CoolingCallback>();
    auto observer = make<CoolingCallback>();
    std::atomic<bool> replaced = false;
    callback->action = [&](const auto&) {
        replaced = f.service->unregisterCoolingDeviceChangedCallback(callback).isOk() &&
            f.service->registerCoolingDeviceChangedCallbackWithType(callback, api::CoolingType::GPU).isOk();
        return ndk::ScopedAStatus::fromExceptionCodeWithMessage(-1, "old transaction failed after replacement");
    };
    ok(f.service->registerCoolingDeviceChangedCallbackWithType(callback, api::CoolingType::GPU));
    ok(f.service->registerCoolingDeviceChangedCallbackWithType(observer, api::CoolingType::GPU));
    f.cooling(2); check(observer->wait(1), "cooling observer absent"); check(replaced, "reentrant cooling replacement failed");
    auto status = f.service->registerCoolingDeviceChangedCallbackWithType(callback, api::CoolingType::GPU);
    check(status.getExceptionCode() == EX_ILLEGAL_ARGUMENT, "old failed transaction erased newer cooling subscription");
}

static void late_registration_characterization() {
    Fixture f;
    auto baseline = make<TemperatureCallback>();
    ok(f.service->registerThermalChangedCallbackWithType(baseline, api::TemperatureType::GPU));
    f.hot(); check(baseline->waitMatching([](const auto& t) { return t.throttlingStatus == api::ThrottlingSeverity::SHUTDOWN; }),
                   "baseline transition absent");
    ok(f.service->unregisterThermalChangedCallback(baseline));
    auto late = make<TemperatureCallback>();
    ok(f.service->registerThermalChangedCallbackWithType(late, api::TemperatureType::GPU));
    check(late->wait(1), "late temperature subscription missed current state");
    check(late->events()[0].throttlingStatus == api::ThrottlingSeverity::SHUTDOWN,
          "late callback did not report active mitigation");
    check(!late->wait(2, 550ms), "unchanged state repeatedly notified");
    const auto next = late->events().size() + 1;
    f.cool(); check(late->wait(next), "late callback missed subsequent severity change");
}

static void late_subscription_types() {
    Fixture f;
    auto barrier = make<TemperatureCallback>();
    ok(f.service->registerThermalChangedCallbackWithType(barrier, api::TemperatureType::GPU));
    check(barrier->wait(1), "initial worker sample not observed");
    ok(f.service->unregisterThermalChangedCallback(barrier));
    // No subsequent fixture change: these must receive state solely from pending-initial.
    auto all = make<TemperatureCallback>();
    auto cpu = make<TemperatureCallback>();
    auto gpu = make<TemperatureCallback>();
    auto skin = make<TemperatureCallback>();
    auto coolingCpu = make<CoolingCallback>();
    auto coolingGpu = make<CoolingCallback>();
    auto fan = make<CoolingCallback>();
    ok(f.service->registerThermalChangedCallback(all));
    ok(f.service->registerThermalChangedCallbackWithType(cpu, api::TemperatureType::CPU));
    ok(f.service->registerThermalChangedCallbackWithType(gpu, api::TemperatureType::GPU));
    ok(f.service->registerThermalChangedCallbackWithType(skin, api::TemperatureType::SKIN));
    ok(f.service->registerCoolingDeviceChangedCallbackWithType(coolingCpu, api::CoolingType::CPU));
    ok(f.service->registerCoolingDeviceChangedCallbackWithType(coolingGpu, api::CoolingType::GPU));
    ok(f.service->registerCoolingDeviceChangedCallbackWithType(fan, api::CoolingType::FAN));
    check(all->wait(11) && cpu->wait(7) && gpu->wait(1), "initial temperature subscription set incomplete");
    check(coolingCpu->wait(2) && coolingGpu->wait(1), "late cooling subscription missed current state");
    check(!all->wait(12, 550ms), "initial snapshots repeated without state change");
    check(all->events().size() == 11 && cpu->events().size() == 7 && gpu->events().size() == 1,
          "wrong initial temperature cardinality");
    for (const auto& t : cpu->events()) check(t.type == api::TemperatureType::CPU, "initial CPU callback filter");
    for (const auto& t : gpu->events()) check(t.type == api::TemperatureType::GPU, "initial GPU callback filter");
    check(coolingCpu->events().size() == 2 && coolingGpu->events().size() == 1, "wrong initial cooler cardinality");
    for (const auto& c : coolingCpu->events()) check(c.type == api::CoolingType::CPU, "initial cooling CPU filter");
    for (const auto& c : coolingGpu->events()) check(c.type == api::CoolingType::GPU, "initial cooling GPU filter");
    check(skin->events().empty() && fan->events().empty(), "unsupported initial type notified");
}

static void failed_sample_and_recovery() {
    Fixture f;
    auto barrier = make<TemperatureCallback>();
    ok(f.service->registerThermalChangedCallbackWithType(barrier, api::TemperatureType::GPU));
    check(barrier->wait(1), "initial sample absent");
    write(f.root / "thermal_zone0/temp", "error");
    auto late = make<TemperatureCallback>();
    auto cooling = make<CoolingCallback>();
    ok(f.service->registerThermalChangedCallbackWithType(late, api::TemperatureType::GPU));
    ok(f.service->registerCoolingDeviceChangedCallbackWithType(cooling, api::CoolingType::GPU));
    check(!late->wait(1, 600ms), "partial snapshot notified temperature during failed read");
    check(cooling->wait(1), "independent initial cooling callback blocked by temperature failure");
    write(f.root / "cooling_device2/cur_state", "2");
    check(cooling->waitMatching([](const auto& c) { return c.value == 2; }), "raw cooling changes lost during temperature failure");
    write(f.root / "cooling_device2/cur_state", "0");
    write(f.root / "thermal_zone0/temp", "40000");
    check(late->wait(1) && cooling->wait(1), "pending initial callbacks lost across read failure");
    check(barrier->wait(2), "recovery did not refresh existing callback");
}

static void active_cooling_policy_gate() {
    Fixture f;
    auto thermal = make<TemperatureCallback>();
    auto cooling = make<CoolingCallback>();
    ok(f.service->registerThermalChangedCallbackWithType(thermal, api::TemperatureType::GPU));
    ok(f.service->registerCoolingDeviceChangedCallbackWithType(cooling, api::CoolingType::GPU));
    check(thermal->wait(1) && cooling->wait(1), "initial state missing");
    write(f.root / "cooling_device2/cur_state", "3");
    std::vector<api::Temperature> temperatures(1);
    std::vector<api::CoolingDevice> coolers;
    exception(f.service->getTemperatures(&temperatures), EX_ILLEGAL_STATE);
    check(temperatures.empty(), "ungraded active GPU cooling published NONE");
    exception(f.service->getTemperaturesWithType(api::TemperatureType::CPU, &temperatures), EX_ILLEGAL_STATE);
    ok(f.service->getCoolingDevicesWithType(api::CoolingType::GPU, &coolers));
    check(coolers.size() == 1 && coolers[0].value == 3, "raw GPU state blocked by policy gate");
    check(cooling->waitMatching([](const auto& c) { return c.value == 3; }), "raw cooling callback blocked by policy gate");
    const auto count = thermal->events().size();
    check(!thermal->wait(count + 1, 550ms), "temperature callbacks continued during unrepresentable policy");
    auto late = make<TemperatureCallback>();
    ok(f.service->registerThermalChangedCallbackWithType(late, api::TemperatureType::GPU));
    check(!late->wait(1, 550ms), "late callback published unrepresentable initial state");
    // A CPU critical trip cannot make an actively cooled GPU representable.
    write(f.root / "thermal_zone1/temp", "115000");
    exception(f.service->getTemperatures(&temperatures), EX_ILLEGAL_STATE);
    // Its own critical trip supports SHUTDOWN despite active GPU cooling.
    write(f.root / "thermal_zone7/temp", "115000");
    ok(f.service->getTemperatures(&temperatures));
    check(late->waitMatching([](const auto& t) { return t.throttlingStatus == api::ThrottlingSeverity::SHUTDOWN; }),
          "pending callback lost across policy gate");
    // Cooling remains active after critical is released; suppress again.
    write(f.root / "thermal_zone7/temp", "40000");
    exception(f.service->getTemperatures(&temperatures), EX_ILLEGAL_STATE);
    write(f.root / "cooling_device2/cur_state", "0");
    ok(f.service->getTemperatures(&temperatures));
    check(late->waitMatching([](const auto& t) { return t.throttlingStatus == api::ThrottlingSeverity::NONE; }),
          "policy recovery did not refresh current state");
}

static void trip_mutation_and_cooling_error_isolation() {
    Fixture f;
    std::vector<api::Temperature> temperatures;
    std::vector<api::TemperatureThreshold> thresholds;
    std::vector<api::CoolingDevice> cooling;
    write(f.root / "thermal_zone7/trip_point_2_temp", "120000");
    exception(f.service->getTemperatures(&temperatures), EX_ILLEGAL_STATE);
    ok(f.service->getCoolingDevices(&cooling)); check(cooling.size() == 3, "trip mutation blocked raw cooling");
    ok(f.service->getTemperatureThresholdsWithType(api::TemperatureType::GPU, &thresholds));
    check(thresholds.size() == 1 && thresholds[0].hotThrottlingThresholds[6] == 110.0f, "mutation changed static threshold");
    write(f.root / "thermal_zone7/trip_point_2_temp", "110000");
    ok(f.service->getTemperatures(&temperatures));
    write(f.root / "cooling_device2/cur_state", "6");
    exception(f.service->getCoolingDevicesWithType(api::CoolingType::CPU, &cooling), EX_ILLEGAL_STATE);
    check(cooling.empty(), "cooling error published filtered partial snapshot");
    exception(f.service->getTemperatures(&temperatures), EX_ILLEGAL_STATE);
    check(temperatures.empty(), "unknown cooler state published temperatures with invented severity");
}

static void active_cpu_rejects_snapshot_despite_critical() {
    Fixture f;
    // cpu4 cooler has no source-proven relationship to cpu0-thermal.
    write(f.root / "cooling_device1/cur_state", "3");
    write(f.root / "thermal_zone1/temp", "115000");
    std::vector<api::Temperature> temperatures;
    exception(f.service->getTemperatures(&temperatures), EX_ILLEGAL_STATE);
    check(temperatures.empty(), "unrelated CPU critical bypassed active-CPU policy gate");
    exception(f.service->getTemperaturesWithType(api::TemperatureType::CPU, &temperatures), EX_ILLEGAL_STATE);
    check(temperatures.empty(), "CPU filtered getter bypassed active-CPU policy gate");
}

static void independent_critical_callbacks_and_once_only_recovery() {
    Fixture f;
    auto cpu = make<TemperatureCallback>();
    auto gpu = make<TemperatureCallback>();
    auto cooling = make<CoolingCallback>();
    ok(f.service->registerThermalChangedCallbackWithType(cpu, api::TemperatureType::CPU));
    ok(f.service->registerThermalChangedCallbackWithType(gpu, api::TemperatureType::GPU));
    ok(f.service->registerCoolingDeviceChangedCallbackWithType(cooling, api::CoolingType::GPU));
    check(cpu->wait(7) && gpu->wait(1) && cooling->wait(1), "initial states missing");
    write(f.root / "cooling_device2/cur_state", "3");
    check(cooling->waitMatching([](const auto& c) { return c.value == 3; }), "GPU-active sample not observed");
    const auto gpuInitial = gpu->events().size();
    auto lateGpu = make<TemperatureCallback>();
    ok(f.service->registerThermalChangedCallbackWithType(lateGpu, api::TemperatureType::GPU));
    write(f.root / "thermal_zone1/temp", "115000");
    check(cpu->waitMatching([](const auto& t) {
        return t.name == "cpu0-thermal" && t.throttlingStatus == api::ThrottlingSeverity::SHUTDOWN;
    }), "active GPU suppressed unrelated CPU SHUTDOWN");
    const auto cpuCritical = cpu->events().size();
    check(!cpu->wait(cpuCritical + 1, 550ms), "unchanged CPU critical repeated during GPU policy failure");
    check(gpu->events().size() == gpuInitial && lateGpu->events().empty(), "false GPU NONE during active GPU cooling");
    // Recovery must replay the previously inaccessible GPU state once, including
    // a late subscription whose initial bit was consumed on a successful sample.
    write(f.root / "cooling_device2/cur_state", "0");
    check(gpu->wait(gpuInitial + 1) && lateGpu->wait(1), "GPU recovery did not replay previously invalid state");
    check(!lateGpu->wait(2, 550ms), "unchanged recovered GPU state repeated");
    check(gpu->events().size() == gpuInitial + 1, "GPU recovery repeated for existing subscriber");
    check(cpu->events().size() == cpuCritical, "unrelated policy recovery repeated unchanged CPU critical");
    check(lateGpu->events()[0].throttlingStatus == api::ThrottlingSeverity::NONE, "wrong recovered GPU status");
    write(f.root / "thermal_zone1/temp", "40000");
    check(cpu->wait(cpuCritical + 1), "CPU critical release missing");
    check(!cpu->wait(cpuCritical + 2, 550ms), "unchanged critical release repeated");
}

static void active_cpu_preserves_critical_callback_only() {
    Fixture f;
    auto cpu = make<TemperatureCallback>();
    auto cooling = make<CoolingCallback>();
    ok(f.service->registerThermalChangedCallbackWithType(cpu, api::TemperatureType::CPU));
    ok(f.service->registerCoolingDeviceChangedCallbackWithType(cooling, api::CoolingType::CPU));
    check(cpu->wait(7) && cooling->wait(2), "initial CPU states missing");
    write(f.root / "cooling_device1/cur_state", "3");
    check(cooling->waitMatching([](const auto& c) { return c.name == "cpufreq-cpu4" && c.value == 3; }),
          "active CPU sample not observed");
    auto late = make<TemperatureCallback>();
    ok(f.service->registerThermalChangedCallbackWithType(late, api::TemperatureType::CPU));
    write(f.root / "thermal_zone1/temp", "115000");
    check(late->wait(1), "active CPU cooler suppressed actual CPU SHUTDOWN");
    check(!late->wait(2, 550ms), "active CPU published false NONE or repeated critical");
    check(late->events()[0].name == "cpu0-thermal" &&
          late->events()[0].throttlingStatus == api::ThrottlingSeverity::SHUTDOWN,
          "CPU callback without representable critical status");
    write(f.root / "cooling_device1/cur_state", "0");
    // Six previously invalid CPU zones recover once; cpu0 was already valid.
    check(late->wait(7), "CPU recovery did not replay previously inaccessible zones");
    check(!late->wait(8, 550ms), "CPU recovery repeated unchanged critical or NONE");
}

int main(int argc, char** argv) {
    if (argc != 2) return 2;
    Fixture::scratch = argv[1];
    const std::vector<std::pair<std::string, std::function<void()>>> tests = {
        {"uninitialized_errors_clear_outputs", uninitialized},
        {"null_duplicate_alias_unregistered_callbacks", registrations},
        {"reads_filtering_thresholds_snapshot_errors", reads_and_thresholds},
        {"forecast_negative_and_unsupported", forecast},
        {"callback_filtering_and_unregister", callback_filters_and_unregister},
        {"dead_temperature_callback_removed", dead_temperature_callback},
        {"dead_cooling_callback_removed", dead_cooling_callback},
        {"reentrant_get_register_unregister_no_service_lock", reentrant_calls},
        {"new_temperature_subscription_survives_old_failure", temperature_reregistration_survives_old_failure},
        {"new_cooling_subscription_survives_old_failure", cooling_reregistration_survives_old_failure},
        {"late_registration_characterization", late_registration_characterization},
        {"late_subscription_initial_types_counts_once", late_subscription_types},
        {"failed_sample_suppresses_events_and_recovery_replays", failed_sample_and_recovery},
        {"active_cooling_policy_gate_and_recovery", active_cooling_policy_gate},
        {"trip_mutation_and_cooling_error_isolation", trip_mutation_and_cooling_error_isolation},
        {"active_cpu_rejects_snapshot_despite_critical", active_cpu_rejects_snapshot_despite_critical},
        {"independent_critical_callbacks_once_only_recovery", independent_critical_callbacks_and_once_only_recovery},
        {"active_cpu_preserves_critical_callback_only", active_cpu_preserves_critical_callback_only},
    };
    int failures = 0;
    for (const auto& [name, test] : tests) {
        try { test(); std::cout << "PASS " << name << '\n'; }
        catch (const std::exception& e) { ++failures; std::cout << "FAIL " << name << ": " << e.what() << '\n'; }
        std::cout.flush();
    }
    std::cout << tests.size() - failures << '/' << tests.size() << " passed\n";
    return failures ? 1 : 0;
}
