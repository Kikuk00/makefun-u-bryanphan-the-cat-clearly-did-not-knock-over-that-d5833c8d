#!/usr/bin/env python3
"""INSPECTOR WHISKERS: the detective is also the only suspect.

One square picture: a wide-eyed cat in a deerstalker, magnifying glass
raised over the evidence, sitting calmly beside a toppled coffee mug,
a glossy spill, numbered evidence markers and a trail of coffee paw
prints that leads straight back to its own paw.

Standard-library-only illustration: hand-written rasterizer at
2048x2048 (2x supersampling), box-downscaled to 1024x1024, PNG via
zlib/struct. Deterministic, no external assets.

Composition note: the joke reads in one glance if the eye lands on
the cat first, then follows the paw-print trail to the mug, so the
cat is drawn largest and highest-contrast, the spill anchors the
lower foreground, and the evidence markers stay small enough to
reward a second look without competing with the suspect.
"""

import math
import os
import struct
import zlib

S = 2
OUT = 1024
W = OUT * S


def mix(c1, c2, t):
    return tuple(int(a + (b - a) * t + 0.5) for a, b in zip(c1, c2))


def arc_pts(cx, cy, rx, ry, a0, a1, n=40):
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n)))
            for i in range(n + 1)]


def smooth_closed(pts, per=9):
    out, m = [], len(pts)
    for i in range(m):
        p0, p1, p2, p3 = pts[i - 1], pts[i], pts[(i + 1) % m], pts[(i + 2) % m]
        for j in range(per):
            t = j / per
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * ((2 * p1[k]) + (-p0[k] + p2[k]) * t
                                    + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2
                                    + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3)
                             for k in (0, 1)))
    return out


def smooth_open(pts, per=9):
    ext = [pts[0]] + list(pts) + [pts[-1]]
    out = []
    for i in range(len(ext) - 3):
        p0, p1, p2, p3 = ext[i], ext[i + 1], ext[i + 2], ext[i + 3]
        for j in range(per):
            t = j / per
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * ((2 * p1[k]) + (-p0[k] + p2[k]) * t
                                    + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2
                                    + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3)
                             for k in (0, 1)))
    out.append(pts[-1])
    return out


