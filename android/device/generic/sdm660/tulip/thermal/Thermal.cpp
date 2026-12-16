// SPDX-License-Identifier: Apache-2.0
#include "Thermal.h"

#include <android-base/logging.h>

#include <algorithm>
#include <chrono>
#include <limits>

namespace tulip::thermal {
namespace {

ndk::ScopedAStatus error(const std::string& message) {
    return ndk::ScopedAStatus::fromExceptionCodeWithMessage(EX_ILLEGAL_STATE, message.c_str());
}

ndk::ScopedAStatus argument(const char* message) {
    return ndk::ScopedAStatus::fromExceptionCodeWithMessage(EX_ILLEGAL_ARGUMENT, message);
}

api::TemperatureType convert(SensorType type) {
    switch (type) {
        case SensorType::Cpu: return api::TemperatureType::CPU;
        case SensorType::Gpu: return api::TemperatureType::GPU;
        case SensorType::Unknown: return api::TemperatureType::UNKNOWN;
    }
    return api::TemperatureType::UNKNOWN;
}

api::CoolingType convert(CoolingType type) {
    return type == CoolingType::Cpu ? api::CoolingType::CPU : api::CoolingType::GPU;
}

api::Temperature convert(const Temperature& value) {
    api::Temperature result;
    result.name = value.name;
    result.type = convert(value.type);
    result.value = value.celsius;
    result.throttlingStatus = static_cast<api::ThrottlingSeverity>(value.severity);
    return result;
}

api::CoolingDevice convert(const CoolingDevice& value) {
    api::CoolingDevice result;
    result.name = value.name;
    result.type = convert(value.type);
    result.value = value.state;
    return result;
}

bool statusRepresentable(const Snapshot& values) {
    for (const auto& cooler : values.cooling) {
        if (cooler.state == 0) continue;
        // There is no audited CPU cooler-to-zone association. One CPU's
        // shutdown trip cannot justify NONE on other actively cooled CPUs.
        if (cooler.type == CoolingType::Cpu) return false;
        // Kernel cooling states express frequency limits, not the graded UX
        // impact required by Android's LIGHT..EMERGENCY statuses. Do not report
        // NONE for an actively cooled component. A critical trip is unambiguous.
        const bool shutdown = std::any_of(values.temperatures.begin(), values.temperatures.end(),
                [&](const auto& temperature) {
                    return temperature.severity == Severity::Shutdown &&
                           temperature.type == SensorType::Gpu;
                });
        if (!shutdown) return false;
    }
    return true;
}

bool eventRepresentable(const Temperature& temperature, const std::vector<CoolingDevice>& cooling) {
    if (temperature.severity == Severity::Shutdown) return true;
    return std::none_of(cooling.begin(), cooling.end(), [&](const auto& cooler) {
        return cooler.state != 0 &&
               ((cooler.type == CoolingType::Cpu && temperature.type == SensorType::Cpu) ||
                (cooler.type == CoolingType::Gpu && temperature.type == SensorType::Gpu));
    });
}

template <typename Callback>
bool same(const std::shared_ptr<Callback>& left, const std::shared_ptr<Callback>& right) {
    return left->asBinder() == right->asBinder();
}

template <typename List, typename Callback>
bool remove(List* list, const std::shared_ptr<Callback>& callback) {
    const auto size = list->size();
    list->erase(std::remove_if(list->begin(), list->end(),
                              [&](const auto& item) { return same(item.callback, callback); }),
                list->end());
    return size != list->size();
}

}  // namespace

Thermal::Thermal(std::string root) : backend_(std::move(root)) {}

Thermal::~Thermal() {
    {
        std::lock_guard lock(mutex_);
        stop_ = true;
        wake_.notify_all();
    }
    if (worker_.joinable()) worker_.join();
}

bool Thermal::initialize(std::string* message) {
    std::lock_guard lock(mutex_);
    if (ready_) return true;
    if (!backend_.initialize(message)) return false;
    ready_ = true;
    worker_ = std::thread(&Thermal::monitor, this);
    return true;
}

ndk::ScopedAStatus Thermal::getTemperatures(std::vector<api::Temperature>* result) {
    std::lock_guard lock(mutex_);
    Snapshot values;
    std::string message;
    result->clear();
    if (!backend_.read(&values, &message)) return error(message);
    if (!statusRepresentable(values))
        return error("active cooling has no calibrated Android severity policy");
    for (const auto& value : values.temperatures) result->push_back(convert(value));
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Thermal::getTemperaturesWithType(
        api::TemperatureType type, std::vector<api::Temperature>* result) {
    auto status = getTemperatures(result);
    if (status.isOk())
        result->erase(std::remove_if(result->begin(), result->end(),
                                    [&](const auto& value) { return value.type != type; }), result->end());
    return status;
}

ndk::ScopedAStatus Thermal::getTemperatureThresholds(
        std::vector<api::TemperatureThreshold>* result) {
    std::lock_guard lock(mutex_);
    result->clear();
    if (!ready_) return error("thermal backend is not initialized");
    for (const auto& value : backend_.thresholds()) {
        api::TemperatureThreshold threshold;
        threshold.name = value.name;
        threshold.type = convert(value.type);
        threshold.hotThrottlingThresholds.assign(value.hot.begin(), value.hot.end());
        threshold.coldThrottlingThresholds.assign(7, std::numeric_limits<float>::quiet_NaN());
        result->push_back(threshold);
    }
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Thermal::getTemperatureThresholdsWithType(
        api::TemperatureType type, std::vector<api::TemperatureThreshold>* result) {
    auto status = getTemperatureThresholds(result);
    if (status.isOk())
        result->erase(std::remove_if(result->begin(), result->end(),
                                    [&](const auto& value) { return value.type != type; }), result->end());
    return status;
}

ndk::ScopedAStatus Thermal::getCoolingDevices(std::vector<api::CoolingDevice>* result) {
    std::lock_guard lock(mutex_);
    std::vector<CoolingDevice> values;
    std::string message;
    result->clear();
    if (!backend_.readCooling(&values, &message)) return error(message);
    for (const auto& value : values) result->push_back(convert(value));
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Thermal::getCoolingDevicesWithType(
        api::CoolingType type, std::vector<api::CoolingDevice>* result) {
    auto status = getCoolingDevices(result);
    if (status.isOk())
        result->erase(std::remove_if(result->begin(), result->end(),
                                    [&](const auto& value) { return value.type != type; }), result->end());
    return status;
}

ndk::ScopedAStatus Thermal::subscribe(
        const std::shared_ptr<api::IThermalChangedCallback>& callback,
        std::optional<api::TemperatureType> type) {
    if (!callback) return argument("null callback");
    std::lock_guard lock(mutex_);
    if (!ready_) return error("thermal backend is not initialized");
    if (std::any_of(temperatures_.begin(), temperatures_.end(),
                    [&](const auto& item) { return same(item.callback, callback); }))
        return argument("callback already registered");
    temperatures_.push_back({callback, type, ++nextId_, true});
    wake_.notify_all();
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Thermal::registerThermalChangedCallback(
        const std::shared_ptr<api::IThermalChangedCallback>& callback) {
    return subscribe(callback, std::nullopt);
}

ndk::ScopedAStatus Thermal::registerThermalChangedCallbackWithType(
        const std::shared_ptr<api::IThermalChangedCallback>& callback, api::TemperatureType type) {
    return subscribe(callback, type);
}

ndk::ScopedAStatus Thermal::unregisterThermalChangedCallback(
        const std::shared_ptr<api::IThermalChangedCallback>& callback) {
    if (!callback) return argument("null callback");
    std::lock_guard lock(mutex_);
    if (!ready_) return error("thermal backend is not initialized");
    if (!remove(&temperatures_, callback)) return argument("callback was not registered");
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Thermal::registerCoolingDeviceChangedCallbackWithType(
        const std::shared_ptr<api::ICoolingDeviceChangedCallback>& callback, api::CoolingType type) {
    if (!callback) return argument("null callback");
    std::lock_guard lock(mutex_);
    if (!ready_) return error("thermal backend is not initialized");
    if (std::any_of(cooling_.begin(), cooling_.end(),
                    [&](const auto& item) { return same(item.callback, callback); }))
        return argument("callback already registered");
    cooling_.push_back({callback, type, ++nextId_, true});
    wake_.notify_all();
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Thermal::unregisterCoolingDeviceChangedCallback(
        const std::shared_ptr<api::ICoolingDeviceChangedCallback>& callback) {
    if (!callback) return argument("null callback");
    std::lock_guard lock(mutex_);
    if (!ready_) return error("thermal backend is not initialized");
    if (!remove(&cooling_, callback)) return argument("callback was not registered");
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Thermal::forecastSkinTemperature(int32_t seconds, float*) {
    if (seconds < 0) return argument("negative forecast interval");
    return ndk::ScopedAStatus::fromExceptionCodeWithMessage(
            EX_UNSUPPORTED_OPERATION, "Tulip has no calibrated skin forecast model");
}

void Thermal::monitor() {
    Snapshot previous;
    std::vector<bool> previousValid;
    bool failed = false;
    std::unique_lock lock(mutex_);
    while (!stop_) {
        Snapshot current;
        std::string message;
        const bool sampleValid = backend_.read(&current, &message);
        if (!sampleValid) previousValid.assign(previous.temperatures.size(), false);
        const bool temperatureValid = sampleValid && statusRepresentable(current);
        if (!temperatureValid) {
            if (sampleValid) message = "active cooling has no calibrated Android severity policy";
            if (!failed) LOG(ERROR) << "Thermal sample failed: " << message;
        }
        const bool recovered = failed && temperatureValid;
        failed = !temperatureValid;
        if (recovered) LOG(INFO) << "Thermal sampling recovered";
        if (sampleValid || backend_.readCooling(&current.cooling, &message)) {
            auto temperatures = temperatures_;
            auto cooling = cooling_;
            if (sampleValid) for (auto& item : temperatures_) item.initial = false;
            for (auto& item : cooling_) item.initial = false;
            lock.unlock();
            std::vector<bool> currentValid;
            for (size_t i = 0; sampleValid && i < current.temperatures.size(); ++i) {
                const bool valid = eventRepresentable(current.temperatures[i], current.cooling);
                currentValid.push_back(valid);
                if (!valid) continue;
                const auto value = convert(current.temperatures[i]);
                const bool changed = i >= previousValid.size() || !previousValid[i] ||
                    i >= previous.temperatures.size() ||
                    current.temperatures[i].severity != previous.temperatures[i].severity;
                for (const auto& item : temperatures) {
                    if (!changed && !item.initial) continue;
                    if (item.type && *item.type != value.type) continue;
                    if (!item.callback->notifyThrottling(value).isOk()) {
                        std::lock_guard guard(mutex_);
                        temperatures_.erase(std::remove_if(temperatures_.begin(), temperatures_.end(),
                                [&](const auto& entry) { return entry.id == item.id; }), temperatures_.end());
                    }
                }
            }
            for (size_t i = 0; i < current.cooling.size(); ++i) {
                const auto value = convert(current.cooling[i]);
                const bool changed = recovered || i >= previous.cooling.size() ||
                    current.cooling[i].state != previous.cooling[i].state;
                for (const auto& item : cooling) {
                    if (!changed && !item.initial) continue;
                    if (item.type && *item.type != value.type) continue;
                    if (!item.callback->notifyCoolingDeviceChanged(value).isOk()) {
                        std::lock_guard guard(mutex_);
                        cooling_.erase(std::remove_if(cooling_.begin(), cooling_.end(),
                                [&](const auto& entry) { return entry.id == item.id; }), cooling_.end());
                    }
                }
            }
            if (sampleValid) {
                previous.temperatures = std::move(current.temperatures);
                previousValid = std::move(currentValid);
            }
            previous.cooling = std::move(current.cooling);
            lock.lock();
        }
        wake_.wait_for(lock, std::chrono::milliseconds(250), [&] { return stop_; });
    }
}

}  // namespace tulip::thermal
