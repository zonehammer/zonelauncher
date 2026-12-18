"""ZoneLauncher's drawing: the whole window is drawn with Pillow and shown on one Tk canvas.

That gives the same look, fonts and smooth text on Windows and Linux, at any size.
Everything is laid out in design units: the window is at least 1280 x 800 of them,
and Stage.s is how many pixels one is.
"""
import os
import time
import tkinter as tk

from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageTk

import looks

FACES = {"title": "BarlowCondensed-Bold.ttf", "name": "BarlowCondensed-SemiBold.ttf", "body": "Barlow-Regular.ttf",
         "medium": "Barlow-Medium.ttf", "bold": "Barlow-SemiBold.ttf", "mono": "RobotoMono.ttf"}
# For file and folder names in writing Barlow doesn't have.
FALLBACK = [r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\malgun.ttf",
            "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/google-noto-sans-cjk-fonts/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/TTF/DejaVuSans.ttf"]
ASSETS = "assets"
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


class Painter:
    """Draws on one picture, in design units, offset by (ox, oy)."""

    def __init__(self, img, s, pal, ox=0.0, oy=0.0):
        self.img, self.s, self.pal, self.ox, self.oy = img, s, pal, ox, oy
        self.d = ImageDraw.Draw(img)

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

    def pill(self, x, y, label, color, edge):
        """A controller button or key; returns its width."""
        w = max(22, self.width(label, 13, "bold") + 14)
        def go(d, k):
            right, bottom = int(w * k) - 2, int(22 * k) - 2         # whole pixels: Pillow is strict about these
            d.rounded_rectangle((1, 1, right, bottom), radius=(bottom - 1) // 2, outline=edge,
                                width=max(1, round(1.1 * k)))
        self.shape(x, y - 11, w, 22, go)
        self.text(x + w / 2, y, label, 13, color, "bold", "c")
        return w

    def section(self, x, y, w, h, title):
        """A panel like the game launchers': its edge, and the accent fading along the top."""
        p = self.pal
        self.rect(x, y, w, h, p["panel"], p["edge"])
        self.gradient(x, y, w * .72, 2, p["accent"], p["edge"], across=True)
        if title:
            self.text(x + 18, y + 24, title, 14.5, p["head"], "bold")


class Widget:
    def __init__(self, id, x, y, w, h, draw, cb=None, enabled=True, default=False, ring=True):
        self.id, self.x, self.y, self.w, self.h = id, x, y, w, h
        # ring: False, True, or how far down the widget the focus outline goes
        self.draw, self.cb, self.enabled, self.default, self.ring = draw, cb, enabled, default, ring
        self.item = self.photo = self.drawn = None