class Canvas:
    def __init__(self):
        self.buf = bytearray(W * W * 3)

    def _span(self, y, x0, x1, col, alpha):
        if y < 0 or y >= W:
            return
        x0, x1 = max(0, x0), min(W - 1, x1)
        if x1 < x0:
            return
        buf, i, n = self.buf, (y * W + x0) * 3, x1 - x0 + 1
        if alpha >= 255:
            buf[i:i + n * 3] = bytes(col) * n
        else:
            a, ia = alpha, 255 - alpha
            r, g, b = col
            for _ in range(n):
                buf[i] = (r * a + buf[i] * ia) // 255
                buf[i + 1] = (g * a + buf[i + 1] * ia) // 255
                buf[i + 2] = (b * a + buf[i + 2] * ia) // 255
                i += 3

    def poly(self, pts, col, alpha=255):
        p = [(x * S, y * S) for x, y in pts]
        ys = [q[1] for q in p]
        y0, y1 = int(math.floor(min(ys))), int(math.ceil(max(ys)))
        m = len(p)
        for y in range(y0, y1 + 1):
            yc, xs = y + 0.5, []
            for i in range(m):
                x1, yy1 = p[i]
                x2, yy2 = p[(i + 1) % m]
                if (yy1 <= yc < yy2) or (yy2 <= yc < yy1):
                    xs.append(x1 + (yc - yy1) * (x2 - x1) / (yy2 - yy1))
            xs.sort()
            for k in range(0, len(xs) - 1, 2):
                self._span(y, int(math.ceil(xs[k])),
                           int(math.floor(xs[k + 1])), col, alpha)

    def ellipse(self, cx, cy, rx, ry, col, alpha=255, rot=0.0):
        if rot:
            a = math.radians(rot)
            ca, sa = math.cos(a), math.sin(a)
            pts = []
            for i in range(64):
                t = 2 * math.pi * i / 64
                ex, ey = rx * math.cos(t), ry * math.sin(t)
                pts.append((cx + ex * ca - ey * sa, cy + ex * sa + ey * ca))
            self.poly(pts, col, alpha)
            return
        cx, cy, rx, ry = cx * S, cy * S, rx * S, ry * S
        for y in range(int(cy - ry), int(cy + ry) + 1):
            dy = (y + 0.5 - cy) / ry
            if abs(dy) >= 1.0:
                continue
            dx = rx * math.sqrt(1.0 - dy * dy)
            self._span(y, int(math.ceil(cx - dx)), int(math.floor(cx + dx)),
                       col, alpha)

    def circle(self, cx, cy, r, col, alpha=255):
        self.ellipse(cx, cy, r, r, col, alpha)

    def rect(self, x0, y0, x1, y1, col, alpha=255):
        for y in range(int(y0 * S), int(y1 * S)):
            self._span(y, int(x0 * S), int(x1 * S) - 1, col, alpha)

    def rrect_pts(self, x0, y0, x1, y1, r):
        pts = []
        for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0),
                           (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
            pts += arc_pts(cx, cy, r, r, a0, a0 + 90, 10)
        return pts

    def rrect(self, x0, y0, x1, y1, r, col, alpha=255):
        self.poly(self.rrect_pts(x0, y0, x1, y1, r), col, alpha)

    def gradient_v(self, x0, y0, x1, y1, top, bot):
        iy0, iy1 = int(y0 * S), int(y1 * S)
        for iy in range(iy0, iy1):
            t = (iy - iy0) / max(1, iy1 - iy0)
            self._span(iy, int(x0 * S), int(x1 * S) - 1, mix(top, bot, t), 255)

    def stroke(self, pts, width, col, alpha=255, closed=False):
        seq = list(pts) + ([pts[0]] if closed else [])
        r = width / 2.0
        step = max(1.2, width * 0.32)
        for i in range(len(seq) - 1):
            x1, y1 = seq[i]
            x2, y2 = seq[i + 1]
            d = math.hypot(x2 - x1, y2 - y1)
            n = max(1, int(d / step))
            for j in range(n + 1):
                t = j / n
                self.circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, r, col, alpha)

    def line(self, p1, p2, width, col, alpha=255):
        self.stroke([p1, p2], width, col, alpha)

    def outline(self, pts, width, col, alpha=255):
        self.stroke(pts, width, col, alpha, closed=True)

    def ellipse_outline(self, cx, cy, rx, ry, width, col, alpha=255,
                        a0=0, a1=360):
        self.stroke(arc_pts(cx, cy, rx, ry, a0, a1, 72), width, col, alpha,
                    closed=(a1 - a0 >= 360))


# ---------------------------------------------------------------- palette
INK = (56, 38, 34)
WALL_T = (252, 224, 186)
WALL_B = (246, 192, 150)
TILE = (238, 176, 138)
WOOD = (176, 112, 66)
WOOD_D = (140, 84, 46)
WOOD_L = (206, 146, 92)
CLOTH = (250, 240, 224)
CLOTH_R = (214, 74, 64)
SKY_T = (140, 206, 238)
SKY_B = (214, 242, 250)
FUR = (244, 158, 72)
FUR_D = (214, 112, 42)
FUR_DEEP = (176, 82, 30)
CREAM = (255, 243, 222)
PINK = (248, 158, 156)
COFFEE = (92, 50, 28)
COFFEE_L = (138, 84, 44)
COFFEE_D = (62, 32, 18)
TEAL = (28, 150, 152)
TEAL_D = (18, 108, 114)
TEAL_L = (96, 198, 196)
YELLOW = (250, 200, 48)
YELLOW_D = (224, 162, 28)
BROWN = (146, 102, 62)
BROWN_D = (108, 72, 40)
GOLD = (232, 178, 64)
WHITE = (255, 252, 246)


