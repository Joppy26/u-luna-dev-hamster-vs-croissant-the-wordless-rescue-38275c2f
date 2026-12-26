#!/usr/bin/env python3
"""Hamster vs. Croissant: The Wordless Rescue.

Pure-stdlib deterministic renderer. Draws a 1024x1024 wordless scene
(no text, letters, numbers, or sound-effect lettering anywhere) of a tiny
determined hamster dragging an enormous croissant across a kitchen counter.
Rendered at 2x and box-downsampled for smooth edges.
"""
import math
import os
import struct
import zlib

SS = 2                 # supersample factor
W = H = 1024
SW, SH = W * SS, H * SS
buf = bytearray(SW * SH * 3)


def S(v):
    return v * SS


def blend(px, py, color, alpha):
    if 0 <= px < SW and 0 <= py < SH:
        i = (py * SW + px) * 3
        if alpha >= 1.0:
            buf[i], buf[i + 1], buf[i + 2] = color
        elif alpha > 0.0:
            ia = 1.0 - alpha
            buf[i] = int(buf[i] * ia + color[0] * alpha)
            buf[i + 1] = int(buf[i + 1] * ia + color[1] * alpha)
            buf[i + 2] = int(buf[i + 2] * ia + color[2] * alpha)


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def span(py, x0, x1, color, alpha=1.0):
    """Fill horizontal span [x0,x1] (supersampled coords) on row py."""
    if py < 0 or py >= SH:
        return
    x0 = max(0, x0); x1 = min(SW - 1, x1)
    if x1 < x0:
        return
    base = py * SW * 3
    if alpha >= 1.0:
        buf[base + x0 * 3: base + (x1 + 1) * 3] = bytes(color) * (x1 - x0 + 1)
    elif alpha > 0.0:
        ia = 1.0 - alpha
        r, g, b = color[0] * alpha, color[1] * alpha, color[2] * alpha
        for x in range(x0, x1 + 1):
            i = base + x * 3
            buf[i] = int(buf[i] * ia + r)
            buf[i + 1] = int(buf[i + 1] * ia + g)
            buf[i + 2] = int(buf[i + 2] * ia + b)


def vgrad(y0, y1, top, bottom):
    for y in range(int(S(y0)), int(S(y1))):
        t = (y / SS - y0) / max(1.0, (y1 - y0))
        span(y, 0, SW - 1, lerp(top, bottom, min(1.0, max(0.0, t))))


def rect(x0, y0, x1, y1, color, alpha=1.0):
    for y in range(int(S(y0)), int(S(y1))):
        span(y, int(S(x0)), int(S(x1)) - 1, color, alpha)


def ellipse(cx, cy, rx, ry, color, alpha=1.0, angle=0.0, grad=None):
    """Filled ellipse, optionally rotated (degrees) and vertical-gradient.
    Row-span fill via the quadratic row intersection; gradient colour is
    sampled at each row's centre, which reads as a smooth vertical wash."""
    ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    ext = math.hypot(rx, ry) + 2
    # (u/rx)^2+(v/ry)^2<=1, u=dx*ca+dy*sa, v=-dx*sa+dy*ca
    A = (ca / rx) ** 2 + (sa / ry) ** 2
    for py in range(int(S(cy - ext)), int(S(cy + ext)) + 1):
        dy = py / SS - cy
        B = 2 * dy * sa * ca * (1.0 / rx ** 2 - 1.0 / ry ** 2)
        C = (dy * sa / rx) ** 2 + (dy * ca / ry) ** 2 - 1.0
        disc = B * B - 4 * A * C
        if disc < 0:
            continue
        root = math.sqrt(disc)
        dx0 = (-B - root) / (2 * A)
        dx1 = (-B + root) / (2 * A)
        c = color
        if grad is not None:
            v = -(dx0 + dx1) / 2 * sa + dy * ca
            t = min(1.0, max(0.0, (v / ry + 1.0) / 2.0))
            c = lerp(grad[0], grad[1], t)
        span(py, int(S(cx + dx0)), int(S(cx + dx1)), c, alpha)


def circle(cx, cy, r, color, alpha=1.0, grad=None):
    ellipse(cx, cy, r, r, color, alpha, 0.0, grad)


def polygon(points, color, alpha=1.0):
    ys = [p[1] for p in points]
    for py in range(int(S(min(ys))), int(S(max(ys))) + 1):
        y = py / SS
        nodes = []
        n = len(points)
        for i in range(n):
            x1, y1 = points[i]
            x2, y2 = points[(i + 1) % n]
            if (y1 <= y < y2) or (y2 <= y < y1):
                nodes.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
        nodes.sort()
        for i in range(0, len(nodes) - 1, 2):
            span(py, int(S(nodes[i])), int(S(nodes[i + 1])), color, alpha)


