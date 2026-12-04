"""Captura da janela do Warudo (Windows, só ctypes) e gravação de PNG sem dependências.

Usada pela galeria de expressões e pelo diagnóstico — prova visual de que o rosto não deforma.
PrintWindow funciona mesmo com a janela atrás de outras.
"""
from __future__ import annotations

import ctypes
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

PW_RENDERFULLCONTENT = 0x00000002   # conteúdo acelerado (DirectX/Unity)


def find_window(title_sub: str = "Warudo") -> int | None:
    if sys.platform != "win32":
        return None
    user32 = ctypes.windll.user32
    found: list[int] = []
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        if title_sub.lower() in buf.value.lower():
            found.append(hwnd)
        return True

    user32.EnumWindows(proto(cb), 0)
    return found[0] if found else None


def capture(title_sub: str = "Warudo") -> np.ndarray | None:
    """RGB (h, w, 3) da janela, ou None (fora do Windows / janela não achada)."""
    hwnd = find_window(title_sub)
    if not hwnd:
        return None
    import ctypes.wintypes as wt
    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    rect = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    w, h = rect.right - rect.left, rect.bottom - rect.top
    if w < 100 or h < 100:
        return None
    hdc = user32.GetWindowDC(hwnd)
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    try:
        gdi32.SelectObject(mdc, bmp)
        user32.PrintWindow(hwnd, mdc, PW_RENDERFULLCONTENT)

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                        ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                        ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
                        ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]
        bi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        buf = ctypes.create_string_buffer(w * h * 4)
        gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
        bgra = np.frombuffer(buf.raw, dtype=np.uint8).reshape(h, w, 4)
        return bgra[:, :, 2::-1].copy()
    finally:
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mdc)
        user32.ReleaseDC(hwnd, hdc)


def write_png(path: Path, rgb: np.ndarray) -> Path:
    """PNG RGB 8 bits (zlib puro)."""
    h, w, _ = rgb.shape
    raw = b"".join(b"\x00" + rgb[y].tobytes() for y in range(h))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(png)
    return Path(path)


def mosaic(images: list[np.ndarray], cols: int = 5, cell: tuple[int, int] = (320, 200)) -> np.ndarray:
    """Junta imagens (redimensionadas por amostragem) numa grade."""
    cw, ch = cell
    rows = (len(images) + cols - 1) // cols
    out = np.zeros((rows * ch, cols * cw, 3), dtype=np.uint8)
    for i, im in enumerate(images):
        ys = np.linspace(0, im.shape[0] - 1, ch).astype(int)
        xs = np.linspace(0, im.shape[1] - 1, cw).astype(int)
        r, c = divmod(i, cols)
        out[r * ch:(r + 1) * ch, c * cw:(c + 1) * cw] = im[ys][:, xs]
    return out
