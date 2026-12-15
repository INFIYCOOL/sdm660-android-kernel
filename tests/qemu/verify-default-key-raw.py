#!/usr/bin/env python3
"""Verify ONLY the public stacked guest fixture; no key or disk input options.

Uses Python stdlib and system libcrypto (OpenSSL). Input is a bounded guest
console file, not a block device or filesystem image. No network access.
"""
import argparse
import ctypes as C
import ctypes.util
import hashlib
import hmac
import re
import stat
import uuid

UUID = '00112233-4455-6677-8899-aabbccddeeff'
MASTER = bytes(range(0x80, 0xc0))
METADATA_KEY = bytes(range(64))
BLOCK = 4096
BLOCKS = 16
IMAGE_SIZE = 32 * 1024 * 1024
MASK = (1 << 64) - 1


def derive(context, info=b'', size=64):
    """fscrypt HKDF-SHA512, including the eight-byte fscrypt NUL prefix."""
    prk = hmac.digest(bytes(64), MASTER, 'sha512')
    previous = b''
    result = b''
    for counter in range(1, (size + 63) // 64 + 1):
        previous = hmac.digest(prk, previous + b'fscrypt\0' + bytes([context])
                               + info + bytes([counter]), 'sha512')
        result += previous
    return result[:size]


def siphash_u64(key, inode):
    """SipHash-2-4 of exactly one little-endian u64."""
    k0, k1 = (int.from_bytes(key[i:i + 8], 'little') for i in (0, 8))
    v = [0x736f6d6570736575 ^ k0, 0x646f72616e646f6d ^ k1,
         0x6c7967656e657261 ^ k0, 0x7465646279746573 ^ k1]

    def rol(x, n):
        return ((x << n) | (x >> (64 - n))) & MASK

    def rounds(count):
        for _ in range(count):
            v[0] = (v[0] + v[1]) & MASK
            v[1] = rol(v[1], 13) ^ v[0]
            v[0] = rol(v[0], 32)
            v[2] = (v[2] + v[3]) & MASK
            v[3] = rol(v[3], 16) ^ v[2]
            v[0] = (v[0] + v[3]) & MASK
            v[3] = rol(v[3], 21) ^ v[0]
            v[2] = (v[2] + v[1]) & MASK
            v[1] = rol(v[1], 17) ^ v[2]
            v[2] = rol(v[2], 32)

    for word in (inode, 8 << 56):
        v[3] ^= word
        rounds(2)
        v[0] ^= word
    v[2] ^= 0xff
    rounds(4)
    return v[0] ^ v[1] ^ v[2] ^ v[3]


def xts(key, iv, data):
    """OpenSSL EVP AES-256-XTS; one complete data unit per invocation."""
    lib = C.CDLL(ctypes.util.find_library('crypto'))
    lib.EVP_CIPHER_CTX_new.restype = C.c_void_p
    lib.EVP_aes_256_xts.restype = C.c_void_p
    lib.EVP_EncryptInit_ex.argtypes = [C.c_void_p, C.c_void_p, C.c_void_p,
                                      C.c_void_p, C.c_void_p]
    lib.EVP_EncryptUpdate.argtypes = [C.c_void_p, C.c_void_p, C.POINTER(C.c_int),
                                     C.c_void_p, C.c_int]
    lib.EVP_EncryptFinal_ex.argtypes = [C.c_void_p, C.c_void_p, C.POINTER(C.c_int)]
    lib.EVP_CIPHER_CTX_free.argtypes = [C.c_void_p]
    ctx = lib.EVP_CIPHER_CTX_new()
    if not ctx:
        raise RuntimeError('EVP allocation failed')
    out = C.create_string_buffer(len(data) + 16)
    length, final = C.c_int(), C.c_int()
    try:
        if lib.EVP_EncryptInit_ex(ctx, lib.EVP_aes_256_xts(), None, key, iv) != 1:
            raise RuntimeError('EVP XTS initialization failed')
        if lib.EVP_EncryptUpdate(ctx, out, C.byref(length), data, len(data)) != 1:
            raise RuntimeError('EVP XTS encryption failed')
        if lib.EVP_EncryptFinal_ex(ctx, C.byref(out, length.value), C.byref(final)) != 1:
            raise RuntimeError('EVP XTS finalization failed')
        return out.raw[:length.value + final.value]
    finally:
        lib.EVP_CIPHER_CTX_free(ctx)


def plaintext(index):
    return bytes((i * 17 + (i >> 8) + (i >> 12)) & 255
                 for i in range(index * BLOCK, (index + 1) * BLOCK))


def expected(inode, index):
    key = derive(6, b'\x01' + uuid.UUID(UUID).bytes)
    hashed = siphash_u64(derive(7, size=16), inode) & 0xffffffff
    dun = (hashed + index) & 0xffffffff
    return xts(key, dun.to_bytes(16, 'little'), plaintext(index))


def verify(text, filesystem='ext4'):
    if filesystem not in ('ext4', 'f2fs'):
        raise ValueError('unsupported fixture filesystem')
    prefix = 'FSCRYPT-RAW' if filesystem == 'ext4' else 'FSCRYPT-F2FS-RAW'
    image_size = IMAGE_SIZE if filesystem == 'ext4' else 128 * 1024 * 1024
    header = re.findall(rf'^{prefix}-V1 uuid=(\S+) ino=(\d+)$', text, re.M)
    if len(header) != 1 or header[0][0] != UUID:
        raise ValueError('missing/duplicate header or wrong public UUID')
    inode = int(header[0][1])
    if not 0 < inode <= 0xffffffff:
        raise ValueError('invalid fixture inode')
    records = [line for line in text.splitlines() if line.startswith(prefix + '-BLOCK ')]
    if len(records) != BLOCKS:
        raise ValueError('expected exactly 16 complete raw blocks')
    seen, physical = set(), set()
    digest = hashlib.sha256()
    for wanted, line in enumerate(records):
        match = re.fullmatch(rf'{prefix}-BLOCK logical=(\d+) physical=(\d+) data=([0-9a-f]{{8192}})', line)
        if not match:
            raise ValueError('malformed/truncated raw block')
        index, offset = map(int, match.group(1, 2))
        if index != wanted or index in seen:
            raise ValueError('duplicate, missing or reordered logical block')
        if offset % BLOCK or not BLOCK <= offset <= image_size - BLOCK or offset in physical:
            raise ValueError('unaligned, out-of-range or duplicate physical block')
        raw = bytes.fromhex(match[3])
        reference = expected(inode, index)
        if raw != reference:
            if raw == plaintext(index):
                reason = 'plaintext'
            elif raw == xts(METADATA_KEY, (offset // BLOCK).to_bytes(16, 'little'), reference):
                reason = 'double encryption with metadata key'
            else:
                reason = 'ciphertext mismatch'
            raise ValueError(f'logical block {index}: {reason}')
        seen.add(index)
        physical.add(offset)
        digest.update(raw)
    if text.splitlines().count(prefix + '-END') != 1:
        raise ValueError('missing/duplicate completion marker')
    return {'inode': inode, 'blocks': len(seen), 'ciphertext_sha256': digest.hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('console', help='synthetic stacked guest console, regular file only')
    parser.add_argument('--filesystem', choices=('ext4', 'f2fs'), default='ext4')
    args = parser.parse_args()
    with open(args.console, 'rb') as stream:
        import os
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > 4 * 1024 * 1024:
            raise ValueError('console must be a regular file of at most 4 MiB')
        text = stream.read(4 * 1024 * 1024 + 1).decode('ascii')
    # UART consoles commonly use CRLF.
    text = text.replace('\r\n', '\n')
    result = verify(text, args.filesystem)
    marker = 'DEFAULT-KEY-FSCRYPT' if args.filesystem == 'ext4' else 'DEFAULT-KEY-F2FS'
    if marker + ': PASS' not in text.splitlines():
        raise ValueError('stacked guest did not report successful completion')
    print('FSCRYPT-RAW: PASS', args.filesystem, result)


if __name__ == '__main__':
    main()
