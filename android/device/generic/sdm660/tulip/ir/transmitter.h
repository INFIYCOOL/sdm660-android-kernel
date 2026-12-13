#pragma once

#include <cstdint>
#include <vector>

namespace tulip {
constexpr int32_t kMinHz = 30000;
constexpr int32_t kMaxHz = 60000;

// Returns zero on completion, otherwise a positive errno.
int sendIr(int32_t hz, const std::vector<int32_t>& pattern);
}
