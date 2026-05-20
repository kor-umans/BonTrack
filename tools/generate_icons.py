"""
Generate PWA icons for BonTrack.
Run from project root: python tools/generate_icons.py
Requires Pillow: pip install pillow
"""
import os
from PIL import Image, ImageDraw

OUTPUT_DIR = os.path.join(os.path.dirname(__file__), '..', 'frontend', 'icons')

BLUE    = (59, 130, 246)   # #3B82F6
WHITE   = (255, 255, 255)
EMERALD = (16, 185, 129)   # #10b981


def make_icon(size: int, maskable: bool = False) -> Image.Image:
    img  = Image.new('RGB', (size, size), BLUE)
    draw = ImageDraw.Draw(img)

    # Extra padding for maskable safe-zone (inner 80% circle = 10% inset each side)
    pad = int(size * (0.14 if maskable else 0.10))

    # Receipt body
    rw   = size - 2 * pad - int(size * 0.06)
    rh   = int(rw * 1.28)
    rx0  = (size - rw) // 2
    ry0  = (size - rh) // 2
    rx1  = rx0 + rw
    ry1  = ry0 + rh
    rad  = max(4, int(rw * 0.09))

    draw.rounded_rectangle([rx0, ry0, rx1, ry1], radius=rad, fill=WHITE)

    # Text lines on receipt (blue on white)
    lx0   = rx0 + int(rw * 0.14)
    lx1   = rx1 - int(rw * 0.14)
    lh    = max(3, int(size * 0.026))
    gap   = int(rh * 0.13)

    # Store name line (shorter, thicker)
    ly = ry0 + int(rh * 0.17)
    draw.rectangle([lx0, ly, lx0 + int((lx1 - lx0) * 0.62), ly + lh + 2], fill=BLUE)

    # Item lines
    for i in range(2):
        ly = ry0 + int(rh * 0.35) + i * gap
        draw.rectangle([lx0, ly, lx1, ly + lh], fill=BLUE)

    # Total line (thicker, full width)
    ly = ry0 + int(rh * 0.64)
    draw.rectangle([lx0, ly, lx1, ly + lh + 2], fill=BLUE)

    # Emerald checkmark circle overlapping bottom-right corner of receipt
    ck_r  = int(rw * 0.19)
    ck_cx = rx1
    ck_cy = ry1
    draw.ellipse([ck_cx - ck_r, ck_cy - ck_r, ck_cx + ck_r, ck_cy + ck_r], fill=EMERALD)

    # Tick mark
    ins = int(ck_r * 0.28)
    tick = [
        (ck_cx - ck_r + ins,        ck_cy),
        (ck_cx - int(ck_r * 0.12),  ck_cy + int(ck_r * 0.48)),
        (ck_cx + ck_r - ins,        ck_cy - int(ck_r * 0.48)),
    ]
    draw.line(tick, fill=WHITE, width=max(2, int(ck_r * 0.28)))

    return img


def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    specs = [
        (192,  False, 'icon-192.png'),
        (512,  False, 'icon-512.png'),
        (192,  True,  'icon-192-maskable.png'),
        (512,  True,  'icon-512-maskable.png'),
        (180,  False, 'apple-touch-icon.png'),
    ]

    for size, maskable, name in specs:
        img  = make_icon(size, maskable)
        path = os.path.join(OUTPUT_DIR, name)
        img.save(path, 'PNG', optimize=True)
        print(f'  {name} ({size}x{size}{"  maskable" if maskable else ""})')

    print('Done — icons written to frontend/icons/')


if __name__ == '__main__':
    main()
