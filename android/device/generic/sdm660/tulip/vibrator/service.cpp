#include "rumble.h"

#include <android/hardware/vibrator/1.1/IVibrator.h>
#include <hidl/HidlTransportSupport.h>
#include <mutex>

using android::hardware::Return;
using android::hardware::Void;
using android::hardware::vibrator::V1_0::Effect;
using android::hardware::vibrator::V1_0::EffectStrength;
using android::hardware::vibrator::V1_0::Status;
using android::hardware::vibrator::V1_1::Effect_1_1;
using android::hardware::vibrator::V1_1::IVibrator;

class TulipVibrator final : public IVibrator {
    std::mutex lock;
    tulip::Rumble motor;

    Return<Status> on(uint32_t milliseconds) override {
        if (!milliseconds || milliseconds > 0x7fff) return Status::BAD_VALUE;
        std::lock_guard<std::mutex> guard(lock);
        return motor.start(milliseconds) ? Status::OK : Status::UNKNOWN_ERROR;
    }
    Return<Status> off() override {
        std::lock_guard<std::mutex> guard(lock);
        return motor.stop() ? Status::OK : Status::UNKNOWN_ERROR;
    }
    Return<bool> supportsAmplitudeControl() override { return false; }
    Return<Status> setAmplitude(uint8_t) override { return Status::UNSUPPORTED_OPERATION; }
    Return<void> perform(Effect, EffectStrength, perform_cb reply) override {
        reply(Status::UNSUPPORTED_OPERATION, 0);
        return Void();
    }
    Return<void> perform_1_1(Effect_1_1, EffectStrength, perform_1_1_cb reply) override {
        reply(Status::UNSUPPORTED_OPERATION, 0);
        return Void();
    }
};

int main() {
    android::hardware::configureRpcThreadpool(1, true);
    auto service = android::sp<TulipVibrator>::make();
    if (service->registerAsService() != android::OK) return 1;
    android::hardware::joinRpcThreadpool();
    return 1;
}
