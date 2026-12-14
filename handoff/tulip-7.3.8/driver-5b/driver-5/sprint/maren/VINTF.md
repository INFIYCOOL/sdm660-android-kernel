# Tulip security HAL declarations

The generic base manifest at `android/device/generic/sdm660/shared/manifest.xml` declares Keymaster 3.0 and omits Gatekeeper. The product also requests software Gatekeeper 1.0, which may supply its own manifest fragment. The separate `out/tulip-services/public-reference/manifest.xml` declares Gatekeeper 1.0 and omits Keymaster. These inputs come from different sources. Neither establishes the final Tulip service set.

## Offline checks

Run from `sprint/maren` with one build's target-files ZIP. If Android's build tools have already selected and merged the device manifest for the target SKU, inspect that XML separately.

```sh
python3 -I -B check-vintf.py "$TARGET_FILES"
python3 -I -B check-vintf.py --merged "$MERGED_DEVICE_XML"
python3 -I -B test-check-vintf.py
```

The ZIP check requires a Tulip vendor identity and `VENDOR/etc/vintf/manifest.xml`. It reads the base and `manifest/*.xml` fragments under the vendor and ODM VINTF directories, including `VENDOR/odm`. It checks for one default HIDL instance each of Keymaster 3.0 (`IKeymasterDevice`) and Gatekeeper 1.0 (`IGatekeeper`) over hwbinder. It understands both `fqname` and explicit version, interface and instance elements. It rejects competing declarations, overrides and legacy or SKU-specific selection because those need Android's merge logic. The `--merged` option checks the same pair in one supplied device XML and has no way to establish its provenance.

The XML profile is deliberately narrow. Other HAL versions, extra instances, mixed declaration styles and APEX contributions require review against the selected Android build. Run the build's `check_target_files_vintf` separately. A matching declaration establishes neither the service implementation nor runtime registration. Use [the service identity check](SERVICES.md) separately for the saved QTI service profile and [the image check](IMAGE.md) for the vendor rule and policy.

## Results

All 14 synthetic tests passed, including both CLI modes, fragment locations, duplicates, missing inputs, transport and version differences, SKU ambiguity and malformed XML. Checking each saved XML independently reported the expected missing peer. No matching real target-files ZIP or Android-selected merged XML was available. No product configuration was changed.
