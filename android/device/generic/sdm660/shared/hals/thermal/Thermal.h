#pragma once

#include <aidl/android/hardware/thermal/BnThermal.h>
#include <aidl/android/hardware/thermal/CoolingDevice.h>
#include <aidl/android/hardware/thermal/CoolingType.h>
#include <aidl/android/hardware/thermal/Temperature.h>
#include <aidl/android/hardware/thermal/TemperatureType.h>
#include <aidl/android/hardware/thermal/ThrottlingSeverity.h>

#include <mutex>
#include <string>
#include <vector>

namespace aidl::android::hardware::thermal::implementation {

class Thermal : public BnThermal {
  public:
    Thermal();
    ~Thermal() override = default;

    ndk::ScopedAStatus getTemperatures(std::vector<Temperature>* out) override;
    ndk::ScopedAStatus getTemperature(const TemperatureType& in_type,
                                     std::vector<Temperature>* out) override;
    ndk::ScopedAStatus getCoolingDevices(std::vector<CoolingDevice>* out) override;
    ndk::ScopedAStatus getCoolingDevice(const CoolingType& in_type,
                                       std::vector<CoolingDevice>* out) override;
    ndk::ScopedAStatus isThermalServiceSupported(bool* out) override;

  private:
    struct Sensor {
        TemperatureType type;
        std::string name;
        std::string tempPath;
    };

    struct Cooling {
        CoolingType type;
        std::string name;
        std::string curStatePath;
        std::string maxStatePath;
    };

    void scanZones();
    void scanCooling();
    bool readCelsius(const std::string& path, float* out) const;
    ThrottlingSeverity severityFor(TemperatureType type, float celsius) const;

    std::mutex mutex_;
    std::vector<Sensor> sensors_;
    std::vector<Cooling> cooling_;
};

}  // namespace aidl::android::hardware::thermal::implementation
