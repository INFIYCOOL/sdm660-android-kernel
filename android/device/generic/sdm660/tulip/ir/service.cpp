#include "transmitter.h"

#include <aidl/android/hardware/ir/BnConsumerIr.h>
#include <android/binder_manager.h>
#include <android/binder_process.h>
#include <cerrno>
#include <string>

using aidl::android::hardware::ir::BnConsumerIr;
using aidl::android::hardware::ir::ConsumerIrFreqRange;
using ndk::ScopedAStatus;

class TulipIr final : public BnConsumerIr {
    ScopedAStatus getCarrierFreqs(std::vector<ConsumerIrFreqRange>* ranges) override {
        ranges->resize(1);
        ranges->front().minHz = tulip::kMinHz;
        ranges->front().maxHz = tulip::kMaxHz;
        return ScopedAStatus::ok();
    }

    ScopedAStatus transmit(int32_t hz, const std::vector<int32_t>& pattern) override {
        int error = tulip::sendIr(hz, pattern);
        if (!error) return ScopedAStatus::ok();
        if (error == EOPNOTSUPP)
            return ScopedAStatus::fromExceptionCode(EX_UNSUPPORTED_OPERATION);
        if (error == EINVAL)
            return ScopedAStatus::fromExceptionCode(EX_ILLEGAL_ARGUMENT);
        return ScopedAStatus::fromServiceSpecificError(error);
    }
};

int main() {
    // Serialize carrier selection, transmission and any trailing gap.
    ABinderProcess_setThreadPoolMaxThreadCount(0);
    auto service = ndk::SharedRefBase::make<TulipIr>();
    const std::string instance = std::string(TulipIr::descriptor) + "/default";
    if (AServiceManager_addService(service->asBinder().get(), instance.c_str()) != STATUS_OK)
        return 1;
    ABinderProcess_joinThreadPool();
    return 1;
}
