#!/usr/bin/env python3
"""ZoneLauncher: installs, updates and adds to Steam all of zonehammer's Xbox 360 recomps on Linux.

For each game it downloads that game's own tools/setup_linux.py (from the latest
release on GitHub) and runs it, exactly as you would by hand:

    python3 setup_linux.py --iso <your disc> --dir <folder>

so nothing in the game repos has to change. The list of games isn't fixed: every
public zonehammer/*-recomp repo with a tools/setup_linux.py shows up by itself.
"Add to Steam" then adds the game's launcher as a non-Steam game with Proton
forced, so it's ready in Game Mode.

Works on SteamOS (Steam Deck), Bazzite and other x86-64 distros. Needs git and
python3, which those come with.
"""
import json
import os
import queue
import re
import shutil
import signal
import struct
import subprocess
import sys
import threading
import time
import urllib.request
import zlib

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

APP = "ZoneLauncher"
VERSION = "1.0.1"
OWNER = "zonehammer"

GAMES = [
    {"id": "wet-recomp", "name": "WET Recompiled", "repo": "wet-recomp", "sub": "wet-recomp",
     "dir": "~/WET-Recomp", "exe": "WetLauncher.exe"},
    {"id": "conan-recomp", "name": "Conan Recompiled", "repo": "conan-recomp", "sub": "conan-recomp",
     "dir": "~/Conan-Recomp", "exe": "ConanLauncher.exe"},
    {"id": "fightnight-recomp", "name": "Fight Night Champion Recompiled", "repo": "fightnight-recomp", "sub": "fightnight-recomp",
     "dir": "~/FightNight-Recomp", "exe": "FightNightLauncher.exe"},
    {"id": "darksector-recomp", "name": "Dark Sector Recompiled", "repo": "darksector-recomp", "sub": "darksector-recomp",
     "dir": "~/DarkSector-Recomp", "exe": "DarkSectorLauncher.exe"},
]

CONFIG_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "zonelauncher")
CACHE_DIR = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "zonelauncher")
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
PROTON = "proton_experimental"


# ---------------------------------------------------------------- helpers

def child_env():
    """The environment for programs we start (git, python3, Steam): without the
    library paths of this bundled app, which would break them."""
    env = dict(os.environ)
    if "LD_LIBRARY_PATH_ORIG" in env:          # set by PyInstaller
        env["LD_LIBRARY_PATH"] = env.pop("LD_LIBRARY_PATH_ORIG")
    elif getattr(sys, "frozen", False):
        env.pop("LD_LIBRARY_PATH", None)
    for k in ("TCL_LIBRARY", "TK_LIBRARY", "PYTHONHOME", "PYTHONPATH"):
        env.pop(k, None)
    env["PYTHONUNBUFFERED"] = "1"
    return env


def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": APP + "/" + VERSION})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def latest_tag(repo):
    try:
        return json.loads(fetch(f"https://api.github.com/repos/{OWNER}/{repo}/releases/latest"))["tag_name"]
    except Exception:
        return None


def parse_setup_script(repo, text):
    """What ZoneLauncher needs to know about a recomp, read from its own setup_linux.py."""
    name = re.search(r"Set up and build (.+?) on Linux", text)
    folder = re.search(r'"--dir",\s*default=os\.path\.expanduser\("([^"]+)"\)', text)
    exe = re.search(r'"runtime",\s*"([^"]+\.exe)"', text)
    sub = re.search(r'repo\s*=\s*os\.path\.join\(root,\s*"([^"]+)"\)', text)
    if not (name and folder and exe):
        return None
    return {"id": repo, "name": name.group(1).strip(), "repo": repo, "sub": sub.group(1) if sub else repo,
            "dir": folder.group(1), "exe": exe.group(1)}


def discover_games():
    """Every zonehammer/*-recomp repo that has tools/setup_linux.py, oldest first, archived
    ones included. None if offline."""
    try:
        repos = json.loads(fetch(f"https://api.github.com/users/{OWNER}/repos?per_page=100&type=owner"))
    except Exception:
        return None
    # Archived ("read-only") repos are included: they still serve their files and releases.
    repos = [r for r in repos if r["name"].lower().endswith("-recomp") and not r.get("fork")]
    repos.sort(key=lambda r: r.get("created_at") or "")
    found = []
    for r in repos:
        branch = r.get("default_branch") or "main"
        try:
            text = fetch(f"https://raw.githubusercontent.com/{OWNER}/{r['name']}/{branch}/tools/setup_linux.py")
        except Exception:
            continue
        info = parse_setup_script(r["name"], text.decode("utf-8", "replace"))
        if info:
            found.append(info)
    return found


def load_config():
    try:
        with open(CONFIG_FILE) as f:
            return json.load(f)
    except Exception:
        return {}


def save_config(cfg):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = CONFIG_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=2)
    os.replace(tmp, CONFIG_FILE)


def open_path(target):
    try:
        subprocess.Popen(["xdg-open", target], env=child_env(), start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except FileNotFoundError:
        pass


# ---------------------------------------------------------------- Steam: binary VDF (shortcuts.vdf)

def bvdf_load(data):
    pos = 0

    def cstr():
        nonlocal pos
        end = data.index(b"\x00", pos)
        s = data[pos:end].decode("utf-8", "surrogateescape")
        pos = end + 1
        return s

    def node():
        nonlocal pos
        items = []
        while True:
            t = data[pos]
            pos += 1
            if t == 0x08:
                return items
            key = cstr()
            if t == 0x00:
                items.append([t, key, node()])
            elif t == 0x01:
                items.append([t, key, cstr()])
            elif t in (0x02, 0x03):
                items.append([t, key, data[pos:pos + 4]])
                pos += 4
            elif t in (0x07, 0x0A):
                items.append([t, key, data[pos:pos + 8]])
                pos += 8
            else:
                raise ValueError(f"unknown VDF type {t:#x} at {pos - 1}")

    root = node()
    return root


def bvdf_dump(items):
    out = bytearray()
    for t, key, val in items:
        out.append(t)
        out += key.encode("utf-8", "surrogateescape") + b"\x00"
        if t == 0x00:
            out += bvdf_dump(val)
        elif t == 0x01:
            out += val.encode("utf-8", "surrogateescape") + b"\x00"
        else:
            out += val
    out.append(0x08)
    return bytes(out)


def bget(items, key):
    for it in items:
        if it[1].lower() == key.lower():
            return it
    return None


# ---------------------------------------------------------------- Steam: text VDF (config.vdf)

_TOKEN = re.compile(r'\s*(?://[^\n]*\n\s*)*(?:"((?:[^"\\]|\\.)*)"|(\{)|(\})|([^\s{}"]+))', re.S)


def _unesc(s):
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), s)


