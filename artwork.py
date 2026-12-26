"""The pictures on the cases: finding them in a game's repo, and framing each one.

Finding: every picture in docs/, art/, art/steam/, docs/art/ or launcher/ whose name says it's artwork
(NAMES below). Asked for again when the repo has had a push since the last look, so new
artwork turns up by itself; "Scan now" looks straight away. Only pictures that changed are downloaded.

Framing: a frame is (x, y, zoom): the middle of
what's shown, as fractions of the picture, and how far in. The part shown always has the shape
of the space it goes in, so a picture is never stretched and never leaves a gap, at any window size.
Where a frame comes from, first one that fits:

  1. the player's own (Manage > Adjust picture)
  2. FRAMES here, set by hand for one exact picture (by its git hash)
  3. worked out from the picture itself: any new recomp, or new artwork in an old one
"""
import hashlib
import json
import os
import re

import looks

SHAPE = 205 / 214         # of the space on a case (width / height)
EXT = (".jpg", ".jpeg", ".png", ".webp")
NAMES = re.compile(r"hero|cover|banner|poster|box|key.?art|capsule|splash", re.I)
FOLDERS = ("docs", "docs/art", "art", "art/steam", "launcher")
# What to try one by one when GitHub won't list a repo's files (it allows 60 questions an hour).
USUAL = ("docs/cover.jpg", "docs/cover.png", "docs/hero.jpg", "docs/hero.png", "docs/banner.jpg", "docs/banner.png",
         "launcher/launcher_banner.png", "launcher/launcher_banner.jpg")
BIGGEST = 25 << 20

FRAMES = {
    "82827aae9b": (0.7100, 0.2893, 1.887),      # WET
    "dd788781d3": (0.6900, 0.3618, 1.669),      # Conan
    "5e31c51cd7": (0.7600, 0.3869, 1.597),      # Fight Night Champion
    "a96ba14311": (0.2500, 0.2592, 2.105),      # Dark Sector
    "c11ca2dfb3": (0.3100, 0.2762, 1.974),      # Fracture
    "523ed10b48": (0.4200, 0.2893, 1.887),      # Splatterhouse
    "efa19cf17d": (0.4000, 0.2674, 2.061),      # NeverDead
    "aa55c9b709": (0.6000, 0.2111, 2.584),      # Stranglehold
    "2e0a69f65d": (0.3300, 0.2824, 1.930),      # Lost Planet 2
    "930c46e692": (0.5000, 0.5942, 2.235),      # Eat Lead
    "a2e36f38b8": (0.3700, 0.3615, 1.524),      # Dynasty Warriors: Gundam 3
    "23dcef7ddc": (0.3300, 0.3756, 1.451),      # Quantum Theory
    "fca8e6cd43": (0.3000, 0.3756, 1.451),      # Afro Samurai
    "8ef8d106b6": (0.6900, 0.1744, 3.135),      # Blades of Time
    "40c3d6d7f0": (0.4200, 0.3756, 1.451),      # Viking
}


class Pic:
    """One picture of a game: where it is in the repo, where it is here, and its git hash."""

    def __init__(self, path, file, sha):
        self.path, self.file, self.sha = path, file, sha
        name = os.path.splitext(path.rsplit("/", 1)[-1])[0].lower()
        self.kind = "splash" if "splash" in name else \
            "capsule" if "capsule" in name else \
            "cover" if re.search(r"cover|poster|box", name) else \
            "hero" if re.search(r"hero|key.?art", name) else \
            "launcher" if path.startswith("launcher/") else "banner"


# ---------------------------------------------------------------- finding them

def is_art(path):
    folder, _, name = path.rpartition("/")
    stem, ext = os.path.splitext(name)
    return folder in FOLDERS and ext.lower() in EXT and bool(NAMES.search(stem))


