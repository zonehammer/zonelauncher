#!/usr/bin/env python3
"""ZoneLauncher: installs, updates and adds to Steam all of zonehammer's Xbox 360 recomps,
on Linux (Steam Deck, Bazzite, desktop distros) and Windows.

The list of games isn't fixed: every public zonehammer/*-recomp repo with a
tools/setup_linux.py shows up by itself (archived ones too). For each game it
runs that game's own installer, so nothing in the game repos has to change:

  Linux:   the game's tools/setup_linux.py, from its latest release:
               python3 setup_linux.py --iso <your disc> --dir <folder>
  Windows: the game's <Name>Setup.exe, from its latest release (with
           --update <folder> once it's installed, like the launcher's Update
           button).

"Add to Steam" adds the game with its own artwork (and Proton forced on Linux).
ZoneLauncher updates itself from its own GitHub releases, and works with a
controller (D-pad/stick to move, A to choose, B to go back, LB/RB for themes).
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
from tkinter import filedialog, ttk

APP = "ZoneLauncher"
VERSION = "1.2.0"
OWNER = "zonehammer"
SELF_REPO = "zonelauncher"
WIN = os.name == "nt"
FROZEN = getattr(sys, "frozen", False)
SELF_ASSET = "ZoneLauncher.exe" if WIN else "ZoneLauncher"
NO_WINDOW = 0x08000000 if WIN else 0         # CREATE_NO_WINDOW: no console flashing up

GAMES = [
    {"id": "wet-recomp", "name": "WET Recompiled", "repo": "wet-recomp", "sub": "wet-recomp",
     "dir": "~/WET-Recomp", "exe": "WetLauncher.exe"},
    {"id": "conan-recomp", "name": "Conan Recompiled", "repo": "conan-recomp", "sub": "conan-recomp",
     "dir": "~/Conan-Recomp", "exe": "ConanLauncher.exe"},
    {"id": "fightnight-recomp", "name": "Fight Night Champion Recompiled", "repo": "fightnight-recomp",
     "sub": "fightnight-recomp", "dir": "~/FightNight-Recomp", "exe": "FightNightLauncher.exe"},
    {"id": "darksector-recomp", "name": "Dark Sector Recompiled", "repo": "darksector-recomp",
     "sub": "darksector-recomp", "dir": "~/DarkSector-Recomp", "exe": "DarkSectorLauncher.exe"},
]

if WIN:
    CONFIG_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), APP)
    CACHE_DIR = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), APP, "cache")
else:
    CONFIG_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "zonelauncher")
    CACHE_DIR = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "zonelauncher")
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
PROTON = "proton_experimental"


# ---------------------------------------------------------------- helpers

def child_env():
    """The environment for programs we start (git, python3, Steam, Setup, a new
    ZoneLauncher): without this bundled app's own library paths, which would break them."""
    env = dict(os.environ)
    if "LD_LIBRARY_PATH_ORIG" in env:          # set by PyInstaller
        env["LD_LIBRARY_PATH"] = env.pop("LD_LIBRARY_PATH_ORIG")
    elif FROZEN:
        env.pop("LD_LIBRARY_PATH", None)
    for k in list(env):
        if k in ("TCL_LIBRARY", "TK_LIBRARY", "PYTHONHOME", "PYTHONPATH", "_MEIPASS2") or k.startswith("_PYI_"):
            env.pop(k, None)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"   # a started ZoneLauncher is a new, separate one
    env["PYTHONUNBUFFERED"] = "1"
    return env


def spawn(cmd, **kw):
    """Start a program that carries on by itself (Steam, a browser, the game)."""
    kw.setdefault("env", child_env())
    kw.setdefault("stdout", subprocess.DEVNULL)
    kw.setdefault("stderr", subprocess.DEVNULL)
    if WIN:
        kw.setdefault("creationflags", NO_WINDOW)
    else:
        kw.setdefault("start_new_session", True)
    return subprocess.Popen(cmd, **kw)


def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": APP + "/" + VERSION})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def download(url, path, progress=None):
    """Download to path (through a .part file); progress(done_bytes, total_bytes)."""
    req = urllib.request.Request(url, headers={"User-Agent": APP + "/" + VERSION})
    part = path + ".part"
    with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    os.replace(part, path)


def latest_release(repo):
    try:
        return json.loads(fetch(f"https://api.github.com/repos/{OWNER}/{repo}/releases/latest"))
    except Exception:
        return None


def latest_tag(repo):
    rel = latest_release(repo)
    return rel.get("tag_name") if rel else None


def version_tuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3]) or (0,)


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


def default_folder(info):
    """Where a game goes by default: what its installer uses (~/X-Recomp on Linux,
    C:\\X-Recomp on Windows, like its Setup.exe)."""
    if WIN:
        drive = os.environ.get("SystemDrive") or "C:"
        return drive + "\\" + os.path.basename(info["dir"].rstrip("/"))
    return os.path.expanduser(info["dir"])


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
        if WIN:
            os.startfile(target)
        else:
            spawn(["xdg-open", target])
    except OSError:
        pass


def home_short(path):
    home = os.path.expanduser("~")
    return ("~" + path[len(home):]) if not WIN and path.startswith(home) else path


def find_isos(game_name, limit_s=2.5):
    """Disc images on this computer, best match for this game first (for picking one with a controller)."""
    home = os.path.expanduser("~")
    roots = [os.path.join(home, d) for d in ("Downloads", "Games", "Desktop", "Documents", "ISOs", "isos", "roms",
                                             "ROMs", "Roms")] + [home]
    if WIN:
        roots += [base for _, base, _, _ in list_locations() if base.rstrip("\\") != home]
    else:
        user = os.environ.get("USER", "")
        for base in (f"/run/media/{user}", f"/media/{user}", "/mnt", "/run/media/deck"):
            try:
                roots += [os.path.join(base, d) for d in os.listdir(base)]
            except OSError:
                pass
    words = [w for w in re.findall(r"[a-z0-9]+", game_name.lower().replace("recompiled", "")) if len(w) >= 3]
    seen, found = set(), []
    deadline = time.time() + limit_s

    def walk(d, depth):
        if time.time() > deadline or depth > 4:
            return
        try:
            entries = list(os.scandir(d))
        except OSError:
            return
        for e in entries:
            if e.name.startswith(".") or e.name in ("node_modules", "proc", "sys"):
                continue
            try:
                if e.is_dir(follow_symlinks=False):
                    if not e.name.endswith("-Recomp") and not e.name.endswith("-recomp"):
                        walk(e.path, depth + 1)
                elif e.name.lower().endswith(".iso"):
                    real = os.path.realpath(e.path)
                    st = e.stat()
                    if real not in seen and st.st_size > (100 << 20):
                        seen.add(real)
                        score = sum(w in e.name.lower() for w in words)
                        found.append((score, st.st_mtime, e.path, st.st_size))
            except OSError:
                pass

    for r in roots:
        if os.path.isdir(r):
            # The home folder and whole drives: only a couple of levels down.
            top = r == home or (WIN and len(r.rstrip("\\")) <= 2)
            walk(r, 3 if r == home else 2 if top else 0)
    found.sort(key=lambda t: (-t[0], -t[1]))
    return [(p, size, score) for score, _, p, size in found]


def list_locations():
    """Places a game can be installed: (label, base folder, free bytes, total bytes).
    Windows: each drive. Linux: the home folder, then SD cards and other drives."""
    out = []
    if WIN:
        import ctypes
        k32 = ctypes.windll.kernel32
        mask = k32.GetLogicalDrives()
        for i in range(26):
            if not mask & (1 << i):
                continue
            root = f"{chr(65 + i)}:\\"
            kind = k32.GetDriveTypeW(root)
            if kind not in (2, 3, 4):           # removable, fixed, network (not CD/DVD or RAM disks)
                continue
            name = ctypes.create_unicode_buffer(261)
            k32.GetVolumeInformationW(root, name, 261, None, None, None, None, 0)
            try:
                du = shutil.disk_usage(root)
            except OSError:
                continue
            label = name.value or {2: "Removable drive", 3: "Local disk", 4: "Network drive"}[kind]
            out.append((f"{root[:2]}   {label}", root, du.free, du.total))
        return out
    home = os.path.expanduser("~")
    try:
        du = shutil.disk_usage(home)
        out.append(("Home folder", home, du.free, du.total))
    except OSError:
        pass
    user = os.environ.get("USER", "")
    seen = {os.stat(home).st_dev} if os.path.isdir(home) else set()
    for base in (f"/run/media/{user}", "/run/media", f"/media/{user}", "/media", "/mnt"):
        try:
            names = sorted(os.listdir(base))
        except OSError:
            continue
        for n in names:
            p = os.path.join(base, n)
            try:
                if not os.path.isdir(p) or not os.path.ismount(p) or not os.access(p, os.W_OK):
                    continue
                dev = os.stat(p).st_dev
                if dev in seen:
                    continue
                seen.add(dev)
                du = shutil.disk_usage(p)
            except OSError:
                continue
            label = "SD card" if "mmcblk" in n else n
            out.append((label, p, du.free, du.total))
    return out


def gb(n):
    return f"{n / (1 << 30):.0f} GB" if n >= (10 << 30) else f"{n / (1 << 30):.1f} GB"


def make_shortcut(lnk, target, description):
    """A Windows .lnk (Start menu, desktop)."""
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:ZL_LNK);"
          "$s.TargetPath=$env:ZL_EXE;$s.WorkingDirectory=Split-Path $env:ZL_EXE;"
          "$s.Description=$env:ZL_DESC;$s.Save()")
    env = child_env()
    env["ZL_LNK"], env["ZL_EXE"], env["ZL_DESC"] = lnk, target, description
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], env=env,
                   creationflags=NO_WINDOW, timeout=60, capture_output=True)
    return os.path.exists(lnk)


def desktop_dir():
    if WIN:
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(260)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf) == 0:   # CSIDL_DESKTOPDIRECTORY
                return buf.value
        except Exception:
            pass
    return os.path.join(os.path.expanduser("~"), "Desktop")


def game_banner(info, repo_dir):
    """A picture for the install pages: the game's docs/banner from its install, or
    downloaded from its repo (cached), or the ZoneHammer artwork."""
    for n in ("banner.jpg", "banner.png"):
        p = os.path.join(repo_dir, "docs", n)
        if os.path.isfile(p):
            return p
    cache = os.path.join(CACHE_DIR, "banners")
    os.makedirs(cache, exist_ok=True)
    for n in ("banner.jpg", "banner.png"):
        p = os.path.join(cache, f"{info['repo']}-{n}")
        if os.path.isfile(p) and os.path.getsize(p) > 0:
            return p
    miss = os.path.join(cache, f"{info['repo']}.none")
    if not (os.path.exists(miss) and time.time() - os.path.getmtime(miss) < 86400):
        for n in ("banner.jpg", "banner.png"):
            try:
                data = fetch(f"https://raw.githubusercontent.com/{OWNER}/{info['repo']}/main/docs/{n}", timeout=6)
                p = os.path.join(cache, f"{info['repo']}-{n}")
                with open(p, "wb") as f:
                    f.write(data)
                return p
            except Exception:
                pass
        try:
            open(miss, "w").close()
        except OSError:
            pass
    return asset("zonehammer_banner.png")


