"""The shelf: where every case goes, the shapes behind them, and the cases themselves."""
import math

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

import looks
import ui

CASE = (236, 332)               # a case, in its own units
ART = (21, 48, 205, 214)        # where the artwork goes on it: x, y, width, height
DEPTH = 44                      # how thick it is (a little thicker than a real one, so the name can be read)
TURN = 78                       # degrees it's turned away on the shelf: its spine, and a slice of the cover
FAR = 1400                      # how far away the eye is
GROW = {2: 1.1, 3: 1.18}        # how much nearer the picked one comes, by how many shelves there are


def seen(turn):
    """How wide the spine and the cover look at this turn, and how tall their far edges, for a case 1 unit to a unit."""
    a = math.radians(turn)
    back = lambda z: FAR / (FAR + z)
    s, c = back(DEPTH * math.cos(a)), back(CASE[0] * math.sin(a))
    return DEPTH * math.sin(a) * s, CASE[0] * math.cos(a) * c, s, c


class Layout:
    """Two shelves of cases standing side on; three smaller ones when they're full; then it scrolls."""

    def __init__(self, W, H, n):
        self.X0, self.P1, self.TOP, self.BOT = 40, W - 40, 72, H - 56
        self.PX = self.P1 - 348
        self.X1 = self.PX - 32
        self.side = 30
        for rows, pad, gap, need in ((2, 20, 6, 8), (3, 13, 5, 13)):
            self.rows = rows
            self.th = (self.BOT - self.TOP - 16 * (rows - 1)) / rows
            room = self.X1 - self.X0 - 2 * self.side
            self.air = 12 if rows == 2 else 9           # extra room beside the picked one
            a, b, _, _ = seen(TURN)
            self.grow = GROW[rows]
            self.k = min((self.th - pad * 2) / CASE[1],
                         (room - self.air * 2 - gap * (need - 1) - 1) / (CASE[0] * self.grow + (a + b) * (need - 1)))
            self.w, self.h = CASE[0] * self.k, CASE[1] * self.k
            self.thin, self.wide = (a + b) * self.k, self.w * self.grow      # a case on the shelf, and picked
            left = room - self.wide - self.air * 2
            self.per = int(left / (self.thin + gap)) + 1
            self.gap = left / (self.per - 1) - self.thin
            self.loose = (self.wide + self.air * 2 - self.thin) / (self.per - 1)    # more, on a shelf with none picked
            if n <= rows * self.per:
                break
        self.have = max(1, -(-n // self.per))       # rows of games there are

    def places(self, row, out):
        """Left edge and room of each case on a shelf. out: how far each one is out, 0 to 1."""
        x, all_ = self.X0 + self.side, []
        gap = self.gap + self.loose * max(0, 1 - sum(out))
        for o in out:
            w = self.thin + (self.wide - self.thin) * o
            x += self.air * o
            all_.append((x, w))
            x += w + gap + self.air * o
        return all_

    def tall(self, row, grow):
        """Top and height of a case on this shelf, this much nearer than the others."""
        h = self.h * grow
        return min(self.BOT + 3 - h, max(self.TOP - 10, self.y(row) + (self.th - h) / 2)), h

    def y(self, row):
        return self.TOP + row * (self.th + 16)

    def flow(self, row, sharp):
        """One shape: the picked game's shelf running into the panel beside it."""
        a, b = self.y(row), self.y(row) + self.th
        up, down = row > 0, row < self.rows - 1
        X0, PX, P1, T, B = self.X0, self.PX, self.P1, self.TOP, self.BOT
        if sharp:
            return ([(X0 + 22, a)] + ([(PX - 30, a), (PX, a - 30), (PX, T + 34), (PX + 34, T)] if up else []) +
                    [(P1, T), (P1, B - 28), (P1 - 28, B)] +
                    ([(PX + 34, B), (PX, B - 34), (PX, b + 30), (PX - 30, b)] if down else []) + [(X0, b)])
        return ui.rounded([(X0, a)] + ([(PX, a), (PX, T)] if up else []) + [(P1, T), (P1, B)] +
                          ([(PX, B), (PX, b)] if down else []) + [(X0, b)], 34)


def backdrop(p, u, W, H):
    """The window behind everything (sharp has stripes)."""
    p.rect(0, 0, W, H, u["ground"]["bg"])
    if u.get("stripes"):
        kx, ky = W / 1280, H / 800
        for shape in ([(250, 0), (470, 0), (170, 800), (-50, 800)], [(560, 0), (620, 0), (320, 800), (260, 800)],
                      [(980, 0), (1280, 0), (1280, 200), (1055, 800), (680, 800)]):
            p.poly([(x * kx, y * ky) for x, y in shape], u["stripes"])


def shelves(p, u, L, row):
    for r in range(L.rows):
        if r != row:
            p.fill("tray", L.X0, L.y(r), L.X1 - L.X0, L.th, u["tray"]["bg"])
    p.poly(L.flow(row, u["panel"]["sharp"]), u["panel"]["bg"])


# ---------------------------------------------------------------- a case

M = 2.5         # pixels to a case unit, for the big copy that every size is made from


def _across(w, h, stops):
    line = Image.new("RGB", (w, 1))
    out = []
    for i in range(w):
        t = i / max(1, w - 1)
        a, b = next(((a, b) for a, b in zip(stops, stops[1:]) if t <= b[0]), (stops[-2], stops[-1]))
        f = min(1, max(0, (t - a[0]) / max(.0001, b[0] - a[0])))
        out.append(tuple(round(x + (y - x) * f) for x, y in zip(looks.rgb(a[1]), looks.rgb(b[1]))))
    line.putdata(out)
    return line.resize((w, h))


def _title(name):
    """The name on a case: one line as big as it fits, or two."""
    width = lambda t, size: ui.font("title", size * M, t).getlength(t) / M
    for size in (40, 36, 32, 30):
        if width(name, size) <= 188:
            return [name], size
    words = name.split()
    if len(words) > 1:
        cut = min(range(1, len(words)), key=lambda i: max(width(" ".join(words[:i]), 24), width(" ".join(words[i:]), 24)))
        lines, size = [" ".join(words[:cut]), " ".join(words[cut:])], 26
    else:
        lines, size = [name], 28
    while size > 12 and max(width(l, size) for l in lines) > 190:
        size -= 1
    return lines, size


def case(front, name, band, ink, sharp, grey):
    """A black PC DVD case with this artwork, as an RGBA picture CASE * M big."""
    q = lambda v: round(v * M)
    w, h = q(CASE[0]), q(CASE[1])
    im = _across(w, h, [(0, "#4b4f57"), (.12, "#24262b"), (.8, "#1a1c20"), (1, "#34373d")])
    im.paste(_across(q(17), h, [(0, "#5d6067"), (.45, "#2b2d32"), (.86, "#0e0f11"), (1, "#4a4d53")]), (0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((w - q(7), q(134), w + q(8), q(198)), q(6), fill="#0b0c0e")         # the thumb notch
    x, y, aw, ah = (q(v) for v in ART)
    # The sleeve: the strip along the top, the art, the name.
    top = q(38)
    sleeve = Image.new("RGB", (aw, top + ah + q(60)), band)
    line = Image.new("RGB", (1, top))
    line.putdata([tuple(round(a + (b - a) * i / top) for a, b in zip((244, 245, 247), (201, 206, 214))) for i in range(top)])
    sleeve.paste(line.resize((aw, top)), (0, 0))
    s = ImageDraw.Draw(sleeve)
    cx, cy = q(20), top // 2
    for r, c in ((12, "#aab6cc"), (4.6, "#ffffff"), (2, "#121317")):
        s.ellipse((cx - q(r), cy - q(r), cx + q(r), cy + q(r)), fill=c)
    s.text((q(40), top // 2 + q(8)), "PC DVD-ROM", font=ui.font("title", 23 * M), fill="#15171b", anchor="ls")
    if front:
        art = front.resize((aw, ah), Image.LANCZOS)
        if grey:
            art = Image.blend(art.convert("L").convert("RGB"), art, .15).point(lambda v: int(v * .75))
        sleeve.paste(art, (0, top))
    lines, size = _title(name)
    for i, l in enumerate(lines):
        s.text((aw // 2, top + ah + q(30) + q((i - (len(lines) - 1) / 2) * size * .98 + size * .35)), l,
               font=ui.font("title", size * M, l), fill=ink, anchor="ms")
    m = Image.new("L", sleeve.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, m.width - 1, m.height - 1), 0 if sharp else q(8), fill=255)
    im.paste(sleeve, (x, q(10)), m)
    # Light on the plastic
    shine = Image.new("L", (w, h), 0)
    g = ImageDraw.Draw(shine)
    g.polygon([(q(19), 0), (q(150), 0), (q(19), q(250))], fill=30)
    g.polygon([(w, q(190)), (w, h), (q(168), h)], fill=20)
    im.paste("#ffffff", (0, 0, w, h), shine)
    ImageDraw.Draw(im).rounded_rectangle((0, 0, w - 1, h - 1), q(2 if sharp else 14), outline="#6d7178", width=q(2))
    a = Image.new("L", (w * 2, h * 2), 0)
    ImageDraw.Draw(a).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), q(4 if sharp else 28), fill=255)
    im.putalpha(a.resize((w, h), Image.LANCZOS))
    return im


def spine(front, name, band, ink, sharp, grey):
    """The side of the same case: DEPTH x CASE[1], at M."""
    q = lambda v: round(v * M)
    w, h = q(DEPTH), q(CASE[1])
    im = _across(w, h, [(0, "#5a5d65"), (.07, "#2a2c31"), (.5, "#1c1e22"), (.93, "#26282d"), (1, "#62656d")])
    if grey:
        band = looks.mix(band, "#3b3d42", .6)
    # The sleeve, behind the clear plastic
    x, y, sw, sh = q(4.5), q(9), w - q(9), h - q(18)
    top, foot = q(46), q(42)
    s = Image.new("RGB", (sw, sh), band)
    s.paste(_across(sw, top, [(0, "#cfd3da"), (.4, "#f4f5f7"), (1, "#c4c9d2")]), (0, 0))
    d = ImageDraw.Draw(s)
    d.text((sw // 2, q(21)), "PC", font=ui.font("title", 21 * M), fill="#15171b", anchor="ms")
    d.text((sw // 2, q(38)), "DVD", font=ui.font("title", 17 * M), fill="#15171b", anchor="ms")
    if front:
        side = min(front.size)
        pic = front.crop(((front.width - side) // 2, 0, (front.width + side) // 2, side)).resize((sw, foot), Image.LANCZOS)
        if grey:
            pic = Image.blend(pic.convert("L").convert("RGB"), pic, .15).point(lambda v: int(v * .75))
        s.paste(pic, (0, sh - foot))
    room = sh - top - foot - q(16)
    size = 31
    while size > 12 and ui.font("title", size * M, name).getlength(name) > room:
        size -= 1
    # The name runs down it, like on a real one
    line = Image.new("L", (sh - top - foot, sw), 0)
    ImageDraw.Draw(line).text((line.width // 2, sw // 2 + q(size * .35)), name, font=ui.font("title", size * M, name),
                              fill=255, anchor="ms")
    line = line.rotate(-90, expand=True)
    s.paste(looks.rgb(ink), (0, top, sw, top + line.height), line)
    m = Image.new("L", s.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, sw - 1, sh - 1), 0 if sharp else q(3), fill=255)
    im.paste(s, (x, y), m)
    # Light down the plastic, and the lip at each end
    shine = Image.new("L", (w, h), 0)
    g = ImageDraw.Draw(shine)
    g.rectangle((q(7), 0, q(12), h), fill=54)
    g.rectangle((q(13.5), 0, q(15), h), fill=26)
    im.paste("#ffffff", (0, 0, w, h), shine)
    d = ImageDraw.Draw(im)
    for yy in (q(5), h - q(6)):
        d.line((0, yy, w, yy), fill="#0b0c0e", width=q(1.2))
    d.rectangle((0, 0, w - 1, h - 1), outline="#6d7178", width=q(1.4))
    im.putalpha(255)
    return im


def _face(im, w, h, near, far, flip):
    """A side of the case seen at an angle: w pixels wide, near and far edges this much of h tall.
    flip: the far edge is on the left."""
    n = max(1, round(w))
    s0, s1 = (far, near) if flip else (near, far)
    U, V = im.size
    g = (s1 - s0) / (s0 * n)
    e = V / h / s0
    return im.transform((n, h), Image.PERSPECTIVE,
                        (U * s1 / (s0 * n), 0, 0, V / 2 * g, e, V / 2 - h / 2 * e, g, 0), Image.BILINEAR)


def _angles(h, turn):
    """Pixel widths of the spine and the cover, and how tall their far edges are, for a case h pixels tall."""
    a, b, s, c = seen(turn)
    k = h / CASE[1]
    lit = math.sin(math.radians(turn))
    return a * k, b * k, s, c, .55 + .5 * lit, 1 - .2 * lit


def turned(front, side, h, turn):
    """The case h pixels tall, turned this many degrees from facing you."""
    z = 3
    H = max(1, h * z)
    a, b, s, c, side_lit, front_lit = _angles(H, turn)
    pick = lambda im, w: im.resize((max(2, min(im.width, round(w * 1.3))), min(im.height, H)), Image.LANCZOS, reducing_gap=1.5)
    lit = lambda im, v: ImageEnhance.Brightness(im).enhance(v)
    out = Image.new("RGBA", (max(1, round(a)) + max(1, round(b)), H), (20, 21, 24, 0))
    out.paste(lit(_face(pick(front, b), b, H, 1, c, False), front_lit), (max(1, round(a)), 0))
    out.paste(lit(_face(pick(side, a), a, H, 1, s, True), side_lit), (0, 0))
    return out.reduce(z)


def small(im, h):
    """A face of the case ready for turning(): h pixels tall, with nothing see-through."""
    flat = Image.new("RGB", im.size, "#1c1e22")
    flat.paste(im, (0, 0), im)
    return flat.resize((max(1, round(im.width * h / im.height)), h), Image.LANCZOS, reducing_gap=2)


def turning(front, side, h, turn):
    """turned(), but quick: for a case that's on the move. (picture, its shape as a mask)"""
    a, b, s, c, side_lit, front_lit = _angles(h, turn)
    a, b = round(a), max(1, round(b))
    out, m = Image.new("RGB", (a + b, h)), Image.new("L", (a + b, h), 0)
    d = ImageDraw.Draw(m)
    lit = lambda im, v: ImageEnhance.Brightness(im).enhance(v)
    out.paste(lit(_face(front, b, h, 1, c, False), front_lit), (a, 0))
    d.polygon([(a, 0), (a + b, h * (1 - c) / 2), (a + b, h * (1 + c) / 2), (a, h)], fill=255)
    if a:
        out.paste(lit(_face(side, a, h, 1, s, True), side_lit), (0, 0))
        d.polygon([(a, 0), (0, h * (1 - s) / 2), (0, h * (1 + s) / 2), (a, h)], fill=255)
    return out, m


def shadow(w, h, blur):
    """A soft shadow's mask for something w x h pixels, with room for the blur all round."""
    pad = int(blur * 2) + 1
    k = 4                       # blurs look the same small, and go much faster
    m = Image.new("L", ((w + pad * 2) // k + 1, (h + pad * 2) // k + 1), 0)
    ImageDraw.Draw(m).rounded_rectangle((pad // k, pad // k, (pad + w) // k, (pad + h) // k), 3, fill=255)
    return m.filter(ImageFilter.GaussianBlur(blur / k)).resize((w + pad * 2, h + pad * 2), Image.BILINEAR), pad
