"""Offline regression tests for the packed Tulip retrofit boot image."""
import gzip
import hashlib
from pathlib import Path
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
import warnings
from zipfile import ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
VERIFY = ROOT / 'scripts/verify-tulip-retrofit-boot.py'
DEVICE = ROOT / 'android/device/generic/sdm660/tulip'
PREFIX = 'device/generic/sdm660/shared/prebuilt-kernel/android-mainline/'
TIANMA = 'sdm636-xiaomi-tulip.dtb'
SHENCHAO = 'sdm636-xiaomi-tulip-shenchao.dtb'
IMAGE = gzip.compress(b'synthetic kernel', mtime=0)
FSTAB = (DEVICE / 'fstab.retrofit-f2fs').read_bytes()
COMMAND = (b'init=/init androidboot.hardware=tulip androidboot.boot_devices=soc@0/c0c4000.mmc '
           b'androidboot.super_partition=system')
VOLUMES = b'odm product system system_ext vendor'
MISC = 'META/misc_info.txt'
DYNAMIC = 'META/dynamic_partitions_info.txt'
META = (b'use_dynamic_partitions=true\nsuper_metadata_device=system\n'
        b'super_block_devices=system vendor\nsuper_system_device_size=3221225472\n'
        b'super_vendor_device_size=2147483648\nsuper_partition_size=5368709120\n'
        b'super_partition_groups=main\nsuper_main_group_size=5364514816\n'
        b'super_main_partition_list=system system_ext product vendor odm\n'
        b'dynamic_partition_list=' + VOLUMES + b'\n')
BOOT_META = (b'boot_images=boot.img\nboot_size=0x04000000\nmkbootimg_args=\n'
             b'mkbootimg_version_args=--os_version 16 --os_patch_level 2025-06-05\n'
             b'recovery_api_version=3\nfstab_version=2\n')


def sparse(blocks, kind=0xcac3, payload=b''):
    return (struct.pack('<I4H4I', 0xed26ff3a, 1, 0, 28, 12, 4096, blocks, 1, 0)
            + struct.pack('<2H2I', kind, 0, blocks, 12 + len(payload)) + payload)


def entry(name, data=b''):
    mode = 0o100755 if name == b'init' else 0o100644
    fields = (1, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(name) + 1, 0)
    header = b'070701' + b''.join(b'%08x' % n for n in fields) + name + b'\0'
    return header + bytes(-len(header) % 4) + data + bytes(-len(data) % 4)


def init_elf(machine=183):
    init = bytearray(120)
    init[:6] = b'\x7fELF\x02\x01'
    struct.pack_into('<H', init, 18, machine)
    struct.pack_into('<Q', init, 32, 64)
    struct.pack_into('<HH', init, 54, 56, 1)
    struct.pack_into('<I', init, 64, 1)
    return bytes(init)


def ramdisk(fstab=FSTAB, extra=b'', tail=b'', machine=183):
    return gzip.compress(entry(b'init', init_elf(machine)) + entry(b'fstab.tulip', fstab) + extra
                         + entry(b'TRAILER!!!') + tail, mtime=0)


def boot(kernel, archive=None, cmd=COMMAND):
    if archive is None:
        archive = ramdisk()
    header = bytearray(4096)
    struct.pack_into('<8s8I', header, 0, b'ANDROID!', len(kernel), 0x8000, len(archive),
                     0x1000000, 0, 0, 0x100, 4096)
    header[64:64 + len(cmd)] = cmd
    return bytes(header) + kernel + bytes(-len(kernel) % 4096) + archive + bytes(-len(archive) % 4096)


def checksums(files):
    return b''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n'.encode()
                    for name, data in files.items() if name != 'SHA256SUMS')


