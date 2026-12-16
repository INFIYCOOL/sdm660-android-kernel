"""Exercise the Tulip make inputs independently of an AOSP checkout."""
from pathlib import Path
from fnmatch import fnmatchcase
import hashlib
import io
import re
import runpy
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from zipfile import ZipFile

ANDROID = Path(__file__).resolve().parents[1] / 'android'
DEVICE = Path('device/generic/sdm660/tulip')
# Synthetic geometry for Make tests only.
LP = ('TULIP_LP_BLOCK_DEVICES=system', 'TULIP_LP_GROUP=fixture',
      'TULIP_LP_SYSTEM_BYTES=67108864', 'TULIP_LP_GROUP_BYTES=50331648')
MAKEFILE = '''include device/generic/sdm660/tulip/device.mk
include device/generic/sdm660/tulip/BoardConfig.mk
all:
\t@echo '$(BOARD_KERNEL_CMDLINE)'
\t@echo '$(PRODUCT_COPY_FILES)'
\t@echo '$(AB_OTA_UPDATER):$(PRODUCT_USE_DYNAMIC_PARTITIONS):$(PRODUCT_USE_DYNAMIC_PARTITION_SIZE):$(PRODUCT_BUILD_SUPER_PARTITION)'
\t@echo '$(BOARD_SYSTEMIMAGE_PARTITION_SIZE):$(BOARD_VENDORIMAGE_PARTITION_SIZE):$(BOARD_SUPER_PARTITION_SIZE):$(BOARD_SUPER_PARTITION_METADATA_DEVICE)'
\t@echo '$(BOARD_SUPER_PARTITION_GROUPS):$(BOARD_FIXTURE_SIZE):$(BOARD_FIXTURE_PARTITION_LIST)'
'''


