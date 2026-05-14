from __future__ import annotations

import os
from typing import Callable


def _js_utf8_bytes(text: str) -> bytes:
    # PMIS credentials are ASCII in current profiles. JavaScript's rsa.js encodes
    # charCodeAt into UTF-8 bytes; Python utf-8 matches for BMP chars we use here.
    return text.encode("utf-8")


def _pkcs1_v15_pad(message: bytes, size: int, randbytes: Callable[[int], bytes] | None = None) -> bytes:
    if size < len(message) + 11:
        raise ValueError("message too long for RSA modulus")
    randbytes = randbytes or os.urandom
    ps_len = size - len(message) - 3
    padding = bytearray()
    while len(padding) < ps_len:
        chunk = randbytes(ps_len - len(padding))
        if not chunk:
            raise ValueError("randbytes returned no data")
        padding.extend(b for b in chunk if b != 0)
    return b"\x00\x02" + bytes(padding[:ps_len]) + b"\x00" + message


def rsa_encrypt_hex(text: str, modulus_hex: str, exponent_hex: str, randbytes: Callable[[int], bytes] | None = None) -> str:
    """Return the same hex-shaped RSA ciphertext as the site's rsa.js RSAKey.encrypt()."""
    n = int(modulus_hex, 16)
    e = int(exponent_hex, 16)
    size = (n.bit_length() + 7) // 8
    padded = _pkcs1_v15_pad(_js_utf8_bytes(text), size, randbytes=randbytes)
    c = pow(int.from_bytes(padded, "big"), e, n)
    return f"{c:0{size * 2}x}"