# ---------------------------------------------------------------- the Windows install (what each game's Setup.exe does)

WIN_TOOLS = [
    ("Git", "git.exe", "git-for-windows/git", r"MinGit-[0-9.]+-64-bit\.zip"),
    ("CMake", "cmake.exe", "Kitware/CMake", r"cmake-[0-9.]+-windows-x86_64\.zip"),
    ("Ninja", "ninja.exe", "ninja-build/ninja", r"ninja-win\.zip"),
    ("Clang", "clang++.exe", "mstorsjo/llvm-mingw", r"llvm-mingw-[0-9]+-ucrt-x86_64\.zip"),
    ("Python", "python.exe", None, None),          # from nuget.org: a full, portable Python 3.12
]


def on_path(exe, path):
    for d in path.split(os.pathsep):
        if not d or "WindowsApps" in d:              # not the Microsoft Store's python.exe placeholder
            continue
        p = os.path.join(d, exe)
        if os.path.isfile(p):
            return p
    return None


def find_under(d, name, depth=3):
    base = d.rstrip("\\/").count(os.sep)
    for cur, dirs, files in os.walk(d):
        if name in files:
            return os.path.join(cur, name)
        if cur.count(os.sep) - base >= depth:
            dirs[:] = []
    return None


def latest_asset(repo, pattern):
    try:
        rel = json.loads(fetch(f"https://api.github.com/repos/{repo}/releases/latest"))
    except Exception:
        raise RuntimeError(f"Couldn't reach GitHub to find {repo}. Check the internet connection.")
    want = re.compile(pattern, re.I)
    for a in rel.get("assets", []):
        if want.fullmatch(a.get("name", "")):
            return a["browser_download_url"]
    raise RuntimeError(f"No download of {repo} matched what ZoneLauncher expects.")


def python_package():
    try:
        index = json.loads(fetch("https://api.nuget.org/v3-flatcontainer/python/index.json"))
    except Exception:
        raise RuntimeError("Couldn't reach nuget.org for Python. Check the internet connection.")
    best = max((v for v in index.get("versions", []) if re.fullmatch(r"3\.12\.[0-9]+", v)),
               key=lambda v: int(v.split(".")[2]), default=None)
    if not best:
        raise RuntimeError("No Python 3.12 package on nuget.org.")
    return f"https://api.nuget.org/v3-flatcontainer/python/{best}/python.{best}.nupkg"


def windows_install(info, root, iso, out, stop):
    """Install or update one game in root, like its Setup.exe: tools, source, build.
    out(text) gets the log (with "==> Step" lines); stop() says whether to cancel.
    Returns the build's exit code."""
    import zipfile
    sub = info.get("sub", info["repo"])
    repo = os.path.join(root, sub)
    os.makedirs(root, exist_ok=True)
    env = child_env()

    def say(msg):
        out(f"\n==> {msg}\n")

    def run(cmd, cwd, keep=None):
        if stop():
            raise RuntimeError("Cancelled.")
        out("   $ " + " ".join(f'"{c}"' if " " in c else c for c in cmd) + "\n")
        p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
        windows_install.proc = p
        first = None
        for raw in iter(p.stdout.readline, b""):
            line = raw.decode("utf-8", "replace")
            if first is None:
                first = line.strip()
            out(line)
        rc = p.wait()
        windows_install.proc = None
        if keep is not None:
            keep.append(first or "")
        return rc

    say("Tools")
    tools = os.path.join(root, "tools")
    os.makedirs(tools, exist_ok=True)
    python = None
    for label, exe, gh_repo, pattern in WIN_TOOLS:
        if stop():
            raise RuntimeError("Cancelled.")
        found = on_path(exe, env.get("PATH", ""))
        if found and label != "Python":
            out(f"   {label}: using {found}\n")
            continue
        d = os.path.join(tools, label)
        found = find_under(d, exe) if os.path.isdir(d) else None
        if not found:
            url = python_package() if gh_repo is None else latest_asset(gh_repo, pattern)
            out(f"   {label}: downloading {url}\n")
            shutil.rmtree(d, ignore_errors=True)
            os.makedirs(d, exist_ok=True)
            z = os.path.join(tools, label + ".zip")
            last = [0]

            def prog(done, total, label=label):
                if total and (done - last[0] > (4 << 20) or done == total):
                    last[0] = done
                    out(f"\r   {label}: {done >> 20} / {total >> 20} MB")

            download(url, z, prog)
            out(f"\n   Unpacking {label}\n")
            with zipfile.ZipFile(z) as zf:
                zf.extractall(d)
            os.remove(z)
            found = find_under(d, exe)
            if not found:
                raise RuntimeError(f"{label} didn't contain {exe}.")
        out(f"   {label}: {found}\n")
        env["PATH"] = os.path.dirname(found) + os.pathsep + env.get("PATH", "")
        if label == "Python":
            python = found

    say("Source code")
    tag = latest_tag(info["repo"])
    git_dir = os.path.join(repo, ".git")
    if not os.path.isdir(git_dir):
        if os.path.isdir(repo) and os.listdir(repo):
            raise RuntimeError(f"{repo} already exists and isn't a copy of the project. Choose another folder.")
        if run(["git", "clone", f"https://github.com/{OWNER}/{info['repo']}.git", repo], root) != 0:
            raise RuntimeError("Couldn't download the source code from GitHub.")
    run(["git", "-C", repo, "fetch", "--tags", "--force", "origin"], root)
    branch, changes = [], []
    on_branch = run(["git", "-C", repo, "symbolic-ref", "-q", "--short", "HEAD"], repo, branch) == 0 and branch[0]
    run(["git", "-C", repo, "status", "--porcelain", "--untracked-files=no", "--ignore-submodules=all"], repo, changes)
    if changes[0]:
        out("   The source folder has changes of its own: building it as it is (no update).\n")
    elif on_branch:
        out(f"   The source folder is on branch {branch[0]}: updating that branch.\n")
        run(["git", "-C", repo, "pull", "--ff-only"], root)
    elif tag and run(["git", "-C", repo, "checkout", "--force", tag], root) == 0:
        out(f"   Building release {tag}.\n")
    elif run(["git", "-C", repo, "checkout", "--force", "main"], root) != 0 or \
            run(["git", "-C", repo, "pull", "--ff-only"], root) != 0:
        out("   (couldn't update - building the code as it is)\n")

    say("Building")
    have_game = os.path.isfile(os.path.join(repo, "game", "extracted", "default.xex"))
    cmd = [python, "-u", os.path.join("tools", "build.py")]
    if not have_game:
        if not iso:
            raise RuntimeError("Choose your disc image first.")
        cmd += ["--iso", iso]
    return run(cmd, repo)


windows_install.proc = None


# ---------------------------------------------------------------- controller (SDL2 game controllers)

class Pad:
    """Reads game controllers through SDL2 (bundled). poll() returns a list of actions:
    up/down/left/right (with key-repeat while held), a, b, x, y, lb, rb, start, back,
    scroll+/scroll- (right stick). Does nothing if SDL2 isn't available."""

    REPEAT_FIRST, REPEAT_NEXT = 0.38, 0.12

    def __init__(self):
        self.ok = False
        self.pads = {}
        self.held = None           # direction being held, when it next repeats
        self.held_at = 0.0
        self.stick = None
        self.rstick = 0
        try:
            os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                import sdl2
            self.sdl = sdl2
            sdl2.SDL_SetHint(b"SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", b"1")
            if sdl2.SDL_Init(sdl2.SDL_INIT_GAMECONTROLLER | sdl2.SDL_INIT_EVENTS) != 0:
                return
            self.ok = True
            for i in range(sdl2.SDL_NumJoysticks()):
                self._open(i)
        except Exception:
            self.ok = False

    def _open(self, index):
        s = self.sdl
        if s.SDL_IsGameController(index):
            c = s.SDL_GameControllerOpen(index)
            if c:
                jid = s.SDL_JoystickInstanceID(s.SDL_GameControllerGetJoystick(c))
                self.pads[jid] = c

    @property
    def connected(self):
        return bool(self.pads)

    def poll(self):
        if not self.ok:
            return []
        s = self.sdl
        out = []
        ev = s.SDL_Event()
        B = {s.SDL_CONTROLLER_BUTTON_A: "a", s.SDL_CONTROLLER_BUTTON_B: "b", s.SDL_CONTROLLER_BUTTON_X: "x",
             s.SDL_CONTROLLER_BUTTON_Y: "y", s.SDL_CONTROLLER_BUTTON_LEFTSHOULDER: "lb",
             s.SDL_CONTROLLER_BUTTON_RIGHTSHOULDER: "rb", s.SDL_CONTROLLER_BUTTON_START: "start",
             s.SDL_CONTROLLER_BUTTON_BACK: "back"}
        D = {s.SDL_CONTROLLER_BUTTON_DPAD_UP: "up", s.SDL_CONTROLLER_BUTTON_DPAD_DOWN: "down",
             s.SDL_CONTROLLER_BUTTON_DPAD_LEFT: "left", s.SDL_CONTROLLER_BUTTON_DPAD_RIGHT: "right"}
        now = time.monotonic()
        while s.SDL_PollEvent(ev):
            t = ev.type
            if t == s.SDL_CONTROLLERDEVICEADDED:
                self._open(ev.cdevice.which)
                out.append("connected")
            elif t == s.SDL_CONTROLLERDEVICEREMOVED:
                c = self.pads.pop(ev.cdevice.which, None)
                if c:
                    s.SDL_GameControllerClose(c)
                out.append("disconnected")
            elif t == s.SDL_CONTROLLERBUTTONDOWN:
                b = ev.cbutton.button
                if b in D:
                    out.append(D[b])
                    self.held, self.held_at = D[b], now + self.REPEAT_FIRST
                elif b in B:
                    out.append(B[b])
            elif t == s.SDL_CONTROLLERBUTTONUP:
                if D.get(ev.cbutton.button) == self.held:
                    self.held = None
            elif t == s.SDL_CONTROLLERAXISMOTION:
                a, v = ev.caxis.axis, ev.caxis.value
                if a in (s.SDL_CONTROLLER_AXIS_LEFTX, s.SDL_CONTROLLER_AXIS_LEFTY):
                    self._stick(a == s.SDL_CONTROLLER_AXIS_LEFTX, v, now, out)
                elif a == s.SDL_CONTROLLER_AXIS_RIGHTY:
                    self.rstick = -1 if v < -16000 else 1 if v > 16000 else 0
        if self.held and now >= self.held_at:
            out.append(self.held)
            self.held_at = now + self.REPEAT_NEXT
        if self.rstick:
            out.append("scroll-" if self.rstick < 0 else "scroll+")
        return out

    def _stick(self, is_x, v, now, out):
        # Only the axis that moved is known; keep the last of each.
        if is_x:
            self._lx = v
        else:
            self._ly = v
        x, y = getattr(self, "_lx", 0), getattr(self, "_ly", 0)
        d = None
        if max(abs(x), abs(y)) > 20000:
            d = ("right" if x > 0 else "left") if abs(x) > abs(y) else ("down" if y > 0 else "up")
        if d != self.stick:
            self.stick = d
            if d:
                out.append(d)
                self.held, self.held_at = d, now + self.REPEAT_FIRST
            elif self.held in ("up", "down", "left", "right"):
                self.held = None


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

