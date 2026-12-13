"""Stage Tulip's pre-vendor drivers from the matching Neutron kernel artifact."""
import argparse
import gzip
import hashlib
import lzma
from pathlib import Path, PurePosixPath
import re
import runpy
import subprocess
import tarfile


DEVICE = Path(__file__).resolve().parents[1] / "android/device/generic/sdm660/tulip"
DRIVERS = (DEVICE / "modules.early").read_text().split()


def verify_artifact(artifact, extra=()):
    entries = {}
    for line in (artifact / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split(maxsplit=1)
        if name in entries:
            raise ValueError(f"duplicate checksum for {name}")
        entries[name] = digest
    for name in ("Image.gz", "modules.tar", *extra):
        with (artifact / name).open("rb") as src:
            if hashlib.file_digest(src, "sha256").hexdigest() != entries.get(name):
                raise ValueError(f"{name} does not match kernel artifact SHA256SUMS")


def vendor_order(archive):
    # On the phone Android modprobe resolves dependencies. The isolated
    # QEMU guest calls finit_module directly and needs their exact order.
    deps = {}
    checker = runpy.run_path(str(Path(__file__).with_name("check-tulip-modules.py")))
    checker["check"](archive, DEVICE, dependency_map=deps)
    remaining = [d for d in (DEVICE / "modules.all").read_text().split() if d not in DRIVERS]
    loaded = set(DRIVERS)
    order = []
    while remaining:
        ready = [d for d in remaining if deps[d] <= loaded]
        if not ready:
            raise ValueError(f"unresolved vendor modules: {remaining}")
        order.extend(ready)
        loaded.update(ready)
        remaining = [d for d in remaining if d not in loaded]
    return order


def stage(artifact, ramdisk, *, qemu_vendor=False):
    verify_artifact(artifact)
    later = vendor_order(artifact / "modules.tar") if qemu_vendor else []
    with tarfile.open(artifact / "modules.tar") as archive:
        indexes = [m for m in archive if m.isfile() and
                   re.fullmatch(r"(?:.*/)?lib/modules/[^/]+/modules\.dep", m.name)]
        if len(indexes) != 1:
            raise ValueError("expected one kernel release with modules.dep")
        index = indexes[0]
        prefix = PurePosixPath(index.name).parent
        release = prefix.name
        if not re.fullmatch(r"[0-9]+\.[0-9]+[A-Za-z0-9._+-]*", release):
            raise ValueError("invalid kernel release")
        deps = {}
        for line in archive.extractfile(index).read().decode().splitlines():
            path, needed = line.split(":", 1)
            deps[path] = needed.split()
        sources = []
        for driver in DRIVERS + later:
            matches = [p for p in deps if re.fullmatch(
                re.escape(driver) + r"\.ko(?:\.(?:zst|xz|gz))?", PurePosixPath(p).name)]
            if len(matches) != 1:
                raise ValueError(f"expected exactly one {driver} module")
            sources.append(matches[0])

        # depmod lists the transitive hard dependencies for each module.
        selected = set(sources)
        for path in sources:
            selected.update(deps[path])
        output = ramdisk / "lib/modules" / release
        output.mkdir(parents=True, exist_ok=False)
        for path in sorted(selected):
            member = archive.getmember(str(prefix / path))
            if not member.isfile() or not selected.issuperset(deps[path]):
                raise ValueError(f"invalid module or incomplete dependency list for {path}")
            data = archive.extractfile(member).read()
            name = PurePosixPath(path).name
            dest = output / (name.split(".ko", 1)[0] + ".ko")
            if name.endswith(".zst"):
                data = subprocess.run(["zstd", "-dq", "-c"], input=data,
                                      stdout=subprocess.PIPE, check=True).stdout
            elif name.endswith(".gz"):
                data = gzip.decompress(data)
            elif name.endswith(".xz"):
                data = lzma.decompress(data)
            with dest.open("xb") as f:
                f.write(data)
            vermagic = subprocess.check_output(["modinfo", "-F", "vermagic", dest], text=True)
            if vermagic.split()[0] != release:
                raise ValueError(f"{dest.name} does not match {release}")

        # Give depmod the same built-in symbol information used for the full build.
        for name in ("modules.builtin", "modules.builtin.modinfo"):
            member = archive.getmember(str(prefix / name))
            if not member.isfile():
                raise ValueError(f"missing module metadata: {name}")
            (output / name).write_bytes(archive.extractfile(member).read())
        (output / "modules.order").write_text("".join(p.name + "\n" for p in sorted(output.glob("*.ko"))))

    # Android libmodprobe reads depmod's text indexes, with paths relative to this directory.
    subprocess.run(["depmod", "-b", ramdisk, release], check=True)
    (output / "modules.load").write_text("".join(f"{driver}.ko\n" for driver in DRIVERS))
    if qemu_vendor:
        (output / "modules.vendor").write_text("".join(f"{driver}.ko\n" for driver in later))
    # Keep the small text and binary lookup indexes for Android and host inspection.
    for name in ("modules.builtin", "modules.builtin.modinfo", "modules.order"):
        (output / name).unlink()
    print(f"{release}: staged {len(selected)} Tulip modules ({len(later)} extra for QEMU)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    parser.add_argument("ramdisk", type=Path)
    parser.add_argument("--qemu-vendor", action="store_true",
                        help="include post-fs modules in a separate list for a disposable guest")
    args = parser.parse_args()
    try:
        stage(args.artifact, args.ramdisk, qemu_vendor=args.qemu_vendor)
    except (OSError, ValueError, IndexError, KeyError, tarfile.TarError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Tulip early modules: {error}\n")