def thick_line(p1, p2, width, color, alpha=1.0):
    dist = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
    steps = max(2, int(dist * SS))
    for i in range(steps + 1):
        t = i / steps
        circle(p1[0] + (p2[0] - p1[0]) * t,
               p1[1] + (p2[1] - p1[1]) * t, width / 2.0, color, alpha)


def polyline(points, width, color, alpha=1.0):
    for i in range(len(points) - 1):
        thick_line(points[i], points[i + 1], width, color, alpha)


def arc(cx, cy, rx, ry, a0, a1, width, color, alpha=1.0, angle=0.0):
    ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    steps = max(8, int(abs(a1 - a0) * max(rx, ry) * SS / 40))
    prev = None
    for i in range(steps + 1):
        a = math.radians(a0 + (a1 - a0) * i / steps)
        u, v = rx * math.cos(a), ry * math.sin(a)
        p = (cx + u * ca - v * sa, cy + u * sa + v * ca)
        if prev is not None:
            thick_line(prev, p, width, color, alpha)
        prev = p


def rrect(x0, y0, x1, y1, r, color, alpha=1.0, grad=None):
    rect(x0 + r, y0, x1 - r, y1, color, alpha)
    rect(x0, y0 + r, x1, y1 - r, color, alpha)
    for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r),
                   (x0 + r, y1 - r), (x1 - r, y1 - r)):
        circle(cx, cy, r, color, alpha)
    if grad is not None:  # soft top-light wash
        ellipse((x0 + x1) / 2, y0 + (y1 - y0) * 0.18,
                (x1 - x0) / 2, (y1 - y0) * 0.22, grad, 0.35)


# ---------------------------------------------------------------- palette
CREAM = (252, 240, 214)
PEACH = (246, 205, 160)
TILE = (238, 222, 190)
GROUT = (214, 190, 152)
WOOD_L = (196, 138, 84)
WOOD_D = (150, 96, 54)
WOOD_EDGE = (112, 68, 38)
CROISS_L = (250, 196, 96)
CROISS_M = (226, 146, 58)
CROISS_D = (172, 96, 34)
CROISS_OUT = (128, 66, 24)
FUR = (238, 176, 106)
FUR_L = (252, 224, 178)
FUR_D = (196, 128, 66)
PINK = (244, 150, 150)
DARK = (74, 44, 28)
ROPE = (176, 140, 92)
ROPE_D = (128, 96, 58)
RED = (196, 52, 60)
GLASS = (214, 236, 240)
SWEAT = (110, 190, 235)
WHITE = (255, 252, 244)


