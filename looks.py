"""Reading a game's colours from its own launcher or artwork, and finding the busy part of a picture.

gameinfo.py has the colours of the games so far; this is for a new recomp that isn't in there
and has no docs/game.json: launcher/theme.h or look.h in its repo, or its artwork while that
is still a copy of another game's.
"""
import colorsys
import re


# ---------------------------------------------------------------- colours

def rgb(c):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def hexc(t):
    return "#" + "".join(f"{max(0, min(255, round(v))):02x}" for v in t)


def mix(a, b, t):
    """a with t of b mixed in."""
    return hexc(x + (y - x) * t for x, y in zip(rgb(a), rgb(b)))


def luminance(c):
    v = [x / 255 for x in rgb(c)]
    v = [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in v]
    return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + .05) / (lb + .05)


def readable(c, on, ratio):
    """c, lightened until it can be read on the (dark) colour on."""
    for i in range(20):
        if contrast(c, on) >= ratio:
            break
        c = mix(c, "#ffffff", .08)
    return c


def on_colour(c):
    """Text for a button filled with c."""
    return "#fff8f2" if contrast("#ffffff", c) >= 3.4 else "#160f08"


def finish(p):
    """Fill in what a palette leaves out, and keep all its text readable."""
    p.setdefault("button", mix(p["panel"], p["text"], .06))
    p.setdefault("head", mix(p["accent"], "#ffffff", .25))
    p.setdefault("top", p["accent"])
    p.setdefault("bottom", mix(p["top"], "#000000", .42))
    p.setdefault("on", on_colour(mix(p["top"], p["bottom"], .5)))
    p["text"] = readable(p["text"], p["panel"], 9)
    p["dim"] = readable(p["dim"], p["panel"], 6.2)
    p["head"] = readable(p["head"], p["panel"], 5.5)
    p["picked"] = mix(p["panel"], p["accent"], .16)
    return p


DEFAULT = finish(dict(bg="#0b0c10", panel="#171a20", edge="#343a46", text="#eceef2", dim="#9aa1ad",
                      accent="#1f8fff", head="#8fd3ff", top="#3a9dff", bottom="#0d55a8", on="#ffffff"))

_RGB = r"RGB\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)"


def parse_theme(text):
    """The palette in a game launcher's theme.h / look.h, or None."""
    names = {m.group(1): hexc(int(m.group(i)) for i in (2, 3, 4))
             for m in re.finditer(r"\bk([A-Z]\w*)\s*=\s*" + _RGB, text)}

    def colour(expr):
        m = re.fullmatch(r"\s*" + _RGB + r"\s*", expr)
        return hexc(int(v) for v in m.groups()) if m else names.get(expr.strip()[1:])

    bg, txt, dim = names.get("Bg"), names.get("Text"), names.get("Dim")
    if not (bg and txt and dim) or luminance(bg) > .1:
        return None
    # The accent is the colour that also has a "Hot" version (kLava/kLavaHot, kGlaive/kGlaiveHot).
    acc = next((n for n in names if n + "Hot" in names), None)
    if acc is None:
        acc = next((n for n in ("Accent", "Gold", "Red", "Blue", "Green", "Orange") if n in names), None)
    if acc is None:
        return None
    p = dict(bg=bg, text=txt, dim=dim, accent=names[acc],
             panel=names.get("Panel") or names.get("Field") or mix(bg, txt, .07),
             edge=names.get("Edge") or names.get("FieldLine") or mix(bg, txt, .2))
    if acc + "Hot" in names:
        p["head"] = names[acc + "Hot"]
    else:
        p["head"] = names[acc]
    if "Button" in names:
        p["button"] = names["Button"]
    # The Play button's gradient: "COLORREF top = down ? x : hot ? y : z;"
    for key in ("top", "bottom"):
        m = re.search(r"COLORREF\s+" + key + r"\s*=\s*down\s*\?[^;]*:\s*([^:;]+);", text)
        c = colour(m.group(1)) if m else None
        if c:
            p[key] = c
    if "top" not in p and "Red" in names:
        p["top"] = names["Red"]
        p["bottom"] = names.get("RedDown") or mix(names["Red"], "#000000", .3)
    on = names.get("OnPrimary") or names.get("On" + acc)
    if on and "top" in p and contrast(on, mix(p["top"], p.get("bottom", p["top"]), .5)) >= 3:
        p["on"] = on
    return finish(p)