def _esc(s):
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")


def tvdf_load(text):
    pos = 0

    def tok():
        nonlocal pos
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            return None
        pos = m.end()
        if m.group(2):
            return ("{",)
        if m.group(3):
            return ("}",)
        return ("s", _unesc(m.group(1)) if m.group(1) is not None else m.group(4))

    def node(top):
        items = []
        while True:
            t = tok()
            if t is None:
                if top:
                    return items
                raise ValueError("config.vdf ended early")
            if t[0] == "}":
                if top:
                    raise ValueError("unexpected } in config.vdf")
                return items
            if t[0] != "s":
                raise ValueError("unexpected { in config.vdf")
            key = t[1]
            v = tok()
            if v is None:
                raise ValueError("config.vdf ended early")
            if v[0] == "{":
                items.append([key, node(False)])
            elif v[0] == "s":
                items.append([key, v[1]])
            else:
                raise ValueError("unexpected } in config.vdf")

    return node(True)


def tvdf_dump(items, depth=0):
    lines = []
    ind = "\t" * depth
    for key, val in items:
        if isinstance(val, list):
            lines.append(f'{ind}"{_esc(key)}"')
            lines.append(ind + "{")
            body = tvdf_dump(val, depth + 1)
            if body:
                lines.append(body)
            lines.append(ind + "}")
        else:
            lines.append(f'{ind}"{_esc(key)}"\t\t"{_esc(val)}"')
    return "\n".join(lines)


def tchild(items, key, create=True):
    for it in items:
        if it[0].lower() == key.lower() and isinstance(it[1], list):
            return it[1]
    if not create:
        return None
    new = []
    items.append([key, new])
    return new


# ---------------------------------------------------------------- Steam integration

def steam_roots():
    cands = [
        "~/.steam/steam", "~/.local/share/Steam", "~/.steam/root",
        "~/.var/app/com.valvesoftware.Steam/.local/share/Steam",
        "~/.var/app/com.valvesoftware.Steam/data/Steam",
    ]
    seen, roots = set(), []
    for c in cands:
        p = os.path.expanduser(c)
        if os.path.isdir(os.path.join(p, "userdata")):
            rp = os.path.realpath(p)
            if rp not in seen:
                seen.add(rp)
                roots.append(rp)
    return roots


def is_flatpak_root(root):
    return "/.var/app/com.valvesoftware.Steam/" in root + "/"


def steam_running():
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/comm") as f:
                if f.read().strip() in ("steam", "steamwebhelper"):
                    return True
        except OSError:
            pass
    return False


def steam_command(root):
    if is_flatpak_root(root) and shutil.which("flatpak"):
        return ["flatpak", "run", "com.valvesoftware.Steam"]
    return [shutil.which("steam") or "steam"]


def shortcut_appid(exe_quoted, name):
    return (zlib.crc32((exe_quoted + name).encode("utf-8")) & 0xFFFFFFFF) | 0x80000000


def shortcut_ids(name, launcher):
    exe_q = f'"{launcher}"'
    appid = shortcut_appid(exe_q, name)
    return exe_q, appid, (appid << 32) | 0x02000000


def steam_users(root):
    ud = os.path.join(root, "userdata")
    return [os.path.join(ud, u) for u in sorted(os.listdir(ud)) if u.isdigit() and u != "0"]


def find_shortcut(root, launcher):
    """The appid of an existing shortcut to this launcher, or None."""
    for user in steam_users(root):
        path = os.path.join(user, "config", "shortcuts.vdf")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "rb") as f:
                items = bvdf_load(f.read())
        except Exception:
            continue
        sc = bget(items, "shortcuts")
        for _, _, entry in (sc[2] if sc else []):
            exe = bget(entry, "Exe") or bget(entry, "exe")
            if exe and exe[2].strip('"') == launcher:
                aid = bget(entry, "appid")
                if aid:
                    return struct.unpack("<I", aid[2])[0]
    return None


