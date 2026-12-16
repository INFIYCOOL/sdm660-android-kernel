// SPDX-License-Identifier: Apache-2.0
#include "Thermal.h"

#include <android-base/logging.h>
#include <android/binder_manager.h>
#include <android/binder_process.h>

#include <chrono>
#include <thread>

int main() {
    ABinderProcess_setThreadPoolMaxThreadCount(4);
    auto service = ndk::SharedRefBase::make<tulip::thermal::Thermal>();
    std::string error;
    // PMIC thermal zones appear after the temp-alarm module probes. Bound each
    // startup attempt; init can restart the service if hardware remains absent.
    bool ready = false;
    for (int attempt = 0; attempt < 30; ++attempt) {
        if (service->initialize(&error)) {
            ready = true;
            break;
        }
        if (attempt == 0) LOG(WARNING) << "Waiting for physical thermal backend: " << error;
        if (attempt != 29) std::this_thread::sleep_for(std::chrono::seconds(1));
    }
    if (!ready) {
        LOG(ERROR) << "Cannot initialize physical thermal backend after 30 attempts: " << error;
        return 1;
    }
    const std::string instance = std::string(service->descriptor) + "/default";
    if (AServiceManager_addService(service->asBinder().get(), instance.c_str()) != STATUS_OK) return 1;
    ABinderProcess_joinThreadPool();
    return 1;
}
