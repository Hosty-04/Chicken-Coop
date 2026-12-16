import colorsys
import math
import re
from contextlib import contextmanager

C, S = math.cos(math.radians(30)), math.sin(math.radians(30))
FS = 8.5
FONT = "DejaVu Sans, sans-serif"
EPS = 1e-6

BROWN_HUE = 41.5 / 360


def hexcolor(r, g, b):
    return "#" + "".join(f"{round(v * 255):02x}" for v in (r, g, b))


def brown(lightness, saturation):
    return hexcolor(*colorsys.hls_to_rgb(BROWN_HUE, lightness, saturation))


WALL, GROUND, BOX, RAIL, WHITE, STEEL = "#e9e4dc", "#f4f4f2", "#d9d9d9", "#bfc3c7", "#ffffff", "#8a9096"
WOOD, OSB, POST = "#a57c52", "#c9a979", brown(0.42, 0.224)
GREEN, PLASTIC, HOLE, ROOF = "#88b481", "#3c3c3c", "#1e1e1e", "#bab6b0"
EGG = brown(0.93, 0.314)
BLACK = "#000000"
BEZEL, ROCKER = "#262626", "#141414"

DX, DY, T = 110.0, 132.0, 6.0
PANEL_W, PANEL_H = 21.2, 22.4
H = 131.8 + PANEL_H - 21.2
ZC, KY = 76.0, 55.0
ZH = ZC + 12.0
BATTEN_D, BATTEN_W = 2.6, 3.0
BOX_Y = KY - 1.8
DUCT_D, DUCT_HW, SEAM_LEN = 1.4, 1.3, 2.6
DROP_X = KY + 9.7 + BATTEN_W + 1.3 + 7.0
WALL_GAP = 4.0
CUT = DROP_X + DUCT_HW + WALL_GAP - T

NEST_DEPTH, NEST_GAP = 34.0, 5.0
NEST_BACK = DX - NEST_GAP
NEST_FRONT = NEST_BACK - NEST_DEPTH
LOW_BOARD_TOP, UP_BOARD_BOTTOM, UP_BOARD_TOP = 2.0, 7.0, 9.0
RING_TOP = UP_BOARD_BOTTOM - 0.6
TRAY_DEPTH, TRAY_WALL = 9.0, 0.8
BASE_FRONT_H, BASE_BACK_H = 6.0, 1.5
BASE_SLOPE = (BASE_FRONT_H - BASE_BACK_H) / (TRAY_DEPTH + NEST_DEPTH)
RIM_Z = UP_BOARD_TOP - BASE_SLOPE * TRAY_DEPTH + BASE_FRONT_H
LID_T, LID_OPEN = 0.8, math.radians(25)
EGG_A, EGG_B = 2.85, 2.2
HOOD_FRONT_H, HOOD_BACK_H = 17 * 4 / 3, 25 * 4 / 3
BLOCK_L, BLOCK_W = 5.0, 2.5

out = []
labels = []
transforms = []


@contextmanager
def transformed(f):
    transforms.append(f)
    try:
        yield
    finally:
        transforms.pop()


def shifted(dx, dy):
    return transformed(lambda x, y, z: (x + dx, y + dy, z))


def rotated(x0, z0, angle):
    c, s = math.cos(angle), math.sin(angle)

    def rotate(x, y, z):
        dx, dz = x - x0, z - z0
        return x0 + dx * c - dz * s, y, z0 + dx * s + dz * c

    return transformed(rotate)


def project(x, y, z):
    for f in reversed(transforms):
        x, y, z = f(x, y, z)
    return (x + y) * C, (y - x) * S - z


def points(p):
    return " ".join(f"{u:.2f},{v:.2f}" for u, v in (project(*q) for q in p))


def poly(p, fill, stroke="#000", sw=0.6):
    out.append(f'<polygon points="{points(p)}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}" stroke-linejoin="round"/>')


def line(p, stroke="#000", sw=0.6):
    out.append(f'<polyline points="{points(p)}" fill="none" stroke="{stroke}" stroke-width="{sw}" stroke-linejoin="round" stroke-linecap="round"/>')


def ellipsoid(center, axes, fill, sw=0.4):
    cu, cv = project(*center)
    cols = [(pu - cu, pv - cv) for pu, pv in (project(*(c + a for c, a in zip(center, axis))) for axis in axes)]
    a = sum(u * u for u, _ in cols)
    b = sum(u * v for u, v in cols)
    d = sum(v * v for _, v in cols)
    mean, diff = (a + d) / 2, math.hypot((a - d) / 2, b)
    angle = math.degrees(math.atan2(2 * b, a - d) / 2)
    out.append(f'<ellipse cx="{cu:.2f}" cy="{cv:.2f}" rx="{math.sqrt(mean + diff):.2f}" ry="{math.sqrt(mean - diff):.2f}" '
               f'transform="rotate({angle:.1f} {cu:.2f} {cv:.2f})" fill="{fill}" stroke="#000" stroke-width="{sw}"/>')


