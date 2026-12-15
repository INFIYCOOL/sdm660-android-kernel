import io
import os
from pathlib import Path
import runpy
import struct
import subprocess
import tempfile
import unittest
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DEMO = runpy.run_path(str(HERE / "tulip_demo.py"))
GUEST = runpy.run_path(str(HERE / "android_second_stage.py"))
DEVICE = ROOT / "android/device/generic/sdm660"
# Offline historical regressions remain available. CI always supplies its own fixture set.
if "TULIP_QEMU_FIXTURES" in os.environ:
    fixtures = Path(os.environ["TULIP_QEMU_FIXTURES"]).resolve()
    PREBUILTS = fixtures / "current"
    PHYSICAL = fixtures / "tulip-android.img"
    LOGICAL = fixtures / "tulip-retrofit.img"
    PHYSICAL_LOG = fixtures / "physical/android-first-stage.log"
else:
    archive = ROOT / "handoff/tulip-7.3.6"
    PREBUILTS = ROOT / "out-73"
    PHYSICAL = archive / "images/boot-tulip-android-7.3.6-physical.img"
    LOGICAL = archive / "images/boot-tulip-android-7.3.6-logical-system.img"
    PHYSICAL_LOG = archive / "logs/physical.log"
FSTAB = (DEVICE / "tulip/fstab.ramdisk").read_bytes()


def package(changes):
    entries = {"META/misc_info.txt": b"vintf_enforce=true\n", "META/kernel_version.txt": b"7.3.8\n",
               "META/kernel_configs.txt": b"CONFIG_SECURITY_SELINUX=y\n", "VENDOR/etc/fstab.tulip": FSTAB,
               "VENDOR/build.prop": b"ro.product.vendor.device=tulip\n"}
    entries.update({f"IMAGES/{name}.img": b"metadata fixture only" for name in DEMO["LIMIT"]})
    entries.update(changes)
    stream = io.BytesIO()
    with ZipFile(stream, "w") as z:
        for path, data in entries.items():
            z.writestr(path, data)
    return ZipFile(stream)


class TargetFiles(unittest.TestCase):
    def test_metadata_accepts_tulip(self):
        with package({}) as z:
            self.assertEqual(DEMO["validate_product"](z), DEMO["physical_fstab"](FSTAB))

    def test_reject_emulator_retrofit_and_skipped_vintf(self):
        for changes in ({"META/kernel_version.txt": b"7.3.6"}, {"../outside": b"untrusted member"}, {"VENDOR/build.prop": b"ro.product.vendor.device=emu64a"},
                        {"META/misc_info.txt": b"vintf_enforce=false"}, {"META/kernel_configs.txt": b""},
                        {"META/misc_info.txt": b"vintf_enforce=true\nab_update=true\n"}, {"IMAGES/product.img": b"another partition"},
                        {"VENDOR/etc/fstab.tulip": (DEVICE / "tulip/fstab.logical").read_bytes()}):
            with self.subTest(changes=list(changes)), package(changes) as z, self.assertRaises(ValueError):
                DEMO["validate_product"](z)

    def test_physical_console_evidence_is_separate(self):
        lines = PHYSICAL_LOG.read_text().split("ANDROID FIRST STAGE HANDOFF PASS", 1)[0].splitlines()
        self.assertFalse(GUEST["judge"](lines, physical=True)[0])
        entered = [*lines, "init: init second stage started!"]
        self.assertTrue(GUEST["judge"](entered, physical=True)[0])
        self.assertFalse(GUEST["judge"](entered)[0])
        wrong = [l.replace("source=/dev/block/by-name/vendor", "source=/dev/block/by-name/system") for l in entered]
        self.assertFalse(GUEST["judge"](wrong, physical=True)[0])
        self.assertFalse(GUEST["judge"]([*entered, "Kernel panic"], physical=True)[0])

    def test_known_board_boot_and_layout(self):
        entries = DEMO["physical_fstab"](FSTAB)
        DEMO["check_boot"](PHYSICAL, PREBUILTS, "shenchao", entries)
        with self.assertRaisesRegex(ValueError, "physical-layout"):
            DEMO["check_boot"](LOGICAL, PREBUILTS, "shenchao", entries)


