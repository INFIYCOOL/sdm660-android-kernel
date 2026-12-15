#include "rumble.h"

#include <aidl/android/hardware/vibrator/BnVibrator.h>
#include <android/binder_manager.h>
#include <android/binder_process.h>
#include <cerrno>
#include <string>

using namespace aidl::android::hardware::vibrator;
using ndk::ScopedAStatus;
using Callback = std::shared_ptr<IVibratorCallback>;

class TulipVibrator final : public BnVibrator {
    tulip::Rumble motor;

    static ScopedAStatus unsupported() {
        return ScopedAStatus::fromExceptionCode(EX_UNSUPPORTED_OPERATION);
    }
    ScopedAStatus getCapabilities(int32_t* caps) override {
        *caps = 0;
        return ScopedAStatus::ok();
    }
    ScopedAStatus on(int32_t milliseconds, const Callback& callback) override {
        if (callback) return unsupported();
        if (milliseconds <= 0 || milliseconds > 0x7fff)
            return ScopedAStatus::fromExceptionCode(EX_ILLEGAL_ARGUMENT);
        return motor.start(milliseconds) ? ScopedAStatus::ok() : ScopedAStatus::fromServiceSpecificError(EIO);
    }
    ScopedAStatus off() override {
        return motor.stop() ? ScopedAStatus::ok() : ScopedAStatus::fromServiceSpecificError(EIO);
    }
    ScopedAStatus getSupportedEffects(std::vector<Effect>* effects) override {
        effects->clear();
        return ScopedAStatus::ok();
    }
    ScopedAStatus perform(Effect, EffectStrength, const Callback&, int32_t*) override {
        return unsupported();
    }
    ScopedAStatus setAmplitude(float) override { return unsupported(); }
    ScopedAStatus setExternalControl(bool) override { return unsupported(); }
    ScopedAStatus getCompositionDelayMax(int32_t*) override { return unsupported(); }
    ScopedAStatus getCompositionSizeMax(int32_t*) override { return unsupported(); }
    ScopedAStatus getSupportedPrimitives(std::vector<CompositePrimitive>*) override {
        return unsupported();
    }
    ScopedAStatus getPrimitiveDuration(CompositePrimitive, int32_t*) override { return unsupported(); }
    ScopedAStatus compose(const std::vector<CompositeEffect>&, const Callback&) override {
        return unsupported();
    }
    ScopedAStatus getSupportedAlwaysOnEffects(std::vector<Effect>*) override { return unsupported(); }
    ScopedAStatus alwaysOnEnable(int32_t, Effect, EffectStrength) override { return unsupported(); }
    ScopedAStatus alwaysOnDisable(int32_t) override { return unsupported(); }
    ScopedAStatus getResonantFrequency(float*) override { return unsupported(); }
    ScopedAStatus getQFactor(float*) override { return unsupported(); }
    ScopedAStatus getFrequencyResolution(float*) override { return unsupported(); }
    ScopedAStatus getFrequencyMinimum(float*) override { return unsupported(); }
    ScopedAStatus getBandwidthAmplitudeMap(std::vector<float>*) override { return unsupported(); }
    ScopedAStatus getPwlePrimitiveDurationMax(int32_t*) override { return unsupported(); }
    ScopedAStatus getPwleCompositionSizeMax(int32_t*) override { return unsupported(); }
    ScopedAStatus getSupportedBraking(std::vector<Braking>*) override { return unsupported(); }
    ScopedAStatus composePwle(const std::vector<PrimitivePwle>&, const Callback&) override {
        return unsupported();
    }
};

int main() {
    // Only the joining thread dispatches requests, serializing motor replacement and stop.
    ABinderProcess_setThreadPoolMaxThreadCount(0);
    auto service = ndk::SharedRefBase::make<TulipVibrator>();
    const std::string instance = std::string(TulipVibrator::descriptor) + "/default";
    if (AServiceManager_addService(service->asBinder().get(), instance.c_str()) != STATUS_OK)
        return 1;
    ABinderProcess_joinThreadPool();
    return 1;
}