def paw_print(cv, cx, cy, scale, rot, col, alpha=255):
    a = math.radians(rot)
    ca, sa = math.cos(a), math.sin(a)

    def place(dx, dy):
        return (cx + (dx * ca - dy * sa) * scale,
                cy + (dx * sa + dy * ca) * scale)
    p = place(0, 9)
    cv.ellipse(p[0], p[1], 16 * scale, 12.5 * scale, col, alpha, rot=rot)
    for dx, dy in ((-18, -8), (-6.5, -16), (6.5, -16), (18, -8)):
        p = place(dx, dy)
        cv.ellipse(p[0], p[1], 7 * scale, 9 * scale, col, alpha, rot=rot)


def sparkle(cv, cx, cy, r, col, alpha=255):
    cv.poly([(cx, cy - r), (cx + r * .22, cy - r * .22), (cx + r, cy),
             (cx + r * .22, cy + r * .22), (cx, cy + r),
             (cx - r * .22, cy + r * .22), (cx - r, cy),
             (cx - r * .22, cy - r * .22)], col, alpha)


def leaf(cv, cx, cy, length, width, rot, col):
    a = math.radians(rot)
    ca, sa = math.cos(a), math.sin(a)
    pts = []
    for i in range(25):
        t = i / 24
        x = (t - .5) * length
        y = -math.sin(t * math.pi) * width
        pts.append((cx + x * ca - y * sa, cy + x * sa + y * ca))
    for i in range(24, -1, -1):
        t = i / 24
        x = (t - .5) * length
        y = math.sin(t * math.pi) * width * .72
        pts.append((cx + x * ca - y * sa, cy + x * sa + y * ca))
    cv.poly(pts, col)
    tip = (cx + .5 * length * ca, cy + .5 * length * sa)
    base = (cx - .5 * length * ca, cy - .5 * length * sa)
    cv.line(base, tip, 4, mix(col, INK, .35), 170)


