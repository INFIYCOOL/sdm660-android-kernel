#!/usr/bin/env python3
"""Pack Tulip WCN3990 calibration records for the mainline ath10k SNOC driver."""
import argparse
import os
from pathlib import Path
import re
import struct


def aligned(data):
    return data + bytes(-len(data) % 4)


def element(kind, data):
    return struct.pack("<II", kind, len(data)) + aligned(data)


def board_id(path):
    # Xiaomi uses bXX for one-byte IDs and three hex digits for IDs over 0xff.
    suffix = path.suffix.lower()
    if suffix == ".bin":
        return 0xff
    if re.fullmatch(r"\.b[0-9a-f]{2}", suffix):
        return int(suffix[2:], 16)
    if re.fullmatch(r"\.[0-9a-f]{3}", suffix):
        return int(suffix[1:], 16)
    return None


def board_file(files):
    entries = {}
    for path in files:
        ident = board_id(path)
        if ident is None:
            continue
        data = path.read_bytes()
        if len(data) != 19152 or int.from_bytes(data[8:10], 'little') != len(data):
            raise ValueError(f"{path}: expected a 19152-byte Tulip WCN3990 record with a matching length")
        if ident in entries and entries[ident] != data:
            raise ValueError(f"conflicting calibration for board {ident:x}")
        entries[ident] = data
    if not entries:
        raise ValueError("no supported Tulip board records")
    output = bytearray(aligned(b"QCA-ATH10K-BOARD\0"))
    for ident, data in sorted(entries.items()):
        name = f"bus=snoc,qmi-board-id={ident:x}".encode()
        output.extend(element(0, element(0, name) + element(1, data)))
    return bytes(output)


def firmware_descriptor():
    # WCN3990 uses a non-BMI descriptor. Match the Tulip vendor recipe for
    # WoWLAN, 4-address padding, mesh broadcast, management TX and channel info.
    features = sum(1 << bit for bit in (6, 8, 16, 18, 19, 20))
    return (aligned(b"QCA-ATH10K\0") +
            element(2, features.to_bytes(3, "little")) +
            element(5, struct.pack("<I", 4)) +  # WMI TLV
            element(6, struct.pack("<I", 3)))  # HTT TLV


def select_file(files, name):
    candidates = [path for path in files if path.name == name]
    # A full firmware bundle often has a board-2.bin for several unrelated radios.
    specific = [path for path in candidates if path.parent.parts[-3:] == ("ath10k", "WCN3990", "hw1.0")]
    fallback = [path for path in candidates if "ath10k" not in path.parts]
    matches = specific or fallback
    if not matches:
        return None
    data = matches[0].read_bytes()
    if any(path.read_bytes() != data for path in matches[1:]):
        raise ValueError(f"conflicting {name} inputs")
    return data


def stage(stock_list, output):
    files = [Path(os.fsdecode(name)) for name in stock_list.read_bytes().split(b"\0") if name]
    board = select_file(files, "board-2.bin")
    descriptor = select_file(files, "firmware-5.bin")
    if board is None:
        records = [path for path in files if path.name.startswith("bdwlan.") and board_id(path) is not None]
        if len({path.parent for path in records}) > 1:
            raise ValueError("multiple bdwlan directories, supply a single Tulip firmware set")
        if records:
            board = board_file(records)
            if descriptor is None:
                descriptor = firmware_descriptor()
    for name, data in (("board-2.bin", board), ("firmware-5.bin", descriptor)):
        if data is not None:
            output.mkdir(parents=True, exist_ok=True)
            (output / name).write_bytes(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock_list", type=Path, help="NUL-separated Wi-Fi input paths")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        stage(args.stock_list, args.output)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Tulip Wi-Fi firmware: {error}\n")