class RetrofitBoot(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(work.cleanup)
        self.target = Path(work.name) / 'target-files.zip'
        self.prebuilt = Path(work.name) / 'prebuilt.zip'
        self.inputs = {PREFIX + 'Image.gz': IMAGE}
        for name in (TIANMA, SHENCHAO):
            self.inputs[PREFIX + name] = (ROOT / 'dtbs' / name).read_bytes()
        self.inputs['SHA256SUMS'] = checksums(self.inputs)
        self.kernel = IMAGE + self.inputs[PREFIX + TIANMA]
        self.files = {'IMAGES/boot.img': boot(self.kernel), 'BOOT/kernel': self.kernel,
                      'BOOT/RAMDISK/init': init_elf(),
                      'BOOT/cmdline': COMMAND + b'\n', 'BOOT/RAMDISK/fstab.tulip': FSTAB,
                      'BOOT/base': b'0x00000000\n', 'BOOT/pagesize': b'4096\n',
                      'VENDOR/etc/fstab.tulip': FSTAB, MISC: BOOT_META + META, DYNAMIC: META,
                      'VENDOR/build.prop': b'ro.product.vendor.device=tulip\n',
                      'VENDOR/etc/init/hw/init.tulip.rc': (DEVICE / 'init.tulip.rc').read_bytes()}
        for name in VOLUMES.decode().split():
            self.files[f'IMAGES/{name}.img'] = bytes(4096)

    def check(self, error=None, *, panel='tianma', changes=None, extra=(), inputs=None):
        with ZipFile(self.target, 'w') as target, ZipFile(self.prebuilt, 'w') as prebuilt:
            for name, data in {**self.files, **(changes or {})}.items():
                if data is not None:
                    target.writestr(name, data)
            with warnings.catch_warnings():
                warnings.filterwarnings('ignore', 'Duplicate name:')
                for name, data in extra:
                    target.writestr(name, data)
            for name, data in {**self.inputs, **(inputs or {})}.items():
                if data is not None:
                    prebuilt.writestr(name, data)
        result = subprocess.run([sys.executable, '-I', '-B', VERIFY, self.target, self.prebuilt,
                                 '--panel', panel], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, int(error is not None), result.stderr + result.stdout)
        if error:
            self.assertEqual(result.stdout, '')
            self.assertIn(error, result.stderr)
            self.assertNotIn('Traceback', result.stderr)
        else:
            self.assertIn('PASS', result.stdout)
            self.assertIn(panel, result.stdout)
            self.assertIn(hashlib.sha256(self.files['IMAGES/boot.img']).hexdigest(), result.stdout)

    def test_both_native_panels(self):
        self.check()
        kernel = IMAGE + self.inputs[PREFIX + SHENCHAO]
        self.files.update({'IMAGES/boot.img': boot(kernel), 'BOOT/kernel': kernel})
        self.check(panel='shenchao')
        self.check('packed kernel', panel='tianma')

    def test_packed_image_is_authoritative(self):
        for altered in (self.kernel[:-1], self.kernel + b'\0', b'X' + self.kernel[1:],
                        self.kernel + self.inputs[PREFIX + SHENCHAO]):
            with self.subTest(size=len(altered)):
                self.check('packed kernel', changes={'IMAGES/boot.img': boot(altered)})
        self.check('BOOT/kernel', changes={'BOOT/kernel': IMAGE})

    def test_prebuilt_checksums_and_paths(self):
        self.check('SHA256SUMS', inputs={PREFIX + 'Image.gz': IMAGE + b'x'})
        self.check('SHA256SUMS', inputs={'SHA256SUMS': self.inputs['SHA256SUMS'] * 2})
        self.check('missing', inputs={PREFIX + TIANMA: None, TIANMA: self.inputs[PREFIX + TIANMA]})
        self.check('ambiguous ZIP', inputs={'../Image.gz': IMAGE})

    def test_relabelled_panel_even_with_updated_manifest(self):
        self.inputs[PREFIX + TIANMA] = self.inputs[PREFIX + SHENCHAO]
        self.inputs['SHA256SUMS'] = checksums(self.inputs)
        wrong = IMAGE + self.inputs[PREFIX + TIANMA]
        self.check('native panel', changes={'IMAGES/boot.img': boot(wrong), 'BOOT/kernel': wrong})

    def test_header_geometry_and_truncation(self):
        for offset, value, issue in [(12, 0x80000, 'geometry'), (20, 0x2000000, 'geometry'),
                                     (32, 0x200, 'geometry'), (36, 2048, 'geometry'),
                                     (40, 1, 'header v0'), (16, 1 << 25, 'truncated')]:
            with self.subTest(offset=offset):
                data = bytearray(self.files['IMAGES/boot.img'])
                struct.pack_into('<I', data, offset, value)
                self.check(issue, changes={'IMAGES/boot.img': data})

    def test_enforcing_selection_in_both_command_lines(self):
        for cmd in (COMMAND + b' enforcing=0', COMMAND + b' androidboot.selinux=permissive',
                    COMMAND + b' androidboot.slot_suffix=_a', COMMAND.replace(b'=system', b'=vendor'),
                    COMMAND + b' androidboot.super_partition=system'):
            with self.subTest(cmd=cmd):
                self.check('boot', changes={'IMAGES/boot.img': boot(self.kernel, cmd=cmd), 'BOOT/cmdline': cmd})
        self.check('BOOT/cmdline', changes={'BOOT/cmdline': COMMAND + b' selinux=0'})
        altered = bytearray(self.files['IMAGES/boot.img'])
        altered[608:618] = b' selinux=0'
        self.check('command line', changes={'IMAGES/boot.img': altered})

    def test_dynamic_layout_evidence(self):
        for change in (META.replace(b'=true', b'=false'), META.replace(b'device=system', b'device=vendor')):
            self.check('A-only', changes={MISC: BOOT_META + change})
        self.check('five', changes={MISC: BOOT_META + META.replace(b'list=odm', b'list=vendor')})
        self.check('ambiguous', changes={DYNAMIC: META + b'use_dynamic_partitions=false\n'})
        self.check('Tulip vendor', changes={'VENDOR/build.prop': b'ro.product.vendor.device=emu64a\n'})
        self.check('missing', changes={'IMAGES/odm.img': None})
        self.check('A-only', changes={'IMAGES/vendor_boot.img': b'other'})

    def test_independent_dynamic_partition_metadata(self):
        for path in (MISC, DYNAMIC):
            self.check('missing', changes={path: None})
            for line, error in [(b'super_partition_groups=main\n', 'super groups'),
                                (b'super_block_devices=system vendor\n', 'backing device'),
                                (b'super_vendor_device_size=2147483648\n', 'device_size'),
                                (b'use_dynamic_partitions=true\n', 'A-only')]:
                with self.subTest(path=path, line=line):
                    self.check(error, changes={path: self.files[path].replace(line, b'')})
        self.check('conflicting', changes={DYNAMIC: META.replace(b'5364514816', b'5358223360')})
        self.check('conflicting', changes={DYNAMIC: META.replace(b'main', b'other')})

    def test_a_only_flags(self):
        for field in (b'ab_update', b'virtual_ab', b'virtual_ab_retrofit', b'virtual_ab_compression',
                      b'dynamic_partition_retrofit', b'build_retrofit_dynamic_partitions_ota_package'):
            for path in (MISC, DYNAMIC):
                with self.subTest(path=path, field=field):
                    self.check('A-only', changes={path: self.files[path] + field + b'=true\n'})
        explicit = b'ab_update=false\ndynamic_partition_retrofit=false\nvirtual_ab=false\n'
        self.check(changes={MISC: BOOT_META + META + explicit})
        self.check('A-only', changes={'META/ab_partitions.txt': b'boot\n'})

    def test_android16_nonsparse_flags(self):
        line = b'build_non_sparse_super_partition=true\n'
        self.check(changes={MISC: BOOT_META + META + line * 2, DYNAMIC: META + line * 2})
        self.check('ambiguous', changes={DYNAMIC: META + line + b'build_non_sparse_super_partition=false\n'})
        self.check('ambiguous', changes={DYNAMIC: META + b'use_dynamic_partitions=true\n'})

    def test_device_group_sizes(self):
        for old, new, error in [(b'3221225472', b'0', 'device_size'), (b'3221225472', b'123', 'alignment'),
                                (b'5368709120', b'5368708608', 'device sum'),
                                (b'5364514816', b'5368709120', 'LP metadata'),
                                (b'5364514816', b'-1', 'group_size'), (b'5364514816', b'16384', 'exceed'),
                                (b'system vendor\n', b'system userdata\n', 'backing device'),
                                (b'system vendor\n', b'system system\n', 'backing device'),
                                (b'vendor odm\n', b'vendor vendor\n', 'super groups')]:
            with self.subTest(field=old, value=new):
                changed = META.replace(old, new)
                self.check(error, changes={MISC: BOOT_META + changed, DYNAMIC: changed})

    def test_two_groups_and_one_backing_device(self):
        meta = META.replace(b'system vendor\n', b'system\n').replace(b'super_vendor_device_size=2147483648\n', b'')
        meta = meta.replace(b'5368709120', b'3221225472').replace(b'5364514816', b'2147483648')
        meta = meta.replace(b'groups=main', b'groups=main aux').replace(b' vendor odm\n', b'\n')
        meta += b'super_aux_partition_list=vendor odm\nsuper_aux_group_size=8192\n'
        self.check(changes={MISC: BOOT_META + meta, DYNAMIC: meta})
        aligned = meta + b'super_partition_alignment=1048576\n'
        self.check('exceed', changes={MISC: BOOT_META + aligned, DYNAMIC: aligned})

    def test_expanded_image_sizes(self):
        for img in (sparse(2), sparse(1, 0xcac1, bytes(4096)), sparse(2, 0xcac2, b'abcd')):
            self.check(changes={'IMAGES/system.img': img})
        self.check('exceed', changes={'IMAGES/system.img': sparse(5364514816 // 4096)})
        self.check('unaligned', changes={'IMAGES/odm.img': b'short raw'})
        for bad in (sparse(1)[:20], sparse(0), sparse(1)[:-1], sparse(1) + b'garbage',
                    sparse(1, 0xcac1), sparse(2)[:28] + sparse(1)[28:]):
            self.check('sparse', changes={'IMAGES/product.img': bad})

    def test_boot_selection(self):
        for key in (b'no_boot', b'init_boot', b'vendor_boot', b'vendor_kernel_boot', b'recovery_as_boot',
                    b'lz4_ramdisks'):
            self.check('A-only', changes={MISC: self.files[MISC] + key + b'=true\n'})
        for images in (b'boot-other.img', b'boot-other.img boot.img', b'boot.img boot-other.img', b''):
            self.check('A-only', changes={MISC: self.files[MISC].replace(b'boot.img', images)})
        self.check('A-only', changes={'IMAGES/vendor_kernel_boot.img': b'other'})
        self.check('A-only', changes={'INIT_BOOT/RAMDISK/init': b'other'})

    def test_rebuild_geometry(self):
        for name in ('BOOT/base', 'BOOT/kernel', 'BOOT/pagesize', 'BOOT/cmdline'):
            self.check('missing', changes={name: None})
        self.check('geometry', changes={'BOOT/base': b'0x10000000\n'})
        self.check('geometry', changes={'BOOT/pagesize': b'2048\n'})
        self.check('boot_size', changes={MISC: self.files[MISC].replace(b'0x04000000', b'33554432')})
        self.check(changes={MISC: self.files[MISC].replace(b'0x04000000', b'67108864')})

    def test_mkbootimg_overrides(self):
        def args(value):
            return {MISC: self.files[MISC].replace(b'mkbootimg_args=\n', b'mkbootimg_args=' + value + b'\n')}
        self.check(changes=args(b'--header_version 0 --tags_offset=0x100 --ramdisk_offset 0x1000000'))
        for value in (b'--cmdline "selinux=0"', b'--kernel replacement', b'--header_version=3',
                      b'--base 0x10000000', b'--tags_offset 0x200', b'--ramdisk_offset 0x100000'):
            self.check('mkbootimg_args', changes=args(value))
        self.check('version_args', changes={MISC: self.files[MISC].replace(b'--os_version', b'--cmdline')})

    def test_linked_logical_image_or_parent(self):
        link = ZipInfo('IMAGES/odm.img')
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        self.check('unsupported', changes={'IMAGES/odm.img': None}, extra=[(link, b'vendor.img')])
        self.check('ambiguous ZIP parent', changes={'IMAGES': b'not a directory'})

    def test_declared_and_packed_fstab(self):
        self.check('staged ramdisk', changes={'BOOT/RAMDISK/fstab.tulip': FSTAB + b'\n'})
        self.check('packed ramdisk', changes={'IMAGES/boot.img': boot(self.kernel, ramdisk(FSTAB + b'\n'))})
        for bad in ((DEVICE / 'fstab.ramdisk').read_bytes(), FSTAB.replace(b'ro,barrier', b'rw,barrier'),
                    FSTAB.replace(b'fileencryption=', b'encryptable=')):
            self.check('vendor', changes={'BOOT/RAMDISK/fstab.tulip': bad, 'VENDOR/etc/fstab.tulip': bad,
                                          'IMAGES/boot.img': boot(self.kernel, ramdisk(bad))})
        self.check('early/late', changes={'VENDOR/etc/init/hw/init.tulip.rc': b'on fs\n'})

    def test_competing_files(self):
        for name in ('BOOT/bootconfig', 'ODM/etc/fstab.tulip', 'ROOT/fstab.qcom'):
            self.check('competing', changes={name: FSTAB})
        for name in (b'fstab.tulip', b'first_stage_ramdisk/fstab.tulip', b'fstab.qcom', b'bootconfig'):
            self.check('competing', changes={'IMAGES/boot.img': boot(self.kernel, ramdisk(extra=entry(name, FSTAB)))})

    def test_staged_init_identity(self):
        self.check('missing BOOT/RAMDISK/init', changes={'BOOT/RAMDISK/init': None})
        self.check('staged init differs', changes={'BOOT/RAMDISK/init': init_elf() + b'X'})
        self.check('ARM', changes={'BOOT/RAMDISK/init': init_elf(62),
                                   'IMAGES/boot.img': boot(self.kernel, ramdisk(machine=62))})

    def test_ramdisk_format_and_init(self):
        for archive, error in [(ramdisk() + ramdisk(), 'single'),
                               (ramdisk(tail=entry(b'fstab.tulip')), 'trailer'), (ramdisk()[:-5], 'single')]:
            self.check(error, changes={'IMAGES/boot.img': boot(self.kernel, archive)})

    def test_ambiguous_archive(self):
        self.check('ambiguous ZIP', extra=[('IMAGES/boot.img', b'other')])
        self.check('ambiguous ZIP', changes={'IMAGES/./boot.img': b'other'})
        link = ZipInfo('IMAGES/boot.img')
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        self.check('unsupported', changes={'IMAGES/boot.img': None}, extra=[(link, b'other')])


if __name__ == '__main__':
    unittest.main()
