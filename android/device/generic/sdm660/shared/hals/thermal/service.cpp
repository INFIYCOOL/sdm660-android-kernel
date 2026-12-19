#include <android-base/logging.h>
#include <android/binder_manager.h>
#include <android/binder_process.h>

#include "Thermal.h"

using aidl::android::hardware::thermal::implementation::Thermal;

int main() {
    ABinderProcess_setThreadPoolMaxThreadCount(0);
    auto thermal = ndk::SharedRefBase::make<Thermal>();

    const std::string instance = std::string() + Thermal::descriptor + "/default";
    binder_status_t status =
        AServiceManager_addService(thermal->asBinder().get(), instance.c_str());
    if (status != STATUS_OK) {
        LOG(ERROR) << "Could not register thermal service";
        return -1;
    }
    ABinderProcess_joinThreadPool();
    return 0;
}
