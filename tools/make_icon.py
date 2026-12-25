"""Draws the app icon: the letter T on an iOS-style superellipse.   python3 tools/make_icon.py 512.png 192.png"""
import math, sys
from PIL import Image, ImageDraw, ImageFilter, ImageChops
N = 2048; k = N / 1024
def lerp(a, b, t): return tuple(round(x + (y - x) * t) for x, y in zip(a, b))
def hexa(h): return tuple(int(h[i:i+2], 16) for i in (1, 3, 5))
def grad(stops, angle=90):
    im = Image.new("RGB", (256, 256)); px = im.load(); a = math.radians(angle); dx, dy = math.cos(a), math.sin(a)
    for y in range(256):
        for x in range(256):
            t = ((x - 127.5) * dx + (y - 127.5) * dy) / (127.5 * (abs(dx) + abs(dy))) / 2 + .5
            for (p, c), (q, d) in zip(stops, stops[1:]):
                if t <= q: break
            px[x, y] = lerp(hexa(c), hexa(d), min(1, max(0, (t - p) / (q - p))))
    return im.resize((N, N), Image.BICUBIC)
def squircle(n=5.0, m=0):
    """superellipse, the shape of iOS icons"""
    r = N / 2 - m; p = []
    for i in range(1440):
        a = 2 * math.pi * i / 1440; c, s = math.cos(a), math.sin(a)
        p.append((N / 2 + r * math.copysign(abs(c) ** (2 / n), c), N / 2 + r * math.copysign(abs(s) ** (2 / n), s)))
    im = Image.new("L", (N, N), 0); ImageDraw.Draw(im).polygon(p, fill=255); return im
def letter():
    m = Image.new("L", (N, N), 0); d = ImageDraw.Draw(m)
    bx = lambda a, b, c, e, r: d.rounded_rectangle((a * k, b * k, c * k, e * k), r * k, fill=255)
    bx(202, 238, 822, 392, 50)                # crossbar
    bx(430, 238, 594, 806, 50)                # stem
    for s in (-1, 1):                         # soft inner corners
        x = 512 + s * 82; r = 44
        d.rectangle((min(x, x + s * r) * k, 392 * k, max(x, x + s * r) * k, (392 + r) * k), fill=255)
        cx = x + s * r; cy = 392 + r
        d.ellipse(((cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k), fill=0)
    d.rectangle((430 * k, 370 * k, 594 * k, 600 * k), fill=255)
    return m
im = grad([(0, "#38C6FF"), (.5, "#1F7BFF"), (1, "#4B3BF0")], 90)
gl = Image.new("L", (N, N), 0); ImageDraw.Draw(gl).ellipse((-.25 * N, -.75 * N, 1.25 * N, .42 * N), fill=38)
im.paste((255, 255, 255), (0, 0), gl.filter(ImageFilter.GaussianBlur(90 * k)))
h = letter()
sh = ImageChops.offset(h, 0, round(20 * k)).filter(ImageFilter.GaussianBlur(26 * k)).point(lambda v: v * 34 // 100)
im.paste((10, 18, 90), (0, 0), sh)
im.paste(grad([(0, "#FFFFFF"), (.55, "#FFFFFF"), (1, "#D9E6FF")], 90), (0, 0), h)
sq = squircle()
edge = ImageChops.subtract(sq, squircle(m=5 * k)).point(lambda v: v * 22 // 100)
im.paste((255, 255, 255), (0, 0), edge)
im = im.convert("RGBA"); im.putalpha(sq)
for f, n in zip([a for a in sys.argv[1:] if a.endswith(".png")], (512, 192)):
    im.resize((n, n), Image.LANCZOS).save(f, optimize=True)
