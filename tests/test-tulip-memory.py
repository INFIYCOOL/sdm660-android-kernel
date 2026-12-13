"""Check static Tulip memory reservations in both shipped panel variants."""
from pathlib import Path
import runpy
import struct
import unittest


ROOT = Path(__file__).resolve().parents[1]
read_tree = runpy.run_path(str(ROOT / "scripts/verify-bootimg.py"))["tree_props"]
FB = "/chosen/framebuffer@9d400000"
FB_MEMORY = "/reserved-memory/memory@9d400000"


def check_tree(nodes):
    regions = []
    for path, props in nodes.items():
        if not path.startswith("/reserved-memory/") or path.count("/") != 2 or "reg" not in props:
            continue
        for start, size in struct.iter_unpack(">QQ", props["reg"]):
            if not size or start + size > 1 << 64:
                raise ValueError(f"Invalid reserved range {path}")
            regions.append((start, start + size, path))
    regions.sort()
    for left, right in zip(regions, regions[1:]):
        if left[1] > right[0]:
            raise ValueError(f"Overlapping reservations {left[2]} and {right[2]}")

    fb = nodes[FB]
    reservation = nodes[FB_MEMORY]
    start, size = struct.unpack(">QQ", fb["reg"])
    base, length = struct.unpack(">QQ", reservation["reg"])
    width, height, stride = (int.from_bytes(fb[k], "big") for k in ("width", "height", "stride"))
    if (width, height, fb["format"]) != (1080, 2280, b"a8r8g8b8\0"):
        raise ValueError("Unexpected Tulip framebuffer geometry")
    if stride < width * 4 or stride * height > size:
        raise ValueError("Framebuffer storage too small")
    if "no-map" not in reservation or start != base or size > length:
        raise ValueError("Framebuffer exceeds no-map reservation")
    return start, start + size, len(regions)


class TulipReservations(unittest.TestCase):
    def test_both_panels(self):
        for suffix in ("", "-shenchao", "-shenchao.qcom"):
            path = ROOT / "dtbs" / f"sdm636-xiaomi-tulip{suffix}.dtb"
            with self.subTest(panel=path.name):
                nodes = read_tree(path.read_bytes())
                motor, = [v for k, v in nodes.items() if k.endswith('/vibrator@c000')]
                self.assertEqual(motor['qcom,actuator-type'], struct.pack('>I', 1))
                self.assertEqual(motor['qcom,wave-shape'], struct.pack('>I', 1))
                start, end, count = check_tree(nodes)
                print(f"{path.name}  {count} fixed ranges  framebuffer [{start:#x}, {end:#x})")

    def test_bad_handoff(self):
        original = read_tree((ROOT / "dtbs/sdm636-xiaomi-tulip-shenchao.dtb").read_bytes())
        for path, key, value, message in (
                (FB, "stride", struct.pack(">I", 1080 * 4 + 4), "storage too small"),
                (FB_MEMORY, "reg", struct.pack(">QQ", 0x9d400000, 4096), "exceeds"),
                (FB_MEMORY, "reg", struct.pack(">QQ", 0x9d400000, 0x2500000), "Overlapping")):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                check_tree({**original, path: {**original[path], key: value}})


if __name__ == "__main__":
    unittest.main()
