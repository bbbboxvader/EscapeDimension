"""Generate assets/knife_held.png: a small cartoon pixel knife (tip points right).

Drawn in code so it matches the navy-outlined cartoon protagonist; no image library needed.
Run: python tools/make_knife_sprite.py
"""
from pathlib import Path
import struct
import zlib

W, H = 26, 9
OUTLINE = (27, 32, 56, 255)
HANDLE, HANDLE_HI = (88, 56, 40, 255), (140, 94, 62, 255)
GUARD, GUARD_HI = (78, 86, 104, 255), (160, 170, 186, 255)
BLADE, BLADE_HI, BLADE_LO = (204, 214, 226, 255), (248, 252, 255, 255), (146, 158, 176, 255)


def build():
    px = [[None]*W for _ in range(H)]
    # Handle with a highlight stripe and a rounded pommel.
    for x in range(1, 8):
        for y in range(3, 6):
            px[y][x] = HANDLE_HI if y == 3 else HANDLE
    px[3][1] = px[5][1] = None
    # Cross guard.
    for x in (8, 9):
        for y in range(1, 8):
            px[y][x] = GUARD_HI if x == 8 else GUARD
    # Blade: straight spine on top, edge curving up to the tip.
    for x in range(10, W-1):
        bottom = 5 - round(max(0, x-17)*3/(W-2-17))
        top = 2 if x < W-3 else 2 + (x-(W-3))
        for y in range(top, bottom+1):
            px[y][x] = BLADE_HI if y == top and x < W-4 else BLADE_LO if y == bottom else BLADE
    # One-pixel cartoon outline around every filled pixel.
    out = [row[:] for row in px]
    for y in range(H):
        for x in range(W):
            if px[y][x] is None and any(
                    0 <= y+dy < H and 0 <= x+dx < W and px[y+dy][x+dx] is not None
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                out[y][x] = OUTLINE
    return out


def write_png(path, pixels):
    raw = b''.join(b'\x00' + b''.join(bytes(c if c else (0, 0, 0, 0)) for c in row) for row in pixels)
    def chunk(tag, data):
        return struct.pack('!I', len(data)) + tag + data + struct.pack('!I', zlib.crc32(tag+data) & 0xffffffff)
    png = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('!2I5B', W, H, 8, 6, 0, 0, 0))
           + chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))
    Path(path).write_bytes(png)


if __name__ == '__main__':
    target = Path(__file__).resolve().parents[1] / 'assets' / 'knife_held.png'
    write_png(target, build())
    print(target)
