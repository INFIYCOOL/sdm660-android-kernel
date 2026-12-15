"""Check one Tulip AOSP target-files build; optionally boot its own images in QEMU."""

import argparse
import gzip
import hashlib
import lzma
import os
from pathlib import Path
import re
import runpy
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
from zipfile import BadZipFile, ZipFile

MIB = 1 << 20
LIMIT = {"boot": 64 * MIB, "system": 3072 * MIB, "vendor": 2048 * MIB}
ROOT = Path(__file__).resolve().parents[2]
DEVICE = ROOT / "android/device/generic/sdm660/tulip"


def properties(text):
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line and not line.startswith("#"))


def physical_fstab(data):
    entries = []
    for line in data.decode().splitlines():
        fields = line.partition("#")[0].split()
        if not fields:
            continue
        if len(fields) < 5:
            raise ValueError("Malformed Tulip fstab")
        src, target, kind, opts, flags = fields[:5]
        flags = set(flags.split(","))
        if "first_stage_mount" not in flags:
            continue
        if (target not in ("/system", "/vendor") or src != "/dev/block/by-name" + target
                or "ro" not in opts.split(",") or kind not in ("ext4", "erofs")
                or flags & {"logical", "slotselect", "slotselect_other"}):
            raise ValueError(f"Not the supported physical Tulip layout: {line}")
        entries.append(tuple(fields))
    if {row[1] for row in entries} != {"/system", "/vendor"}:
        raise ValueError("Tulip fstab must first-stage mount physical system and vendor")
    return entries


def validate_product(z):
    members = z.namelist()
    if len(members) != len(set(members)) or any(p.startswith("/") or "\\" in p or ".." in p.split("/") for p in members):
        raise ValueError("Unsafe or ambiguous target-files member paths")

    def small(name):
        if z.getinfo(name).file_size > MIB:
            raise ValueError(f"Unexpectedly large {name}")
        return z.read(name)

    devices = {properties(small(p).decode()).get("ro.product.vendor.device")
               for p in ("VENDOR/build.prop", "VENDOR/etc/build.prop") if p in members}
    if devices - {None} != {"tulip"}:
        raise ValueError("Expected a Tulip product's vendor build.prop, not an emulator or generic vendor")
    meta = properties(small("META/misc_info.txt").decode())
    if meta.get("vintf_enforce") != "true":
        raise ValueError("AOSP would skip VINTF compatibility checking for this product")
    if not all(small("META/" + name).strip() for name in ("kernel_version.txt", "kernel_configs.txt")):
        raise ValueError("AOSP needs the kernel version and configuration to check kernel compatibility")
    if (any(meta.get(k) == "true" for k in ("ab_update", "use_dynamic_partitions", "dynamic_partition_retrofit"))
            or any(f"IMAGES/{name}.img" in members for name in ("super", "super_empty", "system_ext", "product", "system_dlkm", "vendor_dlkm", "odm", "vendor_boot", "init_boot"))):
        raise ValueError("This demo profile supports only Tulip's physical A-only layout")
    for name in LIMIT:
        size = z.getinfo(f"IMAGES/{name}.img").file_size
        if not 0 < size <= LIMIT[name] + (0 if name == "boot" else 64 * MIB):
            raise ValueError(f"Invalid size for {name}.img")
    version = small("META/kernel_version.txt").decode().strip()
    if not re.fullmatch(r"7\.3\.8(?:-sdm660\+)?", version):
        raise ValueError(f"Expected Tulip 7.3.8 kernel metadata, got {version!r}")
    return physical_fstab(small("VENDOR/etc/fstab.tulip"))


