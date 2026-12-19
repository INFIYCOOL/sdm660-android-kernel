#pragma once

#include <aidl/android/hardware/power/BnPower.h>
#include <aidl/android/hardware/power/Mode.h>

#include <mutex>
#include <string>

namespace aidl::android::hardware::power::implementation {

class Power : public BnPower {
  public:
    Power();
    ~Power() override = default;

    ndk::ScopedAStatus setMode(Mode in_mode, bool in_enabled) override;
    ndk::ScopedAStatus isModeSupported(Mode in_mode, bool* out_supported) override;
    ndk::ScopedAStatus setBoost(int32_t in_boostType, int32_t in_durationMs) override;
    ndk::ScopedAStatus createHintSession(int32_t in_tgid, int32_t in_uid,
                                        const std::vector<int32_t>& in_threadIds,
                                        int64_t in_durationNanos,
                                        std::shared_ptr<ISessionHint>* out_session) override;
    ndk::ScopedAStatus getHintSessionPreferredRate(int64_t* out_rate) override;

  private:
    std::mutex mutex_;
};

}  // namespace aidl::android::hardware::power::implementation