def add_to_steam(root, name, launcher, art=None, proton=True):
    """Add (or update) the shortcut for every Steam user, with its artwork, and force
    Proton (or, for a Linux program, make sure it isn't forced). Steam must be closed."""
    art = art or {}
    exe_q, appid, _ = shortcut_ids(name, launcher)
    start_q = f'"{os.path.dirname(launcher)}"'
    users = steam_users(root)
    if not users:
        raise RuntimeError("No Steam user found. Sign in to Steam once, then try again.")
    for user in users:
        cfg = os.path.join(user, "config")
        os.makedirs(cfg, exist_ok=True)
        path = os.path.join(cfg, "shortcuts.vdf")
        if os.path.isfile(path):
            with open(path, "rb") as f:
                raw = f.read()
            items = bvdf_load(raw)
            shutil.copy2(path, path + ".zonelauncher.bak")
        else:
            items = []
        sc = bget(items, "shortcuts")
        if not sc:
            sc = [0x00, "shortcuts", []]
            items.append(sc)
        entries = sc[2]
        entry = None
        for it in entries:
            e = bget(it[2], "Exe") or bget(it[2], "exe")
            if e and e[2].strip('"') == launcher:
                entry = it[2]
                break
        if entry is None:
            idx = max([int(it[1]) for it in entries if it[1].isdigit()] + [-1]) + 1
            entry = []
            entries.append([0x00, str(idx), entry])

        def put(t, key, val):
            it = bget(entry, key)
            if it:
                it[0], it[2] = t, val
            else:
                entry.append([t, key, val])

        u32 = lambda v: struct.pack("<I", v & 0xFFFFFFFF)
        put(0x02, "appid", u32(appid))
        put(0x01, "AppName", name)
        put(0x01, "Exe", exe_q)
        put(0x01, "StartDir", start_q)
        icon = install_grid_art(user, appid, art)
        put(0x01, "icon", icon or "")
        if not bget(entry, "ShortcutPath"):
            put(0x01, "ShortcutPath", "")
        if not bget(entry, "LaunchOptions"):
            put(0x01, "LaunchOptions", "")
        for key, default in (("IsHidden", 0), ("AllowDesktopConfig", 1), ("AllowOverlay", 1),
                             ("OpenVR", 0), ("Devkit", 0), ("DevkitOverrideAppID", 0), ("LastPlayTime", 0)):
            if not bget(entry, key):
                put(0x02, key, u32(default))
        if not bget(entry, "DevkitGameID"):
            put(0x01, "DevkitGameID", "")
        if not bget(entry, "FlatpakAppID"):
            put(0x01, "FlatpakAppID", "")
        if not bget(entry, "tags"):
            put(0x00, "tags", [])
        tmp = path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(bvdf_dump(items))
        os.replace(tmp, path)

    # Force Proton for it (Properties > Compatibility); a Linux program gets none.
    cpath = os.path.join(root, "config", "config.vdf")
    if os.path.isfile(cpath):
        with open(cpath, encoding="utf-8", errors="surrogateescape") as f:
            conf = tvdf_load(f.read())
        shutil.copy2(cpath, cpath + ".zonelauncher.bak")
    else:
        os.makedirs(os.path.dirname(cpath), exist_ok=True)
        conf = []
    store = tchild(conf, "InstallConfigStore")
    steam = tchild(tchild(tchild(store, "Software"), "Valve"), "Steam")
    mapping = tchild(steam, "CompatToolMapping")
    mapping[:] = [it for it in mapping if it[0] != str(appid)]
    if proton:
        mapping.append([str(appid), [["name", PROTON], ["config", ""], ["priority", "250"]]])
    tmp = cpath + ".tmp"
    with open(tmp, "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write(tvdf_dump(conf) + "\n")
    os.replace(tmp, cpath)
    return appid


# ---------------------------------------------------------------- Steam artwork

# Steam's custom artwork, in userdata/<user>/config/grid: file name suffix -> size
GRID = {"capsule": ("p", (600, 900)), "wide": ("", (920, 430)), "hero": ("_hero", (1920, 620)),
        "logo": ("_logo", None), "icon": ("_icon", (256, 256))}


def install_grid_art(user, appid, art):
    """Copy the artwork into Steam; returns the icon's path for the shortcut."""
    if not art:
        return None
    grid = os.path.join(user, "config", "grid")
    os.makedirs(grid, exist_ok=True)
    icon = None
    for kind, (suffix, _) in GRID.items():
        src = art.get(kind)
        if not src or not os.path.isfile(src):
            continue
        for ext in (".png", ".jpg"):          # a stale file of the other type would win
            try:
                os.remove(os.path.join(grid, f"{appid}{suffix}{ext}"))
            except OSError:
                pass
        dst = os.path.join(grid, f"{appid}{suffix}.png")
        shutil.copyfile(src, dst)
        if kind == "icon":
            icon = dst
    return icon


def make_steam_art(out_dir, title, banner=None, icon=None, ready=None, label_on_art=False):
    """Makes the five Steam images for a game in out_dir and returns {kind: path}.

    ready:  finished images the repo provides (art/steam/<kind>.png), used as they are.
    banner: the picture the rest are made from (a repo's docs/banner.jpg, or the
            ZoneHammer artwork). label_on_art writes the title on the capsules too,
            for a banner that doesn't have the game's name on it.
    """
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

    os.makedirs(out_dir, exist_ok=True)
    ready = ready or {}
    out = {}

    def font(size):
        for name in (asset("Inter-Black.otf"), "DejaVuSans-Bold.ttf", "NotoSans-Bold.ttf"):
            try:
                return ImageFont.truetype(name, size)
            except OSError:
                pass
        try:
            return ImageFont.load_default(size)
        except TypeError:
            return ImageFont.load_default()

    def cover(img, w, h, fx=0.5, fy=0.5):
        sc = max(w / img.width, h / img.height)
        im = img.resize((max(w, round(img.width * sc)), max(h, round(img.height * sc))), Image.LANCZOS)
        x, y = int((im.width - w) * fx), int((im.height - h) * fy)
        return im.crop((x, y, x + w, y + h))

    def backdrop(img, w, h):
        bg = cover(img, w, h).filter(ImageFilter.GaussianBlur(max(w, h) / 40))
        return ImageEnhance.Brightness(bg).enhance(0.45)

    def feather(im, px):
        m = Image.new("L", im.size, 255)
        d = ImageDraw.Draw(m)
        for i in range(px):
            a = int(255 * (i + 1) / px)
            d.rectangle((i, i, im.width - 1 - i, im.height - 1 - i), outline=a)
        return m

    def fit_in(bg, img, w, h, anchor="center"):
        sc = min(w / img.width, h / img.height)
        im = img.resize((round(img.width * sc), round(img.height * sc)), Image.LANCZOS)
        x = (w - im.width) // 2 if anchor == "center" else w - im.width
        y = (h - im.height) // 2
        bg.paste(im, (x, y), feather(im, max(8, min(im.size) // 25)))
        return bg

    def label(img, text, size, y_frac):
        d = ImageDraw.Draw(img)
        f = font(size)
        while d.textlength(text, font=f) > img.width * 0.9 and size > 12:
            size -= 2
            f = font(size)
        tw = d.textlength(text, font=f)
        d.text(((img.width - tw) / 2, img.height * y_frac), text, font=f, fill="white",
               stroke_width=max(2, size // 12), stroke_fill="black")
        return img

    def capsule(img, title):
        """Portrait box art: the banner's middle, darkened at the bottom, with the title."""
        im = cover(img, 600, 900, fx=0.6).convert("RGBA")
        shade = Image.new("L", (1, 900))
        for y in range(900):
            shade.putpixel((0, y), int(235 * max(0.0, (y - 480) / 420) ** 1.2))
        im.alpha_composite(Image.merge("RGBA", [Image.new("L", (600, 900), 0)] * 3 + [shade.resize((600, 900))]))
        words = title.split()
        lines = [title]
        if len(title) > 10 and len(words) > 1:      # two lines, as even as possible
            best = min(range(1, len(words)), key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))))
            lines = [" ".join(words[:best]), " ".join(words[best:])]
        d = ImageDraw.Draw(im)
        size = 110
        while size > 20 and max(d.textlength(l, font=font(size)) for l in lines) > 540:
            size -= 2
        f, sub = font(size), font(30)
        y = 900 - 70 - len(lines) * size * 1.08
        for l in lines:
            d.text(((600 - d.textlength(l, font=f)) / 2, y), l, font=f, fill="white",
                   stroke_width=max(2, size // 20), stroke_fill="black")
            y += size * 1.08
        d.text(((600 - d.textlength("RECOMPILED", font=sub)) / 2, y + 8), "RECOMPILED", font=sub,
               fill=(225, 225, 230), stroke_width=2, stroke_fill="black")
        return im.convert("RGB")

    short = re.sub(r"\s+Recompiled$", "", title).upper()
    src = Image.open(banner).convert("RGB") if banner and os.path.isfile(banner) else None

    for kind, (_, size) in GRID.items():
        path = os.path.join(out_dir, kind + ".png")
        if ready.get(kind) and os.path.isfile(ready[kind]):
            shutil.copyfile(ready[kind], path)
            out[kind] = path
            continue
        if kind == "logo":
            # The title, white with a dark edge, on a clear background.
            f = font(120)
            d = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
            w = int(d.textlength(short, font=f)) + 40
            sub = font(44)
            w = max(w, int(d.textlength("RECOMPILED", font=sub)) + 40)
            im = Image.new("RGBA", (w, 230), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            d.text((20, 10), short, font=f, fill="white", stroke_width=8, stroke_fill=(0, 0, 0, 200))
            d.text((24, 160), "RECOMPILED", font=sub, fill=(220, 220, 225), stroke_width=4,
                   stroke_fill=(0, 0, 0, 200))
            im.crop(im.getbbox() or (0, 0, 1, 1)).save(path)
            out[kind] = path
            continue
        if kind == "icon":
            ic = None
            if icon and os.path.isfile(icon):
                try:
                    ic = Image.open(icon)
                    if getattr(ic, "ico", None):          # the biggest picture in an .ico
                        ic = ic.ico.getimage(max(ic.ico.sizes()))
                    ic = ic.convert("RGBA")
                except Exception:
                    ic = None
            if ic is None and src is not None:
                ic = cover(src, 256, 256).convert("RGBA")
            if ic is None:
                continue
            cover(ic, 256, 256).save(path)
            out[kind] = path
            continue
        if src is None:
            continue
        w, h = size
        if kind == "hero":
            im = fit_in(backdrop(src, w, h), src, w, h, anchor="right")
        elif kind == "capsule":
            im = capsule(src, short)
        else:
            im = fit_in(backdrop(src, w, h), src, w, h)
            if label_on_art:
                label(im, short, 56, 0.80)
        im.save(path, optimize=True)
        out[kind] = path
    return out


def game_art(game):
    """Steam artwork for an installed game, made from what's in its own repo."""
    repo = game.repo_dir
    ready = {k: os.path.join(repo, "art", "steam", k + ".png") for k in GRID}
    banner = next((p for p in (os.path.join(repo, "docs", n) for n in ("banner.png", "banner.jpg"))
                   if os.path.isfile(p)), None)
    label_it = banner is None
    if banner is None:
        banner = asset("zonehammer_banner.png")
        if not os.path.isfile(ready["hero"]):
            ready["hero"] = asset("steam_hero.png")
    return make_steam_art(os.path.join(CACHE_DIR, "art", game.info["repo"]), game.info["name"],
                          banner=banner, icon=os.path.join(repo, "launcher", "game.ico"),
                          ready=ready, label_on_art=label_it)


def launcher_art():
    """ZoneLauncher's own Steam artwork."""
    return make_steam_art(os.path.join(CACHE_DIR, "art", "zonelauncher"), "ZoneLauncher",
                          banner=asset("zonehammer_banner.png"), icon=asset("icon.png"),
                          ready={k: asset(f"steam_{k}.png") for k in GRID})


def in_game_mode():
    env = os.environ
    return (env.get("XDG_CURRENT_DESKTOP", "").lower() == "gamescope" or "GAMESCOPE_WAYLAND_DISPLAY" in env
            or env.get("SteamGamepadUI") == "1")


# ---------------------------------------------------------------- the window

THEMES = {
    # name: header image, accent, accent hover, text on accent, card border, glow text
    "Lightning": dict(img="header_lightning.png", accent="#1f8fff", hover="#4aa8ff", on="#ffffff",
                      border="#1d4f86", hi="#8fd3ff"),
    "Rage": dict(img="header_rage.png", accent="#d91f26", hover="#f0373e", on="#ffffff",
                 border="#6b1418", hi="#ff6b6f"),
    "Steel": dict(img="header_steel.png", accent="#c9ced8", hover="#e4e8ef", on="#111318",
                  border="#4a505c", hi="#e8ebf0"),
    "Inferno": dict(img="header_inferno.png", accent="#ff6a13", hover="#ff8a3d", on="#1a0a00",
                    border="#7a3510", hi="#ffb36b"),
}
BG, CARD, FG, DIM, OK, WARN = "#08090d", "#12141a", "#eceef2", "#8b919c", "#4fd27a", "#ffc24a"


def asset(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "assets", name)


def pick_family(root):
    from tkinter import font as tkfont
    have = set(tkfont.families(root))
    for f in ("Inter", "Noto Sans", "Cantarell", "Ubuntu", "DejaVu Sans", "Liberation Sans"):
        if f in have:
            return f
    return tkfont.nametofont("TkDefaultFont", root).actual("family")


class Game:
    def __init__(self, info, folder):
        self.info = info
        self.folder = folder
        self.latest = None

    @property
    def repo_dir(self):
        return os.path.join(self.folder, self.info.get("sub", self.info["repo"]))

    @property
    def launcher(self):
        return os.path.join(self.repo_dir, "build", "windows", "runtime", self.info["exe"])

    @property
    def icon(self):
        return os.path.join(self.repo_dir, "launcher", "game.ico")

    def installed(self):
        return os.path.isfile(self.launcher)

    def has_disc(self):
        return os.path.isfile(os.path.join(self.repo_dir, "game", "extracted", "default.xex"))

    def version(self):
        try:
            with open(os.path.join(self.repo_dir, "VERSION")) as f:
                return f.read().strip()
        except OSError:
            return None


class App:
    def __init__(self, root):
        self.root = root
        self.cfg = load_config()
        dirs = self.cfg.get("dirs", {})
        self.games = self.make_games(self.cfg.get("games") or GAMES)
        self.proc = None
        self.busy = False
        self.q = queue.Queue()
        self.logfile = None
        self.widgets = {}
        self.images = {}

        root.title(APP)
        root.configure(bg=BG)
        root.geometry("1000x760")
        root.minsize(900, 640)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        try:
            self.images["icon"] = tk.PhotoImage(file=asset("icon.png"))
            root.iconphoto(True, self.images["icon"])
        except tk.TclError:
            pass

        fam = pick_family(root)
        self.f_title = (fam, 13, "bold")
        self.f_body = (fam, 10)
        self.f_small = (fam, 9)
        self.f_state = (fam, 9, "bold")
        self.f_btn = (fam, 10, "bold")
        self.st = ttk.Style(root)
        self.st.theme_use("clam")

        # Header artwork
        self.header = tk.Label(root, bg=BG, bd=0, highlightthickness=0)
        self.header.pack(fill="x")

        # Toolbar: tagline + theme picker
        bar = ttk.Frame(root, style="Bg.TFrame")
        bar.pack(fill="x", padx=20, pady=(6, 4))
        self.tagline = ttk.Label(bar, text="XBOX 360 RECOMPS  ·  LINUX  ·  STEAM DECK  ·  BAZZITE",
                                 style="Tag.TLabel")
        self.tagline.pack(side="left")
        self.theme_var = tk.StringVar(value=self.cfg.get("theme", "Lightning"))
        if self.theme_var.get() not in THEMES:
            self.theme_var.set("Lightning")
        mb = ttk.Menubutton(bar, textvariable=self.theme_var, style="Theme.TMenubutton")
        menu = tk.Menu(mb, tearoff=0, bg=CARD, fg=FG, activebackground="#2a2e38", activeforeground=FG, bd=0)
        for name in THEMES:
            menu.add_radiobutton(label=name, variable=self.theme_var, value=name,
                                 command=lambda: self.apply_theme(self.theme_var.get()))
        mb["menu"] = menu
        mb.pack(side="right")
        ttk.Label(bar, text="THEME", style="Dim.TLabel").pack(side="right", padx=(0, 8))
        self.self_btn = ttk.Button(bar, text="ADD ZONELAUNCHER TO STEAM", style="Ghost.TButton",
                                   command=self.steam_self)
        if getattr(sys, "frozen", False):
            self.self_btn.pack(side="right", padx=(0, 18))

        # Game cards, two per row; scrolls once there are more than three rows
        holder = ttk.Frame(root, style="Bg.TFrame")
        holder.pack(fill="x", padx=14)
        self.canvas = tk.Canvas(holder, bg=BG, highlightthickness=0, bd=0, height=10)
        self.card_sb = ttk.Scrollbar(holder, command=self.canvas.yview, style="Z.Vertical.TScrollbar")
        self.canvas.configure(yscrollcommand=self.card_sb.set)
        self.canvas.pack(side="left", fill="x", expand=True)
        self.grid = ttk.Frame(self.canvas, style="Bg.TFrame")
        self.grid_win = self.canvas.create_window(0, 0, window=self.grid, anchor="nw")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.grid_win, width=e.width))
        self.grid.bind("<Configure>", lambda e: self.fit_cards())
        for seq, d in (("<Button-4>", -1), ("<Button-5>", 1)):
            self.canvas.bind_all(seq, lambda e, d=d: self.scroll_cards(e, d))
        self.canvas.bind_all("<MouseWheel>", lambda e: self.scroll_cards(e, -1 if e.delta > 0 else 1))
        self.build_cards()

        # Status, progress and log
        bottom = ttk.Frame(root, style="Bg.TFrame")
        bottom.pack(fill="both", expand=True, padx=20, pady=(8, 16))
        bar2 = ttk.Frame(bottom, style="Bg.TFrame")
        bar2.pack(fill="x")
        self.status = ttk.Label(bar2, text="Ready.", style="Status.TLabel")
        self.status.pack(side="left")
        self.cancel_btn = ttk.Button(bar2, text="CANCEL", command=self.cancel, state="disabled", style="Ghost.TButton")
        self.cancel_btn.pack(side="right")
        self.progress = ttk.Progressbar(bottom, mode="indeterminate", style="Z.Horizontal.TProgressbar")
        self.progress.pack(fill="x", pady=6)
        self.progress.configure(mode="determinate", value=0)
        self.logframe = tk.Frame(bottom, bg=BG, highlightthickness=1)
        self.logframe.pack(fill="both", expand=True)
        self.log = tk.Text(self.logframe, bg="#05060a", fg="#b8bec8", insertbackground=FG, relief="flat", bd=8,
                           font=("monospace", 9), wrap="char", height=6, state="disabled",
                           highlightthickness=0)
        sb = ttk.Scrollbar(self.logframe, command=self.log.yview, style="Z.Vertical.TScrollbar")
        self.log.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.log.pack(side="left", fill="both", expand=True)

        self.apply_theme(self.theme_var.get(), save=False)
        threading.Thread(target=self.check_latest, daemon=True).start()
        self.root.after(100, self.pump)

    # -- look

    def apply_theme(self, name, save=True):
        t = THEMES[name]
        self.theme = t
        st = self.st
        st.configure(".", background=BG, foreground=FG, fieldbackground=CARD, font=self.f_body,
                     bordercolor=t["border"], lightcolor=CARD, darkcolor=CARD, troughcolor=CARD)
        st.configure("Bg.TFrame", background=BG)
        st.configure("Card.TFrame", background=CARD, bordercolor=t["border"], relief="solid", borderwidth=1)
        st.configure("Inner.TFrame", background=CARD)
        st.configure("Title.TLabel", background=CARD, foreground=FG, font=self.f_title)
        st.configure("Dim.TLabel", background=BG, foreground=DIM, font=self.f_small)
        st.configure("CardDim.TLabel", background=CARD, foreground=DIM, font=self.f_small)
        st.configure("Link.TLabel", background=CARD, foreground=t["hi"], font=self.f_small)
        st.configure("Tag.TLabel", background=BG, foreground=t["hi"], font=self.f_state)
        st.configure("Status.TLabel", background=BG, foreground=FG, font=self.f_body)
        st.configure("Ok.TLabel", background=CARD, foreground=OK, font=self.f_state)
        st.configure("Warn.TLabel", background=CARD, foreground=WARN, font=self.f_state)
        st.configure("Off.TLabel", background=CARD, foreground=DIM, font=self.f_state)
        st.configure("Accent.TButton", background=t["accent"], foreground=t["on"], font=self.f_btn,
                     borderwidth=0, focusthickness=0, padding=(16, 7))
        st.map("Accent.TButton", background=[("disabled", "#23262e"), ("active", t["hover"])],
               foreground=[("disabled", "#5b606b")])
        st.configure("TButton", background="#1d2028", foreground=FG, font=self.f_btn, borderwidth=1,
                     bordercolor=t["border"], focusthickness=0, padding=(14, 7))
        st.map("TButton", background=[("disabled", "#15171d"), ("active", "#2a2e38")],
               foreground=[("disabled", "#4f545e")], bordercolor=[("disabled", "#23262e")])
        st.configure("Ghost.TButton", background=BG, foreground=DIM, font=self.f_small, borderwidth=1,
                     bordercolor="#23262e", padding=(12, 4))
        st.map("Ghost.TButton", background=[("active", "#1d2028")], foreground=[("disabled", "#3d414a")])
        st.configure("Theme.TMenubutton", background="#1d2028", foreground=t["hi"], font=self.f_state,
                     borderwidth=1, bordercolor=t["border"], arrowcolor=t["hi"], padding=(10, 3))
        st.map("Theme.TMenubutton", background=[("active", "#2a2e38")])
        st.configure("Z.Horizontal.TProgressbar", background=t["accent"], troughcolor=CARD,
                     bordercolor=BG, lightcolor=t["hover"], darkcolor=t["accent"], thickness=6)
        st.configure("Z.Vertical.TScrollbar", background="#1d2028", troughcolor="#05060a",
                     bordercolor="#05060a", arrowcolor=DIM, lightcolor="#1d2028", darkcolor="#1d2028",
                     gripcount=0)
        st.map("Z.Vertical.TScrollbar", background=[("active", "#2a2e38"), ("!active", "#1d2028")])
        self.logframe.configure(highlightbackground=t["border"], highlightcolor=t["border"])
        try:
            self.images["header"] = tk.PhotoImage(file=asset(t["img"]))
            self.header.configure(image=self.images["header"], height=230)
        except tk.TclError:
            self.header.configure(text=APP.upper(), fg=t["hi"], font=(self.f_title[0], 28, "bold"), height=2)
        if save:
            self.cfg["theme"] = name
            save_config(self.cfg)

    # -- cards

    def make_games(self, infos):
        dirs = self.cfg.get("dirs", {})
        return [Game(g, os.path.expanduser(dirs.get(g["id"], g["dir"]))) for g in infos]

    def build_cards(self):
        for w in self.grid.winfo_children():
            w.destroy()
        self.widgets = {}
        self.grid.columnconfigure(0, weight=1, uniform="c")
        self.grid.columnconfigure(1, weight=1, uniform="c")
        for i, g in enumerate(self.games):
            self.make_card(self.grid, g, i // 2, i % 2)
        self.refresh()

    def fit_cards(self):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        rows = (len(self.games) + 1) // 2
        row_h = self.grid.winfo_reqheight() / max(rows, 1)
        self.canvas.configure(height=int(row_h * min(rows, 2) + (row_h * 0.35 if rows > 2 else 0)))
        if rows > 2:
            self.card_sb.pack(side="right", fill="y")
        else:
            self.card_sb.pack_forget()
            self.canvas.yview_moveto(0)

    def scroll_cards(self, event, d):
        if (len(self.games) + 1) // 2 > 2 and str(event.widget).startswith(str(self.canvas)):
            self.canvas.yview_scroll(d, "units")

    def make_card(self, parent, g, row, col):
        f = ttk.Frame(parent, style="Card.TFrame", padding=(16, 12))
        f.grid(row=row, column=col, sticky="nsew", padx=6, pady=6)
        top = ttk.Frame(f, style="Inner.TFrame")
        top.pack(fill="x")
        ttk.Label(top, text=g.info["name"].replace(" Recompiled", "").upper(), style="Title.TLabel").pack(side="left")
        state = ttk.Label(top, text="", style="Off.TLabel")
        state.pack(side="right")
        mid = ttk.Frame(f, style="Inner.TFrame")
        mid.pack(fill="x", pady=(3, 10))
        folder = ttk.Label(mid, text="", style="CardDim.TLabel")
        folder.pack(side="left")
        change = ttk.Label(mid, text="change", style="Link.TLabel", cursor="hand2")
        change.pack(side="right")
        change.bind("<Button-1>", lambda e: self.change_folder(g))
        opn = ttk.Label(mid, text="open", style="Link.TLabel", cursor="hand2")
        opn.pack(side="right", padx=10)
        opn.bind("<Button-1>", lambda e: os.path.isdir(g.folder) and open_path(g.folder))
        btns = ttk.Frame(f, style="Inner.TFrame")
        btns.pack(fill="x")
        main = ttk.Button(btns, text="INSTALL", style="Accent.TButton", command=lambda: self.install(g))
        main.pack(side="left")
        steam = ttk.Button(btns, text="ADD TO STEAM", command=lambda: self.steam(g))
        steam.pack(side="left", padx=8)
        play = ttk.Button(btns, text="PLAY", command=lambda: self.play(g))
        play.pack(side="right")
        self.widgets[g.info["id"]] = dict(state=state, folder=folder, main=main, steam=steam, play=play)

    def refresh(self):
        roots = steam_roots()
        if hasattr(self, "self_btn"):
            mine = roots and find_shortcut(roots[0], os.path.abspath(sys.executable)) is not None
            self.self_btn.configure(text="ZONELAUNCHER IN STEAM" if mine else "ADD ZONELAUNCHER TO STEAM",
                                    state="disabled" if self.busy or not roots else "normal")
        for g in self.games:
            w = self.widgets[g.info["id"]]
            w["folder"].configure(text=g.folder.replace(os.path.expanduser("~"), "~", 1))
            inst = g.installed()
            ver = g.version()
            latest = (g.latest or "").lstrip("v")
            if inst:
                newer = latest and ver and latest != ver
                w["state"].configure(text=(f"v{ver}  →  v{latest} OUT" if newer else
                                           f"INSTALLED  v{ver}" if ver else "INSTALLED"),
                                     style="Warn.TLabel" if newer else "Ok.TLabel")
                w["main"].configure(text=f"UPDATE TO v{latest}" if newer else "UPDATE")
            else:
                w["state"].configure(text="NOT INSTALLED" + (f"  ·  v{latest}" if latest else ""), style="Off.TLabel")
                w["main"].configure(text="INSTALL")
            in_steam = inst and roots and find_shortcut(roots[0], g.launcher) is not None
            w["steam"].configure(text="IN STEAM" if in_steam else "ADD TO STEAM")
            w["main"].configure(state="disabled" if self.busy else "normal")
            w["steam"].configure(state="normal" if inst and not self.busy and roots else "disabled")
            w["play"].configure(state="normal" if in_steam and not self.busy else "disabled")

    def check_latest(self):
        found = discover_games()
        if found:
            self.q.put(("games", found))
            time.sleep(0.3)
        for g in list(self.games):
            g.latest = latest_tag(g.info["repo"])
        self.q.put(("refresh", None))

    def set_games(self, found):
        if [g["id"] for g in found] == [g.info["id"] for g in self.games] and self.cfg.get("games") == found:
            return
        self.cfg["games"] = found
        save_config(self.cfg)
        if self.busy:          # don't pull the cards out from under a running install
            return
        old = {g.info["id"]: g for g in self.games}
        self.games = self.make_games(found)
        for g in self.games:
            if g.info["id"] in old:
                g.latest = old[g.info["id"]].latest
        new = [g.info["name"] for g in self.games if g.info["id"] not in old]
        self.build_cards()
        if new and old:
            self.set_status("New: " + ", ".join(new))

    def change_folder(self, g):
        if self.busy:
            return
        start = g.folder if os.path.isdir(g.folder) else os.path.expanduser("~")
        d = filedialog.askdirectory(title=f"Folder for {g.info['name']}", initialdir=start, mustexist=False)
        if not d:
            return
        # Picking the game's own folder (or the repo inside it) means "it's here".
        if os.path.basename(d.rstrip("/")) == g.info["repo"]:
            d = os.path.dirname(d.rstrip("/"))
        g.folder = d
        self.cfg.setdefault("dirs", {})[g.info["id"]] = d
        save_config(self.cfg)
        self.refresh()

    # -- install / update

    def install(self, g):
        if self.busy:
            return
        py = shutil.which("python3", path=child_env().get("PATH"))
        if not py:
            messagebox.showerror(APP, "python3 isn't installed. It comes with SteamOS and Bazzite; "
                                      "elsewhere install it with your package manager.")
            return
        if not shutil.which("git", path=child_env().get("PATH")):
            messagebox.showerror(APP, "git isn't installed. It comes with SteamOS and Bazzite; "
                                      "elsewhere install it with your package manager.")
            return
        iso = None
        if not g.has_disc():
            iso = filedialog.askopenfilename(
                title=f"Your {g.info['name'].replace(' Recompiled', '')} disc image",
                initialdir=os.path.expanduser("~"),
                filetypes=[("Xbox 360 disc images", "*.iso *.ISO"), ("All files", "*")])
            if not iso:
                return
        os.makedirs(g.folder, exist_ok=True)
        free = shutil.disk_usage(g.folder).free >> 30
        if not g.installed() and free < 14 and not messagebox.askyesno(
                APP, f"Only {free} GB is free in {g.folder}; the first build needs about 14 GB.\n\nContinue anyway?"):
            return
        self.start_job(g, py, iso)

    def start_job(self, g, py, iso):
        self.busy = True
        self.refresh()
        self.cancel_btn.configure(state="normal")
        self.progress.configure(mode="indeterminate")
        self.progress.start(12)
        self.clear_log()
        os.makedirs(os.path.join(CACHE_DIR, "logs"), exist_ok=True)
        self.logfile = open(os.path.join(CACHE_DIR, "logs", f"{g.info['repo']}-{time.strftime('%Y%m%d-%H%M%S')}.log"),
                            "w", encoding="utf-8", errors="replace")
        self.set_status(f"{g.info['name']}: getting the setup script...")
        threading.Thread(target=self.job, args=(g, py, iso), daemon=True).start()

    def job(self, g, py, iso):
        rc = 1
        try:
            repo = g.info["repo"]
            tag = g.latest or latest_tag(repo)
            script = None
            for ref in ([tag] if tag else []) + ["main"]:
                try:
                    script = fetch(f"https://raw.githubusercontent.com/{OWNER}/{repo}/{ref}/tools/setup_linux.py")
                    self.q.put(("out", f"==> setup_linux.py from {repo} ({ref})\n"))
                    break
                except Exception as e:
                    self.q.put(("out", f"   couldn't get setup_linux.py at {ref}: {e}\n"))
            if script is None:
                raise RuntimeError("Couldn't download the setup script from GitHub. Check your internet connection.")
            sdir = os.path.join(CACHE_DIR, repo)
            os.makedirs(sdir, exist_ok=True)
            spath = os.path.join(sdir, "setup_linux.py")
            with open(spath, "wb") as f:
                f.write(script)
            cmd = [py, spath, "--dir", g.folder]
            if iso:
                cmd += ["--iso", iso]
            self.q.put(("status", f"{g.info['name']}: installing (the first build takes a while)..."))
            self.q.put(("out", "   $ " + " ".join(cmd) + "\n"))
            self.proc = subprocess.Popen(cmd, cwd=g.folder, env=child_env(), stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
            fd = self.proc.stdout.fileno()
            while True:
                chunk = os.read(fd, 4096)
                if not chunk:
                    break
                self.q.put(("out", chunk.decode("utf-8", "replace")))
            rc = self.proc.wait()
        except Exception as e:
            self.q.put(("out", f"\n{e}\n"))
        finally:
            self.proc = None
            self.q.put(("done", (g, rc)))

    def cancel(self):
        p = self.proc
        if p and p.poll() is None and messagebox.askyesno(APP, "Stop the install?"):
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except OSError:
                pass

    def finished(self, g, rc):
        self.busy = False
        self.progress.stop()
        self.progress.configure(mode="determinate", value=0)
        self.cancel_btn.configure(state="disabled")
        if self.logfile:
            self.logfile.close()
            self.logfile = None
        self.refresh()
        if rc == 0 and g.installed():
            self.set_status(f"{g.info['name']} is ready.")
            roots = steam_roots()
            if roots and find_shortcut(roots[0], g.launcher) is None:
                if messagebox.askyesno(APP, f"{g.info['name']} is installed.\n\nAdd it to Steam now "
                                            f"(with Proton set), so you can play it from Game Mode?"):
                    self.steam(g)
            else:
                messagebox.showinfo(APP, f"{g.info['name']} is up to date.")
        elif rc in (-signal.SIGTERM, 128 + signal.SIGTERM):
            self.set_status("Stopped.")
        else:
            self.set_status(f"{g.info['name']}: the install failed; the log above says why.")
            messagebox.showerror(APP, f"{g.info['name']} didn't install. The log in the window says why "
                                      f"(a copy is in {os.path.join(CACHE_DIR, 'logs')}).")

    # -- Steam

    def steam(self, g):
        if self.busy or not g.installed():
            return
        self.set_status(f"{g.info['name']}: making its Steam artwork...")
        self.root.update()
        try:
            art = game_art(g)
        except Exception as e:
            art = {}
            self.write_log(f"Couldn't make the Steam artwork: {e}\n")
        self.add_shortcut(g.info["name"], g.launcher, art, proton=True,
                          done=f"{g.info['name']} is in your Steam library (Non-Steam), with its artwork, "
                               f"set to run with Proton Experimental.")

    def steam_self(self):
        if self.busy or not getattr(sys, "frozen", False):
            return
        try:
            art = launcher_art()
        except Exception as e:
            art = {}
            self.write_log(f"Couldn't make the Steam artwork: {e}\n")
        self.add_shortcut(APP, os.path.abspath(sys.executable), art, proton=False,
                          done="ZoneLauncher is in your Steam library (Non-Steam), so you can open it from "
                               "Game Mode. Adding games to Steam still needs Desktop Mode.")

    def add_shortcut(self, name, exe, art, proton, done):
        roots = steam_roots()
        if not roots:
            messagebox.showerror(APP, "Steam wasn't found. Install Steam and sign in once, then try again.")
            return
        if in_game_mode():
            messagebox.showinfo(APP, "Steam has to restart to add a game, which would end Game Mode.\n\n"
                                     "Switch to Desktop Mode, open ZoneLauncher there and press Add to Steam.")
            self.set_status("Ready.")
            return
        root = roots[0]
        if steam_running():
            if not messagebox.askyesno(APP, "Steam has to close for a moment while this is added "
                                            "(otherwise it overwrites the change).\n\nClose Steam now? "
                                            "It's started again afterwards."):
                self.set_status("Ready.")
                return
            self.set_status("Closing Steam...")
            try:
                subprocess.Popen(steam_command(root) + ["-shutdown"], env=child_env(), start_new_session=True,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                pass
            deadline = time.time() + 40
            while steam_running() and time.time() < deadline:
                self.root.update()
                time.sleep(0.25)
            if steam_running():
                messagebox.showerror(APP, "Steam didn't close. Quit it (Steam > Exit), then try again.")
                self.set_status("Ready.")
                return
            time.sleep(1)
            restart = True
        else:
            restart = False
        try:
            add_to_steam(root, name, exe, art, proton=proton)
        except Exception as e:
            messagebox.showerror(APP, f"Couldn't add it to Steam: {e}")
            self.set_status("Ready.")
            return
        self.set_status(f"{name} added to Steam.")
        if restart:
            try:
                subprocess.Popen(steam_command(root), env=child_env(), start_new_session=True,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                pass
        self.refresh()
        messagebox.showinfo(APP, done + "\n\nIn Game Mode: Library > Non-Steam.")

    def play(self, g):
        roots = steam_roots()
        aid = find_shortcut(roots[0], g.launcher) if roots else None
        if aid is None:
            return
        open_path(f"steam://rungameid/{(aid << 32) | 0x02000000}")

    # -- log / status

    def clear_log(self):
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def write_log(self, text):
        if self.logfile:
            self.logfile.write(text.replace("\r", "\n"))
        self.log.configure(state="normal")
        for part in re.split(r"(\r\n|\r|\n)", text):
            if part in ("\n", "\r\n"):
                self.log.insert("end", "\n")
            elif part == "\r":
                self.log.delete("end-1c linestart", "end-1c")
            elif part:
                self.log.insert("end", part)
        if int(self.log.index("end-1c").split(".")[0]) > 5000:
            self.log.delete("1.0", "1000.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def set_status(self, text):
        self.status.configure(text=text)

    def pump(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "out":
                    self.write_log(val)
                elif kind == "status":
                    self.set_status(val)
                elif kind == "games":
                    self.set_games(val)
                elif kind == "refresh":
                    self.refresh()
                elif kind == "done":
                    self.finished(*val)
        except queue.Empty:
            pass
        self.root.after(100, self.pump)

    def on_close(self):
        if self.busy:
            if not messagebox.askyesno(APP, "An install is still running. Stop it and quit?"):
                return
            p = self.proc
            if p and p.poll() is None:
                try:
                    os.killpg(p.pid, signal.SIGTERM)
                except OSError:
                    pass
        self.root.destroy()


def register_desktop_entry():
    """Put ZoneLauncher in the app menu (KDE, GNOME...), pointing at wherever this file is now."""
    if not getattr(sys, "frozen", False):
        return
    try:
        data = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
        icon_dir = os.path.join(data, "icons", "hicolor", "256x256", "apps")
        apps = os.path.join(data, "applications")
        os.makedirs(icon_dir, exist_ok=True)
        os.makedirs(apps, exist_ok=True)
        shutil.copyfile(asset("icon.png"), os.path.join(icon_dir, "zonelauncher.png"))
        exe = os.path.abspath(sys.executable)
        entry = ("[Desktop Entry]\nType=Application\nName=ZoneLauncher\n"
                 "Comment=Install and update zonehammer's Xbox 360 recomps\n"
                 f'Exec="{exe}"\nIcon=zonelauncher\nTerminal=false\nCategories=Game;\n'
                 "StartupWMClass=ZoneLauncher\n")
        path = os.path.join(apps, "zonelauncher.desktop")
        try:
            with open(path) as f:
                if f.read() == entry:
                    return
        except OSError:
            pass
        with open(path, "w") as f:
            f.write(entry)
    except Exception:
        pass


def main():
    if "--version" in sys.argv:
        print(f"{APP} {VERSION}")
        return
    register_desktop_entry()
    root = tk.Tk(className=APP)
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
