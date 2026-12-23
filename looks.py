"""How each game looks in ZoneLauncher: its colours and its artwork.

Nothing here has to change for a new recomp:

  colours:  read from the game's own launcher (launcher/theme.h or look.h in its
            repo). A launcher that still has another game's colours (copied from
            the last recomp, not restyled yet) gets colours from its banner instead.
  artwork:  docs/hero.jpg (or .png) if the repo has one: a picture with no writing
            on it. If not, docs/banner.jpg, without its bottom part (where the
            title usually is). CROPS has better cuts for some banners.
  cover:    docs/cover.jpg (or .png) if the repo has one: tall, 2:3, 600x900 or so.
            If not, the part of the artwork where most is going on. COVERS has
            better cuts for some banners.
"""
import colorsys
import re

# Part of docs/banner to show, as fractions (left, top, right, bottom), and how far
# down to look when that part is taller than the space for it (0 top, 1 bottom).
CROPS = {
    "wet-recomp": ((.52, 0, .98, .74), 0),
    "conan-recomp": ((.50, .04, .95, .80), 0),
    "fightnight-recomp": ((.555, 0, 1, .80), .45),
    "darksector-recomp": ((0, .03, 1, .70), 0),
    "fracture-recomp": ((0, 0, 1, .735), 0),
    "splatterhouse-recomp": ((0, 0, 1, .56), 0),
    "neverdead-recomp": ((0, 0, 1, .70), 0),
    "stranglehold-recomp": ((0, 0, 1, .56), 0),
    "eatlead-recomp": ((.10, .351, .90, 1), 0),
}
# The cover cut from docs/banner, the same way.
COVERS = {
    "wet-recomp": (.531, 0, .890, .804),
    "conan-recomp": (.479, .038, .865, .899),
    "fightnight-recomp": (.555, .017, .964, .929),
    "darksector-recomp": (.094, 0, .356, .70),
    "fracture-recomp": (.133, 0, .402, .719),
    "splatterhouse-recomp": (.275, 0, .551, .62),
    "neverdead-recomp": (.355, 0, .625, .719),
    "lostplanet2-recomp": (.148, 0, .426, .740),
    "stranglehold-recomp": (.492, 0, .703, .5625),
    "eatlead-recomp": (.383, .351, .617, .975),
}
DEFAULT_CROP = ((0, 0, 1, .72), 0)
WHOLE = ((0, 0, 1, 1), .2)
HAMMER = ((.30, 0, .74, .42), 0)         # of the ZoneHammer artwork, for a repo with no banner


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

# Settings > Look: one fixed set of colours instead of each game's own.
THEMES = {
    "Lightning": DEFAULT,
    "Rage": finish(dict(bg="#0d0a0b", panel="#1b1516", edge="#4c2226", text="#f0e8e8", dim="#a89a9b",
                        accent="#d91f26", head="#ff7a7e", top="#d8232a", bottom="#7a0a0f", on="#ffffff")),
    "Steel": finish(dict(bg="#0d0e10", panel="#1a1c20", edge="#434852", text="#eef0f3", dim="#a0a6b0",
                         accent="#c9ced8", head="#dfe3ea", top="#e4e8ef", bottom="#9299a6", on="#111318")),
    "Inferno": finish(dict(bg="#110c09", panel="#201814", edge="#573420", text="#f2e9e2", dim="#ac9c90",
                           accent="#ff6a13", head="#ffb36b", top="#ff9038", bottom="#c94a04", on="#1a0a00")),
}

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

def ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def cut(im, crop):
    (l, t, r, b), _ = crop
    return im.crop((int(l * im.width), int(t * im.height), int(r * im.width), int(b * im.height)))


def hero(art, crop, w, h, s, bg, least=.485, lower=0):
    """The big picture at the top: the art on the right, faded into the background.
    w x h in pixels, s = pixels per design unit,
    least = how much of the width the art covers at least,
    lower = look this much further down tall art."""
    from PIL import Image, ImageChops
    a = cut(art, crop)
    k = max(h / a.height, w * least / a.width)
    a = a.resize((max(1, round(a.width * k)), max(1, round(a.height * k))), Image.LANCZOS, reducing_gap=2)
    oy = int((a.height - h) * min(1, crop[1] + lower))
    a = a.crop((max(0, a.width - w), oy, a.width, oy + h))
    x = w - a.width
    start, span = max(x, round(400 * s)), round((320 if a.width > w * .55 else 230) * s)
    across = Image.new("L", (w, 1))
    across.putdata([int(255 * ease((i - start) / span)) for i in range(w)])
    down = Image.new("L", (1, h))
    down.putdata([int(255 * (1 - ease((i / h - .66) / .34))) for i in range(h)])
    mask = ImageChops.multiply(across.resize((w, h)), down.resize((w, h)))
    out = Image.new("RGB", (w, h), bg)
    full = out.copy()
    full.paste(a, (x, 0))
    out.paste(full, (0, 0), mask)
    return out