class Stage:
    """The canvas, what's on it, and the mouse, keyboard and controller focus."""

    PAD = 5          # room around a widget for the focus ring, in design units

    def __init__(self, root, build, on_focus=None, on_wheel=None, prefer=None):
        self.root, self.build = root, build
        self.prefer = prefer            # (from id, to id) -> the id to go to instead
        self.on_focus, self.on_wheel = on_focus, on_wheel
        self.canvas = tk.Canvas(root, bg="#0b0c10", highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.pal = looks.DEFAULT
        self.widgets = []
        self.focus = None
        self.hover = self.pressed = None
        self.show_ring = False          # after a key or controller press, until the mouse moves
        self.base = self.base_photo = self.base_item = None
        self.s, self.W, self.H = 1.0, 1280.0, 800.0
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
        self.s = max(.4, min(e.width / 1280, e.height / 800))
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
        self.pal = painter.pal
        self.base = painter.img
        ids = {w.id: w for w in self.widgets if w.cb and w.enabled}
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

    def new_painter(self, pal):
        return Painter(Image.new("RGB", self.size, pal["bg"]), self.s, pal)

    def state(self, w):
        return (self.hover == w.id and w.enabled and w.cb is not None,
                self.pressed == w.id, self.show_ring and self.focus == w.id and w.enabled)

    def picture(self, w, state):
        pad, s = self.PAD, self.s
        x0, y0 = max(0, int((w.x - pad) * s)), max(0, int((w.y - pad) * s))
        x1 = min(self.size[0], int((w.x + w.w + pad) * s) + 1)
        y1 = min(self.size[1], int((w.y + w.h + pad) * s) + 1)
        img = self.base.crop((x0, y0, max(x0 + 1, x1), max(y0 + 1, y1)))
        p = Painter(img, s, self.pal, x0 / s, y0 / s)
        w.draw(p, w, state[0], state[1])
        if state[2] and w.ring:
            p.rect(w.x - 4, w.y - 4, w.w + 8, (w.ring if w.ring > 1 else w.h) + 8, None, "#ffffff", 2)
        return img, x0, y0

    def paint(self, w):
        w.drawn = self.state(w)
        img, x, y = self.picture(w, w.drawn)
        w.photo = ImageTk.PhotoImage(img)
        if w.item is None:
            w.item = self.canvas.create_image(x, y, image=w.photo, anchor="nw")
        else:
            self.canvas.itemconfigure(w.item, image=w.photo)

    def refresh_states(self):
        for w in self.widgets:
            if w.cb and w.drawn != self.state(w):
                self.paint(w)

    def touch(self, *ids):
        """Draw these again (a progress bar that moved)."""
        for w in self.widgets:
            if w.id in ids:
                self.paint(w)

    def flatten(self, painter, dark=.42):
        """Under a dialog: what's there becomes a dim picture that can't be pressed."""
        self.pal, self.base = painter.pal, painter.img
        for w in self.widgets:
            img, x, y = self.picture(w, (False, False, False))
            painter.img.paste(img, (x, y))
        self.widgets = []
        painter.img = ImageEnhance.Brightness(painter.img).enhance(dark)
        painter.d = ImageDraw.Draw(painter.img)

    # -- adding things

    def add(self, *a, **k):
        w = Widget(*a, **k)
        self.widgets.append(w)
        return w

    def button(self, id, x, y, w, h, text, cb, enabled=True, primary=False, accent=False, size=None, default=False,
               working=None):
        """working: "busy" (moving bar and dots: something is starting) or "on" (still bar: it's running)."""
        size = size or (28 if primary else 16)

        def draw(p, wd, hot, down):
            c = p.pal
            if working:
                # Still focusable, so the controller stays put, but pressing it does nothing.
                a, b = (looks.mix(c["top"], c["panel"], .55), looks.mix(c["bottom"], c["panel"], .55))
                p.gradient(x, y, w, h, a, b)
                p.rect(x, y, w, h, None, b)
                bar = 4
                p.rect(x, y + h - bar, w, bar, looks.mix(c["panel"], "#000000", .3))
                if working == "busy":
                    t = time.time()
                    seg = w * .34
                    pos = ((t * .9) % 1.0) * (w + seg) - seg          # sweeps left to right, then again
                    x0, x1 = max(x, x + pos), min(x + w, x + pos + seg)
                    if x1 > x0:
                        p.rect(x0, y + h - bar, x1 - x0, bar, c["top"])
                    dots = int(t * 3) % 4
                    face, sp = ("title", 1) if primary else ("medium", 0)
                    tw, dw = p.width(text, size, face, sp), p.width("...", size, face, sp)
                    tx = x + w / 2 - (tw + dw) / 2
                    p.text(tx, y + h / 2, text, size, c["on"], face, "l", sp)
                    if dots:
                        p.text(tx + tw + sp, y + h / 2, "." * dots, size, c["on"], face, "l", sp)
                else:
                    p.rect(x, y + h - bar, w, bar, c["top"])
                    p.text(x + w / 2, y + h / 2, text, size, c["on"], "title" if primary else "medium", "c",
                           1 if primary else 0)
                return
            if not enabled:
                p.rect(x, y, w, h, c["panel"], c["edge"])
                p.text(x + w / 2, y + h / 2, text, size, looks.mix(c["dim"], c["panel"], .42),
                       "title" if primary else "medium", "c", 1 if primary else 0)
                return
            if primary:
                a, b = c["top"], c["bottom"]
                if hot:
                    a, b = looks.mix(a, "#ffffff", .14), looks.mix(b, "#ffffff", .10)
                if down:
                    a, b = b, looks.mix(b, "#000000", .25)
                p.gradient(x, y, w, h, a, b)
                p.rect(x, y, w, h, None, looks.mix(b, "#ffffff", .5) if hot else b)
                p.text(x + w / 2, y + h / 2 + (1 if down else 0), text, size, c["on"], "title", "c", 1)
            else:
                fill = c["button"]
                if hot:
                    fill = looks.mix(fill, "#ffffff", .08)
                if down:
                    fill = looks.mix(c["button"], c["accent"], .25)
                p.rect(x, y, w, h, fill, c["accent"] if hot or accent else c["edge"])
                p.text(x + w / 2, y + h / 2 + (1 if down else 0), text, size, None, "medium", "c")

        return self.add(id, x, y, w, h, draw, cb, enabled, default)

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
        if self.show_ring:
            self.show_ring = False
            self.refresh_states()
        self.set_hover(self.hit(e))

    def press(self, e):
        self.show_ring = False
        self.canvas.focus_set()
        self.pressed = self.hit(e)
        if self.pressed:
            self.focus = self.pressed
        self.refresh_states()

    def release(self, e):
        id, self.pressed = self.pressed, None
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
        self.show_ring = self.show_ring or ring
        self.refresh_states()

    def move(self, direction):
        cands = [w for w in self.widgets if w.cb and w.enabled]
        cur = next((w for w in cands if w.id == self.focus), None)
        if not cands:
            return
        if not self.show_ring and cur is not None:      # first press shows where you are
            self.show_ring = True
            self.refresh_states()
            return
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
            if self.on_focus:
                self.on_focus(id)
