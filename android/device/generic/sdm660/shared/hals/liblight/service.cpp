// SPDX-License-Identifier: Apache-2.0
#include <aidl/android/hardware/light/BnLights.h>
#include <android/binder_manager.h>
#include <android/binder_process.h>
#include <hardware/lights.h>

#include <array>
#include <cstring>

// Linked directly with the PM660L backend. Do not load another device's HAL.
extern "C" hw_module_t HAL_MODULE_INFO_SYM;

namespace {
using namespace aidl::android::hardware::light;
using ndk::ScopedAStatus;

struct Channel {
    LightType type;
    const char* name;
    hw_device_t* device = nullptr;
};

class TulipLights final : public BnLights {
    std::array<Channel, 2> channels_{{{LightType::BACKLIGHT, LIGHT_ID_BACKLIGHT},
                                      {LightType::NOTIFICATIONS, LIGHT_ID_NOTIFICATIONS}}};

  public:
    bool init() {
        auto& module = HAL_MODULE_INFO_SYM;
        for (auto& channel : channels_) {
            if (module.methods->open(&module, channel.name, &channel.device) != 0) return false;
        }
        return true;
    }

    ~TulipLights() override {
        for (auto& channel : channels_) {
            if (channel.device) channel.device->close(channel.device);
        }
    }

    ScopedAStatus getLights(std::vector<HwLight>* lights) override {
        lights->resize(channels_.size());
        for (size_t i = 0; i < channels_.size(); ++i) {
            auto& light = (*lights)[i];
            light.id = static_cast<int32_t>(i);
            light.ordinal = light.id + 1;
            light.type = channels_[i].type;
        }
        return ScopedAStatus::ok();
    }

    ScopedAStatus setLightState(int32_t id, const HwLightState& state) override {
        if (id < 0 || static_cast<size_t>(id) >= channels_.size() ||
            state.brightnessMode == BrightnessMode::LOW_PERSISTENCE) {
            return ScopedAStatus::fromExceptionCode(EX_UNSUPPORTED_OPERATION);
        }
        auto* device = reinterpret_cast<light_device_t*>(channels_[id].device);
        light_state_t request{};
        request.color = static_cast<uint32_t>(state.color);
        request.flashMode = static_cast<int>(state.flashMode);
        request.flashOnMS = state.flashOnMs;
        request.flashOffMS = state.flashOffMs;
        int rc = device->set_light(device, &request);
        // Android 16 LightsService catches UnsupportedOperationException, but
        // a ServiceSpecificException would escape the framework light update.
        if (rc) {
            return ScopedAStatus::fromExceptionCodeWithMessage(EX_UNSUPPORTED_OPERATION,
                                                                std::strerror(-rc));
        }
        return ScopedAStatus::ok();
    }
};
}  // namespace

int main() {
    ABinderProcess_setThreadPoolMaxThreadCount(0);
    auto service = ndk::SharedRefBase::make<TulipLights>();
    if (!service->init()) return 1;
    const std::string instance = std::string(TulipLights::descriptor) + "/default";
    if (AServiceManager_addService(service->asBinder().get(), instance.c_str()) != STATUS_OK)
        return 1;
    ABinderProcess_joinThreadPool();
    return 1;
}