class ModuleIndexes(unittest.TestCase):
    def setUp(self):
        self.names = ["base", "aux", "bus", "driver"]
        self.deps = {"base": set(), "aux": set(), "bus": {"base"}, "driver": {"bus", "aux", "base"}}
        self.files = {"modules.load": b"base.ko\naux.ko\nbus.ko\ndriver.ko\n",
                      "modules.dep": (b"driver.ko: bus.ko aux.ko base.ko\n"
                                      b"bus.ko: base.ko\nbase.ko:\naux.ko:\n"),
                      "modules.alias": b"", "modules.softdep": b""}

    def check(self, changes, mount=""):
        DEMO["check_module_index"]({**self.files, **changes}.get, self.names, mount, self.deps)

    def test_android_paths_and_independent_dependencies(self):
        self.check({})
        for mount in ("", "/vendor"):
            prefix = (mount + "/lib/modules/").encode()
            dep = self.files["modules.dep"].replace(b"bus.ko aux.ko", b"aux.ko bus.ko")
            absolute = b"".join(b" ".join(prefix + token for token in row.split()) + b"\n"
                                for row in dep.splitlines())
            with self.subTest(mount=mount):
                self.check({"modules.dep": absolute}, mount)

    def test_one_load_basename_per_line(self):
        load = self.files["modules.load"]
        for bad in (load.replace(b"\n", b" "), load.replace(b"\n", b"\t", 1),
                    load.replace(b"\n", b"\r\n"), load.replace(b"\n", b"\n\n", 1),
                    load.replace(b"base.ko\naux.ko", b"aux.ko\nbase.ko"), load.rstrip(b"\n")):
            with self.subTest(load=bad), self.assertRaisesRegex(ValueError, "modules.load"):
                self.check({"modules.load": bad})

    def test_duplicate_and_malformed_dependencies(self):
        dep = self.files["modules.dep"]
        for bad in (dep + b"/lib/modules/base.ko:\n", dep.removesuffix(b"aux.ko:\n"),
                    dep.replace(b"bus.ko: base.ko", b"bus.ko: base.ko /lib/modules/base.ko"),
                    dep.replace(b"base.ko:", b"base.ko: base.ko"),
                    dep.replace(b": ", b":", 1), dep.replace(b": ", b":\t", 1),
                    dep.replace(b": ", b":  ", 1), dep.replace(b"\n", b"\r\n")):
            with self.subTest(dep=bad), self.assertRaises(ValueError):
                self.check({"modules.dep": bad})

    def test_reverse_load_requires_prerequisites_first(self):
        # Android would visit bus before its prerequisite base with this order.
        bad = self.files["modules.dep"].replace(b"bus.ko aux.ko base.ko", b"base.ko aux.ko bus.ko")
        with self.assertRaisesRegex(ValueError, "dependency order"):
            self.check({"modules.dep": bad})