def same_path(a, b):
    a, b = os.path.normpath(a.strip('"')), os.path.normpath(b.strip('"'))
    return os.path.normcase(a) == os.path.normcase(b)


def win_steam_path():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            return os.path.normpath(winreg.QueryValueEx(k, "SteamPath")[0])
    except (OSError, ImportError):
        return None


def steam_roots():
    if WIN:
        cands = [win_steam_path(), os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), "Steam")]
        roots = []
        for c in cands:
            if c and os.path.isdir(os.path.join(c, "userdata")) and not any(same_path(c, r) for r in roots):
                roots.append(c)
        return roots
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
    if WIN:
        try:
            out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq steam.exe", "/NH"], capture_output=True,
                                 text=True, creationflags=NO_WINDOW, timeout=15).stdout
            return "steam.exe" in out.lower()
        except Exception:
            return False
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
    if WIN:
        return [os.path.join(root, "steam.exe")]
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
            if exe and same_path(exe[2], launcher):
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
            if e and same_path(e[2], launcher):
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
    if not proton and (not os.path.isfile(cpath) or f'"{appid}"' not in open(cpath, encoding="utf-8",
                                                                             errors="replace").read()):
        return appid                      # nothing to set or undo (always the case on Windows)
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
    if WIN:
        return False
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
THEME_NAMES = list(THEMES)
BG, CARD, FG, DIM, OK, WARN, BAD = "#08090d", "#12141a", "#eceef2", "#8b919c", "#4fd27a", "#ffc24a", "#ff5a5f"
FOCUS_BG = "#2b3242"


def blend(a, b, t):
    """Colour a mixed into colour b: t=0 is b, t=1 is a."""
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(y + (x - y) * t):02x}" for x, y in zip(pa, pb))


def asset(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "assets", name)


def pick_family(root):
    from tkinter import font as tkfont
    have = set(tkfont.families(root))
    for f in ("Inter", "Segoe UI", "Noto Sans", "Cantarell", "Ubuntu", "DejaVu Sans", "Liberation Sans"):
        if f in have:
            return f
    return tkfont.nametofont("TkDefaultFont", root).actual("family")


