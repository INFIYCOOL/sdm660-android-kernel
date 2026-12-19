#include <android-base/logging.h>
#include <android/binder_manager.h>
#include <android/binder_process.h>

#include "Power.h"

using aidl::android::hardware::power::implementation::Power;

int main() {
    ABinderProcess_setThreadPoolMaxThreadCount(0);
    auto power = ndk::SharedRefBase::make<Power>();

    const std::string instance = std::string() + Power::descriptor + "/default";
    binder_status_t status =
        AServiceManager_addService(power->asBinder().get(), instance.c_str());
    if (status != STATUS_OK) {
        LOG(ERROR) << "Could not register power service";
        return -1;
    }
    ABinderProcess_joinThreadPool();
    return 0;
}