# ---------------------------------------------------------------- the cat
def draw_cat(cv, cx, base, s, look=(-14, -10), hide_leg=None, tail_side=-1):
    """Sitting front-facing cat. Local origin at the paws, up is -y."""
    def X(dx):
        return cx + dx * s

    def Y(dy):
        return base + dy * s

    def E(dx, dy, rx, ry, col, alpha=255, rot=0.0):
        cv.ellipse(X(dx), Y(dy), rx * s, ry * s, col, alpha, rot)

    def P(pts, col, alpha=255):
        cv.poly([(X(x), Y(y)) for x, y in pts], col, alpha)

    def ST(pts, width, col, alpha=255, closed=False):
        cv.stroke([(X(x), Y(y)) for x, y in pts], width * s, col, alpha, closed)

    # tail curling round the front
    t = tail_side
    tail = smooth_open([(t * 140, -120), (t * 248, -84), (t * 282, -26),
                        (t * 208, 6), (t * 96, 2)], 10)
    ST(tail, 64, INK)
    ST(tail, 50, FUR)
    for dx, dy, rot in ((t * 258, -58, 70), (t * 238, -8, 20),
                        (t * 160, 4, -6)):
        cv.line((X(dx) - 20 * s, Y(dy) - 8 * s),
                (X(dx) + 20 * s, Y(dy) + 8 * s), 13 * s, FUR_DEEP, 200)

    # haunches + body
    E(-148, -96, 98, 112, FUR, rot=14)
    E(148, -96, 98, 112, FUR, rot=-14)
    body = smooth_closed([(-150, -70), (-168, -250), (-118, -392),
                          (0, -432), (118, -392), (168, -250), (150, -70),
                          (70, -26), (-70, -26)], 10)
    P(body, FUR)
    ST(body, 9, INK, closed=True)
    # body stripes
    for side in (-1, 1):
        for dy in (-330, -272, -214):
            ST(smooth_open([(side * 150, dy), (side * 112, dy + 14),
                            (side * 88, dy + 6)], 6), 15, FUR_DEEP, 190)
    E(0, -188, 96, 158, CREAM)                      # belly
    E(0, -188, 96, 158, (240, 214, 178), 90)

    # front legs + paws
    for side in (-1, 1):
        if hide_leg == side:
            continue
        leg = cv.rrect_pts(X(side * 66) - 40 * s, Y(-268),
                           X(side * 66) + 40 * s, Y(-34), 36 * s)
        cv.poly(leg, FUR)
        cv.outline(leg, 8 * s, INK)
        E(side * 66, -26, 58, 30, CREAM)
        cv.ellipse_outline(X(side * 66), Y(-26), 58 * s, 30 * s, 7 * s, INK)
        for dx in (-20, 0, 20):
            cv.line((X(side * 66 + dx), Y(-44)), (X(side * 66 + dx), Y(-16)),
                    5 * s, FUR_DEEP, 180)

    # ears
    for side in (-1, 1):
        ear = [(side * 92, -612), (side * 176, -700), (side * 188, -540),
                (side * 128, -496)]
        P(ear, FUR)
        ST(ear, 9, INK, closed=True)
        inner = [(side * 118, -590), (side * 162, -656), (side * 166, -552)]
        P(inner, PINK)

    # head
    E(0, -520, 188, 168, FUR)
    cv.ellipse_outline(X(0), Y(-520), 188 * s, 168 * s, 9 * s, INK)
    E(-118, -452, 62, 46, FUR, rot=18)               # cheek fluff
    E(118, -452, 62, 46, FUR, rot=-18)
    for dx in (-52, 0, 52):                          # forehead stripes
        ST(smooth_open([(dx, -668), (dx * .92, -622), (dx * .85, -592)], 6),
           16, FUR_DEEP, 200)
    for side in (-1, 1):                             # cheek stripes
        for dy in (-492, -456):
            ST(smooth_open([(side * 176, dy), (side * 132, dy + 10)], 5),
               13, FUR_DEEP, 190)
    E(0, -438, 104, 66, CREAM)                       # muzzle

    # huge innocent eyes, glancing away from the mess
    for side in (-1, 1):
        E(side * 76, -540, 47, 54, WHITE)
        cv.ellipse_outline(X(side * 76), Y(-540), 47 * s, 54 * s, 7 * s, INK)
        px, py = side * 76 + look[0], -540 + look[1]
        E(px, py, 25, 30, (44, 92, 66))
        E(px, py, 15, 20, INK)
        E(px - 8, py - 13, 8, 8, WHITE)
        E(px + 9, py + 10, 4.5, 4.5, WHITE, 220)
        # raised brows: pure innocence
        ST(smooth_open([(side * 122, -622), (side * 78, -644),
                        (side * 34, -626)], 8), 11, FUR_DEEP)
    # nose + tiny flat mouth
    P([(-20, -478), (20, -478), (0, -452)], (232, 96, 110))
    ST(smooth_open([(0, -452), (0, -438)], 4), 6, INK)
    ST(smooth_open([(-30, -428), (-8, -436), (8, -436), (30, -428)], 6),
       7, INK)
    E(-128, -452, 30, 17, PINK, 130, rot=-12)        # blush
    E(128, -452, 30, 17, PINK, 130, rot=12)
    for side in (-1, 1):                             # whiskers
        for i, dy in enumerate((-470, -446, -422)):
            ST(smooth_open([(side * 74, dy), (side * 168, dy - 12 + i * 14),
                            (side * 238, dy - 18 + i * 22)], 7),
               5, (150, 104, 76), 210)


def draw_hat(cv, cx, cy):
    """Deerstalker, slightly crooked, ears poking out either side."""
    dome = arc_pts(cx, cy + 26, 156, 96, 180, 360, 44) + [(cx + 156, cy + 26),
                                                         (cx - 156, cy + 26)]
    cv.poly(dome, BROWN)
    cv.outline(dome, 8, INK)
    for dx in (-96, -48, 0, 48, 96):                 # plaid
        cv.line((cx + dx, cy - 62 + abs(dx) * .32), (cx + dx, cy + 24),
                7, BROWN_D, 150)
    cv.stroke(arc_pts(cx, cy + 26, 156, 96, 205, 335, 40), 7, BROWN_D, 150)
    cv.ellipse(cx, cy + 30, 196, 30, BROWN_D, rot=-5)     # brim
    cv.ellipse_outline(cx, cy + 30, 196, 30, 7, INK)
    cv.ellipse(cx, cy + 22, 196, 28, BROWN, rot=-5)
    for side in (-1, 1):                             # ear flaps
        flap = cv.rrect_pts(cx + side * 150 - 34, cy + 18,
                            cx + side * 150 + 34, cy + 118, 30)
        cv.poly(flap, BROWN)
        cv.outline(flap, 7, INK)
        cv.circle(cx + side * 150, cy + 92, 9, GOLD)
    cv.circle(cx, cy - 70, 15, BROWN_D)              # button
    cv.circle(cx - 4, cy - 75, 5, GOLD)


