"""Self-contained IAchat icon: neon speech bubble with circuit traces.

The icon is drawn here and encoded as PNG, so the app ships no binary assets.
"""

import math
import struct
import zlib
from functools import lru_cache

CYAN = (103, 232, 249)
LILAC = (185, 180, 255)
PINK = (244, 114, 182)
DEEP = (7, 8, 12)
BG_TOP = (14, 18, 30)
BG_BOTTOM = (32, 20, 52)
PANEL = (20, 24, 43)


def _mix(a, b, t):
    t = 0.0 if t < 0 else 1.0 if t > 1 else t
    return (a[0] + (b[0] - a[0]) * t,
            a[1] + (b[1] - a[1]) * t,
            a[2] + (b[2] - a[2]) * t)


def _clamp(value, low=0.0, high=1.0):
    return low if value < low else high if value > high else value


def _round_rect_distance(x, y, cx, cy, hw, hh, r):
    dx = abs(x - cx) - (hw - r)
    dy = abs(y - cy) - (hh - r)
    outside = math.hypot(max(dx, 0.0), max(dy, 0.0))
    return outside + min(max(dx, dy), 0.0) - r


def _arc(cx, cy, r, start, end, steps=10):
    return [(cx + r * math.cos(math.radians(start + (end - start) * i / steps)),
             cy + r * math.sin(math.radians(start + (end - start) * i / steps)))
            for i in range(steps + 1)]


