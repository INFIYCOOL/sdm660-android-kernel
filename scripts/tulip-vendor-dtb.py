"""Build and validate the separate Shenchao DTB for the Qualcomm vendor."""
import argparse
import hashlib
from pathlib import Path
import runpy
import subprocess

repo = Path(__file__).resolve().parents[1]
tree = runpy.run_path(str(repo / 'scripts/verify-bootimg.py'))['tree_props']
stock_path = repo / 'dtbs/sdm636-xiaomi-tulip-shenchao.dtb'
vendor_path = stock_path.with_suffix('.qcom.dtb')


def vendor_name(path):
    parts = path.split('/')
    if parts[:2] == ['', 'soc@0']:
        parts[1] = 'soc'
        if parts[2:3] == ['mmc@c0c4000']:
            parts[2] = 'sdhci@c0c4000'
    return '/'.join(parts)


def verify(stock, vendor):
    # Require the exact known source. Check every property including phandles,
    # partition IDs, power rails, memory reservations and all other buses.
    if stock != stock_path.read_bytes():
        raise ValueError('unrecognized Tulip Shenchao DTB')
    original = tree(stock)
    expected = {vendor_name(path): dict(props) for path, props in original.items()}
    if len(expected) != len(original):
        raise ValueError('vendor node path collision')
    aliases = expected['/aliases']
    for key, value in aliases.items():
        aliases[key] = vendor_name(value.removesuffix(b'\0').decode()).encode() + b'\0'
    if aliases['mmc0'] != b'/soc/sdhci@c0c4000\0' or tree(vendor) != expected:
        raise ValueError('unexpected change outside vendor controller names and aliases')
    for value in aliases.values():
        if value.rstrip(b'\0').decode() not in expected:
            raise ValueError('dangling alias')


def adapt(kernel, cmdline):
    stock = stock_path.read_bytes()
    vendor = vendor_path.read_bytes()
    boot = 'androidboot.boot_devices=soc@0/c0c4000.mmc'
    original = kernel[-len(stock):]
    if original != stock:
        # The signed 5fc236c artifact predates the Tulip-only motor override.
        # Permit precisely that source when the only difference is LRA -> ERM.
        if hashlib.sha256(original).hexdigest() != 'a1f5e6146f1de2ac3744ddd020f16ca2ddfe9efc7527d311e252ebe021499647':
            raise ValueError('unrecognized Shenchao source DTB')
        expected = tree(original)
        motor = expected['/soc@0/spmi@800f000/pmic@1/vibrator@c000']
        motor['qcom,actuator-type'] = (1).to_bytes(4, 'big')
        if tree(stock) != expected:
            raise ValueError('unexpected change beyond Tulip ERM override')
    if cmdline.split().count(boot) != 1:
        raise ValueError('expected stock Shenchao kernel payload and boot device')
    verify(stock, vendor)
    return kernel[:-len(stock)] + vendor, cmdline.replace(boot, 'androidboot.boot_devices=soc/c0c4000.sdhci')


def generate(stock):
    def convert(data, src, dst):
        return subprocess.check_output(['dtc', '-I', src, '-O', dst], input=data)

    source = convert(stock, 'dtb', 'dts')
    if convert(source, 'dts', 'dtb') != stock:
        raise ValueError('dtc cannot reproduce the original DTB on this host')
    # of_device_make_bus_id uses the parent node basename and address.name for
    # the controller. Change neither the controller compatible nor its address.
    source = source.replace(b'soc@0', b'soc').replace(b'mmc@c0c4000', b'sdhci@c0c4000')
    vendor = convert(source, 'dts', 'dtb')
    verify(stock, vendor)
    if convert(vendor, 'dtb', 'dts') != source:
        raise ValueError('vendor DTB failed exact DTS round trip')
    return vendor


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    result = generate(stock_path.read_bytes())
    with args.output.open('xb') as out:
        out.write(result)
    print(f'Validated {len(tree(result))} nodes and all aliases in {args.output}')