DIGITS = {
    1: [[(.5, 0), (.5, 1)], [(.28, .18), (.5, 0)]],
    2: [[(.18, .16), (.4, 0), (.66, .08), (.78, .3), (.2, .98), (.8, .98)]],
    3: [[(.2, .1), (.55, 0), (.76, .2), (.58, .44), (.3, .46)],
        [(.58, .44), (.78, .66), (.62, .94), (.28, .98), (.14, .82)]],
}


def evidence_marker(cv, x, y, num):
    cv.ellipse(x, y + 44, 58, 13, INK, 70)
    cv.poly([(x, y - 56), (x + 52, y + 42), (x + 18, y + 42)], YELLOW_D)
    face = [(x, y - 56), (x - 52, y + 42), (x + 18, y + 42)]
    cv.poly(face, YELLOW)
    cv.outline(face, 6, INK)
    cv.line((x, y - 56), (x + 52, y + 42), 6, INK)
    for stroke in DIGITS[num]:
        pts = [(x - 17 + px * 36, y - 26 + py * 52) for px, py in stroke]
        cv.stroke(smooth_open(pts, 5), 8, INK)


def spill(cv, pts, col=COFFEE):
    blob = smooth_closed(pts, 10)
    cv.poly(blob, col)
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    inner = [(cx + (x - cx) * .68, cy + (y - cy) * .62) for x, y in pts]
    cv.poly(smooth_closed(inner, 10), COFFEE_L, 150)
    cv.ellipse(cx - 40, cy - 16, 90, 20, WHITE, 70, rot=-8)
    cv.ellipse(cx + 90, cy + 26, 52, 13, WHITE, 55, rot=6)