class _Canvas:
    def __init__(self, size):
        self.n = size
        self.buf = [0.0] * (size * size * 3)

    def put(self, x, y, color, alpha):
        if alpha <= 0.003 or x < 0 or y < 0 or x >= self.n or y >= self.n:
            return
        a = 1.0 if alpha > 1.0 else alpha
        i = (y * self.n + x) * 3
        b = self.buf
        b[i] += (color[0] - b[i]) * a
        b[i + 1] += (color[1] - b[i + 1]) * a
        b[i + 2] += (color[2] - b[i + 2]) * a

    def segment(self, p0, p1, width, c0, c1, alpha=1.0, shade=None):
        n = self.n
        x0, y0 = p0[0] * n, p0[1] * n
        x1, y1 = p1[0] * n, p1[1] * n
        half = width * n / 2.0
        reach = half + 1.0
        lo_x = max(0, int(math.floor(min(x0, x1) - reach)))
        hi_x = min(n - 1, int(math.ceil(max(x0, x1) + reach)))
        lo_y = max(0, int(math.floor(min(y0, y1) - reach)))
        hi_y = min(n - 1, int(math.ceil(max(y0, y1) + reach)))
        dx, dy = x1 - x0, y1 - y0
        length2 = max(dx * dx + dy * dy, 1e-9)
        for y in range(lo_y, hi_y + 1):
            py = y + 0.5
            for x in range(lo_x, hi_x + 1):
                px = x + 0.5
                t = _clamp(((px - x0) * dx + (py - y0) * dy) / length2)
                dist = math.hypot(px - (x0 + t * dx), py - (y0 + t * dy))
                cov = _clamp(half + 0.5 - dist)
                if cov > 0:
                    color = shade(px / n) if shade else _mix(c0, c1, t)
                    self.put(x, y, color, cov * alpha)

    def disc(self, center, radius, color, alpha=1.0):
        n = self.n
        cx, cy, r = center[0] * n, center[1] * n, radius * n
        for y in range(max(0, int(cy - r - 1)), min(n, int(cy + r + 2))):
            for x in range(max(0, int(cx - r - 1)), min(n, int(cx + r + 2))):
                cov = _clamp(r + 0.5 - math.hypot(x + 0.5 - cx, y + 0.5 - cy))
                if cov > 0:
                    self.put(x, y, color, cov * alpha)

    def arc(self, center, radius, start, end, width, color, alpha=1.0, steps=14):
        self.path(_arc(center[0], center[1], radius, start, end, steps),
                  width, color, color, alpha)

    def path(self, points, width, c0, c1, alpha=1.0):
        for index in range(len(points) - 1):
            start, end = index / (len(points) - 1), (index + 1) / (len(points) - 1)
            self.segment(points[index], points[index + 1], width,
                         _mix(c0, c1, start), _mix(c0, c1, end), alpha)

    def graded_path(self, points, width, c0, c1, left, right, alpha=1.0):
        def shade(u):
            return _mix(c0, c1, (u - left) / (right - left))
        for index in range(len(points) - 1):
            self.segment(points[index], points[index + 1], width,
                         c0, c1, alpha, shade)

    def fill_round_rect(self, cx, cy, hw, hh, r, color, alpha=1.0):
        n = self.n
        for y in range(max(0, int((cy - hh) * n) - 1), min(n, int((cy + hh) * n) + 2)):
            v = (y + 0.5) / n
            for x in range(max(0, int((cx - hw) * n) - 1), min(n, int((cx + hw) * n) + 2)):
                u = (x + 0.5) / n
                d = _round_rect_distance(u, v, cx, cy, hw, hh, r) * n
                cov = _clamp(0.5 - d)
                if cov > 0:
                    self.put(x, y, color, cov * alpha)

    def stroke_round_rect(self, cx, cy, hw, hh, r, width, c0, c1, alpha=1.0):
        n = self.n
        half = width * n / 2.0
        for y in range(max(0, int((cy - hh) * n) - 2), min(n, int((cy + hh) * n) + 3)):
            v = (y + 0.5) / n
            for x in range(max(0, int((cx - hw) * n) - 2), min(n, int((cx + hw) * n) + 3)):
                u = (x + 0.5) / n
                d = _round_rect_distance(u, v, cx, cy, hw, hh, r) * n
                cov = _clamp(half + 0.5 - abs(d))
                if cov > 0:
                    self.put(x, y, _mix(c0, c1, (u - (cx - hw)) / (2 * hw)), cov * alpha)

    def fill_polygon(self, points, color, alpha=1.0):
        n = self.n
        xs = [p[0] * n for p in points]
        ys = [p[1] * n for p in points]
        for y in range(max(0, int(min(ys))), min(n, int(max(ys)) + 1)):
            for x in range(max(0, int(min(xs))), min(n, int(max(xs)) + 1)):
                hits = 0
                for sy in (0.25, 0.75):
                    for sx in (0.25, 0.75):
                        if _inside_polygon(x + sx, y + sy, xs, ys):
                            hits += 1
                if hits:
                    self.put(x, y, color, hits / 4.0 * alpha)

    def png(self):
        n = self.n
        raw = bytearray()
        for y in range(n):
            raw.append(0)
            base = y * n * 3
            for i in range(base, base + n * 3):
                raw.append(int(_clamp(self.buf[i], 0, 255) + 0.5))

        def chunk(name, data):
            return (struct.pack(">I", len(data)) + name + data
                    + struct.pack(">I", zlib.crc32(name + data) & 0xFFFFFFFF))

        return (b"\x89PNG\r\n\x1a\n"
                + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
                + chunk(b"IEND", b""))


def _inside_polygon(x, y, xs, ys):
    inside = False
    count = len(xs)
    for index in range(count):
        j = (index + 1) % count
        if (ys[index] > y) != (ys[j] > y):
            cross = xs[index] + (y - ys[index]) * (xs[j] - xs[index]) / (ys[j] - ys[index])
            if x < cross:
                inside = not inside
    return inside


def _background(canvas):
    n = canvas.n
    for y in range(n):
        v = (y + 0.5) / n
        inside = _mix(BG_TOP, BG_BOTTOM, v)
        for x in range(n):
            u = (x + 0.5) / n
            d = _round_rect_distance(u, v, 0.5, 0.5, 0.478, 0.478, 0.215) * n
            cov = _clamp(0.5 - d)
            canvas.put(x, y, inside, cov)
            if cov < 1.0:
                canvas.put(x, y, DEEP, 1.0 - cov)