def blob_sha(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def place(cache, repo):
    return os.path.join(cache, "looks", repo)


def read_list(cache, repo):
    try:
        with open(os.path.join(place(cache, repo), "artwork.json"), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d.get("files"), dict) else None
    except (OSError, ValueError, AttributeError):
        return None


def local(cache, repo, path):
    return os.path.join(place(cache, repo), path.replace("/", "-"))


def due(cache, info):
    """Has the repo had a push since its artwork was last looked at?"""
    have = read_list(cache, info["repo"])
    return not have or not info.get("pushed") or have.get("pushed") != info["pushed"] or \
        any(not os.path.isfile(local(cache, info["repo"], p)) for p in have["files"])


def sync(cache, owner, info, fetch):
    """Bring the copies here up to date with the repo. True if any picture is new, different or gone;
    None if GitHub couldn't be reached."""
    repo, branch = info["repo"], info.get("branch", "main")
    raw = f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/"
    have = read_list(cache, repo) or {"files": {}}
    data, listed = {}, True
    try:
        tree = json.loads(fetch(f"https://api.github.com/repos/{owner}/{repo}/git/trees/HEAD?recursive=1"))["tree"]
        want = {t["path"]: t["sha"] for t in tree
                if t.get("type") == "blob" and is_art(t["path"]) and t.get("size", 0) < BIGGEST}
    except Exception:
        listed, want, reached = False, {}, False
        for p in USUAL:
            try:
                data[p] = fetch(raw + p)
                want[p], reached = blob_sha(data[p]), True
            except Exception as e:
                if getattr(e, "code", None) == 404:
                    reached = True
                elif p in have["files"]:
                    want[p] = have["files"][p]
        if not reached:
            return None
        # Pictures with other names can't be asked after this way: keep them.
        want.update({p: s for p, s in have["files"].items() if p not in USUAL})
    os.makedirs(place(cache, repo), exist_ok=True)
    whole, now = listed, {}
    for p, sha in want.items():
        file = local(cache, repo, p)
        if have["files"].get(p) != sha or not os.path.isfile(file):
            try:
                body = data[p] if p in data else fetch(raw + p)
                with open(file + ".part", "wb") as f:
                    f.write(body)
                os.replace(file + ".part", file)
                sha = blob_sha(body)
            except Exception:
                whole = False               # try again next time
                if p in have["files"] and os.path.isfile(file):
                    now[p] = have["files"][p]
                continue
        now[p] = sha
    for p in set(have["files"]) - set(now):
        try:
            os.remove(local(cache, repo, p))
        except OSError:
            pass
    out = {"files": now}
    if whole and info.get("pushed"):
        out["pushed"] = info["pushed"]
    tmp = os.path.join(place(cache, repo), "artwork.json.part")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    os.replace(tmp, tmp[:-5])
    return now != have["files"]


def found(cache, info, repo_dir):
    """The game's pictures on this computer: the copies here, or else the ones in its install."""
    have = read_list(cache, info["repo"])
    if have:
        pics = [Pic(p, local(cache, info["repo"], p), s) for p, s in sorted(have["files"].items())]
        pics = [p for p in pics if os.path.isfile(p.file)]
        if pics:
            return pics
    pics = []
    for p in USUAL:
        for file in (local(cache, info["repo"], p), os.path.join(repo_dir, *p.split("/"))):
            if os.path.isfile(file):
                try:
                    with open(file, "rb") as f:
                        pics.append(Pic(p, file, blob_sha(f.read())))
                    break
                except OSError:
                    pass
    return pics


# ---------------------------------------------------------------- framing them

def box(size, shape, frame):
    """The part of a picture this size to show in a space this shape (width / height), in pixels."""
    w, h = size
    x, y, zoom = frame
    bw, bh = (h * shape, h) if w / h > shape else (w, w / shape)
    zoom = max(1, zoom)
    bw, bh = bw / zoom, bh / zoom
    left = min(max(0, x * w - bw / 2), w - bw)
    top = min(max(0, y * h - bh / 2), h - bh)
    return left, top, left + bw, top + bh


def steady(size, shape, frame):
    """The same frame, with its middle where it really ends up (not off past an edge)."""
    l, t, r, b = box(size, shape, frame)
    return (l + r) / 2 / size[0], (t + b) / 2 / size[1], max(1, frame[2])


def cut(im, w, h, frame):
    """im framed to exactly w x h pixels."""
    from PIL import Image
    w, h = max(1, round(w)), max(1, round(h))
    return im.resize((w, h), Image.LANCZOS, box=box(im.size, w / h, frame), reducing_gap=3)


def same_picture(a, b):
    """Is one of these the other, saved again? (a title added to it makes them different)"""
    if abs(a.width / a.height - b.width / b.height) > .03:
        return False
    x, y = (i.convert("L").resize((48, 27)).tobytes() for i in (a, b))
    return sum(abs(p - q) > 40 for p, q in zip(x, y)) < 20


def work_out(im, titled):
    """A frame for a picture nobody has set one for. titled: its title is probably along the bottom."""
    low = .72 if titled and im.width > im.height else 1
    l, t, r, b = looks.busiest(im, (0, 0, 1, low), SHAPE)
    whole = min(im.height, im.width / SHAPE)
    return (l + r) / 2, (t + b) / 2, max(1, whole / ((b - t) * im.height))


def frame_for(pic, pics, open_):
    """The frame one of these pictures gets when the player hasn't set one."""
    if pic.sha[:10] in FRAMES:
        return FRAMES[pic.sha[:10]]
    im = open_(pic)
    titled = pic.kind == "banner"
    banner = next((p for p in pics if p.kind == "banner"), None)
    if pic.kind == "launcher" and banner:
        b = open_(banner)
        titled = b is not None and same_picture(im, b)
    return work_out(im, titled)


def choose(pics, open_, own=None):
    """(picture, frame) for a game's case. open_(pic) gives its image, or None if it can't be read.
    own: the player's choice, {"file", "sha", "frame"}; it stops counting when that picture changes."""
    if own:
        for p in pics:
            if p.path == own.get("file") and p.sha == own.get("sha") and open_(p):
                return p, tuple(own["frame"])
    order = ["cover", "hero", "launcher", "banner", "capsule"]
    ready = sorted((p for p in pics if p.kind in order), key=lambda p: order.index(p.kind))
    # A cover or hero that was put in docs/ is meant for this, so a new one beats the older picture framed by hand.
    for p in ready:
        if p.kind in ("cover", "hero") and p.path.startswith("docs/") and p.sha[:10] not in FRAMES and open_(p):
            return p, frame_for(p, pics, open_)
    for p in pics:
        if p.sha[:10] in FRAMES and open_(p):
            return p, FRAMES[p.sha[:10]]
    for strict in (True, False):
        for p in ready:
            im = open_(p)
            if im is None:
                continue
            shape = im.width / im.height
            if strict and (im.height < 380 or shape > 2.1 or (p.kind == "cover" and shape > 1)):
                continue                    # a thin strip or a small one: only if there's nothing better
            return p, frame_for(p, pics, open_)
    return None