# ---------------------------------------------------------------- scene
def draw_room(cv):
    cv.gradient_v(0, 0, 1024, 660, WALL_T, WALL_B)
    for x in range(64, 1024, 128):                   # wall tiles
        cv.line((x, 0), (x, 660), 4, TILE, 120)
    for y in range(84, 660, 116):
        cv.line((0, y), (1024, y), 4, TILE, 120)
    # window, top right
    cv.rrect(694, 56, 982, 392, 18, WHITE)
    cv.gradient_v(716, 78, 960, 370, SKY_T, SKY_B)
    cv.circle(892, 140, 40, (252, 208, 76))
    cv.circle(892, 140, 58, (252, 208, 76), 70)
    for cx, cy, r in ((786, 150, 34), (828, 138, 42), (872, 152, 32),
                      (772, 292, 28), (812, 282, 34)):
        cv.ellipse(cx, cy, r * 1.5, r * .62, WHITE, 235)
    cv.line((838, 78), (838, 370), 12, WHITE)
    cv.line((716, 224), (960, 224), 12, WHITE)
    cv.outline(cv.rrect_pts(694, 56, 982, 392, 18), 8, INK)
    for x0, flip in ((672, 1), (978, -1)):           # tied-back curtains
        pts = [(x0, 42), (x0 + flip * 52, 42), (x0 + flip * 30, 190),
               (x0 + flip * 16, 300), (x0 + flip * 44, 438),
               (x0 - flip * 6, 438), (x0 + flip * 2, 260)]
        cv.poly(smooth_closed(pts, 8), CLOTH_R)
        cv.stroke(smooth_open([(x0 + flip * 26, 60), (x0 + flip * 18, 200),
                               (x0 + flip * 26, 420)], 8),
                  7, mix(CLOTH_R, INK, .3), 160)
        cv.ellipse(x0 + flip * 14, 302, 20, 13, GOLD, rot=flip * -18)
    # shelf with jars, top left
    cv.rrect(36, 196, 330, 220, 8, WOOD_D)
    for x, h, col in ((66, 96, TEAL), (140, 126, (238, 170, 72)),
                      (222, 84, (198, 92, 120))):
        cv.rrect(x, 196 - h, x + 58, 196, 12, col)
        cv.rrect(x + 6, 196 - h - 18, x + 52, 196 - h + 4, 8, WOOD_D)
        cv.ellipse(x + 29, 196 - h / 2, 17, 22, WHITE, 200)
    # framed fish picture
    cv.rrect(52, 300, 212, 430, 10, BROWN_D)
    cv.rect(66, 314, 198, 416, (196, 232, 240))
    cv.ellipse(122, 365, 44, 24, (240, 130, 70))
    cv.poly([(160, 365), (192, 340), (192, 390)], (240, 130, 70))
    cv.circle(100, 358, 6, INK)
    for cx, cy in ((86, 336), (104, 326)):
        cv.circle(cx, cy, 7, WHITE, 200)
    # hanging lamp
    cv.line((512, 0), (512, 92), 7, INK)
    cv.poly([(442, 168), (582, 168), (540, 92), (484, 92)], TEAL_D)
    cv.ellipse(512, 176, 66, 20, (252, 220, 130))
    cv.circle(512, 196, 90, (252, 220, 130), 46)
    # table surface
    cv.gradient_v(0, 640, 1024, 1024, WOOD_L, WOOD)
    cv.rect(0, 640, 1024, 664, WOOD_D)
    for y in (726, 818, 912):
        cv.line((0, y), (1024, y), 5, WOOD_D, 150)
    for x, y in ((120, 770), (300, 860), (90, 950), (620, 700)):
        cv.ellipse_outline(x, y, 44, 10, 4, WOOD_D, 130)
    # checked cloth under the crime scene
    cloth = [(468, 664), (1024, 646), (1024, 1024), (392, 1024)]
    cv.poly(cloth, CLOTH)
    for i in range(7):
        x = 452 + i * 92
        cv.line((x, 660), (x - 66, 1024), 26, CLOTH_R, 110)
    for i in range(5):
        y = 706 + i * 82
        cv.line((430, y), (1024, y - 14), 26, CLOTH_R, 110)
    cv.outline(cloth, 6, mix(CLOTH_R, INK, .3), 160)


def draw_mug(cv):
    # handle peeking up behind the tipped mug
    cv.ellipse_outline(856, 618, 92, 58, 34, TEAL_D, a0=180, a1=395)
    cv.ellipse_outline(856, 618, 92, 58, 16, TEAL_L, a0=195, a1=380)
    # body lying on its side, mouth to the left
    body = smooth_closed([(668, 648), (806, 622), (916, 644), (940, 726),
                          (916, 812), (800, 838), (672, 816)], 10)
    cv.poly(body, TEAL)
    cv.outline(body, 9, INK)
    cv.ellipse(922, 728, 34, 88, TEAL_D)             # base
    cv.ellipse_outline(922, 728, 34, 88, 7, INK)
    cv.ellipse(676, 732, 52, 96, TEAL_L)             # rim
    cv.ellipse(676, 732, 38, 80, COFFEE_D)           # coffee inside
    cv.ellipse(668, 700, 20, 34, COFFEE_L, 200)
    cv.ellipse_outline(676, 732, 52, 96, 8, INK)
    paw_print(cv, 812, 728, 2.0, -14, WHITE, 235)     # paw emblem
    cv.stroke(smooth_open([(712, 664), (820, 646), (902, 664)], 8),
              16, WHITE, 110)                        # glaze highlight
    # last drips crawling out of the mouth
    cv.stroke(smooth_open([(656, 788), (626, 824), (606, 862)], 8),
              20, COFFEE)
    cv.circle(602, 878, 13, COFFEE)