class ProductAssembly(unittest.TestCase):
    def setUp(self):
        out = ROOT / "out"
        out.mkdir(exist_ok=True)
        scratch = tempfile.TemporaryDirectory(dir=out)
        self.addCleanup(scratch.cleanup)
        self.work = Path(scratch.name)

    def test_demo_builds_the_expected_kernel_and_board(self):
        dest = self.work / "kernel"
        subprocess.run(["make", "--no-print-directory", "-C", ROOT / "android", "-f", "device/generic/sdm660/build/tasks/kernel.mk",
                        "TARGET_PRODUCT=tulip_demo", "TARGET_DEVICE=tulip", f"PREBUILT_KDIR={PREBUILTS}", f"PRODUCT_OUT={self.work}", dest], check=True)
        self.assertEqual(dest.read_bytes(), (PREBUILTS / "Image.gz").read_bytes() + (PREBUILTS / "sdm636-xiaomi-tulip-shenchao.dtb").read_bytes())

    def test_demo_enforcing_legacy_panel_unchanged(self):
        makefile = "include device/generic/sdm660/tulip/BoardConfig.mk\ninclude device/generic/sdm660/build/tasks/kernel.mk\nfacts:\n\t@printf '%s\\n' '$(DTB)' '$(BOARD_KERNEL_CMDLINE)'\n"
        def facts(product):
            return subprocess.check_output(["make", "--no-print-directory", "-C", ROOT / "android", "-f", "-", "TARGET_DEVICE=tulip",
                                            f"TARGET_PRODUCT={product}", "facts"], input=makefile, text=True)
        demo = facts("tulip_demo")
        self.assertIn("tulip-shenchao.dtb", demo)
        self.assertNotIn("androidboot.selinux=permissive", demo)
        self.assertIn("sdm636-xiaomi-tulip.dtb", facts("tulip"))

    def test_disposable_gpt_preserves_both_filesystems_byte_for_byte(self):
        system, vendor, disk = (self.work / n for n in ("system", "vendor", "disk"))
        system.write_bytes(b"s" * 512 + bytes(1 << 20) + b"e" * 512)
        vendor.write_bytes(b"v" * 512)
        DEMO["physical_disk"](disk, system, vendor)
        _, areas = GUEST["physical_layout"](disk)
        with disk.open("rb") as f:
            for name, raw in (("system", system), ("vendor", vendor)):
                offset, length = areas[name]
                f.seek(offset)
                self.assertEqual(f.read(length), raw.read_bytes())
        with self.assertRaises(FileExistsError):
            DEMO["physical_disk"](disk, system, vendor)

    def test_match_packed_images_not_just_target_files_metadata(self):
        system_props = b"ro.system.build.version.sdk=32\n"
        props = {"system": {"system/build.prop": system_props},
                 "vendor": {"build.prop": b"ro.product.vendor.device=tulip\n", "etc/fstab.tulip": FSTAB}}
        images = {}
        for name, files in props.items():
            staging = self.work / name
            for filename, data in files.items():
                path = staging / filename
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            image = self.work / (name + ".img")
            subprocess.run(["mke2fs", "-q", "-t", "ext4", "-b", "1024", "-d", staging, image, "8192"], check=True)
            images[name] = DEMO["raw_image"](image, name, self.work)
        with package({"SYSTEM/build.prop": system_props}) as z:
            fstab = DEMO["validate_product"](z)
            DEMO["match_image_metadata"](z, images["system"], images["vendor"], fstab)
            with self.assertRaisesRegex(ValueError, "VENDOR image properties"):
                DEMO["match_image_metadata"](z, images["system"], images["system"], fstab)
        with package({"SYSTEM/build.prop": b"ro.system.build.version.sdk=36\n"}) as z, self.assertRaisesRegex(ValueError, "SYSTEM image properties"):
            DEMO["match_image_metadata"](z, images["system"], images["vendor"], fstab)

    def test_modprobe_checks_executable_and_link_target_inside_ext4(self):
        system = self.work / "fs"
        binary = system / "system/bin/toolbox"
        binary.parent.mkdir(parents=True)
        loader = binary.with_name("modprobe")
        loader.symlink_to("toolbox")
        for number, mode in enumerate((None, 0o644, 0o755)):
            if mode:
                binary.write_bytes(b"dummy executable")
                binary.chmod(mode)
            image = self.work / f"system-{number}.img"
            subprocess.run(["mke2fs", "-q", "-t", "ext4", "-b", "1024", "-d", system, image, "8192"], check=True)
            if mode == 0o755:
                DEMO["check_modprobe"](image)
            else:
                with self.assertRaisesRegex(ValueError, "modprobe"):
                    DEMO["check_modprobe"](image)

    def test_vendor_module_indexes_resolve_inside_vendor(self):
        files = {"modules.load": b"rng-core.ko\nqcom-rng.ko\n", "modules.alias": b"", "modules.softdep": b"",
                 "modules.dep": b"/vendor/lib/modules/qcom-rng.ko: /vendor/lib/modules/rng-core.ko\n/vendor/lib/modules/rng-core.ko:\n"}
        names = ["rng-core", "qcom-rng"]
        deps = {"rng-core": set(), "qcom-rng": {"rng-core"}}
        DEMO["check_module_index"](files.get, names, "/vendor", deps)
        for key, bad in (("modules.dep", files["modules.dep"].replace(b"/vendor/", b"/system/")),
                         ("modules.dep", files["modules.dep"].replace(b": /vendor/lib/modules/rng-core.ko", b": missing.ko")),
                         ("modules.dep", files["modules.dep"].replace(b": /vendor/lib/modules/rng-core.ko", b":")),
                         ("modules.load", b"rng-core.ko\nrng-core.ko\n"), ("modules.alias", None)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                DEMO["check_module_index"]({**files, key: bad}.get, names, "/vendor", deps)

    def test_oversized_sparse_image_rejected_before_conversion(self):
        image = self.work / "bad.img"
        image.write_bytes(struct.pack("<I4H4I", 0xed26ff3a, 1, 0, 28, 12, 4096, (3 << 30) // 4096 + 1, 1, 0))
        with self.assertRaisesRegex(ValueError, "Expanded system"):
            DEMO["raw_image"](image, "system", self.work)
        self.assertFalse((self.work / "system.raw").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
