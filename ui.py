"""ZoneLauncher's drawing: the whole window is drawn with Pillow and shown on one Tk canvas.

That gives the same look, fonts and smooth text on Windows and Linux, at any size.
Everything is laid out in design units: the window is at least 1280 x 720 of them,
and Stage.s is how many pixels one is.
"""
import math
import os
import time
import tkinter as tk

from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageTk

import looks

FACES = {"title": "BarlowCondensed-Bold.ttf", "name": "BarlowCondensed-SemiBold.ttf", "body": "Barlow-Regular.ttf",
         "medium": "Barlow-Medium.ttf", "bold": "Barlow-SemiBold.ttf", "mono": "RobotoMono.ttf",
         "slant": "BarlowCondensed-BoldItalic.ttf"}
# For file and folder names in writing Barlow doesn't have.
FALLBACK = [r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\malgun.ttf",
            "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/google-noto-sans-cjk-fonts/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/TTF/DejaVuSans.ttf"]
ASSETS = "assets"
WIDE, HIGH = 1280, 720         # the smallest window everything is laid out for: a 720p screen exactly
_fonts = {}


def font(face, px, text=""):
    px = max(6, round(px))
    if any(ord(c) > 0x24F and not 0x2010 <= ord(c) <= 0x2026 for c in text):
        face = "fallback"
    f = _fonts.get((face, px))
    if f is None:
        paths = FALLBACK if face == "fallback" else [os.path.join(ASSETS, FACES[face])]
        for p in paths + [os.path.join(ASSETS, FACES["body"])]:
            try:
                f = ImageFont.truetype(p, px)
                break
            except OSError:
                pass
        _fonts[(face, px)] = f
    return f


def rounded(points, radius):
    """A shape made of straight up, down and across lines, with every corner (in or out) rounded."""
    out, n = [], len(points)
    for i, (x, y) in enumerate(points):
        (ax, ay), (bx, by) = points[i - 1], points[(i + 1) % n]
        la, lb = math.hypot(ax - x, ay - y), math.hypot(bx - x, by - y)
        r = min(radius, la / 2, lb / 2)
        if r <= 0:
            out.append((x, y))
            continue
        ux, uy, vx, vy = (ax - x) / la * r, (ay - y) / la * r, (bx - x) / lb * r, (by - y) / lb * r
        cx, cy = x + ux + vx, y + uy + vy           # the middle of the corner's circle
        for k in range(13):
            t = math.pi / 2 * k / 12
            out.append((cx - vx * math.cos(t) - ux * math.sin(t), cy - vy * math.cos(t) - uy * math.sin(t)))
    return out


ROUND = {"tray": 34, "panel": 28, "row": 16, "small": 7}         # anything else is round at its ends


def outline(kind, x, y, w, h, sharp):
    """The points of a button, panel, row... in the style that's on."""
    if not sharp:
        return rounded([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], min(ROUND.get(kind, 99), h / 2, w / 2))
    if kind in ("button", "tray"):
        k = 22 if kind == "tray" else min(12, h * .27)
        return [(x + k, y), (x + w, y), (x + w - k, y + h), (x, y + h)]
    if kind in ("panel", "row"):
        k = min(28 if kind == "panel" else 12, h / 3)
        a = [(x, y + k), (x + k, y)] if kind == "panel" else [(x, y)]
        return a + [(x + w, y), (x + w, y + h - k), (x + w - k, y + h), (x, y + h)]
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


_masks = {}


