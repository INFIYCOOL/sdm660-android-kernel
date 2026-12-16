// SPDX-License-Identifier: Apache-2.0
#pragma once

#include "Backend.h"

#include <aidl/android/hardware/thermal/BnThermal.h>

#include <condition_variable>
#include <mutex>
#include <optional>
#include <thread>

namespace tulip::thermal {

namespace api = aidl::android::hardware::thermal;

class Thermal final : public api::BnThermal {
  public:
    explicit Thermal(std::string root = "/sys/class/thermal");
    ~Thermal() override;
    bool initialize(std::string* error);

    ndk::ScopedAStatus getTemperatures(std::vector<api::Temperature>* result) override;
    ndk::ScopedAStatus getTemperaturesWithType(api::TemperatureType type,
                                             std::vector<api::Temperature>* result) override;
    ndk::ScopedAStatus getTemperatureThresholds(
            std::vector<api::TemperatureThreshold>* result) override;
    ndk::ScopedAStatus getTemperatureThresholdsWithType(
            api::TemperatureType type, std::vector<api::TemperatureThreshold>* result) override;
    ndk::ScopedAStatus getCoolingDevices(std::vector<api::CoolingDevice>* result) override;
    ndk::ScopedAStatus getCoolingDevicesWithType(
            api::CoolingType type, std::vector<api::CoolingDevice>* result) override;
    ndk::ScopedAStatus registerThermalChangedCallback(
            const std::shared_ptr<api::IThermalChangedCallback>& callback) override;
    ndk::ScopedAStatus registerThermalChangedCallbackWithType(
            const std::shared_ptr<api::IThermalChangedCallback>& callback,
            api::TemperatureType type) override;
    ndk::ScopedAStatus unregisterThermalChangedCallback(
            const std::shared_ptr<api::IThermalChangedCallback>& callback) override;
    ndk::ScopedAStatus registerCoolingDeviceChangedCallbackWithType(
            const std::shared_ptr<api::ICoolingDeviceChangedCallback>& callback,
            api::CoolingType type) override;
    ndk::ScopedAStatus unregisterCoolingDeviceChangedCallback(
            const std::shared_ptr<api::ICoolingDeviceChangedCallback>& callback) override;
    ndk::ScopedAStatus forecastSkinTemperature(int32_t seconds, float* result) override;

  private:
    template <typename Callback, typename Type> struct Subscription {
        std::shared_ptr<Callback> callback;
        std::optional<Type> type;
        uint64_t id;
        bool initial = true;
    };
    using TemperatureSubscription = Subscription<api::IThermalChangedCallback, api::TemperatureType>;
    using CoolingSubscription = Subscription<api::ICoolingDeviceChangedCallback, api::CoolingType>;
    ndk::ScopedAStatus subscribe(const std::shared_ptr<api::IThermalChangedCallback>& callback,
                                 std::optional<api::TemperatureType> type);
    void monitor();
    Backend backend_;
    std::mutex mutex_;
    std::condition_variable wake_;
    std::thread worker_;
    bool stop_ = false;
    bool ready_ = false;
    uint64_t nextId_ = 0;
    std::vector<TemperatureSubscription> temperatures_;
    std::vector<CoolingSubscription> cooling_;
};

}  // namespace tulip::thermal
