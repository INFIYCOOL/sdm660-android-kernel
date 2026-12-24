#!/usr/bin/env bash
# All firmware-enabled Tulip ramdisks must use the same pinned GPU payloads.
fetch() {
    local stage=$1 name=$2 url=$3 digest=$4
    if [[ -n ${ADB_BUILD_CACHE:-} && -f "$ADB_BUILD_CACHE/$name" ]]; then
        cp "$ADB_BUILD_CACHE/$name" "$stage/$name"
    elif [[ ${TULIP_FIRMWARE_OFFLINE:-0} == 1 ]]; then
        printf 'Missing local firmware input: %s\n' "$name" >&2
        return 1
    else
        curl --fail --location --silent --show-error --retry 2 "$url" -o "$stage/$name"
    fi
    (cd "$stage" && printf '%s  %s\n' "$digest" "$name" | sha256sum -c -)
}

stage_tulip_gpu_firmware() {
    local stage=$1 ramdisk=$2 fw_base zap_base fw_dir
    # Both the vendor A509 table and mainline request these two A530 microcode files.
    fw_base=https://gitlab.com/kernel-firmware/linux-firmware/-/raw/e08b01ffbcfea57ec1ce97ed20f11520cc09a906
    fetch "$stage" a530_pm4.fw "$fw_base/qcom/a530_pm4.fw" 6419f35956ec7307af83723fedfba752520bacd8389eda0d0120e185e4cb1d3f
    fetch "$stage" a530_pfp.fw "$fw_base/qcom/a530_pfp.fw" 7ab3cd917e1f875f6a8387f8bc5efcf11ce9c88542ef2fc3cbda7d4b7b163286
    fetch "$stage" LICENSE.qcom "$fw_base/LICENSES/LICENSE.qcom" be904cd28cb292b80cdb6cf412ab0d9159d431671e987ad433c1f62e0988a9bc
    fetch "$stage" NOTICE.qcom "$fw_base/LICENSES/NOTICE.qcom" fa43e1b9a13b341a07adca9dbe73d0f9072d7966fdfe811c01f0dd2872d7309a
    # The board DT supplies this exact filename to request_firmware_direct().
    # The Tulip vendor ELF contains the metadata, signature and loadable segment.
    zap_base=https://raw.githubusercontent.com/M0Rf30/postmarketos-vendor-xiaomi-tulip/466518cfbaa8dfc70f3cd83adbc989537cbe48f8
    fetch "$stage" a512_zap.elf "$zap_base/qcom/a512_zap.elf" 9f82d9646c312968ace68f259d288958b35a11e2900cd4600cf91a1d2bbdbc82
    fw_dir="$ramdisk/lib/firmware/qcom"
    install -d "$fw_dir"
    install -m 0644 "$stage/a512_zap.elf" "$ramdisk/lib/firmware/a512_zap.mbn"
    install -m 0644 "$stage"/a530_{pm4,pfp}.fw "$fw_dir/"
    install -m 0644 "$stage/LICENSE.qcom" "$fw_dir/LICENSE.qcom.txt"
    install -m 0644 "$stage/NOTICE.qcom" "$fw_dir/NOTICE.qcom.txt"
}
