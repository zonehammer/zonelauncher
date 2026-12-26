"""The shelf: where every case goes, the shapes behind them, and the cases themselves."""
from PIL import Image, ImageDraw, ImageFilter

import looks
import ui

CASE = (236, 332)               # a case, in its own units
ART = (21, 48, 205, 214)        # where the artwork goes on it: x, y, width, height
GROW = {3: 1.24, 4: 1.42}       # how much the picked one pops up, by how many shelves there are


class Layout:
    """Three shelves while everything fits on them; then four, with smaller cases; then it scrolls."""

    def __init__(self, W, H, n):
        self.X0, self.P1, self.TOP, self.BOT = 40, W - 40, 72, H - 56
        self.PX = self.P1 - 348
        self.X1 = self.PX - 32
        for rows, pad, label, side, need, gap in ((3, 15, 0, 32, 5, .18), (4, 10, 22, 26, 8, .19)):
            self.rows, self.label = rows, label
            self.th = (self.BOT - self.TOP - 16 * (rows - 1)) / rows
            room = self.X1 - self.X0 - 2 * side
            h = self.th - pad * 2 - label
            self.k = min(h / CASE[1], room / (need + (need - 1) * gap) / CASE[0])
            self.w, self.h = CASE[0] * self.k, CASE[1] * self.k
            self.per = max(need, int((room - self.w) / (self.w * (1 + gap)) + .001) + 1)
            self.side, self.step = side, (room - self.w) / (self.per - 1)
            self.pad = (self.th - label - self.h) / 2
            if n <= rows * self.per:
                break
        self.have = max(1, -(-n // self.per))       # rows of games there are
        self.grow = GROW[self.rows]

    def y(self, row):
        return self.TOP + row * (self.th + 16)

    def place(self, i, row, at=None):
        """Left and top of case i, on shelf `row`. at: the picked one's place on that shelf, if it's there."""
        col = i % self.per
        x = self.X0 + self.side + col * self.step
        if at is not None and col != at:
            x += (-1 if col < at else 1) * (12 if self.rows == 3 else 9)
        return x, self.y(row) + self.pad

    def popped(self, i, row, grow):
        x, y = self.place(i, row)
        w, h = self.w * grow, self.h * grow
        return (min(self.X1 - 2 - w, max(self.X0 + 2, x - (w - self.w) / 2)),
                min(self.BOT + 10 - h, max(self.TOP - 10, y - (h - self.h) / 2)), w, h)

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


def shadow(w, h, blur):
    """A soft shadow's mask for something w x h pixels, with room for the blur all round."""
    pad = int(blur * 2) + 1
    k = 4                       # blurs look the same small, and go much faster
    m = Image.new("L", ((w + pad * 2) // k + 1, (h + pad * 2) // k + 1), 0)
    ImageDraw.Draw(m).rounded_rectangle((pad // k, pad // k, (pad + w) // k, (pad + h) // k), 3, fill=255)
    return m.filter(ImageFilter.GaussianBlur(blur / k)).resize((w + pad * 2, h + pad * 2), Image.BILINEAR), pad