def _border(canvas):
    canvas.stroke_round_rect(0.5, 0.5, 0.467, 0.467, 0.206, 0.011, CYAN, PINK, 0.8)


def _circuits(canvas):
    rows = (0.345, 0.425, 0.505, 0.585, 0.645)
    for index, y in enumerate(rows):
        length = 0.085 if index % 2 else 0.055
        canvas.segment((0.185, y), (0.185 + length, y), 0.006,
                       CYAN, _mix(CYAN, LILAC, 0.35), 0.6)
        canvas.disc((0.185, y), 0.013, CYAN, 0.85)
        canvas.segment((0.815, y), (0.815 - length, y), 0.006,
                       PINK, _mix(PINK, LILAC, 0.35), 0.6)
        canvas.disc((0.815, y), 0.013, PINK, 0.85)
    for x, y, color, end in ((0.225, 0.245, CYAN, 0.305), (0.775, 0.245, PINK, 0.305),
                             (0.225, 0.695, CYAN, 0.755), (0.775, 0.695, PINK, 0.755)):
        canvas.segment((x, y), (x, y + 0.045), 0.005, color, color, 0.45)
        canvas.disc((x, end), 0.009, color, 0.7)


def _bubble_path():
    points = [(0.34, 0.285), (0.66, 0.285)]
    points += _arc(0.66, 0.37, 0.085, 270, 360)
    points += [(0.745, 0.62)]
    points += _arc(0.66, 0.62, 0.085, 0, 90)
    points += [(0.352, 0.705), (0.298, 0.808), (0.272, 0.700), (0.255, 0.62),
               (0.255, 0.37)]
    points += _arc(0.34, 0.37, 0.085, 180, 270)
    return points


def _bubble(canvas):
    path = _bubble_path()
    canvas.fill_round_rect(0.5, 0.495, 0.245, 0.21, 0.085, PANEL)
    canvas.fill_polygon(path, PANEL)
    canvas.graded_path(path, 0.052, CYAN, PINK, 0.255, 0.745, 0.12)
    canvas.graded_path(path, 0.019, CYAN, PINK, 0.255, 0.745)


def _letters(canvas):
    # "IA" monogram, wide strokes in a cyan-to-pink gradient.
    canvas.segment((0.437, 0.335), (0.437, 0.535), 0.058, CYAN, LILAC)
    canvas.segment((0.553, 0.335), (0.497, 0.535), 0.058, LILAC, LILAC)
    canvas.segment((0.553, 0.335), (0.609, 0.535), 0.058, LILAC, PINK)
    canvas.segment((0.517, 0.472), (0.589, 0.472), 0.044, LILAC, LILAC)
    # "chat" below, thin lilac strokes.
    width = 0.015
    canvas.arc((0.427, 0.617), 0.031, 40, 320, width, LILAC)
    canvas.segment((0.478, 0.558), (0.478, 0.648), width, LILAC, LILAC)
    canvas.path([(0.478, 0.612), (0.488, 0.596), (0.502, 0.593),
                 (0.512, 0.602), (0.512, 0.648)], width, LILAC, LILAC)
    canvas.arc((0.548, 0.617), 0.030, 0, 360, width, LILAC, 1.0, steps=20)
    canvas.segment((0.578, 0.587), (0.578, 0.648), width, LILAC, LILAC)
    canvas.segment((0.606, 0.563), (0.606, 0.648), width, LILAC, LILAC)
    canvas.segment((0.590, 0.579), (0.621, 0.579), width, LILAC, LILAC)


@lru_cache(maxsize=4)
def render_icon(size: int) -> bytes:
    canvas = _Canvas(size)
    _background(canvas)
    _border(canvas)
    _circuits(canvas)
    _bubble(canvas)
    _letters(canvas)
    return canvas.png()
