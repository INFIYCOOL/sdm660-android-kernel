# Tulip LineageOS 24 / Android 17 port

The target is `lineage_tulip`, based on the official `lineage-24.0` manifest.
This is an unofficial bring-up product. A completed Android 17 boot, encrypted
credential unlock, rendering, audio and radios on Tulip have not been verified.
The product now selects FCM 7, AIDL health v5 and Bluetooth Audio AIDL v6.
A physical thermal telemetry/critical-trip provider with cooling-device
reporting is available behind an experimental opt-in; graded mitigation and
skin policy remain incomplete. An experimental `IPower` skeleton exposes only
NORMAL, LOW_POWER and SUSTAINED_PERFORMANCE mode switches (no boost or hint
sessions) behind `TULIP_EXPERIMENTAL_POWER=true`; it selects no real power
policy. Both default products leave these HALs disabled. The build commands
below describe the integration target.

## Source baseline

The reviewed [LineageOS manifest](https://github.com/LineageOS/android/blob/8f999e214b9134cad51f34ff78ac62cb9c1db8a1/default.xml)
uses the `lineage-24.0` branch for Lineage projects and
`android-17.0.0_r1` for AOSP projects. Do not substitute Android 16 validation
or a different AOSP tag for this source graph.

| Project | Reviewed commit |
| --- | --- |
| LineageOS/android | `8f999e214b9134cad51f34ff78ac62cb9c1db8a1` |
| build/make | `90d006387398ae6899145e6531a304500cfa0f70` |
| build/soong | `e25cd8c9937ec7a739a209a310986064d4785dce` |
| vendor/lineage | `be774b63454706df377dffaeaa2f55a06a4ecb72` |
| hardware/interfaces | `a0221f11248a924532444fc7de85d41998b9fe1e` |
| system/core | `65d661b1a536701e8b118be4e9728d7b5ca727c9` |
| system/vold | `98ced3cebfbd68ac216f0ed2a13e450fe237363c` |
| system/fs/fs_mgr | `b1dd5c6ccee0aa3019020925204ed72942a822be` |
| system/libvintf | `df89ad736e14ac375f61d50fa543ae7cd746a140` |
| system/sepolicy | `50f04a0f2c10954c74fb4df1947db338332430d8` |
| frameworks/av | `a4cbc7eac824fcf845a8115d23b76807e94fa8d3` |
| external/drm_hwcomposer | `87daba89b05fabc7f1e9316e3f283f19fd0c45cd` |
| external/minigbm | `ce79bbee67b3e2ea7abb110e1415e9ceceaa6471` |
| external/wpa_supplicant_8 | `4d70ee052a9f65038a24ec7ea2f2bb3f92b17277` |
| packages/modules/Wifi | `a037b186db71f3a2de964875925f026842c24d6f` |
| packages/modules/Bluetooth | `16e42f5086cb67730c873b0e83fe848664b70473` |

These are the projects reviewed for bring-up, not a complete reproducible
checkout manifest. Save `repo manifest -r` with any actual build.

## Product integration

`lineage_tulip.mk` inherits the mainline Tulip product and Lineage's
`vendor/lineage/config/common_full_phone.mk`, plus the Android `telephony.mk`
product because Tulip's `full_base.mk` parent excludes telephony. This includes
the framework phone packages; a functioning cellular modem provider is still
required. It keeps `PRODUCT_DEVICE=tulip`,
enforcing SELinux, encryption, kernel VINTF checks, and the Tulip HAL selections.
Its default panel is Shenchao; `TULIP_PANEL=tianma` selects the other panel.
This product is separate from `tulip`, `tulip_demo`, and `whyred`.
Lineage's generic kernel task is bypassed with `TARGET_NO_KERNEL_OVERRIDE`;
the device's `build/tasks/kernel.mk` owns packaging the CI kernel and the
selected panel DTB. `TARGET_NO_KERNEL` remains false, so boot-image packaging
and kernel metadata checks still require that kernel.

The device and pinned Lineage kernel tasks were evaluated together with GNU
Make in both include orders. Default Shenchao, explicit Shenchao, and Tianma
each produced the expected synthetic kernel-plus-DTB bytes without competing
recipes. Unknown panels and missing DTBs failed without creating a kernel.
The override remained unset for `tulip` and `tulip_demo`.

The reference Lineage vendor configuration selects release `cp2a` and is now
wired into the tree: `lineage_tulip` is registered in `AndroidProducts.mk` and
`scripts/setup-lineage24-host.sh` performs the whole checkout, overlay, build
and VINTF check in one run on an adequately provisioned host (see its header
for the 400 GB / 32 GB requirements). Run it with the v18 kernel artifact,
or follow the manual sequence below. The init tracefs patch documented earlier
is not part of this repository; apply your local `system/core` patch with the
`TRACEFS_PATCH` env var to the script or before the manual build.

```sh
source build/envsetup.sh
lunch lineage_tulip-cp2a-userdebug
m target-files-package check-vintf-all otatools

# Select the target-files ZIP produced by this build, not an older package.
target_files=/absolute/path/to/the/just-built-target_files.zip
export PATH="$ANDROID_HOST_OUT/bin:$PATH"
check_target_files_vintf -p "$ANDROID_HOST_OUT" "$target_files"
```

`check-vintf-all` runs the current build's VINTF checks, including the combined
compatibility check when all required partitions are built. Building the module
`check_target_files_vintf` alone only produces the host checker. The explicit
invocation above checks the assembled package, with `otatools` supplying
`checkvintf`, `apexd_host` and the other required host tools. Before accepting its
result, verify that `META/misc_info.txt` contains `vintf_enforce=true` and that
`META/kernel_version.txt` and `META/kernel_configs.txt` contain the matching
kernel metadata. The checker can return success after skipping checks when
enforcement is absent, and skips kernel checks when either kernel file is absent.
Retain the compatibility logs and resolved source manifest with the package.

The build must resolve all Soong modules and ELF symbols, compile enforcing
policy, and pass final target-files VINTF checks. Host fixture results alone
do not establish those outcomes. Preserve kernel release artifacts and Kern's
existing credit.

## Android 17 audit evidence

All source checks below use the revisions above and individual cached source
files. They do not require an Android source clone or sync.

| Area | Verified result | Remaining validation |
| --- | --- | --- |
| Product | Pinned Make node-import logic preserves `lineage_tulip:tulip:Xiaomi`, Tulip HALs, Lineage phone packages, Android Dialer/Contacts/CarrierConfig, and both VINTF enforcement flags. | Replay covers the cached base-product graph. Generated ART boot-jar configuration and the native heap leaf are excluded, and release flags are not fully modeled. Final Soong and image contents remain unverified. |
| Kernel packaging | Six combined-rule panel/order cases passed; invalid panel and missing-DTB controls failed. `TARGET_NO_KERNEL=false`. | Actual boot-image and target-files packaging on the matching builder. |
| Audio | ARM and ARM64 API-37 compilation and relocatable linking passed against pinned Lineage headers. Audio 7.0/effects 7.0 schemas, six simulated routes and nine capture rates passed; mute clears samples and PCM write failures propagate and reopen. | Final shared-library link, VTS, ALSA card/control assumptions and physical sound. |
| Graphics | Both ABI probes matched all eight Mesa `libui` imports. Both EGL suffix-loader controls passed. Upstream Composer3 v5 and MSM HIDL allocator/mapper 4.0 own their fragments. | Matching vendor dependency closure, enforcing SP-HAL loading and DRM/EGL presentation. |
| Health | AIDL v5 service preserves Tulip fuel-gauge selection. UI and no-UI variants compile with pinned health headers and generated v5 AIDL headers; behavior fixtures verify fallback, mode selection and error propagation. | Complete Android link, Binder registration, actual power supplies and charger UI. Supporting host binder/base objects remain older cached dependencies. |
| HAL compatibility | Final selected-source inventory merges 16 manifests and 18 HAL blocks into 19 unique instances. These declarations match combined FCM 7, 8, 202404, 202504 and 202604; 20 real module definitions were located. | Full product/APEX inheritance, installed fragments, required-provider presence and complete Android 17 `checkvintf`. The scoped matcher reuses Android 16 parser/support objects and headers. |
| Wi-Fi | Tulip installs the upstream-generated supplicant config and uses nl80211 command stubs. Upstream AIDL supplicant owns init and runs with its specified Wi-Fi uid/capabilities. Four-product selection and Blueprint checks pass. | Basic framework nl80211 fallback exists, but association/AP/P2P and a functional vendor `IWifi` backend remain unverified. |
| Bluetooth audio | The existing audio service loads upstream `android.hardware.bluetooth.audio-impl`, which owns the AIDL v6 fragment. The software backend shares its AIDL session library; the combined FCM 7 through 202604 matcher accepts v6. Old HIDL, wrong interface and invalid-version controls fail. | Final shared-library loading, framework startup and real Bluetooth streams. Primary HIDL Audio 7.0/Effects 7.0 remain selected; Whyred keeps legacy Bluetooth audio. |

The final HAL probe uses pinned r1 `HalManifest::addAll` and
`CompatibilityMatrix::combine`, then `checkUnusedHals` with instance-name
checking and empty HIDL inheritance metadata. This checks declared shapes; it
does not establish service presence, Binder registration or complete VINTF
compatibility. Negative controls reject target FCM 6, conflicting target levels,
obsolete HIDL health/Bluetooth Audio, ConfigStore, invalid light versions or
instances, and the wrong Bluetooth Audio interface. Standalone FCM 7 rejects
seven newer declarations; the shipped higher matrices extend the accepted
versions in the combined result.

Uniqueness comes from the independent ownership inventory: the cached hybrid
matcher accepts repeated identical fragment controls. Its passing result does
not prove duplicate rejection. The 20 module definitions cover 18 device-node
selections plus inherited OMX and CAS; their existence does not prove installed
dependency closure. The health service also requires the real
`charger_res_images_vendor` dependency, whose three PNG destinations match the
pinned charger's `/vendor/etc/res/images/default/charger/` fallback paths.

The audit excludes unassembled inherited vendor/ODM/APEX declarations, generated
framework matrices, full required/override expansion, HIDL inheritance and
deprecation checks, and generated kernel requirements. The separate kernel
check below covers the existing local matrix only. Physical power and thermal
provider requirements remain unresolved despite the passing declaration match.

The published v18 config is bound to release commit
`83ce757d17918c10809393d99544d009b56680c5`; its SHA-256 is
`e1861063cd8b66deb47b040c7624ac5af36f551b6a46bf1429d1f0d73b8a2566`,
matching both published `SHA256SUMS` and the GitHub asset digest. It satisfies
all 66 requirements in the existing local Tulip kernel matrix without overrides.
The focused r1 matcher accepts it with inferred kernel FCM 7; disabling fscrypt,
SELinux or CFI in separate negative inputs correctly fails. The local matrix
therefore needs no relaxation. Some supporting matcher objects are cached
Android 16 dependencies; final assembled target-files VINTF remains required.
The retained `out-73` config is a different artifact and fails 13 requirements.

The inherited Android base vendor product additionally selects services through
`PRODUCT_PACKAGES_SHIPPING_API_LEVEL_*`. In particular, shipping API 29 can add
ConfigStore 1.1, OMX 1.0 and CAS 1.2. Removing requests from the device node
does not establish their absence from the final image. These inherited services
must be included in the FCM-7 migration review. The pinned OMX service registers
both existing manifest instances. CAS 1.2 owns a fragment capped at FCM 7 and
overrides the CAS APEX; the base system also inherits the software-codec APEX.
Final installed component/plugin selection still requires the builder.
Tulip selects a local non-installed binary override to remove the unbacked
inherited ConfigStore request after shipping-API inheritance. The pinned Make
override and required-module expansion functions were exercised with negative
controls. Tulip also drops the unbacked `vndk-sp` aggregate; Whyred retains its
legacy selections. No missing-module or ELF checks are disabled.

An init tracefs patch exercised during the migration (rebase and host syscall
checks passed, not built into a guest) is not stored in this repository; it
must be supplied locally. It preserves missing-control errors and ordinary
file creation. The pinned fscrypt parser accepts the preserved policies.
User-0 preparation proves DE setup only, and does not prove CE unlock. Required
metadata encryption remains conditional on the installed vendor policy and
requires production `dm-default-key` support; no policy downgrade is selected.
The repository's physical and retrofit fstabs specify FBE without
`keydirectory` or `metadata_encryption`, so absent `dm-default-key` is not an
established blocker for those source profiles. Installed userdata compatibility
remains unknown.
The retained software Gatekeeper and Keymaster 3.0 selections are not evidence
of hardware-backed authentication or key storage. Those operations and encrypted
credential unlock still need validation with the matching complete image.

## Remaining hardware implementation

| Area | Concrete missing work |
| --- | --- |
| Cellular | Supply an actual modem transport and Android Radio/RIL provider. Remoteproc, QRTR, IPA/rmnet and telephony apps do not implement Android radio requests. |
| Power and thermal | The experimental [power HAL](../android/device/generic/sdm660/shared/hals/power/README.md) (`TULIP_EXPERIMENTAL_POWER=true`) implements only mode switching; real boost, hint sessions and power policy remain absent. The [thermal V3 implementation](../android/device/generic/sdm660/shared/hals/thermal/README.md) reads the eleven DT zones plus cooling devices from sysfs behind `TULIP_EXPERIMENTAL_THERMAL=true`; default selection stays disabled pending calibrated severity/skin policy and target validation. Separate VTS presence requirements at FCM 7 remain unmet by the default product. |
| Sensors | An Android SMGR/IIO backend, sensor discovery, axis/timestamp/calibration metadata, wakeup/FMQ integration and real sample validation. Kernel modules alone do not provide a sensor HAL. |
| Camera | Both supplied DTBs disable CAMSS and CCI. Enable and validate actual sensor/pipeline graphs and provide a physical camera HAL. |
| GNSS | Establish the modem/GNSS data transport and a physical Android provider. The default upstream service supplies mock positions. |
| Hardware codecs | Venus is enabled in the DTBs and module lists, but no selected Android OMX/C2 Venus adapter supplies hardware acceleration. |

Mock sensor, camera and location providers are not selected as substitutes.
Pinned libvintf's `checkCompatibility()` does not itself enforce HAL presence;
its matrix listings and a compatibility result cannot prove these features
exist. Actual framework behavior and feature-specific validation remain required.
Pinned VTS also contains `SystemVendorTest.NoMainlineKernel`, which rejects
REL builds whose runtime classifies the release as mainline. The custom kernel
matrix check does not waive that test, establish ACK/GKI compliance or certify
Android compatibility. Kernel identity and conformance checks remain intact.

Bluetooth's selected Linux HCI service needs an actual registered controller and
firmware. Tulip grants `/dev/rfkill` mode 0660 to the Bluetooth uid/group and
labels it `bt_device`, using the default domain's existing permissions. Controller
registration, exclusive HCI ownership, rfkill operation and enforcing runtime
behavior remain unverified. The Wi-Fi overlay also disables P2P while the product
advertises Wi-Fi Direct; that capability discrepancy remains unresolved.

Repository regression commands (temporary images can use memory-backed scratch):

```sh
TMPDIR=/dev/shm python3 -I -B tests/test-tulip-product.py
TMPDIR=/dev/shm python3 -I -B tests/qemu/test_android_second_stage.py
git diff --check
```

At this audit point, the first two commands passed 17 and 40 tests respectively.
The startup suite tests evidence acceptance and rejection, not a fresh guest boot.

The saved Android 16 API 36 Ranchu guest remains an independent control. Its
encrypted user setup succeeded, but AVC denials and service aborts prevented
strict framework acceptance. Its missing Goldfish graphics transport is not
evidence about the physical Tulip display or this LineageOS 24 product.

Kern (OpenAI Codex) — Mainline Android kernel porting, debugging, hardware integration and QSEECom compatibility development.