class Painter:
    """Draws on one picture, in design units, offset by (ox, oy)."""

    def __init__(self, img, s, pal, ox=0.0, oy=0.0):
        self.img, self.s, self.pal, self.ox, self.oy = img, s, pal, ox, oy
        self.pals = {}
        self.d = ImageDraw.Draw(img)

    def use(self, name):
        """Write and add buttons on this part of the window from here on."""
        self.pal = self.pals[name]
        return self.pal

    def _mask(self, points, hole=None):
        """(left, top, mask) in pixels for a shape, with smooth edges. The same shape is only drawn once."""
        s = self.s
        pts = [((x - self.ox) * s, (y - self.oy) * s) for x, y in points]
        x0, y0 = math.floor(min(p[0] for p in pts)), math.floor(min(p[1] for p in pts))
        w = max(1, math.ceil(max(p[0] for p in pts)) - x0)
        h = max(1, math.ceil(max(p[1] for p in pts)) - y0)
        at = lambda ps: tuple((round(x - x0, 2), round(y - y0, 2)) for x, y in ps)
        inner = hole and at([((x - self.ox) * s, (y - self.oy) * s) for x, y in hole])
        key = (at(pts), inner)
        m = _masks.get(key)
        if m is None:
            if len(_masks) > 400:
                _masks.clear()
            k = 4 if w * h < 400000 else 3
            big = Image.new("L", (w * k, h * k), 0)
            d = ImageDraw.Draw(big)
            d.polygon([(x * k, y * k) for x, y in key[0]], fill=255)
            if inner:
                d.polygon([(x * k, y * k) for x, y in inner], fill=0)
            m = _masks[key] = big.reduce(k)
        return x0, y0, m

    def poly(self, points, fill, hole=None):
        x, y, m = self._mask(points, hole)
        self.img.paste(looks.rgb(fill), (x, y, x + m.width, y + m.height), m)

    def fill(self, kind, x, y, w, h, color):
        self.poly(outline(kind, x, y, w, h, self.pal.get("sharp")), color)

    def ring(self, kind, x, y, w, h, color, width=2.5):
        """A line just inside the edge of a button, panel..."""
        sharp = self.pal.get("sharp")
        self.poly(outline(kind, x, y, w, h, sharp), color,
                  outline(kind, x + width, y + width, w - width * 2, h - width * 2, sharp))

    def within(self, kind, x, y, w, h, draw):
        """draw(painter), showing only inside this shape."""
        x0, y0, m = self._mask(outline(kind, x, y, w, h, self.pal.get("sharp")))
        box = (x0, y0, x0 + m.width, y0 + m.height)
        layer = self.img.crop(box)
        q = Painter(layer, self.s, self.pal, self.ox + x0 / self.s, self.oy + y0 / self.s)
        draw(q)
        self.img.paste(q.img, box, m)

    def big(self, x, y, text, size, color=None, anchor="l"):
        """A heading, or a main button's words."""
        if self.pal.get("sharp"):
            self.text(x, y, text.upper(), size, color, "slant", anchor)
        else:
            self.text(x, y, text, size, color, "title", anchor)

    def big_width(self, text, size):
        return self.width(text.upper(), size, "slant") if self.pal.get("sharp") else self.width(text, size, "title")

    def px(self, x, y):
        return round((x - self.ox) * self.s), round((y - self.oy) * self.s)

    def rect(self, x, y, w, h, fill=None, edge=None, width=1):
        x0, y0 = self.px(x, y)
        x1, y1 = self.px(x + w, y + h)
        if x1 <= x0 or y1 <= y0:
            return
        self.d.rectangle((x0, y0, x1 - 1, y1 - 1), fill=fill, outline=edge,
                         width=max(1, round(width * self.s)) if edge else 0)

    def gradient(self, x, y, w, h, a, b, across=False):
        x0, y0 = self.px(x, y)
        x1, y1 = self.px(x + w, y + h)
        if x1 <= x0 or y1 <= y0:
            return
        ca, cb, n = looks.rgb(a), looks.rgb(b), x1 - x0 if across else y1 - y0
        line = Image.new("RGB", (n, 1) if across else (1, n))
        line.putdata([tuple(round(p + (q - p) * i / max(1, n - 1)) for p, q in zip(ca, cb)) for i in range(n)])
        self.img.paste(line.resize((x1 - x0, y1 - y0)), (x0, y0))

    def width(self, text, size, face="body", spacing=0):
        return font(face, size * self.s, text).getlength(text) / self.s + spacing * max(0, len(text) - 1)

    def fit(self, text, size, width, face="body", middle=False):
        """text, shortened with ... to fit in width."""
        if self.width(text, size, face) <= width:
            return text
        n = len(text)
        while n > 1:
            n -= 1
            t = (text[:(n + 1) // 2] + "…" + text[len(text) - n // 2:]) if middle else text[:n].rstrip() + "…"
            if self.width(t, size, face) <= width:
                return t
        return "…"

    def wrap(self, text, size, width, face="body"):
        out = []
        for para in text.split("\n"):
            line = ""
            for word in para.split(" "):
                t = f"{line} {word}" if line else word
                if self.width(t, size, face) <= width:
                    line = t
                    continue
                if line:
                    out.append(line)
                while self.width(word, size, face) > width and len(word) > 1:     # a long path
                    n = len(word)
                    while n > 1 and self.width(word[:n], size, face) > width:
                        n -= 1
                    out.append(word[:n])
                    word = word[n:]
                line = word
            out.append(line)
        return out

    def text(self, x, y, text, size, color=None, face="body", anchor="l", spacing=0):
        """y is the middle of the line (of its capitals)."""
        f = font(face, size * self.s, text)
        color = color or self.pal["text"]
        if anchor != "l":
            w = self.width(text, size, face, spacing)
            x -= w if anchor == "r" else w / 2
        px = (x - self.ox) * self.s
        base = round((y - self.oy) * self.s + size * self.s * .35)
        if not spacing:
            self.d.text((round(px), base), text, font=f, fill=color, anchor="ls")
            return
        for c in text:
            self.d.text((round(px), base), c, font=f, fill=color, anchor="ls")
            px += f.getlength(c) + spacing * self.s

    def lines(self, x, y, lines, size, color=None, face="body", height=None):
        height = height or size * 1.4
        for i, l in enumerate(lines):
            self.text(x, y + i * height, l, size, color, face)
        return y + len(lines) * height

    def shape(self, x, y, w, h, draw):
        """draw(d, k) on a 4x layer, for smooth circles and ticks."""
        x0, y0 = self.px(x, y)
        pw, ph = max(1, round(w * self.s)), max(1, round(h * self.s))
        x1, y1 = x0 + pw, y0 + ph
        region = self.img.crop((x0, y0, x1, y1)).resize((pw * 4, ph * 4), Image.NEAREST)
        draw(ImageDraw.Draw(region), self.s * 4)
        self.img.paste(region.resize((pw, ph), Image.LANCZOS), (x0, y0))

    def tick(self, x, y, size, color, weight=.13):
        self.shape(x, y, size, size, lambda d, k: d.line(
            [(size * a * k, size * b * k) for a, b in ((.2, .53), (.41, .73), (.8, .29))], fill=color,
            width=max(1, round(size * weight * k)), joint="curve"))

    def cross(self, x, y, size, color, weight=.13):
        def go(d, k):
            for a, b in (((.25, .25), (.75, .75)), ((.75, .25), (.25, .75))):
                d.line([(size * a[0] * k, size * a[1] * k), (size * b[0] * k, size * b[1] * k)], fill=color,
                       width=max(1, round(size * weight * k)))
        self.shape(x, y, size, size, go)

    def radio(self, x, y, size, on, color, dim):
        def go(d, k):
            n = size * k
            d.ellipse((1, 1, n - 2, n - 2), outline=color if on else dim, width=max(1, round(1.4 * k)))
            if on:
                d.ellipse((n * .28, n * .28, n * .72, n * .72), fill=color)
        self.shape(x, y, size, size, go)

    def pill(self, x, y, label):
        """A controller button or key; returns its width."""
        c, w = self.pal, max(26, self.width(label, 14, "bold") + 16)
        self.fill("chip", x, y - 13, w, 26, c["text"])
        self.text(x + w / 2, y, label, 14, c["bg"], "bold", "c")
        return w

    def section(self, x, y, w, h, title):
        """A panel. What's drawn next goes on it, until use("ground")."""
        c = self.use("box")
        self.fill("panel", x, y, w, h, c["bg"])
        if title:
            self.text(x + 22, y + 26, title, 15, c["head"], "bold")


class Widget:
    def __init__(self, id, x, y, w, h, draw, cb=None, enabled=True, default=False, ring="row", drag=None):
        self.id, self.x, self.y, self.w, self.h = id, x, y, w, h
        # ring: the shape of the focus outline, or None. drag(dx, dy): called while it's dragged
        self.draw, self.cb, self.enabled, self.default, self.ring = draw, cb, enabled, default, ring
        self.drag = drag
        self.focused = False            # is it where the keyboard or controller is? (set just before drawing)
        self.pad = None                 # room it needs around it for drawing, if any
        self.label = ""                 # what pressing it does, for the line at the bottom
        self.host = None                # the id of the widget that draws this one, if it doesn't itself
        self.pal = None
        self.item = self.photo = self.drawn = None


class Stage:
    """The canvas, what's on it, and the mouse, keyboard and controller focus."""

    PAD = 8          # room around a widget for the focus ring, in design units

    def __init__(self, root, build, on_focus=None, on_wheel=None, prefer=None):
        self.root, self.build = root, build
        self.prefer = prefer            # (from id, to id) -> the id to go to instead
        self.on_focus, self.on_wheel = on_focus, on_wheel
        self.canvas = tk.Canvas(root, bg="#0b0c10", highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.pal = looks.DEFAULT
        self.painter = None
        self.held = None                # where the mouse is, while something is dragged
        self.widgets = []
        self.focus = None
        self.hover = self.pressed = None
        self.show_ring = True           # the marker shows, until the mouse moves
        self.mouse = None
        self.base = self.base_photo = self.base_item = None
        self.s, self.W, self.H = 1.0, 1280.0, 720.0
        self.size = (0, 0)
        self.pending = None
        c = self.canvas
        c.bind("<Configure>", self.resized)
        c.bind("<Motion>", self.motion)
        c.bind("<Leave>", lambda e: self.set_hover(None))
        c.bind("<ButtonPress-1>", self.press)
        c.bind("<ButtonRelease-1>", self.release)
        c.bind("<MouseWheel>", lambda e: self.wheel(-1 if e.delta > 0 else 1))
        c.bind("<Button-4>", lambda e: self.wheel(-1))
        c.bind("<Button-5>", lambda e: self.wheel(1))

    # -- drawing

    def resized(self, e):
        if (e.width, e.height) == self.size:
            return
        self.size = (e.width, e.height)
        self.s = max(.4, min(e.width / WIDE, e.height / HIGH))
        self.W, self.H = e.width / self.s, e.height / self.s
        self.redraw_soon(60 if self.base else 0)

    def redraw_soon(self, ms=0):
        if self.pending:
            self.root.after_cancel(self.pending)
        self.pending = self.root.after(ms, self.redraw)

    def redraw(self):
        if self.pending:
            self.root.after_cancel(self.pending)
            self.pending = None
        if self.size[0] < 50 or self.size[1] < 50:
            return
        self.widgets = []
        painter = self.build(self)               # paints the page and fills self.widgets
        self.pal = painter.pals["ground"]
        self.base = painter.img
        ids = {w.id: w for w in self.widgets if w.cb and w.enabled and not w.drag}
        if self.focus not in ids:
            self.focus = next((i for i, w in ids.items() if w.default), next(iter(ids), None))
        photo = ImageTk.PhotoImage(self.base)
        old = [i for i in self.canvas.find_all()]
        self.base_item = self.canvas.create_image(0, 0, image=photo, anchor="nw")
        for w in self.widgets:
            self.paint(w)
        for i in old:
            self.canvas.delete(i)
        self.base_photo = photo
        self.canvas.configure(bg=self.pal["bg"])

    def new_painter(self, pals):
        p = self.painter = Painter(Image.new("RGB", self.size, pals["ground"]["bg"]), self.s, pals["ground"])
        p.pals = pals
        return p

    def state(self, w):
        return (self.hover == w.id and w.enabled and w.cb is not None,
                self.pressed == w.id, self.show_ring and self.focus == w.id and w.enabled)

    def picture(self, w, state):
        # Only the one you're on needs room for its outline, so it never cuts into its neighbours.
        pad, s = (self.PAD if state[2] else 1) if w.pad is None else w.pad, self.s
        w.focused = state[2]
        x0, y0 = max(0, int((w.x - pad) * s)), max(0, int((w.y - pad) * s))
        x1 = min(self.size[0], int((w.x + w.w + pad) * s) + 1)
        y1 = min(self.size[1], int((w.y + w.h + pad) * s) + 1)
        img = self.base.crop((x0, y0, max(x0 + 1, x1), max(y0 + 1, y1)))
        p = Painter(img, s, w.pal or self.pal, x0 / s, y0 / s)
        p.pals = self.painter.pals
        w.draw(p, w, state[0], state[1])
        if state[2] and w.ring:
            p.pal = w.pal or self.pal
            p.ring(w.ring, w.x - 7, w.y - 7, w.w + 14, w.h + 14, p.pal["ring"], 3.5)
        return img, x0, y0

    def paint(self, w):
        w.drawn = self.state(w)
        if w.host:
            return
        img, x, y = self.picture(w, w.drawn)
        w.photo = ImageTk.PhotoImage(img)
        if w.item is None:
            w.item = self.canvas.create_image(x, y, image=w.photo, anchor="nw")
        else:
            self.canvas.itemconfigure(w.item, image=w.photo)
            self.canvas.coords(w.item, x, y)
        if w.focused:
            self.canvas.tag_raise(w.item)

    def refresh_states(self):
        todo = [w for w in self.widgets if w.cb and w.drawn != self.state(w)]
        for w in sorted(todo, key=lambda w: self.state(w)[2]):       # the one you're on last, on top
            self.paint(w)
        for id in {w.host for w in todo if w.host}:
            self.touch(id)
        if todo:
            self.touch("foot")          # says what A does here

    def touch(self, *ids):
        """Draw these again (a progress bar that moved)."""
        for w in self.widgets:
            if w.id in ids:
                self.paint(w)

    def flatten(self, painter, dark=.42):
        """Under a dialog: what's there becomes a dim picture that can't be pressed."""
        self.base = painter.img
        for w in self.widgets:
            if w.host:
                continue
            img, x, y = self.picture(w, (False, False, False))
            painter.img.paste(img, (x, y))
        self.widgets = []
        painter.img = ImageEnhance.Brightness(painter.img).enhance(dark)
        painter.d = ImageDraw.Draw(painter.img)

    # -- adding things

    def add(self, *a, **k):
        w = Widget(*a, **k)
        w.pal = self.painter.pal
        self.widgets.append(w)
        return w

    def button(self, id, x, y, w, h, text, cb, enabled=True, primary=False, accent=False, size=None, default=False,
               working=None, flat=False):
        """working: "busy" (moving bar and dots: something is starting) or "on" (still bar: it's running).
        flat: only its words, until it's pointed at."""
        size = size or (29 if primary else 16)

        def label(p, color, dy=0, dots=""):
            if primary:
                tw = p.big_width(text + ("..." if dots is None or working == "busy" else ""), size)
                p.big(x + w / 2 - tw / 2, y + h / 2 + dy, text + dots, size, color)
            else:
                p.text(x + w / 2, y + h / 2 + dy, text, size, color, "bold", "c")

        def draw(p, wd, hot, down):
            c = p.pal
            if working:
                # Still focusable, so the controller stays put, but pressing it does nothing.
                back = looks.mix(c["top"], c["bg"], .3)

                def go(q):
                    q.rect(x, y, w, h, back)
                    if working == "busy":
                        seg = w * .34
                        q.rect(x + ((time.time() * .9) % 1.0) * (w + seg) - seg, y, seg, h, c["top"])
                    else:
                        q.rect(x, y + h - 6, w, 6, c["top"])
                p.within("button", x, y, w, h, go)
                label(p, c["on"], 0, "." * (int(time.time() * 3) % 4) if working == "busy" else "")
            elif not enabled:
                if not flat:
                    p.fill("button", x, y, w, h, looks.mix(c["button"], c["bg"], .45))
                label(p, looks.mix(c["text"], c["bg"], .42))
            elif wd.focused:
                p.fill("button", x, y, w, h, looks.mix(c["focus"], c["focus_ink"], .15 if down else 0))
                label(p, c["focus_ink"], 1 if down else 0)
            elif primary or accent:
                fill = looks.mix(c["top"], c["on"], .2 if down else .1 if hot else 0)
                p.fill("button", x, y, w, h, fill)
                label(p, c["on"], 1 if down else 0)
            else:
                if hot or down or not flat:
                    p.fill("button", x, y, w, h, looks.mix(c["button"], c["text"], .24 if down else .12 if hot and not flat else 0))
                label(p, c["text"], 1 if down else 0)

        b = self.add(id, x, y, w, h, draw, cb, enabled, default, "button")
        b.label = text
        return b

    # -- mouse

    def hit(self, e):
        x, y = e.x / self.s, e.y / self.s
        for w in reversed(self.widgets):
            if w.cb and w.enabled and w.x <= x <= w.x + w.w and w.y <= y <= w.y + w.h:
                return w.id
        return None

    def set_hover(self, id):
        if id != self.hover:
            self.hover = id
            self.canvas.configure(cursor="hand2" if id else "")
            self.refresh_states()

    def motion(self, e):
        if self.held:
            w = self.get(self.pressed)
            if w and w.drag:
                dx, dy = (e.x - self.held[0]) / self.s, (e.y - self.held[1]) / self.s
                self.held = (e.x, e.y)
                w.drag(dx, dy)
            return
        if self.show_ring:
            # A window that's redrawn under a still mouse isn't the mouse being used.
            if self.mouse is None or abs(e.x - self.mouse[0]) + abs(e.y - self.mouse[1]) < 6:
                self.mouse = self.mouse or (e.x, e.y)
                return
            self.keys_used(False)
        self.mouse = (e.x, e.y)
        self.set_hover(self.hit(e))

    def keys_used(self, on):
        """Moving with the keyboard or controller shows the marker; the mouse shows what it points at instead."""
        if on:
            self.hover = None
        if self.show_ring != on:
            self.show_ring = on
            self.refresh_states()
            if self.on_focus:
                self.on_focus(self.focus)

    def press(self, e):
        self.mouse = (e.x, e.y)
        self.keys_used(False)
        self.canvas.focus_set()
        self.pressed = self.hit(e)
        if self.pressed:
            self.focus = self.pressed
            w = self.get(self.pressed)
            self.held = (e.x, e.y) if w.drag else None
        self.refresh_states()

    def release(self, e):
        id, self.pressed, self.held = self.pressed, None, None
        self.refresh_states()
        if id and self.hit(e) == id:
            self.invoke(id)

    def wheel(self, d):
        if self.on_wheel:
            self.on_wheel(d)

    # -- keyboard and controller

    def get(self, id):
        return next((w for w in self.widgets if w.id == id), None)

    def invoke(self, id=None):
        w = self.get(id or self.focus)
        if w and w.cb and w.enabled:
            w.cb()

    def focus_on(self, id, ring=True):
        self.focus = id
        if ring:
            self.show_ring, self.hover = True, None
        self.refresh_states()
        if self.on_focus:
            self.on_focus(id)

    def move(self, direction):
        cands = [w for w in self.widgets if w.cb and w.enabled and not w.drag]
        cur = next((w for w in cands if w.id == self.focus), None)
        if not cands:
            return
        if not self.show_ring and cur is not None:      # first press shows where you are
            return self.keys_used(True)
        if cur is None:
            return self.focus_on(cands[0].id)
        vx, vy = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}[direction]
        best, score = None, None
        for c in cands:
            if c is cur:
                continue
            # Gaps between the two boxes, along and across the way it's going.
            if vx:
                along = (c.x - (cur.x + cur.w)) if vx > 0 else (cur.x - (c.x + c.w))
                across = max(0, c.y - (cur.y + cur.h), cur.y - (c.y + c.h))
                off = abs((c.y + c.h / 2) - (cur.y + cur.h / 2))
            else:
                along = (c.y - (cur.y + cur.h)) if vy > 0 else (cur.y - (c.y + c.h))
                across = max(0, c.x - (cur.x + cur.w), cur.x - (c.x + c.w))
                off = abs(c.x - cur.x)
            if along < -2 or (vx and across > 0):
                continue
            v = along + across * 2 + off * .15 if vx else along * 2 + across * .6 + off * .15
            if score is None or v < score:
                best, score = c, v
        if best is not None:
            id = self.prefer(cur.id, best.id) if self.prefer else best.id
            self.focus_on(id)