def draw_scene(cv):
    draw_room(cv)
    # the spill, spreading toward the viewer
    spill(cv, [(640, 806), (790, 778), (930, 812), (986, 892), (920, 972),
               (742, 998), (580, 972), (516, 896), (556, 830)])
    for cx, cy, r in ((500, 850, 14), (972, 790, 11), (452, 930, 10),
                      (1000, 946, 15), (700, 1010, 12)):
        cv.circle(cx, cy, r, COFFEE)
        cv.circle(cx - r * .3, cy - r * .3, r * .32, COFFEE_L)
    # coffee paw-print trail: spill -> cat
    paw_print(cv, 596, 918, 1.25, -58, COFFEE_D, 235)
    paw_print(cv, 512, 958, 1.25, -72, COFFEE_D, 235)
    paw_print(cv, 438, 916, 1.2, -40, COFFEE_D, 225)

    cv.ellipse(340, 952, 252, 34, INK, 80)           # cat shadow
    draw_cat(cv, 335, 945, 0.98, look=(-23, -14), hide_leg=1, tail_side=-1)
    draw_hat(cv, 330, 292)
    # a coffee paw print on the belly: the evidence is on him
    paw_print(cv, 392, 768, 1.05, 24, COFFEE, 215)
    cv.ellipse(335, 540, 26, 10, COFFEE, 190)        # coffee moustache

    # raised paw holding the magnifying glass over the trail
    arm = smooth_open([(452, 664), (512, 612), (536, 552)], 10)
    cv.stroke(arm, 76, INK)
    cv.stroke(arm, 62, FUR)
    cv.stroke(smooth_open([(470, 640), (516, 596)], 6), 14, FUR_DEEP, 190)
    cv.line((540, 548), (592, 482), 30, BROWN_D)     # handle
    cv.line((540, 548), (592, 482), 14, BROWN)
    cv.circle(652, 420, 96, (206, 238, 248), 120)    # lens
    paw_print(cv, 652, 424, 2.5, -30, COFFEE_D, 235)  # enlarged print
    cv.ellipse(616, 376, 34, 16, WHITE, 150, rot=-32)
    cv.circle(652, 420, 96, GOLD, 0)
    cv.ellipse_outline(652, 420, 96, 96, 17, GOLD)
    cv.ellipse_outline(652, 420, 96, 96, 5, INK)
    cv.ellipse(540, 544, 46, 40, CREAM, rot=-24)     # paw gripping handle
    cv.ellipse_outline(540, 544, 46, 40, 7, INK)
    paw_print(cv, 540, 540, .8, 130, COFFEE, 200)    # coffee on the paw

    draw_mug(cv)
    # one thin steam curl rising from the mug mouth, clear of the body
    cv.stroke(smooth_open([(648, 664), (628, 618), (656, 576),
                           (640, 532)], 10), 10, WHITE, 170)
    cv.stroke(smooth_open([(648, 664), (628, 618), (656, 576),
                           (640, 532)], 10), 4, (190, 170, 160), 120)
    evidence_marker(cv, 584, 724, 1)
    evidence_marker(cv, 906, 930, 2)
    evidence_marker(cv, 478, 968, 3)
    for cx, cy, r in ((128, 512, 17), (566, 300, 14), (618, 196, 11)):
        sparkle(cv, cx, cy, r, (252, 220, 120), 225)


def downscale(buf):
    out = bytearray(OUT * OUT * 3)
    stride = W * 3
    o = 0
    for y in range(OUT):
        row0 = (2 * y) * stride
        row1 = row0 + stride
        for x in range(OUT):
            i, j = row0 + x * 6, row1 + x * 6
            out[o] = (buf[i] + buf[i + 3] + buf[j] + buf[j + 3] + 2) >> 2
            out[o + 1] = (buf[i + 1] + buf[i + 4] + buf[j + 1] + buf[j + 4] + 2) >> 2
            out[o + 2] = (buf[i + 2] + buf[i + 5] + buf[j + 2] + buf[j + 5] + 2) >> 2
            o += 3
    return out


def write_png(path, rgb):
    raw = bytearray()
    stride = OUT * 3
    for y in range(OUT):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", OUT, OUT, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)


def main():
    cv = Canvas()
    draw_scene(cv)
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR")
    path = os.path.join(out_dir, "entry.png") if out_dir else "/output/entry.png"
    write_png(path, downscale(cv.buf))


if __name__ == "__main__":
    main()