class Product(unittest.TestCase):
    def test_lineage_product_registration(self):
        registration = (ANDROID / 'device/generic/sdm660/AndroidProducts.mk').read_text()
        self.assertIn('lineage_tulip:$(LOCAL_DIR)/tulip/lineage_tulip.mk', registration)
        source = (ANDROID / DEVICE / 'lineage_tulip.mk').read_text()
        inherited = re.findall(r'^\$\(call inherit-product, (.+)\)$', source, re.M)
        self.assertEqual(inherited, ['device/generic/sdm660/tulip/tulip.mk',
                                     '$(SRC_TARGET_DIR)/product/telephony.mk',
                                     'vendor/lineage/config/common_full_phone.mk'])
        facts = '''include device/generic/sdm660/tulip/lineage_tulip.mk
all:
\t@echo '$(PRODUCT_NAME) $(PRODUCT_DEVICE) $(LINEAGE_BUILD) $(PRODUCT_ENFORCE_VINTF_MANIFEST)'
'''
        values = subprocess.check_output(['make', '-s', '-f', '-'], input=facts,
                                         cwd=ANDROID, text=True).split()
        self.assertEqual(values, ['lineage_tulip', 'tulip', 'tulip', 'true'])

    def test_lineage_kernel_packaging(self):
        source = '''include device/generic/sdm660/tulip/BoardConfig.mk
include device/generic/sdm660/build/tasks/kernel.mk
facts:
\t@echo '$(TARGET_NO_KERNEL_OVERRIDE):$(TARGET_NO_KERNEL)'
'''
        with tempfile.TemporaryDirectory() as scratch:
            directory = Path(scratch)
            prebuilt = directory / 'prebuilt'
            prebuilt.mkdir()
            output = directory / 'out'
            output.mkdir()
            image = b'CI kernel fixture\0'
            (prebuilt / 'Image.gz').write_bytes(image)
            for name, data in (('sdm636-xiaomi-tulip-shenchao.dtb', b'Shenchao\0'),
                               ('sdm636-xiaomi-tulip.dtb', b'Tianma\0')):
                (prebuilt / name).write_bytes(data)
            command = ['make', '-s', '-f', '-', 'TARGET_DEVICE=tulip',
                       f'PREBUILT_KDIR={prebuilt}', f'PRODUCT_OUT={output}']
            for panel, dtb in ((None, b'Shenchao\0'), ('shenchao', b'Shenchao\0'),
                               ('tianma', b'Tianma\0')):
                with self.subTest(panel=panel):
                    target = output / 'kernel'
                    target.unlink(missing_ok=True)
                    options = [] if panel is None else ['TULIP_PANEL=' + panel]
                    result = subprocess.run([*command, 'TARGET_PRODUCT=lineage_tulip',
                                             *options, 'droidcore', 'facts'], input=source,
                                            cwd=ANDROID, text=True, capture_output=True, check=True)
                    self.assertEqual(result.stderr, '')
                    self.assertEqual(result.stdout.strip(), 'true:false')
                    self.assertEqual(target.read_bytes(), image + dtb)
            target.unlink()
            for panel in ('unknown', 'shenchao'):
                if panel == 'shenchao':
                    (prebuilt / 'sdm636-xiaomi-tulip-shenchao.dtb').unlink()
                result = subprocess.run([*command, 'TARGET_PRODUCT=lineage_tulip',
                                         'TULIP_PANEL=' + panel, 'droidcore'], input=source,
                                        cwd=ANDROID, text=True, capture_output=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(target.exists())
            for product in ('tulip', 'tulip_demo'):
                result = subprocess.check_output([*command, 'TARGET_PRODUCT=' + product,
                                                  'facts'], input=source, cwd=ANDROID, text=True)
                self.assertEqual(result.strip(), ':false')

    def test_product_hal_providers(self):
        src = '''LOCAL_PATH := device/generic/sdm660/$(if $(filter whyred,$(TARGET_PRODUCT)),whyred,tulip)
include $(LOCAL_PATH)/device.mk
include $(LOCAL_PATH)/BoardConfig.mk
# AOSP imports each product node independently. Preserve the leaf's packages.
leaf_packages := $(PRODUCT_PACKAGES)
PRODUCT_PACKAGES :=
LOCAL_PATH := device/generic/sdm660/shared
include $(LOCAL_PATH)/device.mk
all:
\t@echo '$(leaf_packages) $(PRODUCT_PACKAGES)'
\t@echo '$(PRODUCT_PROPERTY_OVERRIDES) $(PRODUCT_VENDOR_PROPERTIES)'
\t@echo '$(DEVICE_MANIFEST_FILE)'
\t@echo '$(PRODUCT_OTA_ENFORCE_VINTF_KERNEL_REQUIREMENTS)'
\t@echo '$(BOARD_SEPOLICY_DIRS) $(PRODUCT_SOONG_NAMESPACES)'
\t@echo '$(BOARD_WLAN_DEVICE):$(BOARD_HOSTAPD_PRIVATE_LIB):$(BOARD_WPA_SUPPLICANT_PRIVATE_LIB):$(WIFI_HIDL_UNIFIED_SUPPLICANT_SERVICE_RC_ENTRY)'
'''
        drm = 'android.hardware.composer.hwc3-service.drm'
        legacy = ['hwcomposer.drm', 'android.hardware.graphics.composer@2.3-impl',
                  'android.hardware.graphics.composer@2.3-service']
        for product in ('tulip', 'tulip_demo', 'lineage_tulip', 'whyred'):
            with self.subTest(product=product):
                output = subprocess.run(['make', '-s', '-f', '-', 'TARGET_PRODUCT=' + product],
                                        input=src, cwd=ANDROID, text=True, capture_output=True,
                                        check=True).stdout.splitlines()
                packages, properties, manifests, kernel_checks, dirs = [line.split() for line in output[:5]]
                whyred = product == 'whyred'
                self.assertEqual(output[5], 'qcwcn:lib_driver_cmd_qcwcn::' if whyred else
                                 'wlan0:::true')
                self.assertEqual(packages.count('tulip-wpa-supplicant-conf'), int(not whyred))
                self.assertEqual(packages.count('wpa_supplicant.conf'), int(whyred))
                self.assertEqual('vndk-sp' in packages, whyred)
                self.assertCountEqual([p for p in packages if p.startswith('android.hardware.health')],
                                      ['android.hardware.health@2.1-service',
                                       'android.hardware.health@2.1-impl-sdm660'] if whyred else
                                      ['android.hardware.health-service.tulip'])
                self.assertEqual(packages.count('disable_configstore.tulip'), int(not whyred))
                self.assertNotIn('android.hardware.thermal-service.tulip', packages)
                self.assertEqual([p for p in packages if p.startswith('android.hardware.bluetooth.audio')],
                                 ['android.hardware.bluetooth.audio@2.0-impl' if whyred else
                                  'android.hardware.bluetooth.audio-impl'])
                self.assertEqual('system/bt/vendor_libs/linux/sepolicy' in dirs, whyred)
                self.assertEqual('external/mesa3d' in dirs, whyred)
                self.assertIn('device/generic/sdm660', dirs)
                self.assertEqual([p for p in packages if p.startswith(('android.hardware.bluetooth@',
                                                                        'android.hardware.bluetooth-service'))],
                                 ['android.hardware.bluetooth@1.1-service.btlinux' if whyred else
                                  'android.hardware.bluetooth-service.default'])
                self.assertCountEqual([p for p in packages if p.startswith(('lights.', 'android.hardware.light'))],
                                      ['lights.whyred', 'android.hardware.light@2.0-impl',
                                       'android.hardware.light@2.0-service'] if whyred else
                                      ['android.hardware.lights-service.tulip'])
                self.assertEqual([p for p in packages if p.startswith('audio.primary.')],
                                 ['audio.primary.whyred' if whyred else 'audio.primary.tulip'])
                self.assertEqual(kernel_checks, ['false' if product == 'whyred' else 'true'])
                self.assertCountEqual([p for p in packages if 'composer' in p],
                                      legacy if product == 'whyred' else [drm])
                self.assertEqual([p for p in properties if p.startswith('ro.hardware.hwcomposer=')],
                                 ['ro.hardware.hwcomposer=drm'] if product == 'whyred' else [])
                self.assertIn('ro.hardware.gralloc=minigbm_msm', properties)
                mesa = ['libEGL_mesa', 'libGLESv1_CM_mesa', 'libGLESv2_mesa', 'libgallium_dri']
                self.assertCountEqual([p for p in packages if p in mesa + ['libGLES_mesa']],
                                      ['libGLES_mesa'] if product == 'whyred' else mesa)
                self.assertEqual([p for p in properties if p.startswith('ro.hardware.egl=')],
                                 [] if product == 'whyred' else ['ro.hardware.egl=mesa'])
                for module in ('gralloc.minigbm_msm', 'android.hardware.graphics.allocator@4.0-service.minigbm_msm',
                               'android.hardware.graphics.mapper@4.0-impl.minigbm_msm'):
                    self.assertEqual(packages.count(module), 1)
                roots = [ET.parse(ANDROID / path).getroot() for path in manifests]
                self.assertEqual([m.get('target-level') for m in roots if m.get('target-level')],
                                  ['4' if whyred else '7'])
                hals = [hal for root in roots for hal in root.findall('hal')]
                self.assertEqual(sum(hal.findtext('name') == 'android.hardware.bluetooth.audio'
                                     for hal in hals), int(whyred))
                for name in ('android.hardware.light', 'android.hardware.configstore', 'android.hardware.bluetooth'):
                    self.assertEqual(sum(hal.findtext('name') == name for hal in hals), int(whyred))
                composers = [hal for hal in hals if hal.findtext('name') in (
                    'android.hardware.graphics.composer', 'android.hardware.graphics.composer3')]
                motors = [hal for hal in hals if hal.findtext('name') == 'android.hardware.vibrator']
                motor_packages = [p for p in packages if p.startswith('android.hardware.vibrator')]
                media = [hal for hal in hals if hal.findtext('name') == 'android.hardware.drm']
                media_packages = [p for p in packages if p.startswith('android.hardware.drm')]
                if product == 'whyred':
                    self.assertCountEqual(media_packages, ['android.hardware.drm@1.0-impl',
                                                           'android.hardware.drm@1.0-service'])
                    factory, = media
                    self.assertEqual((factory.get('format'), factory.findtext('version')), ('hidl', '1.0'))
                    self.assertCountEqual([i.text for i in factory.findall('interface/name')],
                                          ['ICryptoFactory', 'IDrmFactory'])
                    self.assertEqual(motor_packages, ['android.hardware.vibrator@1.1-service.ff'])
                    motor, = motors
                    self.assertEqual((motor.get('format'), motor.findtext('version')), ('hidl', '1.1'))
                    composer, = composers
                    self.assertEqual(composer.get('format'), 'hidl')
                    self.assertEqual(composer.findtext('name'), 'android.hardware.graphics.composer')
                    self.assertEqual(composer.findtext('transport'), 'hwbinder')
                    self.assertEqual(composer.findtext('version'), '2.3')
                    self.assertEqual(composer.findtext('interface/name'), 'IComposer')
                    self.assertEqual(composer.findtext('interface/instance'), 'default')
                else:
                    # These services install their own VINTF fragments.
                    self.assertEqual(media, [])
                    self.assertEqual(media_packages, ['android.hardware.drm-service.clearkey'])
                    self.assertEqual(composers, [])
                    self.assertEqual(motors, [])
                    self.assertEqual(motor_packages, ['android.hardware.vibrator-service.tulip'])

        contexts = (ANDROID / DEVICE / 'sepolicy/file_contexts').read_text().splitlines()
        path = '/vendor/bin/hw/' + drm
        matches = [line.split() for line in contexts if line and not line.startswith('#')
                   and re.fullmatch(line.split()[0], path)]
        self.assertEqual(matches, [[path.replace('.', r'\.'), 'u:object_r:hal_graphics_composer_default_exec:s0']])

    def test_vibrator_registration(self):
        directory = ANDROID / DEVICE / 'vibrator'
        module = (directory / 'Android.bp').read_text()
        binary, = re.findall(r'\bname: "([^"]+)"', module)
        fragment, = re.findall(r'vintf_fragments: \["([^"]+)"\]', module)
        rc, = re.findall(r'init_rc: \["([^"]+)"\]', module)
        hal, = ET.parse(directory / fragment).findall('hal')
        self.assertEqual(hal.get('format'), 'aidl')
        self.assertEqual(hal.findtext('name'), 'android.hardware.vibrator')
        self.assertEqual(hal.findtext('fqname'), 'IVibrator/default')
        self.assertEqual(hal.findtext('version'), '2')
        self.assertIn('"android.hardware.vibrator-V2-ndk"', module)
        self.assertEqual(binary, 'android.hardware.vibrator-service.tulip')
        service = (directory / rc).read_text().splitlines()
        path = '/vendor/bin/hw/' + binary
        self.assertEqual(service[0].split()[2], path)
        self.assertIn('interface aidl android.hardware.vibrator.IVibrator/default',
                      [line.strip() for line in service])
        contexts = (ANDROID / DEVICE / 'sepolicy/file_contexts').read_text().splitlines()
        self.assertEqual([line.split()[-1] for line in contexts if line.startswith('/') and
                          re.fullmatch(line.split()[0], path)], ['u:object_r:hal_vibrator_default_exec:s0'])

    def test_thermal_registration(self):
        directory = ANDROID / DEVICE / 'thermal'
        module = (directory / 'Android.bp').read_text()
        binary, = re.findall(r'\bname: "([^"]+)"', module)
        fragment, = re.findall(r'vintf_fragments: \["([^"]+)"\]', module)
        rc, = re.findall(r'init_rc: \["([^"]+)"\]', module)
        hal, = ET.parse(directory / fragment).findall('hal')
        self.assertEqual((hal.get('format'), hal.findtext('name'), hal.findtext('version'),
                          hal.findtext('fqname')),
                         ('aidl', 'android.hardware.thermal', '3', 'IThermal/default'))
        self.assertIn('"android.hardware.thermal-V3-ndk"', module)
        self.assertEqual(binary, 'android.hardware.thermal-service.tulip')
        service = (directory / rc).read_text().splitlines()
        path = '/vendor/bin/hw/' + binary
        self.assertEqual(service[0].split()[2], path)
        self.assertIn('interface aidl android.hardware.thermal.IThermal/default',
                      [line.strip() for line in service])
        self.assertNotIn('user root', [line.strip() for line in service])
        contexts = (ANDROID / DEVICE / 'sepolicy/file_contexts').read_text().splitlines()
        self.assertEqual([line.split()[-1] for line in contexts if line.startswith('/') and
                          re.fullmatch(line.split()[0], path)], ['u:object_r:hal_thermal_default_exec:s0'])
        labels = (ANDROID / DEVICE / 'sepolicy/genfs_contexts').read_text()
        for target in ('/class/thermal', '/devices/virtual/thermal'):
            self.assertIn(f'genfscon sysfs {target} u:object_r:sysfs_thermal:s0', labels)
        policy = (ANDROID / DEVICE / 'sepolicy/thermal.te').read_text()
        self.assertNotRegex(policy, r'\b(write|create|setattr|permissive)\b')

        make = '''include device/generic/sdm660/tulip/device.mk
all:
\t@echo '$(PRODUCT_PACKAGES)'
'''
        for enabled in ('true', 'false', ''):
            packages = subprocess.check_output(['make', '-s', '-f', '-',
                                                'TULIP_EXPERIMENTAL_THERMAL=' + enabled],
                                               cwd=ANDROID, input=make, text=True).split()
            self.assertEqual(packages.count(binary), int(enabled == 'true'))

    def test_thermal_dtb_contract(self):
        import struct
        parser = runpy.run_path(str(ANDROID.parent / 'scripts/verify-bootimg.py'))['tree_props']
        directory = ANDROID / DEVICE / 'thermal'
        catalog = set(re.findall(r'\{"([^"]+)", SensorType::',
                                 (directory / 'Backend.cpp').read_text()))
        for name in ('sdm636-xiaomi-tulip.dtb', 'sdm636-xiaomi-tulip-shenchao.dtb'):
            with self.subTest(dtb=name):
                nodes = parser((ANDROID.parent / 'dtbs' / name).read_bytes())
                zones = {path.rsplit('/', 1)[1] for path in nodes
                         if path.startswith('/thermal-zones/') and path.count('/') == 2}
                self.assertEqual(catalog, zones)
                critical = {}
                for path, attrs in nodes.items():
                    if path.startswith('/thermal-zones/') and attrs.get('type') == b'critical\0':
                        zone = path.split('/')[2]
                        critical[zone] = (struct.unpack('>I', attrs['temperature'])[0],
                                          struct.unpack('>I', attrs['hysteresis'])[0])
                self.assertEqual(set(critical), zones - {'aoss-thermal', 'cpuss0-thermal', 'cpuss1-thermal'})
                self.assertEqual({zone: value for zone, value in critical.items() if zone.startswith('pm')},
                                 {'pm660-thermal': (125000, 2000), 'pm660l-thermal': (125000, 2000)})
                self.assertEqual({value for zone, value in critical.items() if not zone.startswith('pm')},
                                 {(110000, 1000)})
                gpu = nodes['/thermal-zones/gpu-thermal/cooling-maps/map0']['cooling-device']
                phandle = gpu[:4]
                device, = [attrs for attrs in nodes.values() if attrs.get('phandle') == phandle]
                self.assertIn(b'qcom,adreno', device['compatible'])

    def test_signed_regulatory_database(self):
        _, paths = self.config()
        for name, digest in (
            ('firmware/regulatory.db', '7e236caecd939c8ec98be4870bf30422f28ffef2565a38aaaa2d9ddabd0c2641'),
            ('firmware/regulatory.db.p7s', '50332f0db09b8bcc719235ec4985c27377f2cc2f42abb7b5dcf951866c5a888a'),
            ('etc/wireless-regdb/LICENSE', '3f654fee84d5b2edaf6c2be8262217bf2833f6e9738e9eb77ea19746b80164ea'),
        ):
            self.assertEqual(hashlib.sha256(paths['vendor/' + name].read_bytes()).hexdigest(), digest)

    def test_runtime_drivers(self):
        d = ANDROID / DEVICE
        extras = (d / 'modules.extra').read_text().split()
        self.assertEqual(set(extras), {'rmnet', 'arm_smccc_trng', 'qcom_pd_mapper', 'qcom_sns_reg'} |
                         {'qcom_smgr_' + s for s in ('accel', 'gyro', 'mag', 'prox', 'pressure')})
        modules = (d / 'modules.all').read_text().split()
        self.assertTrue(set(extras + ['kfifo_buf', 'sns_smgr', 'qcom_smgr']) <= set(modules))
        self.assertEqual(len(modules), len(set(modules)))
        for service in ('qcom_pd_mapper', 'qcom_sns_reg'):
            for remote in ('qcom_q6v5_mss', 'qcom_q6v5_pas'):
                self.assertLess(modules.index(service), modules.index(remote))
        self.assertEqual((d / 'init.modules.rc').read_text().split('/vendor/lib/modules ')[-1].split(),
                         modules)

    def test_ir(self):
        _, paths = self.config()
        device = ANDROID / DEVICE
        self.assertIn('vendor/etc/permissions/android.hardware.consumerir.xml', paths)
        xml = ET.parse(device / 'ir/ir.tulip.xml')
        self.assertEqual(xml.findtext('hal/name'), 'android.hardware.ir')
        self.assertEqual(xml.findtext('hal/fqname'), 'IConsumerIr/default')
        self.assertIn('android.hardware.ir.IConsumerIr/default',
                      (device / 'ir/ir.tulip.rc').read_text())
        self.assertIn('gpio-ir-tx', (device / 'modules.all').read_text().split())
        self.assertRegex((device / 'ueventd.rc').read_text(), r'/dev/lirc0\s+0200 system system')
        tree = runpy.run_path(str(ANDROID.parent / 'scripts/tulip-vendor-dtb.py'))['tree']
        for panel in ('', '-shenchao'):
            dt = tree((ANDROID.parent / f'dtbs/sdm636-xiaomi-tulip{panel}.dtb').read_bytes())
            self.assertEqual(dt['/irled']['compatible'], b'gpio-ir-tx\0')
            self.assertEqual(dt['/irled'].get('status', b'okay\0'), b'okay\0')

    def test_device_permissions(self):
        src = '''ifneq ($(TARGET_PRODUCT),control)
LOCAL_PATH := device/generic/sdm660/$(if $(filter whyred,$(TARGET_PRODUCT)),whyred,tulip)
include $(LOCAL_PATH)/device.mk
endif
LOCAL_PATH := device/generic/sdm660/shared
include device/generic/sdm660/shared/device.mk
all:
\t@echo '$(PRODUCT_COPY_FILES)'
'''
        for product in ('tulip', 'tulip_demo', 'lineage_tulip', 'whyred', 'control'):
            output = subprocess.run(['make', '-s', '-f', '-', 'TARGET_COPY_OUT_VENDOR=vendor',
                                     'TARGET_PRODUCT=' + product], input=src, cwd=ANDROID,
                                    text=True, capture_output=True, check=True).stdout.split()
            rules = [pair for pair in output if pair.split(':')[1].endswith('/ueventd.rc')]
            self.assertEqual(len(rules), 1)
            data = (ANDROID / rules[0].split(':')[0]).read_text()
            entries = [line.partition('#')[0].split() for line in data.splitlines()]
            matches = [row for row in entries if row and fnmatchcase('/dev/qseecom', row[0])]
            override = any('set_wlan_mac' in entry for entry in output)
            if product in ('whyred', 'control'):
                self.assertEqual(matches, [])
                self.assertTrue(override)
                self.assertTrue(rules[0].endswith(':vendor/ueventd.rc'))
                continue
            self.assertFalse(override)
            self.assertEqual(rules[0], f'{DEVICE}/ueventd.rc:vendor/etc/ueventd.rc')
            self.assertEqual(matches, [['/dev/qseecom', '0660', 'system', 'drmrpc']])
            rfkill = [row for row in entries if row and fnmatchcase('/dev/rfkill', row[0])]
            self.assertEqual(rfkill, [['/dev/rfkill', '0660', 'bluetooth', 'bluetooth']])
            contexts = (ANDROID / DEVICE / 'sepolicy/file_contexts').read_text().splitlines()
            self.assertEqual([line.split()[-1] for line in contexts if line.startswith('/') and
                              re.fullmatch(line.split()[0], '/dev/rfkill')],
                             ['u:object_r:bt_device:s0'])
            sysfs = [line.split() for line in data.splitlines() if line.startswith('/sys/')]
            self.assertEqual({s[0] for s in sysfs}, {
                '/sys/class/backlight/backlight', '/sys/class/leds/white:status'})
            for fields in sysfs:
                self.assertEqual(fields[1:], ['brightness', '0660', 'system', 'system'])

    def test_qseecom_target_files(self):
        check = runpy.run_path(str(ANDROID.parent / 'scripts/check-tulip-qseecom.py'))['check']
        vendor = 'VENDOR/etc/ueventd.rc'
        contexts = 'VENDOR/etc/selinux/vendor_file_contexts'
        files = {'VENDOR/build.prop': 'ro.product.vendor.device=tulip\n',
                 'SYSTEM/etc/ueventd.rc': 'import /vendor/etc/ueventd.rc\nimport /odm/etc/ueventd.rc\n',
                 vendor: (ANDROID / DEVICE / 'ueventd.rc').read_text(),
                 contexts: '/dev/qseecom -c u:object_r:tee_device:s0\n'}
        header = '#define AID_SYSTEM 1000\n#define AID_DRMRPC 1026 /* drm rpc */\n'

        def verify(changes, aids=header):
            buf = io.BytesIO()
            with ZipFile(buf, 'w') as package:
                for name, value in {**files, **changes}.items():
                    if value is not None:
                        package.writestr(name, value)
            with ZipFile(buf) as package:
                check(package, aids)

        verify({})
        for name, value in [('VENDOR/build.prop', 'ro.product.vendor.device=whyred'),
                            ('SYSTEM/etc/ueventd.rc', '# import /vendor/etc/ueventd.rc'),
                            (vendor, None), (vendor, files[vendor].replace('0660', '0666')),
                            (vendor, files[vendor].replace('drmrpc', 'system')),
                            ('ODM/etc/ueventd.rc', '/dev/qsee* 0666 root root'),
                            ('VENDOR/ueventd.rc', files[vendor]), (contexts, None),
                            (contexts, files[contexts].replace('tee_device', 'device'))]:
            with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                verify({name: value})
        for aids in (header.replace('1026', '1025'), header.replace('1000', '0'), '/*' + header + '*/'):
            with self.subTest(aids=aids), self.assertRaises(ValueError):
                verify({}, aids)

    def test_pmic_paths(self):
        root = ANDROID.parent
        tree = runpy.run_path(str(root / 'scripts/tulip-vendor-dtb.py'))['tree']
        rules = (ANDROID / DEVICE / 'sepolicy/genfs_contexts').read_text()
        for panel in ('', '-shenchao'):
            dt = tree((root / f'dtbs/sdm636-xiaomi-tulip{panel}.dtb').read_bytes())
            for pmic, node, kind in ((0, 'rtc@6000', 'rtc'), (0, 'battery@4000', 'power'),
                                     (0, 'charger@1000', 'power'), (3, 'pwm', 'lights'),
                                     (3, 'leds@d800', 'lights')):
                path = f'/soc@0/spmi@800f000/pmic@{pmic}/{node}'
                self.assertEqual(dt[path].get('status', b'okay\0'), b'okay\0')
                platform = (f'/soc@0/800f000.spmi/spmi-0/0-0{pmic}/'
                            f'800f000.spmi:pmic@{pmic}:{node}/')
                self.assertTrue(any(platform in line and f'sysfs_{kind}:s0' in line
                                    for line in rules.splitlines()))
            self.assertEqual(dt['/soc@0/spmi@800f000/pmic@3/leds@d800']['label'], b'backlight\0')
            led = dt['/soc@0/spmi@800f000/pmic@3/pwm/led@3']
            self.assertEqual(led['function'], b'status\0')
            self.assertEqual(led['color'], bytes(4))

    def config(self, *args):
        cmd = ['make', '-s', '-f', '-', 'TARGET_COPY_OUT_RAMDISK=ramdisk',
               'TARGET_COPY_OUT_VENDOR=vendor', 'TARGET_PRODUCT=tulip_demo', *args]
        result = subprocess.run(cmd, input=MAKEFILE, cwd=ANDROID, text=True,
                                capture_output=True, check=True)
        kernel, copies, flags, sizes, groups = result.stdout.strip().splitlines()
        self.assertNotIn('androidboot.selinux=permissive', kernel)
        paths = {}
        for pair in copies.split():
            src, dst = pair.split(':', 1)
            self.assertNotIn(dst, paths)
            paths[dst] = ANDROID / src
        self.assertEqual(paths['ramdisk/fstab.tulip'], paths['vendor/etc/fstab.tulip'])
        self.assertFalse(any(arg.startswith('androidboot.super_partition=') for arg in kernel.split()))
        if paths['ramdisk/fstab.tulip'].name == 'fstab.retrofit-f2fs':
            self.assertEqual(flags, 'false:true:true:true')
            self.assertEqual(sizes, '::67108864:system')
            self.assertEqual(groups, 'fixture:50331648:system system_ext product vendor odm')
        else:
            self.assertEqual(flags, 'false:::')
            self.assertEqual(sizes, '3221225472:2147483648::')
            self.assertEqual(groups, '::')
        return kernel.split(), paths

    def test_tulip_enforcing_boot_arguments(self):
        for product in ('tulip', 'tulip_demo', 'lineage_tulip'):
            for layout in ('fstab.ramdisk', 'fstab.retrofit-f2fs'):
                with self.subTest(product=product, layout=layout):
                    args, paths = self.config(f'TARGET_PRODUCT={product}',
                                              f'TULIP_FSTAB={DEVICE}/{layout}', *LP)
                    self.assertFalse({'enforcing=0', 'selinux=0', 'androidboot.selinux=permissive'} & set(args))
                    self.assertEqual(paths['ramdisk/fstab.tulip'].name, layout)

    def test_default_and_init(self):
        cmd, paths = self.config()
        self.assertIn('androidboot.hardware=tulip', cmd)
        self.assertNotIn('androidboot.super_partition=system', cmd)
        self.assertEqual(paths['ramdisk/fstab.tulip'].name, 'fstab.ramdisk')
        rc = paths['vendor/etc/init/hw/init.tulip.rc'].read_text()
        imports = [s.split()[1] for s in rc.splitlines() if s.startswith('import ')]
        self.assertEqual(imports, ['/vendor/etc/init/hw/init.tulip.usb.rc'])
        self.assertIn('setprop sys.usb.configfs 1', paths[imports[0][1:]].read_text())
        self.assertIn('setprop sys.usb.controller a800000.usb', rc)
        self.assertIn('on post-fs\n', paths['vendor/etc/init/init.modules.rc'].read_text())
        self.assertNotIn('start_remoteprocs.sh', rc)
        self.assertIn('    start tqftpserv\n', rc)
        self.assertIn('    start rmtfs\n', rc)
        self.assertIn('/dev/block/platform/soc@0/c0c4000.mmc/by-name -P -r -s', rc)
        for stage in ('--early', '--late'):
            self.assertIn('mount_all /vendor/etc/fstab.tulip ' + stage, rc)

    def test_usb_gadget(self):
        _, paths = self.config()
        rc = paths['vendor/etc/init/hw/init.tulip.rc'].read_text()
        usb = paths['vendor/etc/init/hw/init.tulip.usb.rc'].read_text()
        root = ANDROID.parent
        tree = runpy.run_path(str(root / 'scripts/tulip-vendor-dtb.py'))['tree']
        for panel in ('', '-shenchao'):
            dt = tree((root / f'dtbs/sdm636-xiaomi-tulip{panel}.dtb').read_bytes())
            controllers = []
            for path, node in dt.items():
                if b'snps,dwc3' not in node.get('compatible', b'').split(b'\0'):
                    continue
                parent = dt[path.rsplit('/', 1)[0]]
                if any(n.get('status', b'okay\0') not in (b'okay\0', b'ok\0') for n in (node, parent)):
                    continue
                self.assertEqual(parent['ranges'], b'')
                self.assertEqual(node['dr_mode'], b'peripheral\0')
                self.assertEqual(node['phys'], dt['/soc@0/phy@c012000']['phandle'])
                self.assertEqual(dt['/soc@0/phy@c012000']['status'], b'okay\0')
                addr = int.from_bytes(node['reg'][:4], 'big')
                controllers.append(f'{addr:x}.' + path.rsplit('/', 1)[1].split('@')[0])
            self.assertEqual(controllers, [line.split()[2] for line in rc.splitlines()
                                           if line.strip().startswith('setprop sys.usb.controller ')])
        self.assertNotIn('mount configfs ', usb)
        setup = usb.split('on post-fs\n', 1)[1].split('\non ', 1)[0].strip().splitlines()
        self.assertEqual(setup[-1].strip(), 'setprop sys.usb.configfs 1')
        commands = [line.split() for line in setup]
        for function in ('adb', 'mtp', 'ptp'):
            create = ['mkdir', '/config/usb_gadget/g1/functions/ffs.' + function]
            mount = ['mount', 'functionfs', function, '/dev/usb-ffs/' + function]
            self.assertLess(commands.index(create), [c[:4] for c in commands].index(mount))

    def test_transfer_directory(self):
        d = ANDROID / DEVICE
        rc = (d / 'init.tulip.rc').read_text()
        path = '/data/vendor/tmp/tqftpserv'
        self.assertLess(rc.index('mkdir ' + path + ' 0700 root root'),
                        rc.index('restorecon_recursive ' + path))
        self.assertLess(rc.index('restorecon_recursive ' + path), rc.index('start tqftpserv'))
        policy = d.parent / 'shared/sepolicy'
        context = 'vendor_tqftpserv_transfer_file'
        self.assertIn(path + '(/.*)? u:object_r:' + context + ':s0',
                      (policy / 'file_contexts').read_text())
        rules = (policy / 'tqftpserv.te').read_text().splitlines()
        changes = [r for r in rules if r.startswith('allow ') and
                   any(p in r.split() for p in ('rename', 'unlink', 'remove_name'))]
        self.assertEqual(len(changes), 2)
        self.assertTrue(all(r.startswith('allow tqftpserv ' + context + ':') for r in changes))

    def test_remoteproc_ownership(self):
        src = '''LOCAL_PATH := device/generic/sdm660/shared
include device/generic/sdm660/shared/device.mk
all:
\t@echo '$(PRODUCT_PACKAGES) $(PRODUCT_COPY_FILES)'
'''
        for product in ('tulip', 'tulip_demo', 'lineage_tulip', 'control'):
            parts = subprocess.run(['make', '-s', '-f', '-', 'TARGET_PRODUCT=' + product],
                                   input=src, cwd=ANDROID, text=True, capture_output=True,
                                   check=True).stdout.split()
            self.assertTrue({'rmtfs', 'tqftpserv'} <= set(parts))
            for name in ('pd-mapper', 'qrtr-cfg', 'qrtr-ns', 'init.vendor.rc', 'start_remoteprocs.sh'):
                self.assertEqual(any(p == name or p.endswith('/' + name) for p in parts),
                                 product == 'control', (product, name))

    def test_retrofit_rejects_unverified_layouts(self):
        for inputs, message in (((), 'TULIP_LP_BLOCK_DEVICES'),
                                ((LP[0],), 'TULIP_LP_GROUP'),
                                ((*LP, 'TULIP_LP_BLOCK_DEVICES=system vendor'), 'TULIP_LP_BLOCK_DEVICES'),
                                ((*LP, 'TULIP_LP_GROUP_BYTES=67108864'), 'TULIP_LP_GROUP_BYTES'),
                                ((*LP, 'AB_OTA_UPDATER=true'), 'AB_OTA_UPDATER'),
                                ((*LP, 'PRODUCT_RETROFIT_DYNAMIC_PARTITIONS=true'), 'retrofit OTA')):
            with self.subTest(inputs=inputs):
                result = subprocess.run(['make', '-s', '-f', '-',
                                         f'TULIP_FSTAB={DEVICE}/fstab.retrofit-f2fs', *inputs],
                                        input=MAKEFILE, cwd=ANDROID, text=True, capture_output=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)

    def test_retrofit(self):
        _, paths = self.config('TARGET_PRODUCT=tulip', f'TULIP_FSTAB={DEVICE}/fstab.retrofit-f2fs', *LP)
        data = paths['vendor/etc/fstab.tulip'].read_text()
        self.assertNotIn('formattable', data)
        rows = [line.split() for line in data.splitlines() if line and line[0] != '#']
        self.assertTrue(all(len(row) == 5 for row in rows))
        by_mount = {row[1]: row for row in rows}
        self.assertEqual(len(by_mount), len(rows))
        for name in ('system', 'system_ext', 'product', 'vendor', 'odm'):
            row = by_mount['/' + name]
            self.assertEqual((row[0], row[2], row[4]), (name, 'ext4', 'wait,logical,first_stage_mount'))
        self.assertEqual(by_mount['/metadata'][0], '/dev/block/by-name/logdump')
        for path in ('/data', '/cache'):
            self.assertEqual(by_mount[path][2], 'f2fs')
        self.assertIn('fileencryption=aes-256-xts:aes-256-cts:v2+emmc_optimized',
                      by_mount['/data'][4].split(','))
        diagnostic = (ANDROID / DEVICE / 'fstab.retrofit').read_text()
        self.assertNotIn(' /data ', diagnostic)
        self.assertIn('/metadata ext4 ro,', diagnostic)


if __name__ == '__main__':
    unittest.main()
