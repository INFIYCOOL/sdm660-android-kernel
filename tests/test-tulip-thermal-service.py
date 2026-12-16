#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Host behavior tests for the real Tulip Thermal service/backend.

Run: python3 tests/test-tulip-thermal-service.py
Requires Linux, Python 3, and a C++20 compiler (CXX or clang++/c++). No downloads,
Android checkout, device, credentials, or production mocks. The generated host
API doubles exercise service logic, NOT Binder transport, parceling, death
recipients, remote oneway execution, or VTS. Callback failures simulate failed
transaction submission. Sysfs fixtures use the audited Tulip trip/cooling layout.

Optional --real-ndk-root DIR syntax-checks the same tests and production against
externally generated frozen V3 headers and real Binder NDK headers instead of
running doubles. DIR follows the independent compiler's generated/include,
deps/binder-android17-r1, host-include layout; this script fetches nothing.
--work-dir retains commands, source digests, diagnostics and results for review.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile


# Deliberately small host-only API double. Actual-header mode excludes it.
BINDER_DOUBLE = r'''// Generated test-only double, not generated AIDL or Binder transport.
#pragma once
#include <cstdint>
#include <memory>
#include <string>
#include <vector>
constexpr int EX_ILLEGAL_ARGUMENT = -3;
constexpr int EX_ILLEGAL_STATE = -5;
constexpr int EX_UNSUPPORTED_OPERATION = -7;
namespace ndk {
class ScopedAStatus {
    int code_ = 0;
    std::string message_;
  public:
    static ScopedAStatus ok() { return {}; }
    static ScopedAStatus fromExceptionCodeWithMessage(int code, const char* message) {
        ScopedAStatus result; result.code_ = code; result.message_ = message; return result;
    }
    bool isOk() const { return code_ == 0; }
    int getExceptionCode() const { return code_; }
    const char* getMessage() const { return message_.c_str(); }
};
}
namespace aidl::android::hardware::thermal {
enum class TemperatureType : int32_t { UNKNOWN = -1, CPU = 0, GPU = 1, BATTERY = 2, SKIN = 3 };
enum class CoolingType : int32_t { FAN = 0, BATTERY = 1, CPU = 2, GPU = 3 };
enum class ThrottlingSeverity : int32_t { NONE = 0, LIGHT = 1, MODERATE = 2, SEVERE = 3, CRITICAL = 4, EMERGENCY = 5, SHUTDOWN = 6 };
struct Temperature { TemperatureType type{}; std::string name; float value = 0; ThrottlingSeverity throttlingStatus{}; };
struct CoolingDevice { CoolingType type{}; std::string name; int64_t value = 0; };
struct TemperatureThreshold { TemperatureType type{}; std::string name; std::vector<float> hotThrottlingThresholds, coldThrottlingThresholds; };
class IThermalChangedCallback {
  public:
    virtual ~IThermalChangedCallback() = default;
    virtual const void* asBinder() const { return this; }
    virtual ndk::ScopedAStatus notifyThrottling(const Temperature&) = 0;
};
class ICoolingDeviceChangedCallback {
  public:
    virtual ~ICoolingDeviceChangedCallback() = default;
    virtual const void* asBinder() const { return this; }
    virtual ndk::ScopedAStatus notifyCoolingDeviceChanged(const CoolingDevice&) = 0;
};
class BnThermal {
  public:
    virtual ~BnThermal() = default;
    virtual ndk::ScopedAStatus getTemperatures(std::vector<Temperature>*) = 0;
    virtual ndk::ScopedAStatus getTemperaturesWithType(TemperatureType, std::vector<Temperature>*) = 0;
    virtual ndk::ScopedAStatus getTemperatureThresholds(std::vector<TemperatureThreshold>*) = 0;
    virtual ndk::ScopedAStatus getTemperatureThresholdsWithType(TemperatureType, std::vector<TemperatureThreshold>*) = 0;
    virtual ndk::ScopedAStatus getCoolingDevices(std::vector<CoolingDevice>*) = 0;
    virtual ndk::ScopedAStatus getCoolingDevicesWithType(CoolingType, std::vector<CoolingDevice>*) = 0;
    virtual ndk::ScopedAStatus registerThermalChangedCallback(const std::shared_ptr<IThermalChangedCallback>&) = 0;
    virtual ndk::ScopedAStatus registerThermalChangedCallbackWithType(const std::shared_ptr<IThermalChangedCallback>&, TemperatureType) = 0;
    virtual ndk::ScopedAStatus unregisterThermalChangedCallback(const std::shared_ptr<IThermalChangedCallback>&) = 0;
    virtual ndk::ScopedAStatus registerCoolingDeviceChangedCallbackWithType(const std::shared_ptr<ICoolingDeviceChangedCallback>&, CoolingType) = 0;
    virtual ndk::ScopedAStatus unregisterCoolingDeviceChangedCallback(const std::shared_ptr<ICoolingDeviceChangedCallback>&) = 0;
    virtual ndk::ScopedAStatus forecastSkinTemperature(int32_t, float*) = 0;
};
}
'''


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(args, work):
    repo = Path(__file__).resolve().parents[1]
    hal = args.source_dir or repo / 'android/device/generic/sdm660/tulip/thermal'
    test = Path(__file__).with_name('tulip-thermal-service.cpp').resolve()
    production = [hal / name for name in ('Thermal.cpp', 'Thermal.h', 'Backend.cpp', 'Backend.h')]
    report = {'mode': 'real-ndk-syntax' if args.real_ndk_root else 'host-api-doubles',
              'limitations': 'No Binder transport, remote death/oneway execution, Android VTS or hardware validation.',
              'source_sha256': {str(p): digest(p) for p in [*production, test]}}
    # Compile a consistent copy; reject results if the shared production inputs
    # changed while the compiler or suite ran.
    snapshot = work / 'source'
    snapshot.mkdir(exist_ok=True)
    for path in production:
        shutil.copyfile(path, snapshot / path.name)
        if digest(snapshot / path.name) != report['source_sha256'][str(path)]:
            raise RuntimeError(f'Source changed during snapshot: {path}')
    include = work / 'include'
    logging = include / 'android-base/logging.h'
    logging.parent.mkdir(parents=True, exist_ok=True)
    logging.write_text('#pragma once\n#include <iostream>\n#define LOG(level) std::cerr\n')
    compiler = shlex.split(os.environ.get('CXX', shutil.which('clang++') or 'c++'))
    command = compiler + ['-std=c++20', '-Wall', '-Wextra', '-Werror', '-pthread']
    if args.real_ndk_root:
        ndk = args.real_ndk_root.resolve()
        command += ['-DTULIP_REAL_NDK', '-DBINDER_STABILITY_SUPPORT',
                    '-I' + str(ndk / 'host-include'), '-include', 'assert.h',
                    '-I' + str(ndk / 'generated/include'), '-I' + str(ndk / 'deps/binder-android17-r1'),
                    '-fsyntax-only']
    else:
        binder = include / 'aidl/android/hardware/thermal/BnThermal.h'
        binder.parent.mkdir(parents=True, exist_ok=True)
        binder.write_text(BINDER_DOUBLE)
        command += ['-o', str(work / 'service-tests')]
    command += ['-I' + str(include), '-I' + str(snapshot), str(snapshot / 'Thermal.cpp'),
                str(snapshot / 'Backend.cpp'), str(test)]
    report['command'] = command
    env = dict(os.environ, TMPDIR=str(work), CCACHE_DISABLE='1', SCCACHE_DISABLE='1')
    try:
        build = subprocess.run(command, text=True, capture_output=True, env=env, timeout=180)
        report['build'] = {'returncode': build.returncode, 'stdout': build.stdout, 'stderr': build.stderr}
        print(build.stdout + build.stderr, end='', flush=True)
        code = build.returncode
        if code == 0 and not args.real_ndk_root:
            # /dev/shm may be noexec; execute the unchanged ELF through a memfd.
            with os.fdopen(os.memfd_create('thermal-service-tests'), 'wb') as executable:
                executable.write((work / 'service-tests').read_bytes())
                executable.flush()
                result = subprocess.run([f'/proc/self/fd/{executable.fileno()}', str(work)],
                                        pass_fds=(executable.fileno(),), text=True, capture_output=True,
                                        timeout=60, env=env)
            report['run'] = {'returncode': result.returncode, 'stdout': result.stdout, 'stderr': result.stderr}
            print(result.stdout + result.stderr, end='', flush=True)
            code = result.returncode
        changed = [str(p) for p in production if digest(p) != report['source_sha256'][str(p)]]
        report['changed_inputs'] = changed
        if changed:
            print('FAIL: production inputs changed during verification: ' + ', '.join(changed), flush=True)
            code = 1
    except subprocess.TimeoutExpired as error:
        report['timeout'] = str(error)
        print(f'FAIL: timed out (possible callback deadlock): {error}', flush=True)
        code = 1
    (work / 'results.json').write_text(json.dumps(report, indent=2) + '\n')
    if code == 0 and args.real_ndk_root:
        print('PASS actual frozen V3/NDK headers: service, backend, and callback tests')
    return code


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--source-dir', type=Path, help='Alternate production source directory (e.g. scratch regression variant)')
    parser.add_argument('--work-dir', type=Path, help='Keep generated fixtures, executable and results here')
    parser.add_argument('--real-ndk-root', type=Path, help='Use actual generated/NDK headers for syntax checking only')
    args = parser.parse_args()
    if args.work_dir:
        work = args.work_dir.resolve()
        work.mkdir(parents=True, exist_ok=True)
        return run(args, work)
    parent = Path(os.environ.get('TMPDIR', '/tmp/opencode'))
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='tulip-thermal-service-', dir=parent) as temporary:
        return run(args, Path(temporary))


if __name__ == '__main__':
    raise SystemExit(main())
