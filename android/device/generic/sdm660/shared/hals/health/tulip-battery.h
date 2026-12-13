// SPDX-License-Identifier: Apache-2.0
#pragma once
#include <fstream>
#include <string>

inline std::string tulipBatteryStatus(const std::string& root) {
    const std::string dir = root + "/qcom-battery/";
    std::string type, status;
    if (!std::getline(std::ifstream(dir + "type"), type) || type != "Battery")
        return {};
    if (!std::getline(std::ifstream(dir + "status"), status) || status.empty())
        return {};
    return dir + "status";
}