def similar(a, b):
    """Two launchers with the same accent and background: one is a copy of the other's look."""
    return all(abs(x - y) <= 3 for k in ("accent", "bg") for x, y in zip(rgb(a[k]), rgb(b[k])))


def palette_from_image(im):
    """Colours taken from a banner: its strongest colour as the accent, on a near-black."""

    small = im.convert("RGB").resize((96, 64))
    bins = {}
    data = small.tobytes()
    for i in range(0, len(data), 3):
        r, g, b = data[i], data[i + 1], data[i + 2]
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        w = s * s * v * v
        if s < .35 or v < .18:
            continue
        e = bins.setdefault(int(h * 24) % 24, [0, 0, 0, 0])
        e[0] += w
        e[1] += r * w
        e[2] += g * w
        e[3] += b * w
    if not bins:
        return dict(DEFAULT)
    best = max(bins.values(), key=lambda e: e[0])
    h, s, v = colorsys.rgb_to_hsv(*(c / best[0] / 255 for c in best[1:]))

    def hsv(hh, ss, vv):
        return hexc(c * 255 for c in colorsys.hsv_to_rgb(hh, ss, vv))

    # The background takes the banner's second colour, if it has a clearly different one.
    far = [e for n, e in bins.items() if min((n / 24 - h) % 1, (h - n / 24) % 1) > .2 and e[0] > best[0] * .002]
    ground = h
    if far:
        e = max(far, key=lambda e: e[0])
        ground = colorsys.rgb_to_hsv(*(c / e[0] / 255 for c in e[1:]))[0]
    s = max(.65, s)
    v = max(.9, v)
    top = hsv(h, s * .88, 1)
    light = contrast("#ffffff", hsv(h, s, v)) < 2.8
    return finish(dict(bg=hsv(ground, .22, .07), panel=hsv(ground, .21, .135), edge=hsv(ground, .42, .35),
                       text=hsv(ground, .04, .95), dim=hsv(ground, .11, .68), accent=hsv(h, s, v),
                       head=hsv(h, s * .78, 1), top=top, bottom=hsv(h, s, v * (.86 if light else .55))))


# ---------------------------------------------------------------- artwork

def cut(im, crop):
    (l, t, r, b), _ = crop
    return im.crop((int(l * im.width), int(t * im.height), int(r * im.width), int(b * im.height)))


def find_cover(im, crop, shape=2 / 3):
    """The 2:3 part of the art with the most in it, as fractions of the whole picture."""
    l, t, r, b = crop[0]
    a = cut(im, crop)
    w = min(1.0, a.height * shape / a.width)          # of the cut's width
    cols = 96
    small = a.resize((cols, 54)).convert("HSV")
    sat, val = small.split()[1:]
    v, sa = val.tobytes(), sat.tobytes()
    busy = []
    for x in range(cols):
        e = 0
        for y in range(54):
            i = y * cols + x
            e += (abs(v[i] - v[i - 1]) if x else 0) + (abs(v[i] - v[i - cols]) if y else 0) + sa[i] * v[i] / 1600
        busy.append(e)
    n = max(1, round(w * cols))
    best, at = -1, 0
    for x in range(cols - n + 1):
        mid = (x + n / 2) / cols
        e = sum(busy[x:x + n]) * (1 - .55 * abs(mid - .5))       # all else equal, nearer the middle
        if e > best:
            best, at = e, x / cols
    at = min(at, 1 - w)
    h = min(1.0, a.width * w / shape / a.height)
    return (l + at * (r - l), t, l + (at + w) * (r - l), t + h * (b - t))


def busiest(im, part, shape):
    """The part of a picture, in this shape (width / height), with the most in it; all in fractions."""
    return find_cover(im, (part, 0), shape)
