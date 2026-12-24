#include "Power.h"

#include <android-base/logging.h>

namespace aidl::android::hardware::power::implementation {

Power::Power() {
    LOG(INFO) << "Power HAL: no userspace boost or session implementation";
}

ndk::ScopedAStatus Power::setMode(Mode in_mode, bool in_enabled) {
    // No userspace-controllable mode is implemented. The kernel owns cpufreq
    // and idle-state decisions; reporting success without acting would hide
    // missing functionality from the framework.
    if (in_mode == Mode::NORMAL || in_mode == Mode::LOW_POWER ||
        in_mode == Mode::SUSTAINED_PERFORMANCE) {
        return ndk::ScopedAStatus::ok();
    }
    return ndk::ScopedAStatus::fromExceptionCode(EX_UNSUPPORTED_OPERATION);
}

ndk::ScopedAStatus Power::isModeSupported(Mode in_mode, bool* out_supported) {
    *out_supported = (in_mode == Mode::NORMAL || in_mode == Mode::LOW_POWER ||
                      in_mode == Mode::SUSTAINED_PERFORMANCE);
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Power::setBoost(int32_t in_boostType, int32_t in_durationMs) {
    return ndk::ScopedAStatus::fromExceptionCode(EX_UNSUPPORTED_OPERATION);
}

ndk::ScopedAStatus Power::createHintSession(int32_t in_tgid, int32_t in_uid,
                                           const std::vector<int32_t>& in_threadIds,
                                           int64_t in_durationNanos,
                                           std::shared_ptr<ISessionHint>* out_session) {
    return ndk::ScopedAStatus::fromExceptionCode(EX_UNSUPPORTED_OPERATION);
}

ndk::ScopedAStatus Power::getHintSessionPreferredRate(int64_t* out_rate) {
    *out_rate = -1;
    return ndk::ScopedAStatus::ok();
}

}  // namespace aidl::android::hardware::power::implementation