def shade(color, f):
    r, g, b = (int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    if f < 1:
        return hexcolor(r * f, g * f, b * f)
    hue, light, sat = colorsys.rgb_to_hls(r, g, b)
    return hexcolor(*colorsys.hls_to_rgb(hue, light + (1 - light) * (f - 1), sat))


def box(x0, x1, y0, y1, z0, z1, col, sw=0.6, faces="xyz", stroke="#000", thin=1.2, shades=(0.8, 1.4)):
    side, top = shades
    if "x" in faces:
        poly([(x0, y0, z0), (x0, y1, z0), (x0, y1, z1), (x0, y0, z1)], shade(col, side), stroke if y1 - y0 >= thin else "none", sw)
    if "y" in faces:
        poly([(x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)], col, stroke if x1 - x0 >= thin else "none", sw)
    if "z" in faces:
        poly([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], shade(col, top), stroke, sw)


def prism(section, z0, z1, col, sw=0.6, where=lambda x, y: True, top=True, edge=None):
    edges = list(zip(section, section[1:] + section[:1]))
    if sum(xa * yb - xb * ya for (xa, ya), (xb, yb) in edges) < 0:
        edges = [(b, a) for a, b in reversed(edges)]
    faces = []
    for (xa, ya), (xb, yb) in edges:
        nx, ny = yb - ya, xa - xb
        mx, my = (xa + xb) / 2, (ya + yb) / 2
        if ny - nx > EPS and where(mx, my):
            fill = shade(col, 0.8) if abs(nx) > abs(ny) else col
            if edge and math.hypot(nx, ny) < 1:
                fill = edge
            faces.append((mx - my, [(xa, ya, z0), (xb, yb, z0), (xb, yb, z1), (xa, ya, z1)], fill))
    for _, face, fill in sorted(faces, key=lambda f: -f[0]):
        poly(face, fill, sw=sw)
    if top:
        poly([(x, y, z1) for x, y in section], edge or shade(col, 1.4), sw=sw)


def channel(y_closed, y_open):
    t = math.copysign(0.5, y_open - y_closed)
    return [(-2.6, y_closed), (0, y_closed), (0, y_open), (-0.5, y_open),
            (-0.5, y_closed + t), (-2.1, y_closed + t), (-2.1, y_open), (-2.6, y_open)]


def union_loops(rects):
    us = sorted({round(v, 6) for r in rects for v in r[:2]})
    zs = sorted({round(v, 6) for r in rects for v in r[2:]})
    covered = set()
    for i in range(len(us) - 1):
        for j in range(len(zs) - 1):
            cu, cz = (us[i] + us[i + 1]) / 2, (zs[j] + zs[j + 1]) / 2
            if any(r[0] < cu < r[1] and r[2] < cz < r[3] for r in rects):
                covered.add((i, j))
    edges = {}
    for i, j in covered:
        if (i, j - 1) not in covered:
            edges.setdefault((i, j), []).append((i + 1, j))
        if (i + 1, j) not in covered:
            edges.setdefault((i + 1, j), []).append((i + 1, j + 1))
        if (i, j + 1) not in covered:
            edges.setdefault((i + 1, j + 1), []).append((i, j + 1))
        if (i - 1, j) not in covered:
            edges.setdefault((i, j + 1), []).append((i, j))
    loops = []
    while edges:
        start = cur = next(iter(edges))
        loop = [cur]
        while True:
            targets = edges[cur]
            nxt = targets.pop()
            if not targets:
                del edges[cur]
            if nxt == start:
                break
            loop.append(nxt)
            cur = nxt
        corners = []
        for k, v in enumerate(loop):
            prev, nxt = loop[k - 1], loop[(k + 1) % len(loop)]
            if (v[0] - prev[0]) * (nxt[1] - v[1]) != (v[1] - prev[1]) * (nxt[0] - v[0]):
                corners.append(v)
        loops.append([(us[i], zs[j]) for i, j in corners])
    return loops


def merge_intervals(intervals):
    merged = []
    for lo, hi in sorted(intervals):
        if merged and lo <= merged[-1][1] + EPS:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    return merged


def subtract_intervals(interval, cuts):
    rest = [list(interval)]
    for c0, c1 in merge_intervals(cuts):
        nxt = []
        for lo, hi in rest:
            if c1 <= lo or c0 >= hi:
                nxt.append([lo, hi])
                continue
            if c0 > lo:
                nxt.append([lo, c0])
            if c1 < hi:
                nxt.append([c1, hi])
        rest = nxt
    return [r for r in rest if r[1] - r[0] > EPS]


def duct(paths, axis, off, sign, w=2.6, d=DUCT_D, col=WHITE, fittings=True):
    if not isinstance(paths[0], list):
        paths = [paths]
    hw = w / 2
    rects = []
    for path in paths:
        for (ua, za), (ub, zb) in zip(path, path[1:]):
            if za == zb:
                rects.append((min(ua, ub) - hw, max(ua, ub) + hw, za - hw, za + hw))
            else:
                rects.append((ua - hw, ua + hw, min(za, zb) - hw, max(za, zb) + hw))

    near, far = sorted((off, off + sign * d))
    front, back = (near, far) if axis == "x" else (far, near)
    at = (lambda u, depth, z: (depth, u, z)) if axis == "x" else (lambda u, depth, z: (u, depth, z))
    c_front, c_side, c_top = (shade(col, 0.8), col, shade(col, 1.4)) if axis == "x" else (col, shade(col, 0.8), shade(col, 1.4))

    sides = {}
    for r in rects:
        u = r[1] if axis == "x" else r[0]
        if axis == "x":
            cuts = [(q[2], q[3]) for q in rects if q[0] <= u + EPS and u < q[1] - EPS]
        else:
            cuts = [(q[2], q[3]) for q in rects if q[0] + EPS < u <= q[1] + EPS]
        for iv in subtract_intervals((r[2], r[3]), cuts):
            sides.setdefault(round(u, 6), []).append(iv)
    sides = {u: merge_intervals(iv) for u, iv in sides.items()}
    for u, ivs in sides.items():
        for z0, z1 in ivs:
            poly([at(u, front, z0), at(u, back, z0), at(u, back, z1), at(u, front, z1)], c_side, sw=0.45)

    tops = {}
    for r in rects:
        cuts = [(q[0], q[1]) for q in rects if q[2] <= r[3] + EPS and r[3] < q[3] - EPS]
        for iv in subtract_intervals((r[0], r[1]), cuts):
            tops.setdefault(round(r[3], 6), []).append(iv)
    tops = {z: merge_intervals(iv) for z, iv in tops.items()}
    for z, ivs in tops.items():
        for u0, u1 in ivs:
            poly([at(u0, front, z), at(u0, back, z), at(u1, back, z), at(u1, front, z)], c_top, sw=0.45)

    def arm_seam(center, other):
        (u, z), (u2, z2) = center, other
        if abs(z - z2) < 1e-9:
            if abs(u2 - u) <= hw + SEAM_LEN:
                return None
            return ("v", u + (hw + SEAM_LEN) * (1 if u2 > u else -1), z - hw, z + hw)
        if abs(z2 - z) <= hw + SEAM_LEN:
            return None
        return ("h", z + (hw + SEAM_LEN) * (1 if z2 > z else -1), u - hw, u + hw)



    def lies_inside(c, h0, h1):
        horizontal = abs(c[1] - h0[1]) < 1e-9 and abs(h1[1] - h0[1]) < 1e-9
        vertical = abs(c[0] - h0[0]) < 1e-9 and abs(h1[0] - h0[0]) < 1e-9
        if horizontal:
            return min(h0[0], h1[0]) + EPS < c[0] < max(h0[0], h1[0]) - EPS
        if vertical:
            return min(h0[1], h1[1]) + EPS < c[1] < max(h0[1], h1[1]) - EPS
        return False

    found = []
    if fittings:
        for path in paths:
            for i in range(1, len(path) - 1):
                found += [arm_seam(path[i], o) for o in (path[i - 1], path[i + 1])]
            for i in (0, len(path) - 1):
                c = path[i]
                own = path[1] if i == 0 else path[-2]
                for host in paths:
                    for h0, h1 in zip(host, host[1:]):
                        if host is path and c in (h0, h1):
                            continue
                        if lies_inside(c, h0, h1):
                            found += [arm_seam(c, o) for o in (h0, h1, own)]

    for loop in union_loops(rects):
        poly([at(u, front, z) for u, z in loop], c_front, sw=0.45)

    drawn = set()
    for seam in found:
        if seam is None:
            continue
        key = (seam[0], round(seam[1], 3), round(seam[2], 3), round(seam[3], 3))
        if key in drawn:
            continue
        drawn.add(key)
        kind, pos, lo, hi = seam
        if kind == "v":
            line([at(pos, front, lo), at(pos, front, hi)], sw=0.45)
            for zt, ivs in tops.items():
                if abs(zt - hi) < EPS and any(i0 < pos < i1 for i0, i1 in ivs):
                    line([at(pos, front, zt), at(pos, back, zt)], sw=0.45)
        else:
            line([at(lo, front, pos), at(hi, front, pos)], sw=0.45)
            for u, ivs in sides.items():
                edge = hi if axis == "x" else lo
                if abs(u - edge) < EPS and any(i0 < pos < i1 for i0, i1 in ivs):
                    line([at(u, front, pos), at(u, back, pos)], sw=0.45)


def text(x, y, content, anchor="start"):
    out.append(f'<text x="{x:.2f}" y="{y:.2f}" font-family="{FONT}" font-size="{FS}" text-anchor="{anchor}">{content}</text>')


def label(anchors, side, content, dy=0.0):
    if isinstance(anchors[0], (int, float)):
        anchors = [anchors]
    anchor_pts = [project(*a) for a in anchors]
    labels.append({"pts": anchor_pts, "side": side, "lines": content.split("|"), "y": anchor_pts[0][1] + dy})


def place_labels(x0, x1, gap=10, step=FS * 1.15):
    for side, col_x in (("L", x0 - gap), ("R", x1 + gap)):
        items = sorted((l for l in labels if l["side"] == side), key=lambda l: l["y"])
        prev = -1e9
        for item in items:
            height = len(item["lines"]) * step
            item["top"] = max(item["y"] - height / 2, prev + 3)
            prev = item["top"] + height
        for item in items:
            height = len(item["lines"]) * step
            center_y = item["top"] + height / 2
            text_x = col_x - 2 if side == "L" else col_x + 2
            for ax, ay in item["pts"]:
                out.append(f'<circle cx="{ax:.2f}" cy="{ay:.2f}" r="0.9" fill="#000"/>')
                out.append(f'<line x1="{ax:.2f}" y1="{ay:.2f}" x2="{col_x:.2f}" y2="{center_y:.2f}" stroke="#000" stroke-width="0.4"/>')
            for k, content in enumerate(item["lines"]):
                text(text_x, item["top"] + step * (k + 0.75), content, "end" if side == "L" else "start")


def fence(axis, fixed, u0, u1, h=62, post=2.4):
    length = u1 - u0

    def at(u, z):
        return (u0 + u, fixed, z) if axis == "x" else (fixed, u0 + u, z)

    n = max(2, round(length / 30))
    for i in range(n + 1):
        u = u0 + length * i / n
        if axis == "x":
            box(u - post / 2, u + post / 2, fixed - post / 2, fixed + post / 2, 0, h, POST, sw=0.4)
        else:
            box(fixed - post / 2, fixed + post / 2, u - post / 2, u + post / 2, 0, h, POST, sw=0.4)
    step, c = 5.0, -h
    while c < length:
        lo, hi = max(0, c), min(length, c + h)
        if lo < hi:
            line([at(lo, lo - c), at(hi, hi - c)], stroke="#666", sw=0.22)
        c += step
    c = 0.0
    while c < length + h:
        lo, hi = max(0, c - h), min(length, c)
        if lo < hi:
            line([at(lo, c - lo), at(hi, c - hi)], stroke="#666", sw=0.22)
        c += step
    line([at(0, h), at(length, h)], sw=0.6)


def wall_items(duct_end, dz=T * S):
    rail_z0, rail_z1 = 1.5 + dz, 39 + dz
    yl_out, yl_in, yr_in, yr_out = KY - 9.7, KY - 7.35, KY + 7.35, KY + 9.7
    box_top, exit_z, door_top = ZC + 5.3, ZC + 2.5, 32.3 + dz
    eye_r, eye_z = 1.1, door_top - 4.0
    eye_x = -2.6 - eye_r

    door_x0, door_x1 = -1.8, -0.7
    channels = [channel(yl_out, yl_in), channel(yr_out, yr_in)]

    box(-BATTEN_D, 0, yl_out - BATTEN_W, yl_out, rail_z0, rail_z1, WOOD, sw=0.4, faces="xz", shades=(0.8, 1))
    for section in channels:
        prism(section, rail_z0, rail_z1, RAIL, sw=0.4, where=lambda x, y: x > door_x0, top=False, edge=BLACK)
    box(door_x0, door_x1, KY - 8.6, KY + 8.6, 3 + dz, door_top, "#f2f2f2", sw=0.4)
    for section in channels:
        prism(section, rail_z0, rail_z1, RAIL, sw=0.4, where=lambda x, y: x <= door_x0, edge=BLACK)
    box(-BATTEN_D, 0, yr_out, yr_out + BATTEN_W, rail_z0, rail_z1, WOOD, sw=0.4, shades=(0.8, 1))

    box(-2.6, -1.8, KY - 0.4, KY + 0.4, eye_z - 0.4, eye_z + 0.4, STEEL, stroke="none")
    ring = [(eye_x + eye_r * math.cos(t), KY, eye_z + eye_r * math.sin(t)) for t in (2 * math.pi * i / 36 for i in range(37))]
    line(ring, sw=1.5)
    line(ring, stroke=STEEL, sw=0.7)
    line([(eye_x, KY, eye_z + eye_r), (eye_x, KY, ZC - 5.3)], sw=0.45)

    box(-4, 0, BOX_Y - 5.55, BOX_Y + 5.55, ZC - 5.3, box_top, BOX)
    rocker_switch(-2.8, -1.2, BOX_Y + 2.15, BOX_Y + 4.65, box_top)
    duct([[(BOX_Y, ZH), (BOX_Y, box_top + DUCT_HW)],
          [(17.8, 101.9 - DUCT_HW), (17.8, ZH), (duct_end, ZH)]], "x", 0, -1)

    arm_end = yr_out + BATTEN_W + DUCT_HW
    z_upper, z_lower = door_top - DUCT_HW, 3 + dz + DUCT_HW
    duct([[(BOX_Y + 5.55 + DUCT_HW, exit_z), (DROP_X, exit_z), (DROP_X, z_lower), (arm_end, z_lower)],
          [(DROP_X, z_upper), (arm_end, z_upper)]], "x", 0, -1)
    box(-5, 0, 12.1, 23.4, 101.9, 112.5, BOX)


def outside_corner(z):
    d, z0, z1 = DUCT_D, z - DUCT_HW, z + DUCT_HW
    y_s, x_s = DY - SEAM_LEN, SEAM_LEN
    poly([(-d, y_s, z0), (-d, DY + d, z0), (-d, DY + d, z1), (-d, y_s, z1)], shade(WHITE, 0.8), sw=0.45)
    poly([(-d, DY + d, z0), (x_s, DY + d, z0), (x_s, DY + d, z1), (-d, DY + d, z1)], WHITE, sw=0.45)
    poly([(-d, y_s, z1), (0, y_s, z1), (0, DY, z1), (x_s, DY, z1), (x_s, DY + d, z1), (-d, DY + d, z1)], shade(WHITE, 1.4), sw=0.45)
    line([(0, DY, z1), (-d, DY + d, z1)], sw=0.45)


def exterior():
    box(-88, DX + 8, -8, DY + 48, -3, 0, GROUND)
    box(0, DX, 0, DY, 0, H, WALL)
    wall_items(duct_end=DY - SEAM_LEN - DUCT_HW)
    duct([(SEAM_LEN + DUCT_HW, ZH), (16.8, ZH), (16.8, 96.6 - DUCT_HW)], "y", DY, +1)
    outside_corner(ZH)

    pz0, pz1 = 96.6, 96.6 + PANEL_H
    px0, px1 = 16.8 - PANEL_W / 2, 16.8 + PANEL_W / 2
    box(px0, px1, DY, DY + 2, pz0, pz1, "#9aa0a6")
    ix0, ix1, iz0, iz1 = px0 + 1.4, px1 - 1.4, pz0 + 1.4, pz1 - 1.4
    poly([(ix0, DY + 2, iz0), (ix1, DY + 2, iz0), (ix1, DY + 2, iz1), (ix0, DY + 2, iz1)], "#2f4a6b", sw=0.4)
    for i in range(1, 3):
        x = ix0 + i * (ix1 - ix0) / 3
        line([(x, DY + 2, iz0), (x, DY + 2, iz1)], stroke="#8fa6c2", sw=0.3)
    for i in range(1, 4):
        z = iz0 + i * (iz1 - iz0) / 4
        line([(ix0, DY + 2, z), (ix1, DY + 2, z)], stroke="#8fa6c2", sw=0.3)

    box(34, 60.5, DY, DY + 1.6, 0, 107.2, shade(WOOD, 1.3))
    line([(55.5, DY + 1.6, 50), (55.5, DY + 1.6, 56)], sw=1.4)
    box(-9, DX + 3, -3, DY + 9, H, H + 4.5, ROOF, shades=(0.8, 1.2))
    fence("x", DY, -80, 0)

    label((-5, 17.8, 107), "L", "Akumulátor")
    label((-4, BOX_Y, ZC), "L", "Krabička K")
    label((-3.7, KY, 55), "L", "Lanko")
    label((-1.8, KY, 18), "L", "Dvířka")
    label((-50, 40, 0), "L", "Výběh")
    label((-56, DY, 30), "L", "Plot výběhu")
    label((50, DY + 9, H + 4.5), "R", "Střecha", dy=-40)
    label((16.8, DY + 2, 110), "R", "Fotovoltaický panel", dy=-38)
    label((16.8, DY + 1.4, 88), "R", "Lišta s kabely", dy=-30)
    label((47, DY + 1.6, 40), "R", "Vchod")


def inside_corner(z, y_end):
    d, z0, z1 = DUCT_D, z - DUCT_HW, z + DUCT_HW
    x_start = -DUCT_HW
    poly([(x_start, d, z0), (DX - d, d, z0), (DX - d, d, z1), (x_start, d, z1)], WHITE, sw=0.45)
    poly([(DX - d, d, z0), (DX - d, y_end, z0), (DX - d, y_end, z1), (DX - d, d, z1)], shade(WHITE, 0.8), sw=0.45)
    poly([(x_start, 0, z1), (DX, 0, z1), (DX, y_end, z1), (DX - d, y_end, z1), (DX - d, d, z1), (x_start, d, z1)], shade(WHITE, 1.4), sw=0.45)
    line([(DX, 0, z1), (DX - d, d, z1)], sw=0.45)
    seam_x, seam_y = DX - d - SEAM_LEN, d + SEAM_LEN
    line([(seam_x, d, z0), (seam_x, d, z1)], sw=0.45)
    line([(seam_x, 0, z1), (seam_x, d, z1)], sw=0.45)
    line([(DX - d, seam_y, z0), (DX - d, seam_y, z1)], sw=0.45)
    line([(DX - d, seam_y, z1), (DX, seam_y, z1)], sw=0.45)


def board_ring(x0, x1, ya, yb):
    a, b, z0, z1 = ya + 1, yb - 1, LOW_BOARD_TOP, RING_TOP
    poly([(x1 - 1, a, z0), (x1 - 1, b, z0), (x1 - 1, b, z1), (x1 - 1, a, z1)], shade(OSB, 0.8))
    poly([(x0 + 1, a, z0), (x1 - 1, a, z0), (x1 - 1, a, z1), (x0 + 1, a, z1)], OSB)
    poly([(x0, ya, z0), (x0, yb, z0), (x0, yb, z1), (x0, ya, z1)], shade(OSB, 0.8))
    poly([(x0, yb, z0), (x1, yb, z0), (x1, yb, z1), (x0, yb, z1)], OSB)
    for ring_top in ([(x0, ya, z1), (x1, ya, z1), (x1, a, z1), (x0, a, z1)],
                     [(x0, b, z1), (x1, b, z1), (x1, yb, z1), (x0, yb, z1)],
                     [(x0, a, z1), (x0 + 1, a, z1), (x0 + 1, b, z1), (x0, b, z1)],
                     [(x1 - 1, a, z1), (x1, a, z1), (x1, b, z1), (x1 - 1, b, z1)]):
        poly(ring_top, BLACK, BLACK)


def base_bottom(x):
    return UP_BOARD_TOP + BASE_SLOPE * (x - NEST_FRONT)


def egg(x_wall, y, yaw):
    c, s = math.cos(yaw), math.sin(yaw)
    x = x_wall + math.hypot(EGG_A * c, EGG_B * s)
    center = (x, y, base_bottom(x) + TRAY_WALL + EGG_B)
    ellipsoid(center, [(EGG_A * c, EGG_A * s, 0), (-EGG_B * s, EGG_B * c, 0), (0, 0, EGG_B)], EGG)


def basket(x_front, x_hood, x_back, ya, yb, eggs):
    w = TRAY_WALL
    xi, yi0, yi1 = x_front + w, ya + w, yb - w

    def rim(x, y):
        return x, y, RIM_Z

    poly([rim(xi, yi0), rim(x_hood, yi0), rim(x_hood, yi1), rim(xi, yi1)], PLASTIC, stroke="none")

    for dy, yaw in sorted(eggs):
        egg(xi, ya + dy, yaw)

    poly([(x_front, ya, base_bottom(x_front)), (x_front, yb, base_bottom(x_front)), rim(x_front, yb), rim(x_front, ya)], PLASTIC)
    poly([(x_front, yb, base_bottom(x_front)), (x_back, yb, base_bottom(x_back)), rim(x_back, yb), rim(x_front, yb)], PLASTIC)
    poly([rim(x_front, ya), rim(x_hood, ya), rim(x_hood, yi0), rim(xi, yi0),
          rim(xi, yi1), rim(x_hood, yi1), rim(x_hood, yb), rim(x_front, yb)], BLACK)


def lid(x_front, x_hood, ya, yb):
    z1 = RIM_Z + LID_T
    with rotated(x_hood, z1, -LID_OPEN):
        box(x_front, x_hood, ya, yb, RIM_Z, z1, BLACK, faces="xy", shades=(1, 1))
        poly([(x_front, ya, z1), (x_hood, ya, z1), (x_hood, yb, z1), (x_front, yb, z1)], shade(PLASTIC, 1.4))


def rocker_switch(x0, x1, y0, y1, z0):
    box(x0, x1, y0, y1, z0, z0 + 0.15, BEZEL, sw=0.3, shades=(0.8, 1.25))
    xa, xb, ya, yb, zb = x0 + 0.22, x1 - 0.22, y0 + 0.22, y1 - 0.22, z0 + 0.15
    low, high = zb + 0.12, zb + 0.5
    poly([(xa, ya, zb), (xa, yb, zb), (xa, yb, high), (xa, ya, low)], shade(ROCKER, 0.8), sw=0.3)
    poly([(xa, yb, zb), (xb, yb, zb), (xb, yb, high), (xa, yb, high)], ROCKER, sw=0.3)
    poly([(xa, ya, low), (xb, ya, low), (xb, yb, high), (xa, yb, high)], shade(ROCKER, 1.2), sw=0.3)
    line([(xa + 0.15, yb - 0.12, high - 0.03), (xb - 0.15, yb - 0.12, high - 0.03)], stroke="#5a5a5a", sw=0.25)


def hood(x0, x1, ya, yb):
    z_front, z_back = UP_BOARD_TOP + HOOD_FRONT_H, UP_BOARD_TOP + HOOD_BACK_H
    y_left, y_right, z_hole = ya + 0.25 * (yb - ya), yb - 0.25 * (yb - ya), z_front - 4
    hole = HOLE

    poly([(x0, y_left, RIM_Z), (x0, y_right, RIM_Z), (x0, y_right, z_hole), (x0, y_left, z_hole)], hole, stroke=hole)
    poly([(x0, ya, RIM_Z), (x0, y_left, RIM_Z), (x0, y_left, z_hole), (x0, y_right, z_hole),
          (x0, y_right, RIM_Z), (x0, yb, RIM_Z), (x0, yb, z_front), (x0, ya, z_front)], shade(GREEN, 0.8))
    poly([(x0, yb, RIM_Z), (x1, yb, RIM_Z), (x1, yb, z_back), (x0, yb, z_front)], GREEN)
    poly([(x0, ya, z_front), (x0, yb, z_front), (x1, yb, z_back), (x1, ya, z_back)], GREEN)


def block(x0, x1, y0, y1):
    z0 = UP_BOARD_TOP
    poly([(x0, y0, z0), (x0, y1, z0), (x0, y1, base_bottom(x0)), (x0, y0, base_bottom(x0))], shade(WOOD, 0.8))
    poly([(x0, y1, z0), (x1, y1, z0), (x1, y1, base_bottom(x1)), (x0, y1, base_bottom(x0))], WOOD)


def nest(a, b, eggs):
    ya, yb = a - 1, b + 1
    x0, x1 = NEST_FRONT, NEST_BACK

    box(x0, DX, ya, yb, 0, LOW_BOARD_TOP, OSB, shades=(0.8, 1))
    board_ring(x0, x1, ya, yb)
    box(x0, x1, ya, yb, UP_BOARD_BOTTOM, UP_BOARD_TOP, OSB, shades=(0.8, 1))
    block(x1 - BLOCK_L, x1, yb - BLOCK_W, yb)
    basket(x0 - TRAY_DEPTH, x0, x1, ya, yb, eggs)
    hood(x0, x1, ya, yb)
    lid(x0 - TRAY_DEPTH, x0, ya, yb)


def interior():
    low = 14
    box(-T - 4, DX + T + 4, -T - 4, DY + T + 30, -3, 0, GROUND)
    box(0, DX, 0, DY, 0, 0.01, "#efebe4", faces="z")
    box(-T, DX, -T, 0, 0, H, WALL, faces="xy")
    poly([(DX, 0, 0), (DX, DY + T, 0), (DX, DY + T, H), (DX, 0, H)], shade(WALL, 0.8))

    nests = [(8, 32, [(6.5, 0.2), (12, -0.25), (18, 0.1)]), (51, 75, [(9, -0.3), (15, 0.15)])]
    cz = 58.0
    kz0, kz1 = cz - 4.25, cz + 4.25
    ky = [(a + b) / 2 for a, b, _ in nests]

    inside_corner(cz, ky[0] - 5)
    for k in ky:
        duct([(k, kz0), (k, 10)], "x", DX, -1, w=1.6, d=1.0, fittings=False)

    def junction_box(k):
        box(DX - 4, DX, k - 5, k + 5, kz0, kz1, BOX)

    junction_box(ky[0])
    duct([(ky[1] - 5 - DUCT_HW, cz), (ky[0] + 5 + DUCT_HW, cz)], "x", DX, -1)
    junction_box(ky[1])

    for a, b, eggs in nests:
        nest(a, b, eggs)

    poly([(-T, -T, 0), (-T, DY + T, 0), (-T, DY + T, low), (-T, CUT, low), (-T, CUT, H), (-T, -T, H)], shade(WALL, 0.8))
    poly([(-T, CUT, H), (-T, -T, H), (DX + T, -T, H), (DX + T, DY + T, H), (DX, DY + T, H), (DX, 0, H), (0, 0, H), (0, CUT, H)], shade(WALL, 1.4))
    poly([(-T, CUT, low), (0, CUT, low), (0, CUT, H), (-T, CUT, H)], WALL)
    with shifted(-T, -T):
        wall_items(duct_end=CUT + T - DUCT_HW)
        label((-4, BOX_Y, ZC), "L", "Krabička K")
        label((-1.8, KY, 18), "L", "Dvířka")

    door_y0, door_y1 = 34, 60.5
    poly([(-T, CUT, low), (0, CUT, low), (0, DY, low), (door_y0, DY, low), (door_y0, DY + T, low), (-T, DY + T, low)], shade(WALL, 1.4))
    poly([(-T, DY + T, 0), (door_y0, DY + T, 0), (door_y0, DY + T, low), (-T, DY + T, low)], WALL)
    poly([(door_y1, DY, 0), (door_y1, DY + T, 0), (door_y1, DY + T, low), (door_y1, DY, low)], shade(WALL, 0.8))
    poly([(door_y1, DY, low), (DX, DY, low), (DX, DY + T, low), (door_y1, DY + T, low)], shade(WALL, 1.4))
    poly([(door_y1, DY + T, 0), (DX + T, DY + T, 0), (DX + T, DY + T, H), (DX, DY + T, H), (DX, DY + T, low), (door_y1, DY + T, low)], WALL)

    label((DX - 0.7, (ky[0] + ky[1]) / 2, cz + 1.3), "R", "Lišta s datovým kabelem")
    label((DX - 4, ky[0], cz), "R", "Krabička K1")
    label((DX - 4, ky[1], cz), "R", "Krabička K2")
    label((DX - 1, ky[1], 46), "R", "Kabel tenzometru")
    label([(DX - 18, ky[0] + 4, 27), (DX - 18, ky[1] + 4, 27)], "R", "Snášková hnízda", dy=30)
    label(((door_y0 + door_y1) / 2, DY + T / 2, 0), "R", "Vchod")


NUMBER = re.compile(r"(-?\d+\.\d+),(-?\d+\.\d+)")
TEXT = re.compile(r'<text x="(-?[\d.]+)" y="(-?[\d.]+)"[^>]*text-anchor="(\w+)"[^>]*>([^<]*)<')
COLOR = re.compile(r"#([0-9a-fA-F]{6})\b")


def gray(m):
    r, g, b = (int(m.group(1)[i:i + 2], 16) for i in (0, 2, 4))
    v = round(0.299 * r + 0.587 * g + 0.114 * b)
    return f"#{v:02x}{v:02x}{v:02x}"


def render(draw):
    out.clear()
    labels.clear()
    draw()
    xs = [float(m.group(1)) for m in NUMBER.finditer("".join(out))]
    place_labels(min(xs), max(xs))
    svg = "".join(out)
    xs = [float(m.group(1)) for m in NUMBER.finditer(svg)]
    ys = [float(m.group(2)) for m in NUMBER.finditer(svg)]
    for m in TEXT.finditer(svg):
        x, y, anchor, content = float(m.group(1)), float(m.group(2)), m.group(3), m.group(4)
        width = len(content) * FS * 0.58
        left = x - (width if anchor == "end" else width / 2 if anchor == "middle" else 0)
        xs += [left, left + width]
        ys += [y - FS, y + 2]
    return out[:], (min(xs), min(ys), max(xs), max(ys))


def write(draw, path, pad=4):
    body, (x0, y0, x1, y1) = render(draw)
    width, height = x1 - x0 + 2 * pad, y1 - y0 + 2 * pad
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.1f}mm" height="{height:.1f}mm" viewBox="0 0 {width:.1f} {height:.1f}">',
           '<rect width="100%" height="100%" fill="#ffffff"/>',
           f'<g transform="translate({pad - x0:.2f},{pad - y0:.2f})">'] + body + ["</g></svg>"]
    with open(path, "w") as f:
        f.write(COLOR.sub(gray, "\n".join(svg)))
    print(path, f"{width:.0f} x {height:.0f}")


write(exterior, "layout_3d_vnejsi.svg")
write(interior, "layout_3d_vnitrni.svg")
