"""Makes ZoneLauncher's pictures from the ZoneHammer artwork (art/zonehammer.png): the
header for each theme, the icon, and ZoneLauncher's own Steam artwork.

    python3 tools/make_assets.py        # from the repo's top folder; needs numpy and pillow
"""
import numpy as np
from PIL import Image

W, H = 1000, 230
BG = np.array([8, 9, 13], float)
src = Image.open("art/zonehammer.png").convert("RGB")
banner = src.crop((0, 0, 1672, 566))
panels = {"rage": (src.crop((0, 568, 607, 941)), (200, 20, 25)),
          "steel": (src.crop((608, 568, 1066, 941)), (120, 130, 145)),
          "inferno": (src.crop((1066, 568, 1672, 941)), (235, 90, 15))}


def cover(img, w, h, ytop=0.5):
    s = max(w / img.width, h / img.height)
    im = img.resize((round(img.width * s), round(img.height * s)), Image.LANCZOS)
    x, y = (im.width - w) // 2, int((im.height - h) * ytop)
    return im.crop((x, y, x + w, y + h))


def ramp(n, px):
    i = np.arange(n, dtype=float)
    return np.clip(np.minimum(i, n - 1 - i) / px, 0, 1)


def fade(arr, px=60, bottom=True):
    h, w, _ = arr.shape
    mx = ramp(w, px)[None, :]
    my = np.clip((h - 1 - np.arange(h)) / 40, 0, 1)[:, None] if bottom else 1
    m = (mx * my)[..., None] ** 1.5
    return arr * m + BG * (1 - m)


# The whole banner, centred, its edges faded into the black (nothing cut off).
_lw = round(banner.width * H / banner.height)
_logo = fade(np.asarray(banner.resize((_lw, H), Image.LANCZOS), float), 50)
_canvas = np.tile(BG, (H, W, 1))
_canvas[:, (W - _lw) // 2:(W - _lw) // 2 + _lw] = _logo
Image.fromarray(_canvas.astype(np.uint8)).save("assets/header_lightning.png")

yy, xx = np.mgrid[0:H, 0:W]
for name, (p, glow) in panels.items():
    d = np.sqrt(((xx - W / 2) / (W * 0.42)) ** 2 + ((yy - H / 2) / (H * 0.9)) ** 2)
    g = np.clip(1 - d, 0, 1)[..., None] ** 2 * 0.8
    canvas = BG * (1 - g) + np.array(glow, float) * g
    logo = np.asarray(p.resize((round(p.width * H / p.height), H), Image.LANCZOS), float)
    lw = logo.shape[1]
    lm = (ramp(lw, 45)[None, :] ** 1.5)[..., None]
    x0 = (W - lw) // 2
    under = canvas[:, x0:x0 + lw]
    canvas[:, x0:x0 + lw] = np.maximum(logo * lm, under)  # lighten: the logo's black shows the glow
    Image.fromarray(fade(canvas, 30).astype(np.uint8)).save(f"assets/header_{name}.png", optimize=True)

z = panels["steel"][0]
sq = Image.new("RGB", (420, 420), tuple(int(v) for v in np.asarray(z)[5, 5]))
sq.paste(z.crop((20, 0, 440, 373)), (0, 23))
sq.resize((256, 256), Image.LANCZOS).save("assets/icon.png", optimize=True)


# ---- Steam artwork for ZoneLauncher itself, and the banner games without their own use
from PIL import ImageDraw, ImageFilter, ImageEnhance, ImageFont

banner.save("assets/zonehammer_banner.png", optimize=True)
FONT = "assets/Inter-Black.otf"


def text_glow(img, text, size, y, glow=(40, 150, 255), spacing=0):
    f = ImageFont.truetype(FONT, size)
    d = ImageDraw.Draw(img)
    def width(sz):
        ff = ImageFont.truetype(FONT, sz)
        return sum(d.textlength(c, font=ff) for c in text) + spacing * (len(text) - 1), ff
    tw, f = width(size)
    while tw > img.width * 0.9:
        size -= 2
        tw, f = width(size)
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    x = (img.width - tw) / 2
    for c in text:
        ld.text((x, y), c, font=f, fill=glow + (255,))
        x += ld.textlength(c, font=f) + spacing
    blur = layer.filter(ImageFilter.GaussianBlur(size / 5))
    for _ in range(4):
        img.alpha_composite(blur)
    x = (img.width - tw) / 2
    d = ImageDraw.Draw(img)
    for c in text:
        d.text((x, y), c, font=f, fill="white", stroke_width=max(1, size // 30), stroke_fill=(10, 20, 40))
        x += d.textlength(c, font=f) + spacing
    return img


def blurred(img, w, h, r, b):
    return ImageEnhance.Brightness(cover(img, w, h).filter(ImageFilter.GaussianBlur(r))).enhance(b).convert("RGBA")


steel = panels["steel"][0]
# Portrait capsule: lightning backdrop, the steel Z, the name.
cap = blurred(banner, 600, 900, 22, 0.4)
z = steel.resize((600, round(steel.height * 600 / steel.width)), Image.LANCZOS).convert("RGBA")
zm = np.asarray(z, float)
lum = zm[..., :3].max(axis=2)
alpha = np.clip((lum - 18) * 4, 0, 255)                      # drop the dark background
z.putalpha(Image.fromarray(alpha.astype(np.uint8)))
cap.alpha_composite(z, (0, 170))
text_glow(cap, "ZONE", 120, 650)
text_glow(cap, "LAUNCHER", 82, 780, spacing=4)
cap.convert("RGB").save("assets/steam_capsule.png", optimize=True)

# Wide capsule: the whole banner with LAUNCHER under it.
wide = blurred(banner, 920, 430, 10, 0.45)
bw = banner.resize((920, round(banner.height * 920 / banner.width)), Image.LANCZOS).convert("RGBA")
wide.alpha_composite(bw, (0, 10))
text_glow(wide, "L A U N C H E R", 56, 336)
wide.convert("RGB").save("assets/steam_wide.png", optimize=True)

# Hero: the banner, softened so the logo stands out.
# (the lightning and hammer above the lettering, so the logo isn't on top of other words)
hero = ImageEnhance.Brightness(cover(banner.crop((0, 0, 1672, 250)), 1920, 620, 0.5)
                               .filter(ImageFilter.GaussianBlur(2))).enhance(0.8)
hero.save("assets/steam_hero.png", optimize=True)

# Logo: ZONELAUNCHER with a blue glow, on a clear background.
logo = Image.new("RGBA", (1400, 260), (0, 0, 0, 0))
text_glow(logo, "ZONELAUNCHER", 170, 30)
logo = logo.crop(logo.getbbox())
logo.save("assets/steam_logo.png", optimize=True)

# Windows icon for ZoneLauncher.exe
Image.open("assets/icon.png").save("assets/icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
                                                            (128, 128), (256, 256)])
