"""Encode a public case URL as a low-error QR code and render it as a PNG.

Only the vendored Nayuki encoder and the Python standard library are used, so the
product needs no Pillow, no package installation and no network at runtime.
"""

from __future__ import annotations

import struct
import zlib

from .vendor.qrcodegen import QrCode

ECC = QrCode.Ecc.LOW
SCALE = 8
BORDER = 4  # quiet zone in modules, on all four sides


def encode(text):
    """Return a QrCode symbol for the text at the required LOW error level."""
    if not isinstance(text, str) or not text:
        raise ValueError('expected non-empty text to encode')
    return QrCode.encode_text(text, ECC)


def _module_rows(qr, border=BORDER):
    """Yield every module row of the symbol, padded with a white quiet zone."""
    size = qr.get_size()
    blank = bytes(size + 2 * border)
    for _ in range(border):
        yield blank
    for y in range(size):
        row = bytearray(size + 2 * border)
        for x in range(size):
            if qr.get_module(x, y):
                row[border + x] = 1
        yield bytes(row)
    for _ in range(border):
        yield blank


def grayscale_rows(qr, scale=SCALE, border=BORDER):
    """Return 8-bit grayscale scanlines (0 = black module, 255 = white)."""
    rows = []
    for row in _module_rows(qr, border):
        line = b''.join(bytes((0,)) if dark else bytes((255,)) for dark in row)
        line = b''.join(line[i:i + 1] * scale for i in range(len(line)))
        rows.extend([line] * scale)
    return rows


def _chunk(tag, payload):
    return (struct.pack('>I', len(payload)) + tag + payload
            + struct.pack('>I', zlib.crc32(tag + payload) & 0xFFFFFFFF))


def png_bytes(text, scale=SCALE, border=BORDER):
    """Complete 8-bit grayscale PNG (colour type 0) for the text."""
    qr = encode(text)
    rows = grayscale_rows(qr, scale=scale, border=border)
    height, width = len(rows), len(rows[0])
    raw = b''.join(b'\x00' + row for row in rows)  # filter type 0 per scanline
    header = struct.pack('>IIBBBBB', width, height, 8, 0, 0, 0, 0)
    return (b'\x89PNG\r\n\x1a\n'
            + _chunk(b'IHDR', header)
            + _chunk(b'IDAT', zlib.compress(raw, 9))
            + _chunk(b'IEND', b''))