def draw():
    # ---- wall + tiles -------------------------------------------------
    vgrad(0, 712, CREAM, PEACH)
    for gx in range(0, 1025, 128):
        rect(gx - 2, 0, gx + 2, 712, GROUT, 0.55)
    for gy in range(0, 713, 128):
        rect(0, gy - 2, 1024, gy + 2, GROUT, 0.55)
    for ty in range(4):
        for tx in range(8):
            if (tx + ty) % 2 == 0:
                rect(tx * 128 + 3, ty * 128 + 3, tx * 128 + 125,
                     ty * 128 + 125, TILE, 0.35)

    # ---- window with morning light (top right) ------------------------
    rrect(726, 56, 968, 330, 18, (120, 82, 52))
    rrect(742, 72, 952, 314, 12, (196, 228, 240))
    vgrad_win = [(742, 72), (952, 72), (952, 314), (742, 314)]
    polygon(vgrad_win, (222, 240, 246), 0.55)
    circle(884, 138, 40, (255, 224, 120))           # sun
    circle(884, 138, 54, (255, 232, 150), 0.35)
    ellipse(798, 256, 50, 24, (168, 208, 150))      # hills
    ellipse(902, 266, 44, 20, (146, 194, 134))
    rect(841, 72, 853, 314, (120, 82, 52))          # mullions
    rect(742, 186, 952, 198, (120, 82, 52))
    rect(712, 330, 982, 350, (140, 96, 58))         # sill
    # light shaft slanting down-left
    polygon([(742, 120), (952, 330), (560, 712), (300, 712)],
            (255, 240, 190), 0.16)
    polygon([(800, 90), (952, 220), (700, 712), (500, 712)],
            (255, 244, 200), 0.13)

    # hanging utensils silhouette (left wall, no markings)
    thick_line((96, 60), (96, 150), 7, (150, 110, 74))
    ellipse(96, 196, 34, 48, (168, 124, 84))
    ellipse(96, 196, 24, 38, (188, 144, 100))
    thick_line((196, 60), (196, 140), 7, (150, 110, 74))
    circle(196, 196, 52, (160, 116, 78))
    circle(196, 196, 40, (182, 138, 96))

    # ---- counter ------------------------------------------------------
    vgrad(700, 1024, WOOD_L, WOOD_D)
    rect(0, 700, 1024, 716, (222, 168, 108))
    rect(0, 716, 1024, 724, WOOD_EDGE, 0.6)
    for gy in (800, 884, 962):
        rect(0, gy, 1024, gy + 5, WOOD_EDGE, 0.45)
    for i in range(46):  # deterministic grain streaks
        gx = (i * 173) % 980 + 20
        gy = 736 + (i * 97) % 260
        thick_line((gx, gy), (gx + 60 + (i * 31) % 90, gy + 3),
                   3, WOOD_EDGE, 0.18)

    # ---- scale props: milk bottle (left), jam jar (right) -------------
    ellipse(84, 706, 56, 14, (90, 52, 30), 0.30)   # shadow
    rrect(44, 512, 124, 704, 26, WHITE)
    rrect(44, 512, 124, 704, 26, GLASS, 0.35)
    rect(62, 462, 106, 528, WHITE)
    rect(62, 462, 106, 528, GLASS, 0.35)
    rrect(56, 436, 112, 470, 8, RED)                # plain cap, no label
    rect(44, 586, 124, 640, (240, 178, 92), 0.85)   # blank band
    thick_line((60, 530), (60, 680), 10, WHITE, 0.8)

    ellipse(918, 710, 76, 15, (90, 52, 30), 0.30)
    rrect(852, 540, 984, 706, 22, RED)
    rrect(852, 540, 984, 706, 22, (120, 20, 30), 0.18)
    ellipse(918, 640, 52, 44, (222, 84, 92), 0.8)   # jam glow
    rrect(844, 500, 992, 548, 14, (236, 196, 120))  # gingham-less lid
    for gx in range(860, 986, 26):
        rect(gx, 502, gx + 12, 546, (214, 120, 96), 0.55)
    thick_line((876, 566), (876, 682), 12, WHITE, 0.55)
    circle(918, 612, 15, (160, 30, 44))             # berry shapes, no text
    circle(946, 646, 12, (160, 30, 44))
    circle(892, 654, 11, (160, 30, 44))

    # ---- plate under croissant ----------------------------------------
    ellipse(640, 766, 348, 60, (90, 52, 30), 0.28)  # contact shadow
    ellipse(640, 748, 340, 58, (238, 240, 242))
    ellipse(640, 742, 340, 58, WHITE)
    ellipse(640, 740, 272, 42, (226, 232, 236))
    arc(640, 742, 330, 54, 8, 172, 5, (196, 206, 214))

    # ---- THE CROISSANT (enormous, segmented crescent) -----------------
    # segments along a shallow arc, fat middle tapering to curled tips
    segs = [
        # cx, cy, rx, ry, angle
        (352, 690, 62, 44, -38),
        (420, 636, 92, 68, -30),
        (512, 592, 118, 92, -16),
        (622, 578, 134, 108, -2),
        (736, 592, 118, 94, 14),
        (830, 640, 92, 70, 30),
        (896, 700, 60, 44, 42),
    ]
    # outline pass (slightly larger, dark)
    for cx, cy, rx, ry, ang in segs:
        ellipse(cx, cy + 5, rx + 7, ry + 7, CROISS_OUT, 1.0, ang)
    # body pass with golden gradient
    for cx, cy, rx, ry, ang in segs:
        ellipse(cx, cy, rx, ry, CROISS_M, 1.0, ang,
                grad=(CROISS_L, CROISS_D))
    # flaky layer arcs + toasted ridges on each segment
    for cx, cy, rx, ry, ang in segs:
        for k, frac in enumerate((0.78, 0.55, 0.32)):
            arc(cx, cy, rx * frac, ry * frac, 195, 345, 7,
                CROISS_D if k % 2 == 0 else CROISS_L,
                0.75 if k % 2 == 0 else 0.9, ang)
        arc(cx, cy, rx * 0.92, ry * 0.92, 205, 335, 6, CROISS_OUT, 0.55, ang)
        # glossy highlight
        ellipse(cx - rx * 0.28, cy - ry * 0.42, rx * 0.26, ry * 0.14,
                (255, 230, 170), 0.45, ang)
    # curled tip spirals
    for cx, cy, ang in ((352, 690, -38), (896, 700, 42)):
        arc(cx, cy, 30, 22, 0, 300, 8, CROISS_D, 0.9, ang)
        arc(cx, cy, 15, 11, 0, 300, 7, CROISS_OUT, 0.9, ang)
    # sesame-like toasted flecks (deterministic)
    for i in range(60):
        cx, cy, rx, ry, ang = segs[i % len(segs)]
        ox = ((i * 53) % 100 - 50) / 50.0 * rx * 0.62
        oy = ((i * 37) % 100 - 50) / 50.0 * ry * 0.55 - ry * 0.15
        ellipse(cx + ox, cy + oy, 7, 4, CROISS_OUT, 0.5, (i * 47) % 90 - 45)

    # crumbs trail behind / around
    crumbs = [(300, 786, 13), (356, 812, 10), (452, 826, 12), (548, 838, 9),
              (668, 836, 11), (782, 822, 9), (872, 800, 12), (252, 820, 8),
              (404, 856, 8), (716, 862, 8), (596, 868, 7), (318, 756, 8)]
    for cx, cy, r in crumbs:
        ellipse(cx, cy + 4, r, r * 0.45, (90, 52, 30), 0.25)
        ellipse(cx, cy, r, r * 0.72, CROISS_M, 1.0, cx % 50 - 25,
                grad=(CROISS_L, CROISS_D))

    # ---- rope: tied around left tip, taut to hamster paws -------------
    arc(368, 676, 58, 46, 90, 430, 13, ROPE_D, 1.0, -30)
    arc(368, 676, 58, 46, 90, 430, 8, ROPE, 1.0, -30)
    circle(330, 640, 17, ROPE_D)
    circle(330, 640, 12, ROPE)
    rope_pts = [(330, 640), (292, 640), (254, 638), (222, 636)]
    polyline(rope_pts, 13, ROPE_D)
    polyline(rope_pts, 8, ROPE)
    for t in (0.18, 0.38, 0.58, 0.78):  # rope twist ticks
        x = 330 + (222 - 330) * t
        y = 640 + (636 - 640) * t
        thick_line((x - 5, y - 7), (x + 5, y + 7), 4, ROPE_D, 0.8)

    # ---- THE HAMSTER (tiny, leaning back, straining) ------------------
    hx, hy = 168, 660            # body centre; feet near y=806
    ellipse(hx + 6, 772, 104, 20, (90, 52, 30), 0.32)   # shadow
    # dust puffs at braced feet
    for cx, cy, r in ((96, 766, 26), (128, 780, 20), (232, 778, 18)):
        circle(cx, cy, r, (240, 226, 198), 0.55)
    # tail
    circle(hx - 88, hy + 62, 22, FUR_L)
    circle(hx - 88, hy + 62, 22, FUR_D, 0.25)
    # far leg + foot (braced forward)
    ellipse(hx + 44, hy + 84, 52, 24, FUR_D, 1.0, 18)
    ellipse(hx + 92, hy + 104, 30, 15, PINK, 1.0, 6)
    # body leaning back ~ -24 degrees
    ellipse(hx, hy, 86, 102, FUR_D, 1.0, -24)
    ellipse(hx - 4, hy - 6, 80, 96, FUR, 1.0, -24, grad=(FUR_L, FUR))
    ellipse(hx + 26, hy + 30, 46, 62, FUR_L, 1.0, -24)   # belly
    # back stripe
    arc(hx - 8, hy - 4, 66, 84, 130, 245, 16, FUR_D, 0.65, -24)
    # near leg + foot dug in behind
    ellipse(hx - 40, hy + 88, 54, 25, FUR, 1.0, -14)
    ellipse(hx - 88, hy + 106, 32, 15, PINK, 1.0, -4)
    for dx in (-14, 0, 14):                              # toes
        circle(hx - 88 + dx, hy + 112, 7, PINK)
        circle(hx + 92 + dx, hy + 110, 7, PINK)
    # head (tilted up toward croissant, cheeks puffed)
    gx, gy = hx + 38, hy - 96
    circle(gx - 46, gy - 44, 27, FUR_D)                  # far ear
    circle(gx - 46, gy - 44, 16, PINK)
    circle(gx, gy, 66, FUR_D)
    circle(gx - 3, gy - 4, 62, FUR, 1.0, grad=(FUR_L, FUR))
    circle(gx + 30, gy - 52, 29, FUR)                    # near ear
    circle(gx + 30, gy - 52, 17, PINK)
    ellipse(gx + 34, gy + 30, 40, 34, FUR_L)             # cheek pouch R
    ellipse(gx - 38, gy + 34, 34, 30, FUR_L)             # cheek pouch L
    ellipse(gx + 8, gy + 44, 34, 26, WHITE)              # muzzle
    circle(gx + 34, gy + 34, 10, PINK)                   # nose
    ellipse(gx + 31, gy + 31, 4, 3, WHITE, 0.9)
    arc(gx + 16, gy + 52, 20, 13, 15, 150, 6, DARK)      # gritted mouth
    for tx in (4, 16, 28):                               # buck teeth
        rrect(gx + tx, gy + 52, gx + tx + 10, gy + 68, 3, WHITE)
    arc(gx + 16, gy + 52, 20, 13, 15, 150, 4, DARK)
    # squeezed-shut determined eye + brow
    arc(gx + 22, gy - 12, 20, 15, 200, 340, 8, DARK)
    thick_line((gx + 2, gy - 38), (gx + 42, gy - 28), 9, FUR_D)
    circle(gx - 52, gy + 8, 17, PINK, 0.55)              # blush
    # whiskers swept back by effort
    for dy, ln in ((-2, 44), (9, 50), (20, 42)):
        thick_line((gx + 38, gy + 40 + dy), (gx + 38 - ln, gy + 34 + dy),
                   3, (170, 128, 92), 0.65)
    # arms reaching forward, paws gripping the rope
    thick_line((hx + 52, hy - 34), (222, 636), 30, FUR_D)
    thick_line((hx + 52, hy - 34), (222, 636), 22, FUR)
    thick_line((hx + 40, hy + 6), (206, 654), 28, FUR_D)
    thick_line((hx + 40, hy + 6), (206, 654), 20, FUR)
    circle(224, 634, 19, PINK)                           # paw over rope
    circle(206, 656, 17, PINK)
    for dx in (-10, 0, 10):
        arc(224 + dx, 626, 6, 8, 180, 360, 4, (196, 110, 110))
    # sweat drops flying off
    for cx, cy, r, ang in ((gx - 84, gy - 58, 13, -30), (gx - 108, gy - 8, 10, -50),
                           (gx - 66, gy - 104, 11, -15), (gx + 66, gy - 88, 9, 25)):
        ellipse(cx, cy, r * 0.72, r, SWEAT, 0.95, ang)
        polygon([(cx - r * 0.6, cy - r * 0.5), (cx + r * 0.6, cy - r * 0.5),
                 (cx, cy - r * 1.9)], SWEAT, 0.95)
        circle(cx - r * 0.25, cy - r * 0.2, r * 0.28, WHITE, 0.9)
    # motion / strain lines behind hamster
    for (x1, y1, x2, y2) in ((44, 572, 96, 588), (30, 636, 84, 644),
                             (48, 702, 100, 696), (70, 516, 112, 538)):
        thick_line((x1, y1), (x2, y2), 9, (196, 140, 92), 0.75)
    # little effort starbursts near rope (shapes only, no lettering)
    for cx, cy in ((268, 600), (300, 688)):
        for a in range(0, 360, 60):
            rad = math.radians(a)
            thick_line((cx + 8 * math.cos(rad), cy + 8 * math.sin(rad)),
                       (cx + 22 * math.cos(rad), cy + 22 * math.sin(rad)),
                       6, (240, 178, 92), 0.9)

    # warm vignette corners
    for cx, cy in ((0, 0), (1024, 0), (0, 1024), (1024, 1024)):
        ellipse(cx, cy, 320, 320, (120, 66, 34), 0.06)


def downsample():
    out = bytearray(W * H * 3)
    for y in range(H):
        for x in range(W):
            r = g = b = 0
            for dy in range(SS):
                base = ((y * SS + dy) * SW + x * SS) * 3
                for dx in range(SS):
                    i = base + dx * 3
                    r += buf[i]
                    g += buf[i + 1]
                    b += buf[i + 2]
            o = (y * W + x) * 3
            n = SS * SS
            out[o], out[o + 1], out[o + 2] = r // n, g // n, b // n
    return bytes(out)


def write_png(path, pixels):
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw += pixels[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def main():
    draw()
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    size = write_png(path, downsample())
    print(f"wrote {path} ({W}x{H}, {size} bytes)")


if __name__ == "__main__":
    main()