def check_boot(boot, prebuilts, panel, expected_fstab):
    dtb = "sdm636-xiaomi-tulip-shenchao.dtb" if panel == "shenchao" else "sdm636-xiaomi-tulip.dtb"
    subprocess.run([sys.executable, "-I", "-B", ROOT / "scripts/verify-bootimg.py", boot,
                    "--image", prebuilts / "Image.gz", "--dtb", prebuilts / dtb, "--test-init", "--expect-page", "4096",
                    "--exact-ids", "--expect-msm-id", "0x159 0", "--expect-board-id", "0x40008 0"], check=True)
    with boot.open("rb") as f:
        header = f.read(1632)
        ksize, kaddr, rsize, raddr, second, _, tags, page = struct.unpack_from("<8I", header, 8)
        if (kaddr, raddr, second, tags) != (0x8000, 0x1000000, 0, 0x100):
            raise ValueError("Boot image does not use Tulip's stock load addresses")
        cmdline = header[64:576].split(b"\0", 1)[0] + header[608:1632].split(b"\0", 1)[0]
        args = cmdline.decode().split()
        if not {"androidboot.hardware=tulip", "androidboot.boot_devices=soc@0/c0c4000.mmc"} <= set(args):
            raise ValueError("Boot image does not select Tulip hardware and mainline eMMC")
        if any(a.startswith(("androidboot.super_partition=", "androidboot.slot_suffix=", "androidboot.qemu="))
               or a in ("androidboot.selinux=permissive", "selinux=0", "enforcing=0") for a in args):
            raise ValueError("Not an enforcing physical-layout Tulip boot candidate")
        f.seek(page + (ksize + page - 1) // page * page)
        ramdisk = f.read(rsize)
    found = False
    for prefix in ("first_stage_ramdisk/", ""):
        member = subprocess.run(["bsdtar", "-xOf", "-", prefix + "fstab.tulip"], input=ramdisk, capture_output=True)
        if member.returncode == 0:
            if physical_fstab(member.stdout) != expected_fstab:
                raise ValueError("Boot and vendor first-stage fstab entries differ")
            found = True
    if not found:
        raise ValueError("No Tulip fstab in the build's own boot ramdisk")
    return ramdisk


def raw_image(path, name, work):
    with path.open("rb") as f:
        header = f.read(28)
    raw = path
    if header[:4] == b"\x3a\xff\x26\xed":
        _, major, _, _, _, block_size, blocks, _, _ = struct.unpack("<I4H4I", header)
        if major != 1 or not 0 < block_size * blocks <= LIMIT[name]:
            raise ValueError(f"Expanded {name} exceeds the Tulip partition or has an invalid sparse header")
        raw = work / (name + ".raw")
        subprocess.run(["simg2img", path, raw], check=True)
        if raw.stat().st_size != block_size * blocks:
            raise ValueError(f"Truncated sparse {name}")
    size = raw.stat().st_size
    if not 0 < size <= LIMIT[name] or size % 512:
        raise ValueError(f"Invalid expanded size for Tulip {name}: {size}")
    kind = subprocess.run(["blkid", "-p", "-s", "TYPE", "-o", "value", raw], capture_output=True, text=True)
    if kind.returncode or kind.stdout.strip() != "ext4":
        raise ValueError(f"Expected the demo product's bare ext4 {name}, not an SDK disk or super image")
    return raw


def ext4_text(image, path, limit=MIB):
    listing = subprocess.run(["debugfs", "-R", f"stat {path}", image], capture_output=True)
    if listing.returncode or not re.search(rb"^Inode:\s*\d+\s+Type:\s*regular\b", listing.stdout, re.M):
        return None
    size = re.search(rb"\bSize:\s*(\d+)", listing.stdout)
    if not size or int(size[1]) > limit:
        raise ValueError(f"Invalid size for {path} inside {image.name}")
    data = subprocess.check_output(["debugfs", "-R", f"cat {path}", image], stderr=subprocess.PIPE)
    if len(data) != int(size[1]):
        raise ValueError(f"Incomplete read of {path} inside {image.name}")
    return data


def check_modprobe(system):
    # init.modules.rc invokes this absolute path. Resolve Android toolbox symlinks
    # inside the ext4 filesystem, without following links on the build host.
    path = "/system/bin/modprobe"
    for _ in range(4):
        info = subprocess.run(["debugfs", "-R", f"stat {path}", system], capture_output=True)
        mode = re.search(rb"Type:\s*regular\s+Mode:\s*([0-7]+)", info.stdout)
        if mode and int(mode[1], 8) & 0o111 and re.search(rb"\bSize:\s*[1-9]", info.stdout):
            return
        target = re.search(rb'Fast link dest: "(?:/system/bin/|\./)?([a-zA-Z0-9_.-]+)"', info.stdout)
        if not target:
            break
        path = "/system/bin/" + target[1].decode()
    raise ValueError("Missing, empty or non-executable /system/bin/modprobe in system.img")


def check_module_index(read, names, mount, dependencies):
    expected = {n + ".ko" for n in names}
    load = read("modules.load")
    # AOSP writes one basename per line. Android only reads the first token.
    if not load or load != "".join(f"{n}.ko\n" for n in names).encode("ascii"):
        raise ValueError(f"{mount} modules.load does not match Tulip manifest")
    dep = read("modules.dep")
    if not dep or read("modules.alias") is None or read("modules.softdep") is None:
        raise ValueError(f"{mount} missing Android module indexes")

    def resolve(path):
        name = path.removeprefix(mount + "/lib/modules/")
        if name not in expected:
            raise ValueError(f"Unresolvable dependency {path}")
        return name.removesuffix(".ko")

    indexed = set()
    for line in dep.decode("ascii").removesuffix("\n").split("\n"):
        # libmodprobe splits on literal spaces, and depmod emits one space per entry.
        tokens = line.split(" ")
        if not tokens[0].endswith(":") or not all(tokens):
            raise ValueError(f"{mount} malformed modules.dep row")
        driver = resolve(tokens[0][:-1])
        if driver in indexed:
            raise ValueError(f"Duplicate index entry for {driver}")
        # Android traverses this list in reverse. Depmod may order unrelated
        # entries differently in the kernel archive and the flattened AOSP tree.
        loaded = set()
        for path in reversed(tokens[1:]):
            prerequisite = resolve(path)
            if prerequisite == driver or prerequisite in loaded:
                raise ValueError(f"Invalid repeated or self dependency for {driver}")
            if not dependencies[prerequisite] <= loaded:
                raise ValueError(f"Wrong dependency order for {driver}")
            loaded.add(prerequisite)
        if loaded != dependencies[driver]:
            raise ValueError(f"Wrong dependency list for {driver}")
        indexed.add(driver)
    if indexed != set(names):
        raise ValueError(f"{mount} modules.dep does not cover the required drivers")


def check_payload(prebuilts, panel, vendor, ramdisk):
    helpers = runpy.run_path(str(ROOT / "scripts/stage-tulip-early-modules.py"))
    panel_dtb = "sdm636-xiaomi-tulip" + ("-shenchao" if panel == "shenchao" else "") + ".dtb"
    helpers["verify_artifact"](prebuilts, (panel_dtb,))
    archive = prebuilts / "modules.tar"
    dependencies = {}
    check = runpy.run_path(str(ROOT / "scripts/check-tulip-modules.py"))["check"]
    release, _ = check(archive, DEVICE, dependency_map=dependencies)
    if release != "7.3.8-sdm660+":
        raise ValueError(f"Unexpected Tulip module release {release}")
    vendor_names = (DEVICE / "modules.all").read_text().split()
    early_names = (DEVICE / "modules.early").read_text().split()

    def boot_file(name):
        return subprocess.check_output(["bsdtar", "-xOf", "-", "lib/modules/" + name], input=ramdisk)

    def vendor_file(name):
        return ext4_text(vendor, "/lib/modules/" + name, 64 * MIB)

    check_module_index(vendor_file, vendor_names, "/vendor", dependencies)
    check_module_index(boot_file, early_names, "", dependencies)
    for dest, src in (
        ("init.modules.rc", DEVICE / "init.modules.rc"),
        ("hw/init.tulip.rc", DEVICE / "init.tulip.rc"),
        ("hw/init.tulip.usb.rc", DEVICE.parent / "shared/init.sdm660.usb.rc"),
    ):
        if ext4_text(vendor, "/etc/init/" + dest) != src.read_bytes():
            raise ValueError(f"Vendor {dest} differs from the checked file")
    remaining = set(vendor_names)
    with tarfile.open(archive) as modules:
        for member in modules:
            if not member.isfile() or "/lib/modules/" + release + "/kernel/" not in "/" + member.name:
                continue
            name = Path(member.name).name
            driver = name.partition(".ko")[0]
            if driver not in remaining or not re.fullmatch(re.escape(driver) + r"\.ko(?:\.(?:xz|gz|zst))?", name):
                continue
            data = modules.extractfile(member).read()
            if name.endswith(".zst"):
                data = subprocess.check_output(["zstd", "-dq", "-c"], input=data)
            elif name.endswith(".xz"):
                data = lzma.decompress(data)
            elif name.endswith(".gz"):
                data = gzip.decompress(data)
            if b"vermagic=" + release.encode() + b" " not in data:
                raise ValueError(f"{driver} vermagic does not match {release}")
            if vendor_file(driver + ".ko") != data:
                raise ValueError(f"Vendor module differs from the artifact: {driver}")
            if driver in early_names and boot_file(driver + ".ko") != data:
                raise ValueError(f"Boot module differs from the artifact: {driver}")
            remaining.remove(driver)
    if remaining:
        raise ValueError(f"Missing artifact modules: {sorted(remaining)}")


def match_image_metadata(z, system, vendor, fstab):
    # AOSP's VINTF checker reads the unpacked target-files metadata, not IMAGES/*.img.
    for name, raw, prefix in (("SYSTEM", system, "/system/"), ("VENDOR", vendor, "/")):
        for prop in ("etc/build.prop", "build.prop"):
            member = f"{name}/{prop}"
            if member not in z.namelist() or z.getinfo(member).file_size > MIB:
                continue
            actual = ext4_text(raw, prefix + prop)
            if not actual or actual != z.read(member):
                continue
            values = properties(actual.decode())
            if (name == "VENDOR" and values.get("ro.product.vendor.device") == "tulip") or (
                    name == "SYSTEM" and (values.get("ro.build.version.sdk") or values.get("ro.system.build.version.sdk"))):
                break
        else:
            raise ValueError(f"{name} image properties do not match the checked Tulip build")
    packed_fstab = ext4_text(vendor, "/etc/fstab.tulip")
    if not packed_fstab or physical_fstab(packed_fstab) != fstab:
        raise ValueError("Vendor image does not contain the checked Tulip fstab")


def physical_disk(disk, system, vendor):
    parts = []
    start = 2048
    for name, raw in (("system", system), ("vendor", vendor)):
        size = raw.stat().st_size
        if not 0 < size <= LIMIT[name] or size % 512:
            raise ValueError(f"Invalid sector count for {name}")
        parts.append((name, raw, start, size // 512))
        start = (start + size // 512 + 2047) // 2048 * 2048
    with disk.open("xb") as f:
        f.truncate((start + 2048) * 512)
    table = "label: gpt\nunit: sectors\n\n" + "".join(f"start={s}, size={n}, name={name}\n" for name, _, s, n in parts)
    subprocess.run(["sfdisk", "--no-reread", "--no-tell-kernel", disk], input=table, text=True, check=True)
    with disk.open("r+b") as dest:
        for _, raw, sector, _ in parts:
            dest.seek(sector * 512)
            with raw.open("rb") as src:
                while chunk := src.read(MIB):
                    if chunk.count(0) == len(chunk):
                        dest.seek(len(chunk), 1)
                    else:
                        dest.write(chunk)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target_files", type=Path)
    parser.add_argument("new_output_dir", type=Path)
    parser.add_argument("--qemu-kernel", type=Path, help="QEMU debug ARM64 Image; omit for package checks only")
    parser.add_argument("--prebuilts", type=Path, required=True, help="Complete matching kernel CI artifact")
    parser.add_argument("--panel", choices=("shenchao", "tianma"), default="shenchao")
    args = parser.parse_args()
    if not args.target_files.is_file() or (args.qemu_kernel and not args.qemu_kernel.is_file()):
        raise ValueError("Expected regular input files")
    archive = args.target_files.resolve()
    out = args.new_output_dir.resolve()
    with ZipFile(archive) as z:
        fstab = validate_product(z)
        checker = shutil.which("check_target_files_vintf")
        if not checker:
            raise ValueError("Run on the Android build host with check_target_files_vintf and its host tools on PATH")
        out.mkdir(parents=True, exist_ok=False)
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            work = Path(tmp)
            vintf_tmp = work / "vintf"
            vintf_tmp.mkdir()
            subprocess.run([Path(checker).resolve(), archive], cwd=ROOT, env={**os.environ, "TMPDIR": str(vintf_tmp), "PYTHONDONTWRITEBYTECODE": "1"}, check=True)
            images = work / "images"
            images.mkdir()
            hashes = []
            for name in LIMIT:
                member = f"IMAGES/{name}.img"
                digest = hashlib.sha256()
                with z.open(member) as src, (images / (name + ".img")).open("xb") as dest:
                    while chunk := src.read(MIB):
                        dest.write(chunk)
                        digest.update(chunk)
                hashes.append(f"{digest.hexdigest()}  {member}\n")
            boot = images / "boot.img"
            ramdisk = check_boot(boot, args.prebuilts, args.panel, fstab)
            system, vendor = (raw_image(images / (name + ".img"), name, work) for name in ("system", "vendor"))
            match_image_metadata(z, system, vendor, fstab)
            check_modprobe(system)
            check_payload(args.prebuilts, args.panel, vendor, ramdisk)
            (out / "source-image-sha256.txt").write_text("".join(hashes))
            print("Tulip package checks passed; this is not a handset boot test.", flush=True)
            if args.qemu_kernel:
                disk = work / "emulator-only.raw"
                physical_disk(disk, system, vendor)
                subprocess.run([sys.executable, "-I", "-B", ROOT / "tests/qemu/android_second_stage.py", "--tulip-physical",
                                args.qemu_kernel, boot, disk, out / "guest"], check=True)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, struct.error, BadZipFile, tarfile.TarError, subprocess.CalledProcessError) as error:
        sys.exit(f"Tulip demo: {error}")