class Game:
    def __init__(self, info, folder):
        self.info = info
        self.folder = folder
        self.latest = None

    @property
    def short(self):
        return self.info["name"].replace(" Recompiled", "")

    @property
    def repo_dir(self):
        return os.path.join(self.folder, self.info.get("sub", self.info["repo"]))

    @property
    def launcher(self):
        # Windows' Setup builds into build\runtime; Linux cross-compiles into build/windows/runtime.
        sub = ("build", "runtime") if WIN else ("build", "windows", "runtime")
        return os.path.join(self.repo_dir, *sub, self.info["exe"])

    def installed(self):
        return os.path.isfile(self.launcher)

    def has_source(self):
        return os.path.isdir(os.path.join(self.repo_dir, ".git"))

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
        self.games = self.make_games(self.cfg.get("games") or GAMES)
        self.busy = False
        self.job = None             # the install running now (dict), if any
        self.q = queue.Queue()
        self.logfile = None
        self.log_lines = [""]
        self.log_view = None        # the log box, while the progress page shows it
        self.widgets = {}
        self.images = {}
        self.dialogs = []           # open dialogs, topmost last
        self.self_update = None     # (tag, download url) when a newer ZoneLauncher is out
        self.page = None            # the install pages' frame, when one is showing
        self.page_kind = None
        self.back = None            # what B / Escape does on a page
        self.pad = Pad()

        root.title(APP)
        root.configure(bg=BG)
        root.geometry("1000x760")
        root.minsize(900, 680)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        try:
            self.images["icon"] = tk.PhotoImage(file=asset("icon.png"))
            root.iconphoto(True, self.images["icon"])
        except tk.TclError:
            pass

        fam = pick_family(root)
        self.fam = fam
        self.f_title = (fam, 13, "bold")
        self.f_body = (fam, 10)
        self.f_small = (fam, 9)
        self.f_state = (fam, 9, "bold")
        self.f_btn = (fam, 10, "bold")
        self.st = ttk.Style(root)
        self.st.theme_use("clam")

        # Header artwork (the theme's on the home screen, the game's on its install pages)
        self.header = tk.Label(root, bg=BG, bd=0, highlightthickness=0)
        self.header.pack(fill="x")

        # Footer: status and controller hints
        self.footer = ttk.Frame(root, style="Bg.TFrame")
        self.footer.pack(side="bottom", fill="x", padx=20, pady=(4, 10))
        self.status = ttk.Label(self.footer, text="Ready.", style="Status.TLabel")
        self.status.pack(side="left")
        self.hints = ttk.Label(self.footer, text="", style="Dim.TLabel")
        self.hints.pack(side="right")

        # Home screen: toolbar and the game cards
        self.home = ttk.Frame(root, style="Bg.TFrame")
        self.home.pack(fill="both", expand=True)
        bar = ttk.Frame(self.home, style="Bg.TFrame")
        bar.pack(fill="x", padx=20, pady=(8, 4))
        where = "WINDOWS" if WIN else "LINUX  ·  STEAM DECK  ·  BAZZITE"
        self.tagline = ttk.Label(bar, text=f"XBOX 360 RECOMPS  ·  {where}", style="Tag.TLabel")
        self.tagline.pack(side="left")
        ttk.Label(bar, text=f"v{VERSION}", style="Dim.TLabel").pack(side="left", padx=10)
        self.theme_name = self.cfg.get("theme", "Lightning")
        if self.theme_name not in THEMES:
            self.theme_name = "Lightning"
        self.theme_btn = ttk.Button(bar, text="", style="Ghost.TButton", command=lambda: self.cycle_theme(1))
        self.theme_btn.pack(side="right")
        self.self_btn = ttk.Button(bar, text="ADD ZONELAUNCHER TO STEAM", style="Ghost.TButton",
                                   command=self.steam_self)
        if FROZEN:
            self.self_btn.pack(side="right", padx=(0, 8))
        self.update_btn = ttk.Button(bar, text="", style="Accent.TButton", command=self.update_self)

        holder = ttk.Frame(self.home, style="Bg.TFrame")
        holder.pack(fill="both", expand=True, padx=14, pady=(0, 4))
        self.canvas = tk.Canvas(holder, bg=BG, highlightthickness=0, bd=0)
        self.card_sb = ttk.Scrollbar(holder, command=self.canvas.yview, style="Z.Vertical.TScrollbar")
        self.canvas.configure(yscrollcommand=self.card_sb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.grid = ttk.Frame(self.canvas, style="Bg.TFrame")
        self.grid_win = self.canvas.create_window(0, 0, window=self.grid, anchor="nw")
        self.canvas.bind("<Configure>", lambda e: (self.canvas.itemconfigure(self.grid_win, width=e.width),
                                                   self.fit_cards()))
        self.grid.bind("<Configure>", lambda e: self.fit_cards())
        for seq, d in (("<Button-4>", -1), ("<Button-5>", 1)):
            self.canvas.bind_all(seq, lambda e, d=d: self.scroll_cards(e, d))
        self.canvas.bind_all("<MouseWheel>", lambda e: self.scroll_cards(e, -1 if e.delta > 0 else 1))
        self.build_cards()

        # Keyboard does what the controller does.
        for key, act in (("<Up>", "up"), ("<Down>", "down"), ("<Left>", "left"), ("<Right>", "right"),
                         ("<Escape>", "b"), ("<Prior>", "lb"), ("<Next>", "rb")):
            root.bind_all(key, lambda e, a=act: (self.action(a), "break")[1])
        root.bind_all("<Return>", lambda e: (self.action("a"), "break")[1])

        self.apply_theme(self.theme_name, save=False)
        self.update_hints()
        threading.Thread(target=self.check_latest, daemon=True).start()
        self.root.after(100, self.pump)
        self.root.after(16, self.poll_pad)
        self.root.after(300, self.first_focus)

    def extra_styles(self):
        t, st = self.theme, self.st
        tint = blend(t["accent"], CARD, 0.16)
        st.configure("Page.TFrame", background=BG)
        st.configure("PTitle.TLabel", background=BG, foreground=FG, font=(self.fam, 22, "bold"))
        st.configure("PSub.TLabel", background=BG, foreground=DIM, font=self.f_body)
        st.configure("PSec.TLabel", background=CARD, foreground=t["hi"], font=self.f_state)
        st.configure("PNote.TLabel", background=CARD, foreground=DIM, font=self.f_small)
        st.configure("PText.TLabel", background=CARD, foreground=FG, font=self.f_body)
        st.configure("POk.TLabel", background=BG, foreground=OK, font=self.f_state)
        st.configure("PBad.TLabel", background=BG, foreground=BAD, font=self.f_state)
        st.configure("PDim.TLabel", background=BG, foreground=DIM, font=self.f_small)
        st.configure("Step.TLabel", background=CARD, foreground=DIM, font=self.f_body)
        st.configure("StepOn.TLabel", background=CARD, foreground=FG, font=(self.fam, 10, "bold"))
        st.configure("StepDone.TLabel", background=CARD, foreground=FG, font=self.f_body)
        st.configure("StepState.TLabel", background=CARD, foreground=DIM, font=self.f_small)
        st.configure("Pct.TLabel", background=BG, foreground=FG, font=(self.fam, 18, "bold"))
        for name, bg, border, fg in (("Pick", "#1a1d24", "#262a33", FG), ("Picked", tint, t["accent"], FG)):
            st.configure(f"{name}.TButton", background=bg, foreground=fg, font=self.f_body, borderwidth=2,
                         bordercolor=border, lightcolor=bg, darkcolor=bg, focusthickness=0, padding=(12, 7),
                         anchor="w", justify="left")
            st.map(f"{name}.TButton", background=[("focus", FOCUS_BG if name == "Pick" else blend(t["accent"], CARD, 0.3)),
                                                  ("active", "#232731")],
                   bordercolor=[("focus", t["hi"])], lightcolor=[("focus", t["hi"])], darkcolor=[("focus", t["hi"])])
        st.configure("Big.Horizontal.TProgressbar", background=t["accent"], troughcolor="#1a1d24",
                     bordercolor=BG, lightcolor=t["hover"], darkcolor=t["accent"], thickness=14)

    # -- cards

    def apply_theme(self, name, save=True):
        t = THEMES[name]
        self.theme_name, self.theme = name, t
        st = self.st
        st.configure(".", background=BG, foreground=FG, fieldbackground=CARD, font=self.f_body,
                     bordercolor=t["border"], lightcolor=CARD, darkcolor=CARD, troughcolor=CARD, focuscolor=t["hi"])
        st.configure("Bg.TFrame", background=BG)
        st.configure("Card.TFrame", background=CARD, bordercolor=t["border"], relief="solid", borderwidth=1)
        st.configure("Inner.TFrame", background=CARD)
        st.configure("Dialog.TFrame", background=CARD, bordercolor=t["accent"], relief="solid", borderwidth=2)
        st.configure("Title.TLabel", background=CARD, foreground=FG, font=self.f_title)
        st.configure("DTitle.TLabel", background=CARD, foreground=t["hi"], font=(self.fam, 14, "bold"))
        st.configure("DBad.TLabel", background=CARD, foreground=BAD, font=(self.fam, 14, "bold"))
        st.configure("DText.TLabel", background=CARD, foreground=FG, font=self.f_body)
        st.configure("Dim.TLabel", background=BG, foreground=DIM, font=self.f_small)
        st.configure("CardDim.TLabel", background=CARD, foreground=DIM, font=self.f_small)
        st.configure("Link.TLabel", background=CARD, foreground=t["hi"], font=self.f_small)
        st.configure("Tag.TLabel", background=BG, foreground=t["hi"], font=self.f_state)
        st.configure("Status.TLabel", background=BG, foreground=FG, font=self.f_body)
        st.configure("Ok.TLabel", background=CARD, foreground=OK, font=self.f_state)
        st.configure("Warn.TLabel", background=CARD, foreground=WARN, font=self.f_state)
        st.configure("Off.TLabel", background=CARD, foreground=DIM, font=self.f_state)
        # Buttons: a bright border and lighter fill show which one the controller is on.
        st.configure("Accent.TButton", background=t["accent"], foreground=t["on"], font=self.f_btn,
                     borderwidth=2, bordercolor=t["accent"], lightcolor=t["accent"], darkcolor=t["accent"],
                     focusthickness=0, padding=(16, 7))
        st.map("Accent.TButton",
               background=[("disabled", "#23262e"), ("focus", t["hover"]), ("active", t["hover"])],
               foreground=[("disabled", "#5b606b")],
               bordercolor=[("disabled", "#23262e"), ("focus", "#ffffff")],
               lightcolor=[("disabled", "#23262e"), ("focus", "#ffffff")],
               darkcolor=[("disabled", "#23262e"), ("focus", "#ffffff")])
        st.configure("TButton", background="#1d2028", foreground=FG, font=self.f_btn, borderwidth=2,
                     bordercolor=t["border"], lightcolor="#1d2028", darkcolor="#1d2028", focusthickness=0,
                     padding=(14, 7))
        st.map("TButton", background=[("disabled", "#15171d"), ("focus", FOCUS_BG), ("active", "#2a2e38")],
               foreground=[("disabled", "#4f545e")],
               bordercolor=[("disabled", "#23262e"), ("focus", t["hi"])],
               lightcolor=[("focus", t["hi"])], darkcolor=[("focus", t["hi"])])
        st.configure("Ghost.TButton", background=BG, foreground=DIM, font=self.f_small, borderwidth=2,
                     bordercolor="#23262e", lightcolor=BG, darkcolor=BG, focusthickness=0, padding=(12, 4))
        st.map("Ghost.TButton", background=[("focus", FOCUS_BG), ("active", "#1d2028")],
               foreground=[("disabled", "#3d414a"), ("focus", FG)],
               bordercolor=[("focus", t["hi"])], lightcolor=[("focus", t["hi"])], darkcolor=[("focus", t["hi"])])
        st.configure("Row.TButton", background="#1a1d24", foreground=FG, font=self.f_body, borderwidth=2,
                     bordercolor="#262a33", lightcolor="#1a1d24", darkcolor="#1a1d24", focusthickness=0,
                     padding=(12, 8), anchor="w", justify="left")
        st.map("Row.TButton", background=[("focus", FOCUS_BG), ("active", "#232731")],
               bordercolor=[("focus", t["hi"])], lightcolor=[("focus", t["hi"])], darkcolor=[("focus", t["hi"])])
        st.configure("Z.Horizontal.TProgressbar", background=t["accent"], troughcolor=CARD,
                     bordercolor=BG, lightcolor=t["hover"], darkcolor=t["accent"], thickness=6)
        st.configure("Z.Vertical.TScrollbar", background="#1d2028", troughcolor="#05060a",
                     bordercolor="#05060a", arrowcolor=DIM, lightcolor="#1d2028", darkcolor="#1d2028",
                     gripcount=0)
        st.map("Z.Vertical.TScrollbar", background=[("active", "#2a2e38"), ("!active", "#1d2028")])
        self.theme_btn.configure(text=f"THEME: {name.upper()}")
        self.extra_styles()
        if self.page is None:
            try:
                self.images["header"] = tk.PhotoImage(file=asset(t["img"]))
                self.header.configure(image=self.images["header"], height=230)
            except tk.TclError:
                self.header.configure(text=APP.upper(), fg=t["hi"], font=(self.fam, 28, "bold"), height=2)
        if save:
            self.cfg["theme"] = name
            save_config(self.cfg)

    def cycle_theme(self, step):
        i = THEME_NAMES.index(self.theme_name)
        self.apply_theme(THEME_NAMES[(i + step) % len(THEME_NAMES)])

    def update_hints(self):
        if self.pad.connected:
            self.hints.configure(text="CONTROLLER:   A  select     B  back     D-PAD / STICK  move     "
                                      "LB / RB  theme     RIGHT STICK  scroll log" +
                                      ("     START  update ZoneLauncher" if self.self_update else ""))
        else:
            self.hints.configure(text="")

    # -- cards

    def make_games(self, infos):
        dirs = self.cfg.get("dirs_win" if WIN else "dirs", {})
        return [Game(g, dirs.get(g["id"]) or default_folder(g)) for g in infos]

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
        need = self.grid.winfo_reqheight() > self.canvas.winfo_height() + 2
        if need and not self.card_sb.winfo_ismapped():
            self.card_sb.pack(side="right", fill="y")
        elif not need and self.card_sb.winfo_ismapped():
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
        ttk.Label(top, text=g.short.upper(), style="Title.TLabel").pack(side="left")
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
        main = ttk.Button(btns, text="INSTALL", style="Accent.TButton", command=lambda: self.open_game(g))
        main.pack(side="left")
        steam = ttk.Button(btns, text="ADD TO STEAM", command=lambda: self.steam(g))
        steam.pack(side="left", padx=8)
        play = ttk.Button(btns, text="PLAY", command=lambda: self.play(g))
        play.pack(side="right")
        self.widgets[g.info["id"]] = dict(state=state, folder=folder, main=main, steam=steam, play=play)

    def refresh(self):
        roots = steam_roots()
        if FROZEN:
            mine = roots and find_shortcut(roots[0], os.path.abspath(sys.executable)) is not None
            self.self_btn.configure(text="ZONELAUNCHER IN STEAM" if mine else "ADD ZONELAUNCHER TO STEAM",
                                    state="disabled" if self.busy or not roots else "normal")
        if self.self_update:
            self.update_btn.configure(text=f"UPDATE ZONELAUNCHER TO {self.self_update[0]}",
                                      state="disabled" if self.busy else "normal")
            if not self.update_btn.winfo_ismapped():
                self.update_btn.pack(side="right", padx=(0, 8), before=self.self_btn if FROZEN else self.theme_btn)
        for g in self.games:
            w = self.widgets[g.info["id"]]
            w["folder"].configure(text=home_short(g.folder))
            inst = g.installed()
            ver = g.version()
            latest = (g.latest or "").lstrip("v")
            mine = self.job and self.job["g"] is g
            if mine:
                w["state"].configure(text=f"{self.job['verb'].upper()}  {int(self.job['pct'])}%", style="Warn.TLabel")
                w["main"].configure(text="SHOW PROGRESS")
            elif inst:
                newer = bool(latest and ver and version_tuple(latest) > version_tuple(ver))
                w["state"].configure(text=(f"v{ver}  →  v{latest} OUT" if newer else
                                           f"INSTALLED  v{ver}" if ver else "INSTALLED"),
                                     style="Warn.TLabel" if newer else "Ok.TLabel")
                w["main"].configure(text=f"UPDATE TO v{latest}" if newer else "UPDATE")
            else:
                w["state"].configure(text="NOT INSTALLED" + (f"  ·  v{latest}" if latest else ""), style="Off.TLabel")
                w["main"].configure(text="INSTALL")
            in_steam = inst and roots and find_shortcut(roots[0], g.launcher) is not None
            w["steam"].configure(text="IN STEAM" if in_steam else "ADD TO STEAM")
            w["main"].configure(state="normal" if mine or not self.busy else "disabled")
            w["steam"].configure(state="normal" if inst and not self.busy and roots else "disabled")
            # Windows runs the launcher itself; Linux needs Steam (and Proton) for it.
            can_play = inst if WIN else in_steam
            w["play"].configure(state="normal" if can_play and not self.busy else "disabled")

    def check_latest(self):
        rel = latest_release(SELF_REPO) if FROZEN else None
        if rel and version_tuple(rel.get("tag_name")) > version_tuple(VERSION):
            url = next((a["browser_download_url"] for a in rel.get("assets", []) if a.get("name") == SELF_ASSET), None)
            if url:
                self.q.put(("self_update", (rel["tag_name"], url)))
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
        had_focus = self.root.focus_get() is not None
        self.games = self.make_games(found)
        for g in self.games:
            if g.info["id"] in old:
                g.latest = old[g.info["id"]].latest
        new = [g.info["name"] for g in self.games if g.info["id"] not in old]
        self.build_cards()
        if had_focus and not self.dialogs:
            self.first_focus()
        if new and old:
            self.set_status("New: " + ", ".join(new))

    def change_folder(self, g):
        if self.busy:
            return
        start = g.folder if os.path.isdir(g.folder) else os.path.expanduser("~")
        d = filedialog.askdirectory(title=f"Folder for {g.info['name']}", initialdir=start, mustexist=False)
        if not d:
            return
        d = os.path.normpath(d)
        # Picking the game's own folder (or the repo inside it) means "it's here".
        if os.path.basename(d).lower() == g.info.get("sub", g.info["repo"]).lower():
            d = os.path.dirname(d)
        g.folder = d
        self.cfg.setdefault("dirs_win" if WIN else "dirs", {})[g.info["id"]] = d
        save_config(self.cfg)
        self.refresh()

    # -- dialogs (drawn by ZoneLauncher, so they look right and work with a controller)

    def dialog(self, title, text, buttons=(("OK", True),), bad=False, rows=None, width=520):
        """A modal box. buttons: (label, value) pairs, first one highlighted; B/Escape
        picks the last. rows: optional (label, value) list shown as a column of big
        buttons above them (used to pick a disc). Returns the value picked."""
        prev = self.active_top().focus_get()
        top = tk.Toplevel(self.root, bg=BG)
        top.withdraw()
        top.title(title)
        top.transient(self.root)
        top.resizable(False, False)
        result = [buttons[-1][1]]
        frame = ttk.Frame(top, style="Dialog.TFrame", padding=(22, 18))
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=title, style="DBad.TLabel" if bad else "DTitle.TLabel").pack(anchor="w")
        ttk.Label(frame, text=text, style="DText.TLabel", wraplength=width, justify="left").pack(
            anchor="w", pady=(8, 14))

        def pick(v):
            result[0] = v
            top.destroy()

        first = None
        if rows:
            box = ttk.Frame(frame, style="Inner.TFrame")
            box.pack(fill="x", pady=(0, 14))
            for label, value in rows:
                b = ttk.Button(box, text=label, style="Row.TButton", command=lambda v=value: pick(v))
                b.pack(fill="x", pady=3)
                first = first or b
        row = ttk.Frame(frame, style="Inner.TFrame")
        row.pack(fill="x")
        made = []
        for i, (label, value) in enumerate(buttons):
            b = ttk.Button(row, text=label.upper(), style="Accent.TButton" if i == 0 else "TButton",
                           command=lambda v=value: pick(v))
            made.append(b)
        for b in reversed(made):
            b.pack(side="right", padx=(8, 0))
        first = first or made[0]
        top.protocol("WM_DELETE_WINDOW", lambda: pick(buttons[-1][1]))
        top.update_idletasks()
        w, h = top.winfo_reqwidth(), top.winfo_reqheight()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - w) // 2
        y = self.root.winfo_rooty() + max(40, (self.root.winfo_height() - h) // 3)
        top.geometry(f"+{max(0, x)}+{max(0, y)}")
        top.deiconify()
        self.dialogs.append((top, buttons[-1][1], pick))
        try:
            top.wait_visibility()
            top.grab_set()
        except tk.TclError:
            pass
        first.focus_force()
        self.root.wait_window(top)
        self.dialogs = [d for d in self.dialogs if d[0] is not top]
        # Back to where the controller was (the window manager may not give focus back by itself).
        try:
            if prev is not None and prev.winfo_exists() and prev.winfo_viewable():
                prev.focus_force()
            elif not self.dialogs:
                self.root.focus_force()
                self.first_focus()
        except tk.TclError:
            pass
        return result[0]

    def info(self, title, text):
        self.dialog(title, text)

    def error(self, title, text):
        self.dialog(title, text, bad=True)

    def ask(self, title, text, yes="Yes", no="No"):
        return bool(self.dialog(title, text, ((yes, True), (no, False))))

    # -- controller / keyboard navigation

    def active_top(self):
        return self.dialogs[-1][0] if self.dialogs else self.root

    def focusables(self, top):
        out = []

        def walk(w):
            for c in w.winfo_children():
                if isinstance(c, tk.Toplevel):
                    continue
                if isinstance(c, ttk.Button):
                    try:
                        if c.winfo_viewable() and not c.instate(["disabled"]):
                            out.append(c)
                    except tk.TclError:
                        pass
                walk(c)

        walk(top)
        return out

    def first_focus(self):
        if self.dialogs:
            return
        top = self.page if self.page is not None else self.home
        cands = self.focusables(top)
        if self.page is None:
            cards = [w for w in cands if str(w).startswith(str(self.grid))]
            cands = cards or cands
        else:
            accent = [w for w in cands if str(w.cget("style")) == "Accent.TButton"]
            cands = accent or cands
        (cands or [self.root])[0].focus_set()

    def move(self, direction):
        top = self.active_top()
        cands = self.focusables(top)
        if not cands:
            return
        cur = top.focus_get()
        if cur not in cands:
            cands[0].focus_set()
            self.ensure_visible(cands[0])
            return
        vx, vy = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}[direction]
        cx = cur.winfo_rootx() + cur.winfo_width() / 2
        cy = cur.winfo_rooty() + cur.winfo_height() / 2
        best, best_score = None, None
        for c in cands:
            if c is cur:
                continue
            dx = c.winfo_rootx() + c.winfo_width() / 2 - cx
            dy = c.winfo_rooty() + c.winfo_height() / 2 - cy
            along = dx * vx + dy * vy
            if along <= 4:
                continue
            across = abs(dx * vy - dy * vx)
            score = along + across * 2.5
            if best_score is None or score < best_score:
                best, best_score = c, score
        if best is not None:
            best.focus_set()
            self.ensure_visible(best)

    def ensure_visible(self, w):
        if not str(w).startswith(str(self.grid)):
            return
        self.root.update_idletasks()
        total = max(1, self.grid.winfo_height())
        y0 = w.winfo_rooty() - self.grid.winfo_rooty() - 40
        y1 = y0 + w.winfo_height() + 80
        view0 = self.canvas.canvasy(0)
        view1 = view0 + self.canvas.winfo_height()
        if y0 < view0:
            self.canvas.yview_moveto(max(0, y0) / total)
        elif y1 > view1:
            self.canvas.yview_moveto(max(0, y1 - self.canvas.winfo_height()) / total)

    def action(self, a):
        if a in ("up", "down", "left", "right"):
            self.move(a)
        elif a == "a":
            w = self.active_top().focus_get()
            if isinstance(w, ttk.Button) and not w.instate(["disabled"]):
                w.invoke()
        elif a == "b":
            if self.dialogs:
                top, cancel, pick = self.dialogs[-1]
                pick(cancel)
            elif self.page is not None and self.back:
                self.back()
        elif a in ("lb", "rb") and not self.dialogs and self.page is None:
            self.cycle_theme(-1 if a == "lb" else 1)
        elif a == "start" and not self.dialogs and self.self_update and not self.busy and self.page is None:
            self.update_self()
        elif a in ("scroll-", "scroll+"):
            if self.log_view is not None:
                self.log_view.yview_scroll(-1 if a == "scroll-" else 1, "units")
            elif self.page is None:
                self.canvas.yview_scroll(-1 if a == "scroll-" else 1, "units")

    # -- pages (install, progress, finished)

    def poll_pad(self):
        # Next read first: an action can open a dialog, which waits here until it's closed.
        self.root.after(16, self.poll_pad)
        try:
            acts = self.pad.poll()
        except Exception:
            acts = []
        if any(a in ("connected", "disconnected") for a in acts):
            self.update_hints()
        # Only when ZoneLauncher is the window in front.
        if self.root.focus_get() is not None:
            for a in acts:
                if a not in ("connected", "disconnected"):
                    self.action(a)
                    if a in ("a", "b"):
                        break          # a dialog may have opened or closed: the rest belong to the next poll

    # -- install / update

    def game_header(self, g):
        """The game's whole banner, centred in a 1000 x 230 header, its edges faded into the black."""
        key = "banner:" + g.info["repo"]
        if key not in self.images:
            try:
                import base64
                import io
                from PIL import Image
                src = Image.open(game_banner(g.info, g.repo_dir)).convert("RGB")
                w, h = 1000, 230
                sc = min(w / src.width, h / src.height)
                im = src.resize((max(1, round(src.width * sc)), max(1, round(src.height * sc))), Image.LANCZOS)
                mask = Image.new("L", im.size, 255)
                edge = max(6, min(im.size) // 12)
                for i in range(edge):
                    a = int(255 * ((i + 1) / edge) ** 1.5)
                    for box in ((i, 0, i + 1, im.height), (im.width - 1 - i, 0, im.width - i, im.height),
                                (0, im.height - 1 - i, im.width, im.height - i)):
                        mask.paste(min(a, mask.getpixel((box[0], box[1]))), box)
                canvas = Image.new("RGB", (w, h), BG)
                canvas.paste(im, ((w - im.width) // 2, (h - im.height) // 2), mask)
                buf = io.BytesIO()
                canvas.save(buf, "PNG")
                self.images[key] = tk.PhotoImage(data=base64.b64encode(buf.getvalue()))
            except Exception:
                self.images[key] = None
        return self.images[key]

    def show_page(self, g, kind, build):
        if self.page is not None:
            self.page.destroy()
        self.log_view = None
        self.home.pack_forget()
        img = self.game_header(g)
        if img is not None:
            self.header.configure(image=img, height=230)
        self.page = ttk.Frame(self.root, style="Page.TFrame", padding=(28, 4, 28, 0))
        self.page.pack(fill="both", expand=True)
        self.page_kind = kind
        self.set_status("")
        build(self.page)
        self.root.after(50, self.first_focus)

    def show_home(self):
        if self.page is not None:
            self.page.destroy()
            self.page = None
        self.page_kind = None
        self.log_view = None
        self.back = None
        self.apply_theme(self.theme_name, save=False)
        self.home.pack(fill="both", expand=True)
        self.set_status(f"{self.job['g'].short}: {self.job['verb'].lower()}..." if self.job else "Ready.")
        self.refresh()
        self.root.after(50, self.first_focus)

    def section(self, parent, title, note=None):
        f = ttk.Frame(parent, style="Card.TFrame", padding=(16, 12))
        head = ttk.Frame(f, style="Inner.TFrame")
        head.pack(fill="x", pady=(0, 8))
        ttk.Label(head, text=title, style="PSec.TLabel").pack(side="left")
        if note:
            ttk.Label(head, text=note, style="PNote.TLabel").pack(side="right")
        return f

    def open_game(self, g):
        if self.job and self.job["g"] is g:
            return self.progress_page()
        if self.busy:
            return self.info("One at a time", f"{self.job['g'].short} is installing. Its card shows how far it is.")
        self.install_page(g)

    def install_page(self, g, keep=None):
        update = g.has_source() or g.installed()
        latest = (g.latest or latest_tag(g.info["repo"]) or "").lstrip("v")
        sel = keep or {"iso": None, "base": None, "folder": g.folder, "steam": True, "desktop": WIN,
                       "delete_iso": False}
        self.sel = sel
        name = os.path.basename(default_folder(g.info).rstrip("\\/"))
        if keep is not None and "isos" in keep:
            isos = keep["isos"]
        else:
            isos = [] if update or g.has_disc() else find_isos(g.info["name"])
            sel["isos"] = isos
        if keep is None and isos and isos[0][2] > 0:
            sel["iso"] = isos[0][0]
        locs = list_locations()
        here = os.path.normcase(os.path.dirname(g.folder.rstrip("\\/")))
        if keep is None:
            for _, base, _, _ in locs:
                if os.path.normcase(base).rstrip("\\/") == here.rstrip("\\/"):
                    sel["base"] = base
        if keep is not None:
            pass
        elif sel["base"] is None and locs and not os.path.isdir(g.folder):
            sel["base"] = locs[0][1]
            sel["folder"] = os.path.join(locs[0][1], name)
        need = 6 << 30 if (update or g.has_disc()) else 14 << 30

        def build(p):
            top = ttk.Frame(p, style="Page.TFrame")
            top.pack(fill="x")
            ttk.Label(top, text=("UPDATE " if update else "INSTALL ") + g.short.upper(), style="PTitle.TLabel").pack(
                side="left")
            ver = g.version()
            vtext = (f"v{ver} installed   →   v{latest}" if update and ver and latest else
                     f"latest release v{latest}" if latest else "")
            ttk.Label(top, text=vtext, style="PSub.TLabel").pack(side="right", pady=(10, 0))
            ttk.Label(p, text=(f"Gets the latest {g.info['name']} and rebuilds it. Your saves and settings stay; "
                               "it takes 2 to 30 minutes." if update else
                               f"Builds {g.info['name']} on this computer from your own disc. The first build takes "
                               "10 to 30 minutes."), style="PSub.TLabel").pack(anchor="w", pady=(0, 10))
            body = ttk.Frame(p, style="Page.TFrame")
            body.pack(fill="x")
            body.columnconfigure(0, weight=1, uniform="b")
            body.columnconfigure(1, weight=1, uniform="b")

            # 1. Disc
            if update or g.has_disc():
                left = self.section(body, "YOUR DISC")
                ttk.Label(left, text="Not needed: the game's files are already in this install.",
                          style="PText.TLabel", wraplength=400).pack(anchor="w")
                ttk.Label(left, text=f"Installed in {home_short(g.folder)}", style="PNote.TLabel").pack(
                    anchor="w", pady=(6, 0))
            else:
                left = self.section(body, "1   YOUR DISC", f"{len(isos)} found" if isos else None)
                rows = ttk.Frame(left, style="Inner.TFrame")
                rows.pack(fill="x")
                self.iso_btns = []

                def pick_iso(path):
                    sel["iso"] = path
                    for b, pth in self.iso_btns:
                        b.configure(style="Picked.TButton" if pth == path else "Pick.TButton")
                    check()

                shown = isos[:4]
                if sel["iso"] and sel["iso"] not in [i[0] for i in shown]:
                    shown = [(sel["iso"], os.path.getsize(sel["iso"]), 1)] + shown[:3]
                for path, size, score in shown:
                    tag = "   ·   MATCHES " + g.short.upper() if score else ""
                    b = ttk.Button(rows, text=f"{os.path.basename(path)}\n{home_short(os.path.dirname(path))}   ·   "
                                              f"{gb(size)}{tag}",
                                   style="Picked.TButton" if path == sel["iso"] else "Pick.TButton",
                                   command=lambda pth=path: pick_iso(pth))
                    b.pack(fill="x", pady=2)
                    self.iso_btns.append((b, path))
                if not shown:
                    ttk.Label(rows, text="No disc images (.iso) found in your home folder, Downloads, Games or on "
                                         "other drives.", style="PText.TLabel", wraplength=400).pack(anchor="w")

                def browse():
                    f = filedialog.askopenfilename(
                        title=f"Your {g.short} disc image", initialdir=self.cfg.get("iso_dir") or os.path.expanduser("~"),
                        filetypes=[("Xbox 360 disc images", "*.iso *.ISO"), ("All files", "*")])
                    if f:
                        f = os.path.normpath(f)
                        self.cfg["iso_dir"] = os.path.dirname(f)
                        save_config(self.cfg)
                        if f not in [pth for _, pth in self.iso_btns]:
                            isos[:] = [i for i in isos if i[0] != f]
                            isos.insert(0, (f, os.path.getsize(f), 0))
                            sel["iso"] = f
                            self.install_page(g, keep=sel)
                        else:
                            pick_iso(f)

                ttk.Button(left, text="BROWSE...", style="TButton", command=browse).pack(anchor="w", pady=(8, 0))
            left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

            # 2. Location
            right = self.section(body, ("2   " if not (update or g.has_disc()) else "") + "INSTALL LOCATION",
                                 f"needs about {gb(need)}")
            if update:
                ttk.Label(right, text=home_short(g.folder), style="PText.TLabel", wraplength=400).pack(anchor="w")
                try:
                    free = shutil.disk_usage(g.folder).free
                    ttk.Label(right, text=f"{gb(free)} free on that drive", style="PNote.TLabel").pack(anchor="w",
                                                                                                    pady=(6, 0))
                except OSError:
                    pass
            else:
                rows = ttk.Frame(right, style="Inner.TFrame")
                rows.pack(fill="x")
                self.loc_btns = []

                def pick_loc(base, folder=None):
                    sel["base"] = base
                    sel["folder"] = folder or os.path.join(base, name)
                    for b, bs in self.loc_btns:
                        b.configure(style="Picked.TButton" if bs == base else "Pick.TButton")
                    check()

                for label, base, free, total in locs[:4]:
                    b = ttk.Button(rows, text=f"{label}\n{gb(free)} free of {gb(total)}",
                                   style="Picked.TButton" if base == sel["base"] else "Pick.TButton",
                                   command=lambda bs=base: pick_loc(bs))
                    b.pack(fill="x", pady=2)
                    self.loc_btns.append((b, base))

                def other():
                    d = filedialog.askdirectory(title=f"Where to install {g.short}", mustexist=False,
                                                initialdir=os.path.dirname(sel["folder"]) or os.path.expanduser("~"))
                    if not d:
                        return
                    d = os.path.normpath(d)
                    folder = d if os.path.basename(d).lower() == name.lower() else os.path.join(d, name)
                    pick_loc(d, folder)

                ttk.Button(right, text="OTHER FOLDER...", style="TButton", command=other).pack(anchor="w", pady=(8, 0))
                self.dest = ttk.Label(right, text="", style="PText.TLabel", wraplength=420)
                self.dest.pack(anchor="w", pady=(8, 0))
            right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

            # 3. Options
            opts = self.section(p, ("3   " if not (update or g.has_disc()) else "") + "OPTIONS")
            opts.pack(fill="x", pady=(12, 0))
            orow = ttk.Frame(opts, style="Inner.TFrame")
            orow.pack(fill="x")
            self.opt_btns = {}

            def toggle(key):
                sel[key] = not sel[key]
                paint_opts()

            items = [("steam", "Add to Steam when it's done")]
            if WIN:
                items.append(("desktop", "Desktop shortcut"))
            if not (update or g.has_disc()):
                items.append(("delete_iso", "Delete the disc image afterwards"))
            for key, label in items:
                b = ttk.Button(orow, text="", style="Pick.TButton", command=lambda k=key: toggle(k))
                b.pack(side="left", padx=(0, 8))
                self.opt_btns[key] = (b, label)

            def paint_opts():
                for key, (b, label) in self.opt_btns.items():
                    b.configure(text=f"{'ON ' if sel[key] else 'OFF'}    {label}",
                                style="Picked.TButton" if sel[key] else "Pick.TButton")

            paint_opts()

            # Bottom bar
            bottom = ttk.Frame(p, style="Page.TFrame")
            bottom.pack(fill="x", pady=(14, 0))
            self.check_lbl = ttk.Label(bottom, text="", style="POk.TLabel")
            self.check_lbl.pack(side="left")
            self.go_btn = ttk.Button(bottom, text=("UPDATE " if update else "INSTALL ") + g.short.upper(),
                                     style="Accent.TButton", command=lambda: self.start_install(g, update))
            ttk.Button(bottom, text="CANCEL", style="TButton", command=self.show_home).pack(side="right")
            self.go_btn.pack(side="right", padx=(0, 8))

            def check():
                folder = sel["folder"]
                probe = folder
                while probe and not os.path.exists(probe):
                    parent = os.path.dirname(probe)
                    if parent == probe:
                        break
                    probe = parent
                try:
                    free = shutil.disk_usage(probe).free
                except OSError:
                    free = None
                if not update:
                    self.dest.configure(text=f"Installs to   {home_short(folder)}")
                problems = []
                if not update and not g.has_disc() and not sel["iso"]:
                    problems.append("Pick your disc")
                if free is not None and free < need:
                    problems.append(f"Not enough space: {gb(free)} free, about {gb(need)} needed")
                if problems:
                    self.check_lbl.configure(text="   ·   ".join(problems), style="PBad.TLabel")
                else:
                    self.check_lbl.configure(text=f"Ready   ·   {gb(free)} free" if free is not None else "Ready",
                                             style="POk.TLabel")
                self.go_btn.configure(state="disabled" if not update and not g.has_disc() and not sel["iso"]
                                      else "normal")

            check()

        self.back = self.show_home
        self.show_page(g, "install", build)

    def start_install(self, g, update):
        sel = self.sel
        if self.busy:
            return
        if not WIN:
            py = shutil.which("python3", path=child_env().get("PATH"))
            if not py:
                return self.error("python3 is missing", "python3 isn't installed. It comes with SteamOS and Bazzite; "
                                                        "elsewhere install it with your package manager.")
            if not shutil.which("git", path=child_env().get("PATH")):
                return self.error("git is missing", "git isn't installed. It comes with SteamOS and Bazzite; "
                                                    "elsewhere install it with your package manager.")
        folder = sel["folder"]
        if not update:
            repo = os.path.join(folder, g.info.get("sub", g.info["repo"]))
            if os.path.isdir(repo) and os.listdir(repo) and not os.path.isdir(os.path.join(repo, ".git")):
                return self.error("Folder in use", f"{repo} already has other files in it. Choose another place.")
        if os.path.normcase(folder) != os.path.normcase(g.folder):
            g.folder = folder
            self.cfg.setdefault("dirs_win" if WIN else "dirs", {})[g.info["id"]] = folder
            save_config(self.cfg)
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as e:
            return self.error("Can't use that folder", f"{folder}: {e.strerror or e}")
        iso = None if g.has_disc() else sel["iso"]
        self.job = {"g": g, "verb": "Updating" if update else "Installing", "stage": 0, "pct": 0.0,
                    "started": time.time(), "opts": dict(sel), "iso": iso, "cancel": False, "proc": None,
                    "partial": "", "last": "", "rc": None}
        self.busy = True
        self.log_lines = [""]
        os.makedirs(os.path.join(CACHE_DIR, "logs"), exist_ok=True)
        self.logfile = open(os.path.join(CACHE_DIR, "logs", f"{g.info['repo']}-{time.strftime('%Y%m%d-%H%M%S')}.log"),
                            "w", encoding="utf-8", errors="replace")
        threading.Thread(target=self.run_job, args=(g,), daemon=True).start()
        self.progress_page()
        self.root.after(1000, self.tick)

    STEPS = [("tools", "Getting the build tools"), ("source", "Downloading the source code"),
             ("disc", "Reading the game files"), ("recompile", "Recompiling the game"),
             ("build", "Building")]
    STEP_RANGE = [(0, 8), (8, 18), (18, 34), (34, 46), (46, 99)]

    def progress_page(self):
        j = self.job
        g = j["g"]

        def build(p):
            top = ttk.Frame(p, style="Page.TFrame")
            top.pack(fill="x")
            ttk.Label(top, text=f"{j['verb'].upper()} {g.short.upper()}", style="PTitle.TLabel").pack(side="left")
            self.pct_lbl = ttk.Label(top, text="", style="Pct.TLabel")
            self.pct_lbl.pack(side="right")
            ttk.Label(p, text=f"to {home_short(g.folder)}", style="PSub.TLabel").pack(anchor="w", pady=(0, 10))
            self.bar = ttk.Progressbar(p, mode="determinate", maximum=100, style="Big.Horizontal.TProgressbar")
            self.bar.pack(fill="x")
            info = ttk.Frame(p, style="Page.TFrame")
            info.pack(fill="x", pady=(6, 10))
            self.now_lbl = ttk.Label(info, text="", style="PDim.TLabel")
            self.now_lbl.pack(side="left")
            self.time_lbl = ttk.Label(info, text="", style="PDim.TLabel")
            self.time_lbl.pack(side="right")
            steps = self.section(p, "STEPS")
            steps.pack(fill="x")
            self.step_rows = []
            for i, (_, label) in enumerate(self.STEPS):
                r = ttk.Frame(steps, style="Inner.TFrame")
                r.pack(fill="x", pady=3)
                c = tk.Canvas(r, width=22, height=22, bg=CARD, highlightthickness=0, bd=0)
                c.pack(side="left")
                lbl = ttk.Label(r, text=label, style="Step.TLabel")
                lbl.pack(side="left", padx=10)
                st = ttk.Label(r, text="", style="StepState.TLabel")
                st.pack(side="right")
                self.step_rows.append((c, lbl, st))
            self.details = tk.Frame(p, bg=BG, highlightthickness=1, highlightbackground=self.theme["border"])
            self.log_view = tk.Text(self.details, bg="#05060a", fg="#b8bec8", relief="flat", bd=8, height=8,
                                    font=("Consolas" if WIN else "monospace", 9), wrap="char", state="disabled",
                                    highlightthickness=0, takefocus=0)
            sb = ttk.Scrollbar(self.details, command=self.log_view.yview, style="Z.Vertical.TScrollbar")
            self.log_view.configure(yscrollcommand=sb.set)
            sb.pack(side="right", fill="y")
            self.log_view.pack(side="left", fill="both", expand=True)
            self.log_view.configure(state="normal")
            self.log_view.insert("end", "\n".join(self.log_lines))
            self.log_view.see("end")
            self.log_view.configure(state="disabled")
            bottom = ttk.Frame(p, style="Page.TFrame")
            bottom.pack(side="bottom", fill="x", pady=(10, 0))
            self.det_btn = ttk.Button(bottom, text="SHOW DETAILS", style="TButton", command=self.toggle_details)
            self.det_btn.pack(side="left")
            ttk.Button(bottom, text="CANCEL", style="TButton", command=self.cancel).pack(side="right")
            ttk.Button(bottom, text="KEEP GOING IN THE BACKGROUND", style="Accent.TButton",
                       command=self.show_home).pack(side="right", padx=(0, 8))
            if self.cfg.get("details"):
                self.details.pack(fill="both", expand=True, pady=(10, 0), before=bottom)
                self.det_btn.configure(text="HIDE DETAILS")
            self.paint_progress()

        self.back = self.show_home
        self.show_page(g, "progress", build)

    def toggle_details(self):
        if self.details.winfo_ismapped():
            self.details.pack_forget()
            self.det_btn.configure(text="SHOW DETAILS")
            self.cfg["details"] = False
        else:
            self.details.pack(fill="both", expand=True, pady=(10, 0), before=self.det_btn.master)
            self.det_btn.configure(text="HIDE DETAILS")
            self.log_view.see("end")
            self.cfg["details"] = True
        save_config(self.cfg)

    def paint_step(self, c, state):
        c.delete("all")
        t = self.theme
        if state == "done":
            c.create_oval(2, 2, 20, 20, fill=OK, outline=OK)
            c.create_line(6, 11, 9.5, 15, 16, 7, fill="#08140c", width=2.4, capstyle="round", joinstyle="round")
        elif state == "active":
            c.create_oval(2, 2, 20, 20, outline=t["accent"], width=2)
            r = 4 + (int(time.time() * 2) % 2)
            c.create_oval(11 - r, 11 - r, 11 + r, 11 + r, fill=t["accent"], outline=t["accent"])
        elif state == "failed":
            c.create_oval(2, 2, 20, 20, fill=BAD, outline=BAD)
            c.create_line(7, 7, 15, 15, fill="#1a0505", width=2.4, capstyle="round")
            c.create_line(15, 7, 7, 15, fill="#1a0505", width=2.4, capstyle="round")
        else:
            c.create_oval(3, 3, 19, 19, outline="#3a3f4a", width=2)

    def paint_progress(self):
        j = self.job
        if j is None or self.page_kind != "progress":
            return
        failed = j["rc"] not in (None, 0)
        for i, (c, lbl, st) in enumerate(self.step_rows):
            if i < j["stage"] or (j["rc"] == 0):
                state, text, style = "done", "Done", "StepDone.TLabel"
            elif i == j["stage"]:
                state, text, style = ("failed", "Failed", "StepOn.TLabel") if failed else \
                    ("active", "In progress", "StepOn.TLabel")
            else:
                state, text, style = "pending", "", "Step.TLabel"
            self.paint_step(c, state)
            lbl.configure(style=style)
            st.configure(text=text)
        self.bar.configure(value=j["pct"])
        self.pct_lbl.configure(text=f"{int(j['pct'])}%")
        last = j["last"].strip()
        self.now_lbl.configure(text=(last[:110] + "...") if len(last) > 110 else last)
        mins, secs = divmod(int(time.time() - j["started"]), 60)
        self.time_lbl.configure(text=f"{mins}:{secs:02d} elapsed")

    def tick(self):
        if self.job is None or self.job["rc"] is not None:
            return
        self.paint_progress()
        if self.page is None:
            self.refresh_job_card()
        self.root.after(500, self.tick)

    def refresh_job_card(self):
        j = self.job
        if j:
            w = self.widgets.get(j["g"].info["id"])
            if w:
                w["state"].configure(text=f"{j['verb'].upper()}  {int(j['pct'])}%", style="Warn.TLabel")

    def track(self, text):
        """Follow the installer's output: which step it's on and how far."""
        j = self.job
        if j is None:
            return
        data = j["partial"] + text.replace("\r\n", "\n")
        lines = data.split("\n")
        j["partial"] = lines.pop()
        tail = j["partial"].split("\r")[-1].strip()
        if tail:
            j["last"] = tail
        for line in lines:
            line = line.split("\r")[-1]
            if line.strip():
                j["last"] = line.strip()
            if line.startswith("==> "):
                msg = line[4:].strip().lower()
                stage = None
                if msg.startswith("tool") or msg.startswith("checking tool") or msg.startswith("checking the tool"):
                    stage = 0
                elif msg.startswith("source") or msg.startswith("submodule") or "source code" in msg:
                    stage = 1
                elif msg == "building" or msg.startswith("game files"):
                    stage = 2
                elif msg.startswith("building the recompiler") or msg.startswith("configuring") or \
                        msg.startswith("recompiling"):
                    stage = 3
                elif msg.startswith("building"):
                    stage = 4
                if stage is not None and stage > j["stage"]:
                    j["stage"] = stage
                    j["pct"] = max(j["pct"], self.STEP_RANGE[stage][0])
            m = re.match(r"\s*\[(\d+)/(\d+)\]", line)
            if m and int(m.group(2)) > 0:
                lo, hi = self.STEP_RANGE[j["stage"]]
                j["pct"] = max(j["pct"], lo + (hi - lo) * int(m.group(1)) / int(m.group(2)))
            m = re.match(r"\s*(\d{1,3})%", line)
            if m and j["stage"] >= 2:
                lo, hi = self.STEP_RANGE[j["stage"]]
                j["pct"] = max(j["pct"], lo + (hi - lo) * min(100, int(m.group(1))) / 100)

    def run_job(self, g):
        j = self.job
        rc = 1
        try:
            if WIN:
                rc = windows_install(g.info, g.folder, j["iso"], lambda t: self.q.put(("out", t)),
                                     lambda: j["cancel"])
            else:
                rc = self.job_linux(g, j["iso"])
        except Exception as e:
            self.q.put(("out", f"\n{e}\n"))
            j["error"] = str(e)
        finally:
            j["proc"] = None
            self.q.put(("done", (g, rc)))

    def job_linux(self, g, iso):
        j = self.job
        py = shutil.which("python3", path=child_env().get("PATH"))
        repo = g.info["repo"]
        tag = g.latest or latest_tag(repo)
        script = None
        for ref in ([tag] if tag else []) + ["main"]:
            try:
                script = fetch(f"https://raw.githubusercontent.com/{OWNER}/{repo}/{ref}/tools/setup_linux.py")
                self.q.put(("out", f"setup_linux.py from {repo} ({ref})\n"))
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
        self.q.put(("out", "   $ " + " ".join(cmd) + "\n"))
        if j["cancel"]:
            raise RuntimeError("Cancelled.")
        j["proc"] = subprocess.Popen(cmd, cwd=g.folder, env=child_env(), stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
        fd = j["proc"].stdout.fileno()
        while True:
            chunk = os.read(fd, 4096)
            if not chunk:
                break
            self.q.put(("out", chunk.decode("utf-8", "replace")))
        return j["proc"].wait()

    def stop_proc(self):
        j = self.job
        if not j:
            return
        j["cancel"] = True
        p = j.get("proc") or (windows_install.proc if WIN else None)
        if p and p.poll() is None:
            try:
                if WIN:     # the build's own programs (ninja, clang) too
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], creationflags=NO_WINDOW,
                                   capture_output=True, timeout=30)
                else:
                    os.killpg(p.pid, signal.SIGTERM)
            except (OSError, subprocess.SubprocessError):
                pass

    def cancel(self):
        if self.job and self.job["rc"] is None and self.ask(
                "Stop?", f"Stop {self.job['verb'].lower()} {self.job['g'].short}? You can start again later; "
                         "what's done so far is kept.", "Stop", "Keep going"):
            self.stop_proc()

    def finished(self, g, rc):
        j = self.job
        j["rc"] = rc if rc is not None else 1
        if self.logfile:
            self.logfile.close()
            self.logfile = None
        ok = rc == 0 and g.installed()
        if ok:
            j["stage"], j["pct"] = len(self.STEPS), 100
            opts = j["opts"]
            if opts.get("delete_iso") and j["iso"] and g.has_disc():
                try:
                    os.remove(j["iso"])
                    j["deleted_iso"] = True
                except OSError:
                    pass
            if WIN and opts.get("desktop"):
                try:
                    make_shortcut(os.path.join(desktop_dir(), g.info["name"] + ".lnk"), g.launcher, g.info["name"])
                except Exception:
                    pass
        self.busy = False
        self.job_done = j
        self.job = None
        self.finish_page(g, ok, j)
        if ok and j["opts"].get("steam"):
            roots = steam_roots()
            if roots and find_shortcut(roots[0], g.launcher) is None:
                self.root.after(400, lambda: (self.steam(g), self.page_kind == "finish" and self.finish_page(g, ok, j)))

    def finish_page(self, g, ok, j):
        cancelled = j.get("cancel")
        mins = max(1, round((time.time() - j["started"]) / 60))

        def build(p):
            top = ttk.Frame(p, style="Page.TFrame")
            top.pack(fill="x", pady=(10, 0))
            c = tk.Canvas(top, width=56, height=56, bg=BG, highlightthickness=0, bd=0)
            c.pack(side="left", padx=(0, 16))
            if ok:
                c.create_oval(3, 3, 53, 53, fill=OK, outline=OK)
                c.create_line(16, 29, 25, 38, 41, 19, fill="#08140c", width=5, capstyle="round", joinstyle="round")
                title = f"{g.short.upper()} IS READY"
            elif cancelled:
                c.create_oval(3, 3, 53, 53, outline=DIM, width=3)
                c.create_line(22, 18, 22, 38, fill=DIM, width=5, capstyle="round")
                c.create_line(34, 18, 34, 38, fill=DIM, width=5, capstyle="round")
                title = f"{j['verb'][:-3].upper()}E STOPPED" if j["verb"] == "Updating" else "INSTALL STOPPED"
            else:
                c.create_oval(3, 3, 53, 53, fill=BAD, outline=BAD)
                c.create_line(19, 19, 37, 37, fill="#1a0505", width=5, capstyle="round")
                c.create_line(37, 19, 19, 37, fill="#1a0505", width=5, capstyle="round")
                title = f"{g.short.upper()} DIDN'T {'UPDATE' if j['verb'] == 'Updating' else 'INSTALL'}"
            words = ttk.Frame(top, style="Page.TFrame")
            words.pack(side="left", fill="x")
            ttk.Label(words, text=title, style="PTitle.TLabel").pack(anchor="w")
            if ok:
                ver = g.version()
                sub = (f"{'Updated' if j['verb'] == 'Updating' else 'Installed'}"
                       f"{' v' + ver if ver else ''} in {home_short(g.folder)}, in {mins} minute{'s' if mins != 1 else ''}.")
            elif cancelled:
                sub = "Nothing is lost: starting again carries on from what's already done."
            else:
                sub = "Something went wrong. The details below say what."
            ttk.Label(words, text=sub, style="PSub.TLabel").pack(anchor="w")

            box = self.section(p, "WHAT'S NEXT" if ok else "DETAILS")
            box.pack(fill="both", expand=not ok, pady=(16, 0))
            if ok:
                notes = []
                if WIN:
                    notes.append("Play starts the game's launcher. Its settings, mods and updates are all in there.")
                else:
                    notes.append("Play starts it through Steam (it runs with Proton). In Game Mode it's under "
                                 "Library > Non-Steam.")
                if j.get("deleted_iso"):
                    notes.append("The disc image was deleted, as asked: the game's files are in the install now.")
                if j["opts"].get("desktop") and WIN:
                    notes.append("There's a shortcut to it on the desktop.")
                notes.append("When there's an update, its card here shows UPDATE TO vX.")
                for n in notes:
                    ttk.Label(box, text=n, style="PText.TLabel", wraplength=880).pack(anchor="w", pady=2)
            else:
                lines = [l for l in self.log_lines if l.strip()][-14:]
                err = j.get("error")
                if err:
                    ttk.Label(box, text=err, style="PText.TLabel", wraplength=880).pack(anchor="w", pady=(0, 8))
                t = tk.Text(box, bg="#05060a", fg="#b8bec8", relief="flat", bd=8, height=10,
                            font=("Consolas" if WIN else "monospace", 9), wrap="char", highlightthickness=0,
                            takefocus=0)
                t.insert("end", "\n".join(lines))
                t.configure(state="disabled")
                t.pack(fill="both", expand=True)
                self.log_view = t

            bottom = ttk.Frame(p, style="Page.TFrame")
            bottom.pack(fill="x", pady=(14, 0)) if ok else bottom.pack(side="bottom", fill="x", pady=(12, 0),
                                                                         before=box)
            ttk.Button(bottom, text="DONE", style="TButton", command=self.show_home).pack(side="right")
            if ok:
                roots = steam_roots()
                in_steam = roots and find_shortcut(roots[0], g.launcher) is not None
                can_play = WIN or in_steam
                ttk.Button(bottom, text="OPEN FOLDER", style="TButton",
                           command=lambda: open_path(g.folder)).pack(side="right", padx=(0, 8))
                ttk.Button(bottom, text="IN STEAM" if in_steam else "ADD TO STEAM", style="TButton",
                           command=lambda: (self.steam(g), self.finish_page(g, ok, j)),
                           state="disabled" if in_steam or not roots else "normal").pack(side="right", padx=(0, 8))
                ttk.Button(bottom, text="PLAY", style="Accent.TButton", command=lambda: self.play(g),
                           state="normal" if can_play else "disabled").pack(side="right", padx=(0, 8))
            else:
                ttk.Button(bottom, text="OPEN LOG FOLDER", style="TButton",
                           command=lambda: open_path(os.path.join(CACHE_DIR, "logs"))).pack(side="right", padx=(0, 8))
                ttk.Button(bottom, text="TRY AGAIN", style="Accent.TButton",
                           command=lambda: self.install_page(g)).pack(side="right", padx=(0, 8))

        self.back = self.show_home
        self.show_page(g, "finish", build)

    # -- log / status

    def update_self(self):
        if not self.self_update or self.busy or not FROZEN:
            return
        tag, url = self.self_update
        if not self.ask("Update ZoneLauncher", f"ZoneLauncher {tag} is out (you have v{VERSION}).\n\n"
                                               "Download it now? ZoneLauncher restarts when it's done.",
                        "Update", "Later"):
            return
        exe = os.path.abspath(sys.executable)
        new = exe + ".new"
        self.busy = True
        self.refresh()
        self.set_status(f"Downloading ZoneLauncher {tag}...")

        def prog(done, total):
            if total:
                self.q.put(("progress", done * 100 / total))

        def work():
            try:
                download(url, new, prog)
                self.q.put(("self_ready", None))
            except Exception as e:
                self.q.put(("self_failed", str(e)))

        threading.Thread(target=work, daemon=True).start()

    def self_ready(self):
        exe = os.path.abspath(sys.executable)
        new = exe + ".new"
        try:
            if WIN:
                old = exe + ".old"           # a running .exe can be renamed, not overwritten
                try:
                    os.remove(old)
                except OSError:
                    pass
                os.replace(exe, old)
                os.replace(new, exe)
            else:
                os.chmod(new, 0o755)
                os.replace(new, exe)         # the running copy carries on until it exits
            spawn([exe])
        except OSError as e:
            return self.self_failed(f"{e}. Download it from github.com/{OWNER}/{SELF_REPO}/releases instead.")
        self.root.destroy()

    def self_failed(self, why):
        self.busy = False
        self.refresh()
        self.set_status("The update didn't work.")
        self.error("Update failed", f"ZoneLauncher couldn't update itself: {why}")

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
        how = "" if WIN else ", set to run with Proton Experimental"
        self.add_shortcut(g.info["name"], g.launcher, art, proton=not WIN,
                          done=f"{g.info['name']} is in your Steam library (Non-Steam games), with its artwork{how}.")

    def steam_self(self):
        if self.busy or not FROZEN:
            return
        try:
            art = launcher_art()
        except Exception as e:
            art = {}
            self.write_log(f"Couldn't make the Steam artwork: {e}\n")
        where = "Big Picture" if WIN else "Game Mode"
        self.add_shortcut(APP, os.path.abspath(sys.executable), art, proton=False,
                          done=f"ZoneLauncher is in your Steam library (Non-Steam games), so you can open it from "
                               f"{where} and use it with a controller.")

    def add_shortcut(self, name, exe, art, proton, done):
        roots = steam_roots()
        if not roots:
            return self.error("Steam not found", "Install Steam and sign in once, then try again.")
        if in_game_mode():
            self.set_status("Ready.")
            return self.info("Desktop Mode needed", "Steam has to restart to add a game, which would end Game Mode.\n\n"
                                                    "Switch to Desktop Mode, open ZoneLauncher there and press "
                                                    "Add to Steam.")
        root = roots[0]
        if steam_running():
            if not self.ask("Close Steam?", "Steam has to close for a moment while this is added (otherwise it "
                                            "overwrites the change). It's started again afterwards.",
                            "Close Steam", "Cancel"):
                self.set_status("Ready.")
                return
            self.set_status("Closing Steam...")
            try:
                spawn(steam_command(root) + ["-shutdown"])
            except OSError:
                pass
            deadline = time.time() + 40
            while steam_running() and time.time() < deadline:
                self.root.update()
                time.sleep(0.25)
            if steam_running():
                self.set_status("Ready.")
                return self.error("Steam didn't close", "Quit Steam (Steam > Exit), then try again.")
            time.sleep(1)
            restart = True
        else:
            restart = False
        try:
            add_to_steam(root, name, exe, art, proton=proton)
        except Exception as e:
            self.set_status("Ready.")
            return self.error("Couldn't add it to Steam", str(e))
        self.set_status(f"{name} added to Steam.")
        if restart:
            try:
                spawn(steam_command(root))
            except OSError:
                pass
        self.refresh()
        self.info("Added to Steam", done + ("" if WIN else "\n\nIn Game Mode: Library > Non-Steam."))

    def play(self, g):
        if WIN:
            if g.installed():
                spawn([g.launcher], cwd=os.path.dirname(g.launcher))
            return
        roots = steam_roots()
        aid = find_shortcut(roots[0], g.launcher) if roots else None
        if aid is not None:
            open_path(f"steam://rungameid/{(aid << 32) | 0x02000000}")

    # -- log / status

    def write_log(self, text):
        if self.logfile:
            self.logfile.write(text.replace("\r", "\n"))
        self.track(text)
        lines = self.log_lines
        for part in re.split(r"(\r\n|\r|\n)", text):
            if part in ("\n", "\r\n"):
                lines.append("")
            elif part == "\r":
                lines[-1] = ""
            elif part:
                lines[-1] += part
        if len(lines) > 5000:
            del lines[:1000]
        v = self.log_view
        if v is not None and self.page_kind == "progress":
            try:
                v.configure(state="normal")
                for part in re.split(r"(\r\n|\r|\n)", text):
                    if part in ("\n", "\r\n"):
                        v.insert("end", "\n")
                    elif part == "\r":
                        v.delete("end-1c linestart", "end-1c")
                    elif part:
                        v.insert("end", part)
                if int(v.index("end-1c").split(".")[0]) > 5000:
                    v.delete("1.0", "1000.0")
                v.see("end")
                v.configure(state="disabled")
            except tk.TclError:
                pass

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
                    if self.page is None:
                        self.refresh()
                elif kind == "done":
                    self.finished(*val)
                elif kind == "self_update":
                    self.self_update = val
                    self.refresh()
                    self.update_hints()
                    self.set_status(f"ZoneLauncher {val[0]} is out: press Update at the top.")
                elif kind == "progress":
                    self.set_status(f"Downloading ZoneLauncher... {int(val)}%")
                elif kind == "self_ready":
                    self.self_ready()
                    return
                elif kind == "self_failed":
                    self.self_failed(val)
        except queue.Empty:
            pass
        except tk.TclError:
            return
        self.root.after(100, self.pump)

    def on_close(self):
        if self.busy and self.job:
            if not self.ask("Quit?", f"{self.job['g'].short} is still {self.job['verb'].lower()}. Stop it and quit?",
                            "Quit", "Keep going"):
                return
            self.stop_proc()
        self.root.destroy()


def register_desktop_entry():
    """Put ZoneLauncher in the app menu (Linux) or Start menu (Windows), pointing at
    wherever this file is now."""
    if not FROZEN:
        return
    exe = os.path.abspath(sys.executable)
    try:
        if WIN:
            old = exe + ".old"                  # left behind by an update
            if os.path.exists(old):
                try:
                    os.remove(old)
                except OSError:
                    pass
            cfg = load_config()
            lnk = os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs",
                               "ZoneLauncher.lnk")
            if cfg.get("start_menu") == exe and os.path.exists(lnk):
                return
            ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:ZL_LNK);"
                  "$s.TargetPath=$env:ZL_EXE;$s.WorkingDirectory=Split-Path $env:ZL_EXE;"
                  "$s.Description='Install and update zonehammer''s Xbox 360 recomps';$s.Save()")
            env = child_env()
            env["ZL_LNK"], env["ZL_EXE"] = lnk, exe
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], env=env,
                           creationflags=NO_WINDOW, timeout=30, capture_output=True)
            if os.path.exists(lnk):
                cfg["start_menu"] = exe
                save_config(cfg)
            return
        data = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
        icon_dir = os.path.join(data, "icons", "hicolor", "256x256", "apps")
        apps = os.path.join(data, "applications")
        os.makedirs(icon_dir, exist_ok=True)
        os.makedirs(apps, exist_ok=True)
        shutil.copyfile(asset("icon.png"), os.path.join(icon_dir, "zonelauncher.png"))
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
    if WIN:
        try:                                     # its own taskbar icon, not Python's
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("zonehammer.ZoneLauncher")
        except Exception:
            pass
    register_desktop_entry()
    root = tk.Tk(className=APP)
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