def tile(art, crop, w, h):
    """The small picture in the row of games."""
    from PIL import Image
    a = cut(art, crop)
    k = max(w / a.width, h / a.height)
    a = a.resize((max(w, round(a.width * k)), max(h, round(a.height * k))), Image.LANCZOS, reducing_gap=2)
    x, y = (a.width - w) // 2, int((a.height - h) * max(.12, crop[1]))
    return a.crop((x, y, x + w, y + h))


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


def cover(im, box, w, h):
    """A tall picture of one game. box: which part of im, as fractions; None is all of it."""
    from PIL import Image
    a = cut(im, (box or (0, 0, 1, 1), 0))
    k = max(w / a.width, h / a.height)
    a = a.resize((max(w, round(a.width * k)), max(h, round(a.height * k))), Image.LANCZOS, reducing_gap=2)
    x, y = (a.width - w) // 2, int((a.height - h) * .12)
    return a.crop((x, y, x + w, y + h))


def blurred(im, crop, w, h, bg, dark):
    """The art out of focus, filling w x h, with this much of the background colour over it."""
    from PIL import Image, ImageFilter
    a = cut(im, crop)
    sw, sh = 160, max(1, round(160 * h / w))
    k = max(sw / a.width, sh / a.height)
    a = a.resize((max(sw, round(a.width * k)), max(sh, round(a.height * k))), Image.BILINEAR, reducing_gap=2)
    x, y = (a.width - sw) // 2, (a.height - sh) // 2
    a = a.crop((x, y, x + sw, y + sh)).filter(ImageFilter.GaussianBlur(7))
    return Image.blend(a, Image.new("RGB", a.size, bg), dark).resize((w, h), Image.BICUBIC)


def showcase(art, crop, box, w, h, s, bg):
    """The whole window's picture: the art over the right and middle, whoever is on it
    (box, the cover's part) clear of the writing on the left, fading into itself."""
    from PIL import Image, ImageChops
    out = blurred(art, crop, w, h, bg, .5)
    a = cut(art, crop)
    l, _, r, _ = crop[0]
    who = ((box[0] + box[2]) / 2 - l) / (r - l) if box else .5
    # A cut that starts well down the picture (a title above it) begins at a head: lower it clear of the tabs.
    top = round(h * .075) if crop[0][1] > .2 else 0
    ah = round(h * .86) - top
    k = max(ah / a.height, w * .74 / a.width)
    aw = round(a.width * k)
    x = round(w * .63 - who * aw)
    x = min(max(x, w - aw), round(w * .30))                  # no gap on the right
    if x + aw < w:
        k *= (w - x) / aw
        aw = w - x
    a = a.resize((aw, max(ah, round(a.height * k))), Image.LANCZOS, reducing_gap=2)
    a = a.crop((0, int((a.height - ah) * min(1, crop[1])), aw, int((a.height - ah) * min(1, crop[1])) + ah))
    if x < 0:
        a, x = a.crop((-x, 0, aw, ah)), 0
    a = a.crop((0, 0, min(a.width, w - x), ah))
    span = max(1, round(w * .27))
    left = max(x, round(w * .24))
    across = Image.new("L", (a.width, 1))
    across.putdata([int(255 * ease((x + i - left) / span)) for i in range(a.width)])
    down = Image.new("L", (1, ah))
    down.putdata([int(255 * (1 - ease((i / ah - .60) / .40))) for i in range(ah)])
    if top:
        soft = max(1, round(h * .02))
        for i in range(soft):
            down.putpixel((0, i), int(255 * ease(i / soft)))
    out.paste(a, (x, top), ImageChops.multiply(across.resize(a.size), down.resize(a.size)))
    # Darker at the top (the tabs), the left (the name) and the bottom (the covers).
    shade = Image.new("L", (1, h))
    shade.putdata([int(255 * max(.72 * (1 - ease(i / (h * .15))), .97 * ease((i / h - .50) / .30))) for i in range(h)])
    out.paste(Image.new("RGB", (w, h), bg), (0, 0), shade.resize((w, h)))
    side = Image.new("L", (w, 1))
    side.putdata([int(255 * .66 * (1 - ease(i / (w * .52)))) for i in range(w)])
    out.paste(Image.new("RGB", (w, h), bg), (0, 0), side.resize((w, h)))
    return out
