#!/usr/bin/env python3
"""Verify a test boot image before flashing it.

usage: verify-bootimg.py boot.img [--image Image.gz] [--expect-msm-id 0x159]
                                  [--expect-board-id 0x40008] [--expect-page 4096]

Checks the ANDROID! header (v0), that the kernel area really starts with the given
Image.gz, that an appended DTB is present, and that its qcom,msm-id / qcom,board-id
start with the expected cells. Exits non-zero on any mismatch.
"""
import argparse
import gzip
import stat
from pathlib import Path
import struct
import sys

FDT_MAGIC = b"\xd0\x0d\xfe\xed"
FDT_BEGIN_NODE, FDT_END_NODE, FDT_PROP, FDT_NOP, FDT_END = 1, 2, 3, 4, 9


def parse_header(data):
    if len(data) < 1632 or data[:8] != b"ANDROID!":
        sys.exit("not a boot image: missing ANDROID! magic")
    (ksize, kaddr, rsize, raddr, ssize, saddr, tags, page) = struct.unpack("<8I", data[8:40])
    dt_size, unused = struct.unpack("<2I", data[40:48])
    cmdline = data[64:64 + 512].split(b"\0")[0].decode(errors="replace")
    if page not in (2048, 4096, 8192, 16384):
        sys.exit(f"implausible page size {page}")
    if page + ksize > len(data):
        sys.exit(f"kernel area runs past end of file ({ksize} B at page {page})")
    if dt_size != 0:
        sys.exit(f"expected boot header v0, got {dt_size}")
    ramdisk_offset = page + ((ksize + page - 1) // page) * page
    if not rsize or ramdisk_offset + rsize > len(data):
        sys.exit("missing or truncated boot ramdisk")
    second_offset = ramdisk_offset + ((rsize + page - 1) // page) * page
    if ssize and second_offset + ssize > len(data):
        sys.exit("truncated second stage")
    return dict(ramdisk_offset=ramdisk_offset, kernel_size=ksize, kernel_addr=kaddr, ramdisk_size=rsize,
                ramdisk_addr=raddr, second_size=ssize, tags=tags, page=page,
                header_version=dt_size, cmdline=cmdline)


def ramdisk_entries(ramdisk):
    archive = gzip.decompress(ramdisk)
    pos = 0
    while pos + 110 <= len(archive):
        header = archive[pos:pos + 110]
        if header[:6] != b"070701":
            raise ValueError("invalid newc header")
        fields = [int(header[i:i + 8], 16) for i in range(6, 110, 8)]
        mode, size, namesize = fields[1], fields[6], fields[11]
        name_end = pos + 110 + namesize
        start = (name_end + 3) & ~3
        if not namesize or start + size > len(archive) or archive[name_end - 1] != 0:
            raise ValueError("invalid newc entry bounds")
        name = archive[pos + 110:name_end - 1]
        if name == b"TRAILER!!!":
            return
        yield name, mode, archive[start:start + size]
        pos = (start + size + 3) & ~3
    raise ValueError("incomplete test ramdisk")


def verify_test_init(ramdisk):
    found = False
    for name, mode, elf in ramdisk_entries(ramdisk):
        if name in (b"./init", b"init"):
            if found or not stat.S_ISREG(mode) or not mode & 0o111:
                raise ValueError("invalid test init entry")
            if len(elf) < 64 or elf[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<H", elf, 18)[0] != 183:
                raise ValueError("test init must be a 64-bit ARM executable")
            phoff = struct.unpack_from("<Q", elf, 32)[0]
            stride, count = struct.unpack_from("<HH", elf, 54)
            if stride < 56 or phoff + count * stride > len(elf):
                raise ValueError("invalid ELF program headers")
            types = {struct.unpack_from("<I", elf, phoff + i * stride)[0] for i in range(count)}
            if 1 not in types or 3 in types:
                raise ValueError("test init must run without a dynamic linker")
            found = True
    if not found:
        raise ValueError("test ramdisk lacks /init")


def find_dtb(blob):
    i = 0
    while True:
        i = blob.find(FDT_MAGIC, i)
        if i < 0:
            return None
        if len(blob) - i >= 40:
            total, off_struct, off_str, _, ver, last = struct.unpack(">6I", blob[i + 4:i + 28])
            if 40 <= total <= len(blob) - i and ver >= 16 and last <= ver \
                    and off_struct < total and off_str < total:
                return i, blob[i:i + total]
        i += 4


def tree_props(dtb):
    total, off_struct, off_str = struct.unpack(">3I", dtb[4:16])
    strings = dtb[off_str:off_str + struct.unpack(">I", dtb[32:36])[0]]
    pos, stack, nodes = off_struct, [], {}
    while pos + 4 <= len(dtb):
        tok = struct.unpack(">I", dtb[pos:pos + 4])[0]
        pos += 4
        if tok == FDT_BEGIN_NODE:
            end = dtb.index(b"\0", pos)
            stack.append(dtb[pos:end].decode())
            nodes["/".join(stack)] = {}
            pos = (end + 4) & ~3
        elif tok == FDT_END_NODE:
            stack.pop()
            if not stack:
                break
        elif tok == FDT_PROP:
            length, nameoff = struct.unpack(">2I", dtb[pos:pos + 8])
            pos += 8
            name = strings[nameoff:strings.index(b"\0", nameoff)].decode()
            value = dtb[pos:pos + length]
            pos = (pos + length + 3) & ~3
            nodes["/".join(stack)][name] = value
        elif tok in (FDT_NOP,):
            continue
        elif tok == FDT_END:
            break
        else:
            break
    return nodes


def root_props(dtb):
    return tree_props(dtb)[""]


def cells(value):
    return list(struct.unpack(f">{len(value) // 4}I", value[:len(value) // 4 * 4]))


def parse_expect(text):
    out = []
    for tok in text.replace(",", " ").split():
        out.append(int(tok, 0))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bootimg")
    ap.add_argument("--image")
    ap.add_argument("--dtb", help="require exactly this DTB after Image.gz")
    ap.add_argument("--test-init", action="store_true")
    ap.add_argument("--exact-ids", action="store_true")
    ap.add_argument("--expect-msm-id")
    ap.add_argument("--expect-board-id")
    ap.add_argument("--expect-page", type=int)
    a = ap.parse_args()

    data = open(a.bootimg, "rb").read()
    h = parse_header(data)
    print(f"{a.bootimg}: {len(data)} B, page {h['page']}, kernel {h['kernel_size']} B "
          f"@ {h['kernel_addr']:#x}, ramdisk {h['ramdisk_size']} B @ {h['ramdisk_addr']:#x}, "
          f"tags {h['tags']:#x}, header v{h['header_version']}")
    print(f"  cmdline: {h['cmdline']}")

    errors = []
    if a.expect_page and h["page"] != a.expect_page:
        errors.append(f"page size {h['page']} != expected {a.expect_page}")

    kernel = data[h["page"]:h["page"] + h["kernel_size"]]

    if a.image:
        image = open(a.image, "rb").read()
        if len(kernel) < len(image) or kernel[:len(image)] != image:
            errors.append(f"kernel area does not start with {a.image}")
        else:
            print(f"  kernel area starts with {a.image} ({len(image)} B) - ok")

    if a.test_init:
        offset = h["ramdisk_offset"]
        try:
            verify_test_init(data[offset:offset + h["ramdisk_size"]])
        except (ValueError, OSError, EOFError, struct.error) as exc:
            errors.append(str(exc))
    if a.dtb and (not a.image or kernel[len(image):] != Path(a.dtb).read_bytes()):
        errors.append("expected Image.gz followed by the specified DTB")
    found = find_dtb(kernel[len(image):] if a.image else kernel)
    if not found:
        errors.append("no appended DTB found in the kernel area")
        props = {}
    else:
        off, dtb = found
        if a.image:
            off += len(image)
        props = root_props(dtb)
        print(f"  appended DTB at {h['page'] + off:#x}, {len(dtb)} B")

    model = props.get("model", b"").rstrip(b"\0").decode(errors="replace")
    compat = props.get("compatible", b"")
    if model:
        print(f"  model: {model}")
    if compat:
        names = [s.decode() for s in compat.split(b"\0") if s]
        print(f"  compatible: {', '.join(names)}")

    for key, expect in (("qcom,msm-id", a.expect_msm_id), ("qcom,board-id", a.expect_board_id)):
        if key not in props:
            if expect:
                errors.append(f"{key} missing from the appended DTB")
            continue
        actual = cells(props[key])
        shown = " ".join(f"{v:#x}" for v in actual)
        if expect:
            want = parse_expect(expect)
            if (actual if a.exact_ids else actual[:len(want)]) != want:
                errors.append(f"{key} = <{shown}> does not start with "
                              f"<{' '.join(f'{v:#x}' for v in want)}>")
            else:
                print(f"  {key} = <{shown}> - matches")
        else:
            print(f"  {key} = <{shown}>")

    if errors:
        for e in errors:
            print(f"FAIL: {e}", file=sys.stderr)
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
