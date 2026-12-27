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
controller (D-pad/stick to move, A to choose, B to go back, LB/RB to switch game).
shelf.py has the shelf and its cases, styles.py the styles, gameinfo.py the facts and colours of
each game, artwork.py the pictures from the repos, looks.py colours for a new recomp, ui.py the drawing.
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
import urllib.error
import urllib.request
import zlib

import tkinter as tk
from tkinter import filedialog

import artwork
import gameinfo
import looks
import shelf
import styles
import ui

APP = "ZoneLauncher"
VERSION = "3.1.0"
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
    {"id": "Fracture-recomp", "name": "Fracture Recompiled", "repo": "Fracture-recomp",
     "sub": "fracture-recomp", "dir": "~/Fracture-Recomp", "exe": "FractureLauncher.exe"},
    {"id": "Splatterhouse-recomp", "name": "Splatterhouse Recompiled", "repo": "Splatterhouse-recomp",
     "sub": "splatterhouse-recomp", "dir": "~/Splatterhouse-Recomp", "exe": "SplatterhouseLauncher.exe"},
    {"id": "neverdead-recomp", "name": "NeverDead Recompiled", "repo": "neverdead-recomp",
     "sub": "neverdead-recomp", "dir": "~/NeverDead-Recomp", "exe": "NeverDeadLauncher.exe"},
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


# Who is asking, and where to find out more: Wikidata wants both.
AGENT = f"{APP}/{VERSION} (https://github.com/{OWNER}/{SELF_REPO})"


def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def download(url, path, progress=None):
    """Download to path (through a .part file); progress(done_bytes, total_bytes)."""
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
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
            info["branch"] = branch
            info["created"] = (r.get("created_at") or "")[:10]
            info["pushed"] = r.get("pushed_at") or ""       # new artwork is looked for after a push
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


def game_file(info, repo_dir, names, network=True, days=3):
    """The first of these files that a game's repo has, as a path on this computer:
    from the cache, downloaded when that's old, or from the install. None if it has none.
    A file that isn't there is looked for again after an hour: a new recomp often gets its
    artwork just after its first release."""
    cache = os.path.join(CACHE_DIR, "looks", info["repo"])
    for n in names:
        p = os.path.join(cache, n.replace("/", "-"))
        gone = p + ".none"
        mark = p if os.path.isfile(p) else gone if os.path.exists(gone) else None
        fresh = mark and time.time() - os.path.getmtime(mark) < (min(3600, days * 86400) if mark == gone else days * 86400)
        if network and not fresh:
            try:
                data = fetch(f"https://raw.githubusercontent.com/{OWNER}/{info['repo']}/"
                             f"{info.get('branch', 'main')}/{n}", timeout=15)
                os.makedirs(cache, exist_ok=True)
                with open(p + ".part", "wb") as f:
                    f.write(data)
                os.replace(p + ".part", p)
                if os.path.exists(gone):
                    os.remove(gone)
                return p
            except urllib.error.HTTPError as e:
                if e.code == 404:           # it isn't in the repo (any more)
                    os.makedirs(cache, exist_ok=True)
                    open(gone, "w").close()
                    if os.path.isfile(p):
                        os.remove(p)
                    continue
            except Exception:
                pass
        if os.path.isfile(p):
            return p
    for n in names:
        p = os.path.join(repo_dir, *n.split("/"))
        if os.path.isfile(p):
            return p
    return None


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
        # On Windows the program is looked up on ZoneLauncher's own PATH, not
        # env's, so a tool downloaded into tools\ (Git on a PC without it) would
        # not be found: resolve it against env's PATH first.
        if os.name == "nt" and not os.path.isabs(cmd[0]):
            cmd = [shutil.which(cmd[0], path=env.get("PATH")) or cmd[0]] + list(cmd[1:])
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
            os.environ.setdefault("SDL_NO_SIGNAL_HANDLERS", "1")     # so closing it from outside works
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


# ---------------------------------------------------------------- Linux: playing without adding the game to Steam

def steam_libraries(root):
    """Every folder Steam installs to, the main one first."""
    libs = [root]
    for f in ("steamapps/libraryfolders.vdf", "config/libraryfolders.vdf"):
        try:
            with open(os.path.join(root, f), encoding="utf-8", errors="replace") as h:
                libs += re.findall(r'"path"\s+"([^"]+)"', h.read())
        except OSError:
            pass
    out = []
    for lib in libs:
        if os.path.isdir(os.path.join(lib, "steamapps")) and os.path.realpath(lib) not in map(os.path.realpath, out):
            out.append(lib)
    return out


def proton_rank(folder):
    """Experimental first (what Add to Steam sets too), then the newest numbered one, then the rest."""
    name = os.path.basename(folder)
    num = tuple(int(x) for x in re.findall(r"\d+", name))
    if name == "Proton - Experimental":
        return 3, num
    return (2 if re.fullmatch(r"Proton \d+\.\d+.*", name) else 1 if name.startswith("GE-Proton") else 0), num


def find_protons(roots):
    """Folders of the Protons on this computer, best first."""
    places = [os.path.join(lib, "steamapps", "common") for r in roots for lib in steam_libraries(r)]
    places += [os.path.join(r, "compatibilitytools.d") for r in roots]
    places += [os.path.expanduser("~/.local/share/Steam/compatibilitytools.d"), "/usr/share/steam/compatibilitytools.d"]
    found = []
    for place in places:
        try:
            names = os.listdir(place)
        except OSError:
            continue
        for n in names:
            d = os.path.join(place, n)
            if os.path.isfile(os.path.join(d, "proton")) and d not in found:
                found.append(d)
    return sorted(found, key=proton_rank, reverse=True)


def proton_runtime(proton, roots):
    """(the Steam Linux Runtime this Proton asks for, or None; whether it asks for one)."""
    try:
        with open(os.path.join(proton, "toolmanifest.vdf"), encoding="utf-8", errors="replace") as f:
            need = re.search(r'"require_tool_appid"\s+"(\d+)"', f.read())
    except OSError:
        need = None
    if not need:
        return None, False
    for lib in (lib for r in roots for lib in steam_libraries(r)):
        try:
            with open(os.path.join(lib, "steamapps", f"appmanifest_{need.group(1)}.acf"), encoding="utf-8",
                      errors="replace") as f:
                name = re.search(r'"installdir"\s+"([^"]+)"', f.read())
        except OSError:
            continue
        d = os.path.join(lib, "steamapps", "common", name.group(1)) if name else ""
        if os.path.isfile(os.path.join(d, "_v2-entry-point")):
            return d, True
    return None, True


def proton_command(g):
    """(command, environment) that starts a game's launcher with Proton, as Steam itself would.
    None if there's no Proton here."""
    roots = steam_roots()
    env = child_env()
    data = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"),
                        "zonelauncher", "proton", g.id)
    best = [(d, *proton_runtime(d, roots)) for d in find_protons(roots)]
    # One that has all it needs, before a better one that's missing its runtime.
    best.sort(key=lambda b: bool(b[2] and not b[1]))
    if best:
        proton, runtime, _ = best[0]
        os.makedirs(data, exist_ok=True)
        libs = [lib for r in roots for lib in steam_libraries(r)]
        env.update(STEAM_COMPAT_DATA_PATH=data,
                   STEAM_COMPAT_CLIENT_INSTALL_PATH=roots[0] if roots else data,
                   STEAM_COMPAT_INSTALL_PATH=g.repo_dir,
                   STEAM_COMPAT_LIBRARY_PATHS=":".join(libs + [g.folder]),
                   STEAM_COMPAT_TOOL_PATHS=":".join(d for d in (proton, runtime) if d))
        # In Game Mode these are ZoneLauncher's own, and have to stay: they put the game's window on the screen.
        env.setdefault("SteamAppId", "0")
        env.setdefault("SteamGameId", env["SteamAppId"])
        cmd = [os.path.join(proton, "proton"), "waitforexitandrun", g.launcher]
        if runtime:
            cmd = [os.path.join(runtime, "_v2-entry-point"), "--verb=waitforexitandrun", "--"] + cmd
        return cmd, env
    umu = shutil.which("umu-run", path=env.get("PATH"))
    if umu:                             # gets a Proton of its own the first time
        os.makedirs(data, exist_ok=True)
        env.update(WINEPREFIX=os.path.join(data, "pfx"), GAMEID="umu-default")
        env.setdefault("STEAM_COMPAT_LIBRARY_PATHS", g.folder)
        return [umu, g.launcher], env
    return None


def in_game_mode():
    if WIN:
        return False
    env = os.environ
    return (env.get("XDG_CURRENT_DESKTOP", "").lower() == "gamescope" or "GAMESCOPE_WAYLAND_DISPLAY" in env
            or env.get("SteamGamepadUI") == "1")


# ---------------------------------------------------------------- the window

PAGES = f"https://github.com/{OWNER}"


def asset(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "assets", name)


def game_running(folder, windows=False):
    """Is anything running from inside this game's folder? (Its launcher, the game, or Proton running them.)
    windows=True, on Linux: only the launcher or game itself, not Proton getting ready to start it."""
    real = os.path.normcase(os.path.realpath(folder)).rstrip("\\/")
    if WIN:
        import ctypes
        from ctypes import wintypes
        k32, psapi = ctypes.windll.kernel32, ctypes.windll.psapi
        pids = (wintypes.DWORD * 4096)()
        got = wintypes.DWORD()
        if not psapi.EnumProcesses(pids, ctypes.sizeof(pids), ctypes.byref(got)):
            return False
        buf = ctypes.create_unicode_buffer(1024)
        me = os.getpid()
        for pid in pids[:got.value // ctypes.sizeof(wintypes.DWORD)]:
            if not pid or pid == me:
                continue
            h = k32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                continue
            try:
                n = wintypes.DWORD(len(buf))
                if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) and \
                        os.path.normcase(buf.value).startswith(real + os.sep):
                    return True
            finally:
                k32.CloseHandle(h)
        return False
    # Linux: the folder shows up in the command line of Steam's reaper, Proton and the game,
    # as a Linux path or as Wine's Z:\ one.
    # Both the path as given and as resolved: on Bazzite /home is a link to /var/home.
    paths = {real.lower(), os.path.abspath(folder).rstrip("/").lower()}
    needles = [n for d in paths for n in ([] if windows else [d + "/"]) + ["z:" + d.replace("/", "\\") + "\\"]]
    me = str(os.getpid())
    try:
        pids = [d for d in os.listdir("/proc") if d.isdigit() and d != me]
    except OSError:
        return False
    for pid in pids:
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                cmd = f.read().replace(b"\0", b" ").decode("utf-8", "replace").lower()
        except OSError:
            continue
        if any(n in cmd for n in needles):
            return True
    return False


class Game:
    def __init__(self, info, folder):
        self.info = info
        self.folder = folder
        self.latest = None          # latest release's tag, once known
        self.notes = None           # and what it says is new
        self.refresh()

    @property
    def id(self):
        return self.info["id"]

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

    def refresh(self, steam=None):
        """Look at the disk once, so that drawing doesn't have to."""
        self.inst = self.installed()
        self.ver = self.version() if self.inst else None
        self.in_steam = bool(self.inst and steam and find_shortcut(steam, self.launcher) is not None)
        self.free = free_space(self.folder)

    @property
    def new(self):
        """The newer version's number, if there is one."""
        latest = (self.latest or "").lstrip("v")
        return latest if self.inst and latest and self.ver and version_tuple(latest) > version_tuple(self.ver) else None


def free_space(folder):
    """Free bytes where folder is, or would be; None if that drive isn't there."""
    probe = folder
    while probe and not os.path.exists(probe):
        parent = os.path.dirname(probe)
        if parent == probe:
            return None
        probe = parent
    try:
        return shutil.disk_usage(probe).free
    except OSError:
        return None


def plain_notes(text):
    """GitHub release notes (Markdown) as plain lines."""
    text = re.sub(r"<!--.*?-->", "", text or "", flags=re.S).replace("\r", "")
    out = []
    for l in text.split("\n"):
        if re.match(r"\s*(```|\|[\s:|-]+\|?\s*$|---+\s*$)", l):
            continue
        head = re.match(r"\s*#+\s+(.*)", l)
        l = re.sub(r"!\[[^\]]*\]\([^)]*\)|<[^>]+>", "", head.group(1) if head else l)
        l = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", l)
        l = re.sub(r"(\*\*|__|`)", "", l)
        l = re.sub(r"^(\s*)[-*]\s+", r"\1•  ", l.rstrip())
        out.append(("head" if head else "text", l))
    while out and not out[-1][1].strip():
        out.pop()
    while out and not out[0][1].strip():
        out.pop(0)
    return out


class App:
    def __init__(self, root):
        self.root = root
        self.cfg = load_config()
        self.games = self.make_games(self.cfg.get("games") or GAMES)
        self.sel_id = self.cfg.get("selected")
        if self.sel_id not in [g.id for g in self.games]:
            self.sel_id = self.games[0].id
        self.busy = False           # an install, or ZoneLauncher's own update, is running
        self.job = None             # the install running now (dict), if any
        self.launch = None          # the game being started or played now (dict), if any
        self.q = queue.Queue()
        self.logfile = None
        self.log_lines = [""]
        self.log_up = 0             # how many lines the log is scrolled up
        self.dialogs = []           # open dialogs, topmost last
        self.self_update = None     # (tag, download url) when a newer ZoneLauncher is out
        self.page = None            # None (the shelf), "manage", "adjust", "install", "progress", "finish" or "settings"
        self.page_game = None
        self.page_up = 0            # how far a page's list is scrolled
        self.status = ""
        self.status_at = 0.0
        self.filter = "all"         # "all", "in" (installed), "new" (updates) or "out" (not installed)
        self.up = 0                 # shelves it's scrolled down
        self.L = None               # where everything on the shelf is
        self.was_on = True          # what on_shelf() was when it was drawn
        self.pop_at = 0.0           # when the picked case started to come out
        self.last_id = None         # the one that was picked before, which goes back
        self.line = []              # games still to update, after the one that's on
        self.line_n = 0             # how many there were
        self.fronts = {}            # game id -> (the picture on its case, stamp)
        self.facts = {}             # game id -> what gameinfo.py or its repo says about it
        self.paints, self.shots = {}, {}
        self.adj = None             # the picture being adjusted
        self.missed = []
        self.scanning, self.scan_n = False, 0
        self.checking = False
        self.pad = Pad()
        self.steam_root = None
        self.look_lock = threading.Lock()
        ui.ASSETS = asset("")

        root.title(APP)
        root.configure(bg="#0b0c10")
        self.place_window()
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        try:
            self.icon = tk.PhotoImage(file=asset("icon.png"))
            root.iconphoto(True, self.icon)
        except tk.TclError:
            pass
        from PIL import Image
        self.mark = Image.open(asset("icon.png"))

        self.refresh(draw=False)
        self.load_looks(network=False)
        self.stage = ui.Stage(root, self.draw, on_focus=self.focused, on_wheel=self.wheel, prefer=self.prefer)
        self.stage.focus = "tile:" + self.sel_id

        # The keyboard does what the controller does.
        for key, act in (("<Up>", "up"), ("<Down>", "down"), ("<Left>", "left"), ("<Right>", "right"),
                         ("<Escape>", "b"), ("<Prior>", "lb"), ("<Next>", "rb"), ("<Return>", "a"),
                         ("<KP_Enter>", "a"), ("<space>", "a"), ("<x>", "x"), ("<m>", "x"), ("<f>", "y"), ("<s>", "start"),
                         ("<F11>", "full")):
            try:
                root.bind(key, lambda e, a=act: (self.action(a), "break")[1])
            except tk.TclError:
                pass
        self.stage.canvas.focus_set()

        self.check()
        self.root.after(100, self.pump)
        self.root.after(16, self.poll_pad)

    def place_window(self):
        r = self.root
        sw, sh = r.winfo_screenwidth(), r.winfo_screenheight()
        k = max(1.0, r.winfo_fpixels("1i") / 96) if WIN else 1.0
        k = max(k, min(1.5, sh / 1080))
        w, h = 1280 * k, 720 * k
        fit = min(1, sw * .94 / w, sh * .88 / h)
        w, h = int(w * fit), int(h * fit)
        r.geometry(f"{w}x{h}+{(sw - w) // 2}+{max(0, (sh - h) // 2 - 20)}")
        r.minsize(min(800, w), min(450, h))
        # A small screen (720p, or a handheld's) is filled from the start; Settings and F11 change it.
        full = self.cfg.get("full")
        if full if full is not None else sh <= 800 or in_game_mode():
            r.attributes("-fullscreen", True)

    def toggle_full(self):
        full = not self.root.attributes("-fullscreen")
        self.root.attributes("-fullscreen", full)
        self.cfg["full"] = bool(full)
        try:
            save_config(self.cfg)
        except OSError:
            pass
        self.root.after(200, self.stage.redraw_soon)

    # -- what each game looks like

    def load_looks(self, network, force=False):
        """Colours, facts and the case picture for every game. network=False: only what's ready on this computer.
        force: look in every repo for artwork, whether it's had a push or not. Returns the games whose picture changed."""
        from concurrent.futures import ThreadPoolExecutor
        with self.look_lock:
            changed, missed = [], []

            def one(g):
                info = g.info
                news = network and (force or artwork.due(CACHE_DIR, info))      # a push, or Scan now
                if news:
                    if artwork.sync(CACHE_DIR, OWNER, info, fetch) is None:
                        missed.append(g)
                    self.q.put(("scanned", g.id))
                own = game_file(info, g.repo_dir, ("docs/game.json",), network, 0 if news else 3)
                facts, old_facts = gameinfo.about(info["repo"], own), self.facts.get(g.id)
                gameinfo.fill_in(facts, g.short, os.path.join(CACHE_DIR, "looks", info["repo"], "facts.json"),
                                 fetch if network else None, force)
                before = self.fronts.get(g.id)
                front = self.make_front(g, network)
                if front:
                    self.fronts[g.id] = front
                if "colours" not in facts:
                    facts["colours"] = self.own_colours(g, front, network)
                self.facts[g.id] = facts
                if old_facts != facts:
                    self.q.put(("draw", None))
                if front and (before is None or before[1] != front[1]):
                    if before is not None:
                        changed.append(g)
                    self.q.put(("draw", None))

            with ThreadPoolExecutor(4) as pool:
                list(pool.map(one, list(self.games)))
            self.missed = missed
            return changed

    def own_colours(self, g, front, network):
        """For a game that gameinfo.py doesn't have: from its launcher, or its artwork."""
        path = game_file(g.info, g.repo_dir, ("launcher/theme.h", "launcher/look.h"), network)
        pal = self.read_theme(path) if path else None
        if pal and front:
            # A launcher that still has the last recomp's colours: its artwork knows better.
            for o in self.games:
                p = o is not g and game_file(o.info, o.repo_dir, ("launcher/theme.h", "launcher/look.h"), network)
                q = p and self.read_theme(p)
                if q and looks.similar(pal, q):
                    pal = None
                    break
        if pal is None and front:
            pal = looks.palette_from_image(front[0])
        return styles.from_accent(pal["accent"]) if pal else styles.PLAIN

    @staticmethod
    def read_theme(path):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                return looks.parse_theme(f.read())
        except OSError:
            return None

    @staticmethod
    def open_picture(pic):
        """A picture from a repo, no bigger than it needs to be; None if it can't be read."""
        from PIL import Image
        try:
            im = Image.open(pic.file)
            im.draft("RGB", (2560, 1600))
            im = im.convert("RGB")
            im.thumbnail((2560, 1600))
            return im
        except (OSError, ValueError, Image.DecompressionBombError):
            return None

    def make_front(self, g, work):
        """(picture for the case, stamp). It's kept ready cut in the cache, so opening is quick.
        work=False: only that one."""
        from PIL import Image
        base = os.path.join(CACHE_DIR, "looks", g.info["repo"])
        file, note = os.path.join(base, "front.jpg"), os.path.join(base, "front.json")
        try:
            with open(note, encoding="utf-8") as f:
                stamp = json.load(f)["stamp"]
            im = Image.open(file).convert("RGB")
        except (OSError, ValueError, KeyError, TypeError):
            im = stamp = None
        if not work:
            return (im, stamp) if im else None
        pics = artwork.found(CACHE_DIR, g.info, g.repo_dir)
        own = self.cfg.get("frames", {}).get(g.id)
        want = json.dumps([VERSION, sorted((p.path, p.sha) for p in pics), own])
        if im and stamp == want or not pics:
            return (im, stamp) if im else None
        opened = {}

        def get(pic):
            if pic.path not in opened:
                opened[pic.path] = self.open_picture(pic)
            return opened[pic.path]
        try:
            got = artwork.choose(pics, get, own)
            if not got:
                return (im, stamp) if im else None
            w, h = shelf.ART[2:]
            im = artwork.cut(get(got[0]), w * shelf.M, h * shelf.M, got[1])
            os.makedirs(base, exist_ok=True)
            im.save(file + ".part", "JPEG", quality=93)
            os.replace(file + ".part", file)
            with open(note, "w", encoding="utf-8") as f:
                json.dump({"stamp": want}, f)
        except (OSError, ValueError):
            pass
        return (im, want) if im else None

    @property
    def style(self):
        now = self.cfg.get("style")
        return now if now in [s[0] for s in styles.STYLES] else "vivid"

    def colours(self, g):
        return styles.THEMES.get(self.cfg.get("look")) or self.facts.get(g.id, {}).get("colours") or styles.PLAIN

    def pals(self, g, style=None):
        style, colours = style or self.style, self.colours(g)
        key = (style, tuple(colours))
        if key not in self.paints:
            self.paints[key] = styles.paint(style, colours)
        return self.paints[key]

    def kept(self, key, make):
        """A picture that takes a moment to make, kept for next time."""
        im = self.shots.get(key)
        if im is None:
            if len(self.shots) > 300 + 8 * len(self.games):
                self.shots = {}
            im = self.shots[key] = make()
        return im

    def faces(self, g, sharp):
        """(cover, spine) of a game's case, big, and what they were made from."""
        front, stamp = self.fronts.get(g.id) or (None, None)
        facts = self.facts.get(g.id, {})
        band = facts.get("band") or looks.mix((facts.get("colours") or styles.PLAIN)[0], "#000000", .35)
        name = (g.id, stamp, band, g.inst, bool(sharp), g.short)
        how = (front, g.short, band, facts.get("ink") or looks.on_colour(band), sharp, not g.inst)
        return (self.kept(("big",) + name, lambda: shelf.case(*how)),
                self.kept(("spine",) + name, lambda: shelf.spine(*how)), name)

    def case(self, g, w, h, sharp):
        """A game's case facing you, w x h pixels, with see-through corners."""
        from PIL import Image
        w, h = max(1, round(w)), max(1, round(h))
        big, _, name = self.faces(g, sharp)
        return self.kept(("case", w, h) + name, lambda: big.resize((w, h), Image.LANCZOS, reducing_gap=3))

    def turned(self, g, h, sharp, turn=shelf.TURN):
        """The same case h pixels tall, turned away."""
        h = max(1, round(h))
        big, side, name = self.faces(g, sharp)
        return self.kept(("turned", h, turn) + name, lambda: shelf.turned(big, side, h, turn))

    def spinning(self, g, h, sharp, turn, tall):
        """(picture, mask) of the case while it's turning. tall: how big it gets."""
        big, side, name = self.faces(g, sharp)
        tall = max(1, round(tall))
        a, b = self.kept(("small", tall) + name, lambda: (shelf.small(big, tall), shelf.small(side, tall)))
        return shelf.turning(a, b, max(1, round(h)), turn)

    def put_case(self, p, g, x, y, w, h):
        im = self.case(g, w * p.s, h * p.s, p.pal.get("sharp"))
        p.img.paste(im, p.px(x, y), im)

    def put_shadow(self, p, x, y, w, h, blur, drop, strength):
        pw, ph, b = round(w * p.s), round(h * p.s), blur * p.s
        m, pad = self.kept(("shadow", pw, ph, round(b, 1), strength), lambda: self.soft(pw, ph, b, strength))
        x0, y0 = p.px(x, y + drop)
        p.img.paste((0, 0, 0), (x0 - pad, y0 - pad, x0 - pad + m.width, y0 - pad + m.height), m)

    @staticmethod
    def soft(w, h, blur, strength):
        m, pad = shelf.shadow(w, h, blur)
        return m.point(lambda v: int(v * strength)), pad

    @property
    def sel(self):
        return next((g for g in self.games if g.id == self.sel_id), self.games[0])

    SORTS = [("newest", "Newest first"), ("played", "Last played first"), ("name", "A to Z")]

    def ordered(self):
        """The games in the order that's picked."""
        how = self.cfg.get("sort")
        games = list(reversed(self.games))          # GitHub's list is oldest first
        if how == "name":
            games.sort(key=lambda g: g.short.lower())
        elif how == "played":
            last = self.cfg.get("last", {})
            games.sort(key=lambda g: -last.get(g.id, 0))
        return games

    def shown(self):
        """The games on the shelf, with the filter."""
        test = {"in": lambda g: g.inst, "new": lambda g: g.new, "out": lambda g: not g.inst}.get(self.filter)
        return [g for g in self.ordered() if not test or test(g)]

    def is_fresh(self, g):
        """Made in the last three weeks, and not played yet."""
        try:
            made = time.mktime(time.strptime(g.info.get("created") or "", "%Y-%m-%d"))
        except (ValueError, OverflowError):
            return False
        return time.time() - made < 21 * 86400 and g.id not in self.cfg.get("last", {})

    def played(self, g):
        """How long it's been played, in words; None if hardly at all."""
        m = int(self.cfg.get("played", {}).get(g.id, 0) // 60)
        if m < 1:
            return None
        if m < 60:
            return f"{m} minute{'s' if m != 1 else ''}"
        h, m = divmod(m, 60)
        if h >= 10 or m == 0:
            return f"{h} hour{'s' if h != 1 else ''}"
        return f"{h} h {m} min"

    def count_play(self, l):
        """Add a game that has closed (or that ZoneLauncher is leaving) to the time played."""
        at, l["from"] = l.get("from"), None
        if not at:
            return
        t = self.cfg.setdefault("played", {})
        t[l["g"].id] = round(t.get(l["g"].id, 0) + max(0, time.time() - at))
        try:
            save_config(self.cfg)
        except OSError:
            pass

    # -- checking for games and updates

    def make_games(self, infos, old=()):
        dirs = self.cfg.get("dirs_win" if WIN else "dirs", {})
        old = {g.id: g for g in old}
        out = []
        for i in infos:
            g = old.get(i["id"])
            if g:
                g.info = i
            else:
                g = Game(i, dirs.get(i["id"]) or default_folder(i))
            out.append(g)
        return out

    def check(self, tell=False):
        """New games, new releases, a new ZoneLauncher; again every two hours while it's open."""
        if self.checking:
            return
        self.checking = True
        if tell:
            self.set_status("Checking for new games and updates...")
        threading.Thread(target=self.check_latest, args=(tell,), daemon=True).start()
        if not tell:
            self.root.after(2 * 3600 * 1000, self.check)

    def check_latest(self, tell):
        from concurrent.futures import ThreadPoolExecutor
        ok = False
        try:
            if FROZEN:
                rel = latest_release(SELF_REPO)
                if rel and version_tuple(rel.get("tag_name")) > version_tuple(VERSION):
                    url = next((a["browser_download_url"] for a in rel.get("assets", [])
                                if a.get("name") == SELF_ASSET), None)
                    if url:
                        self.q.put(("self_update", (rel["tag_name"], url)))
            found = discover_games()
            if found:
                done = threading.Event()
                self.q.put(("games", (found, done)))
                done.wait(5)
            games = list(self.games)
            with ThreadPoolExecutor(4) as pool:
                for g, rel in zip(games, pool.map(lambda g: latest_release(g.info["repo"]), games)):
                    if rel:
                        g.latest, g.notes = rel.get("tag_name"), rel.get("body")
                        ok = True
            self.q.put(("refresh", None))
            changed = self.load_looks(network=True)
            if found and not self.missed:
                self.cfg["scanned"] = time.time()
            self.q.put(("draw", None))
            if changed:
                self.q.put(("say", "New artwork for " + ", ".join(g.short for g in changed)))
        except Exception:
            pass
        self.checking = False
        if tell:
            self.q.put(("checked", ok))

    def set_games(self, found):
        if not found or ([g.info for g in self.games] == found and self.cfg.get("games") == found):
            return
        had = {g.id for g in self.games}
        self.cfg["games"] = found
        save_config(self.cfg)
        self.games = self.make_games(found, self.games)
        if self.sel_id not in [g.id for g in self.games]:
            self.sel_id = self.games[0].id
        new = [g.info["name"] for g in self.games if g.id not in had]
        if new:
            self.set_status("New game: " + ", ".join(new) if len(new) < 3 else f"{len(new)} new games")
        self.refresh()

    def refresh(self, draw=True):
        roots = steam_roots()
        self.steam_root = roots[0] if roots else None
        for g in self.games:
            g.refresh(self.steam_root)
        self.self_in_steam = bool(FROZEN and self.steam_root and
                                  find_shortcut(self.steam_root, os.path.abspath(sys.executable)) is not None)
        if draw:
            self.stage.redraw_soon()

    # -- drawing: what every page has

    def draw(self, st):
        g = self.page_game if self.page in ("install", "progress", "finish", "adjust") else self.sel
        p = st.new_painter(self.pals(g))
        shelf.backdrop(p, p.pals, st.W, st.H)
        getattr(self, "draw_" + (self.page or "home"))(st, p, g)
        for d in self.dialogs:
            st.flatten(p)
            self.draw_dialog(st, p, d)
        return p

    def put_mark(self, st, p, x, y, h):
        """The ZoneHammer mark, in the colour of the writing."""
        from PIL import Image

        def make():
            m = self.mark.convert("L").point(lambda v: min(255, int(max(0, v - 58) * 1.9)))
            box = m.point(lambda v: 255 if v > 40 else 0).getbbox() or (0, 0) + m.size
            m = m.crop(box)
            n = max(1, round(h * st.s))
            return m.resize((max(1, round(m.width * n / m.height)), n), Image.LANCZOS)
        m = self.kept(("mark", round(h * st.s)), make)
        x0, y0 = p.px(x, y)
        p.img.paste(looks.rgb(p.pal["text"]), (x0, y0, x0 + m.width, y0 + m.height), m)
        return m.width / st.s

    def draw_foot(self, st, p, keys):
        """The line at the bottom. What A does follows the marker around."""
        p.use("ground")

        def draw(q, wd, hot, down):
            c, y = q.pal, st.H - 27
            busy = f"{self.job['verb']} {self.job['g'].short}: {int(self.job['pct'])}%" if self.job else ""
            if busy and self.line_n > 1:
                busy += f" ({self.line_n - len(self.line)} of {self.line_n})"
            fresh = self.status if time.time() - self.status_at < 12 else ""
            x, on = 46, st.get(st.focus)
            for k, label in keys:
                if k in ("A", "Enter") and on and not on.id.startswith("tile:") and on.label:
                    label = on.label
                label = q.fit(label, 15, 190, "medium")
                x += q.pill(x, y, k) + 9
                q.text(x, y, label, 15, None, "medium")
                x += q.width(label, 15, "medium") + 22
            if st.W - 60 - x > 90:
                q.text(st.W - 46, y, q.fit(fresh or busy or f"ZoneLauncher {VERSION}", 15, st.W - 60 - x), 15,
                       c["text"] if fresh or busy else c["dim"], "medium" if fresh or busy else "body", "r")
        st.add("foot", 40, st.H - 43, st.W - 80, 36, draw)

    def keys(self, *pairs):
        """(controller button, keyboard key, what it does), for the one that's in use."""
        return [(a if self.pad.connected else b, t) for a, b, t in pairs]

    # -- the shelf: every game, with the picked one facing you and its details beside it

    def status_line(self, g):
        ls = self.launch_state(g)
        if ls == "busy":
            return "Starting the launcher. This takes a few seconds" if WIN else \
                "Starting through Steam. This takes a few seconds" if not self.launch.get("proc") else \
                "Starting it with Proton. The first time takes longer"
        if ls == "on":
            return "Running now. Play comes back when it's closed"
        if self.job and self.job["g"] is g:
            return f"{self.job['verb']}, {int(self.job['pct'])}% done"
        if not g.inst:
            return "Not installed yet. It needs your own disc and about 14 GB"
        v = f"Version {g.ver}" if g.ver else "Installed"
        if g.new:
            return f"{v} installed, {g.new} is out"
        return v + (", up to date" if g.latest else "")

    FILTERS = [("all", "All"), ("in", "Installed"), ("new", "Updates"), ("out", "Not installed")]
    EMPTY = {"in": "Nothing is installed yet", "new": "Every game is up to date", "out": "Every game is installed"}

    def draw_bar(self, st, p):
        c, W = p.pal, st.W
        x = 46 + self.put_mark(st, p, 46, 19, 36) + 16
        every = self.games
        count = {"all": len(every), "in": sum(t.inst for t in every), "new": sum(bool(t.new) for t in every),
                 "out": sum(not t.inst for t in every)}
        for key, t in self.FILTERS:
            t = f"{t} {count[key]}"
            w = p.width(t, 16, "bold") + 30

            def draw(q, wd, hot, down, x=x, w=w, t=t, on=key == self.filter):
                if on or hot or wd.focused:
                    q.fill("button", x, 14, w, 44, c["focus"] if wd.focused else c["top"] if on else c["button"])
                q.text(x + w / 2, 36, t, 16, c["focus_ink"] if wd.focused else c["on"] if on else None, "bold", "c")
            st.add("filter:" + key, x, 14, w, 44, draw, lambda k=key: self.set_filter(k), ring="button").label = \
                "Show " + self.FILTERS[[f[0] for f in self.FILTERS].index(key)][1].lower()
            x += w + 8
        right = [("settings", "Settings", self.show_settings, True, False)]
        n = count["new"]
        if n:
            right.append(("updateall", f"Update all ({n})" if n > 1 else "Update 1 game", self.update_all, not self.busy, False))
        right.append(("sort", "Sort: " + dict(self.SORTS).get(self.cfg.get("sort"), self.SORTS[0][1]), self.next_sort, True, False))
        if self.self_update:
            right.append(("selfup", f"Get ZoneLauncher {self.self_update[0].lstrip('v')}", self.update_self, not self.busy, True))
        x = W - 40
        for id, t, cb, on, loud in right:
            w = p.width(t, 16, "bold") + 28
            x -= w
            st.button(id, x, 14, w, 44, t, cb, enabled=on, accent=loud, flat=not loud)
            x -= 8

    def draw_home(self, st, p, g):
        u, W, H = p.pals, st.W, st.H
        games = self.shown()
        L = self.L = shelf.Layout(W, H, len(games))
        if st.focus is None:
            st.focus = "tile:" + g.id
        self.was_on = self.on_shelf()
        if not self.was_on:             # put back a little, but still facing you
            L.grow = 1
        at = games.index(g) if g in games else -1
        if at >= 0:                     # keep its shelf in sight
            row = at // L.per
            self.up = min(max(self.up, row - L.rows + 1), row)
        self.up = max(0, min(self.up, L.have - L.rows))
        row = at // L.per - self.up if at >= 0 else 0
        shelf.shelves(p, u, L, row)
        self.draw_bar(st, p)

        rows = [games[(self.up + r) * L.per:(self.up + r + 1) * L.per] for r in range(L.rows)]
        # One picture of every case, so they can slide and turn together...
        st.add("cases", L.X0 - 10, L.TOP - 14, L.X1 - L.X0 + 36, L.BOT - L.TOP + 24,
               lambda q, wd, hot, down: self.draw_cases(q, u, L, rows, g, self.turning(), st.hover)).pad = 0
        # ...and a part for each one, to point at and to pick.
        for r, line in enumerate(rows):
            top, h = L.tall(r, 1)
            for t, (x, w) in zip(line, L.places(r, [float(t is g) for t in line])):
                tile = st.add("tile:" + t.id, x, top, w, h, None, lambda t=t: self.select(t, "tile:" + t.id),
                              default=t is g, ring=None)
                tile.host = "cases"
        if self.turning() < 1:
            self.root.after_idle(self.start_turn, g.id)
        if not games:
            p.use("panel")
            p.big(L.X0 + 40, L.y(0) + L.th / 2, self.EMPTY.get(self.filter, "No games found"), 34)
        if L.have > L.rows:             # there are more shelves than fit
            t = L.BOT - L.TOP
            p.fill("chip", L.X0 - 18, L.TOP, 6, t, u["ground"]["button"])
            p.fill("chip", L.X0 - 18, L.TOP + t * self.up / L.have, 6, t * L.rows / L.have, u["ground"]["text"])
        p.use("panel")
        self.draw_info(st, p, g, L)
        self.draw_foot(st, p, self.keys(("A", "Enter", self.main_action(g)[0]), ("LB / RB", "PgUp / PgDn", "Change game"),
                                        ("X", "M", "Manage"), ("Y", "F", "Filter"), ("Start", "S", "Settings")))
        p.use("ground")

    def tag(self, g):
        if self.job and self.job["g"] is g:
            return f"{int(self.job['pct'])}%"
        return "Update" if g.new else "" if g.inst else "New" if self.is_fresh(g) else "Install"

    SPIN = .3               # seconds a case takes to come out and turn round

    def turning(self):
        """How far the picked case has come out, 0 to 1."""
        t = min(1, max(0, (time.monotonic() - self.pop_at) / self.SPIN))
        return t * t * (3 - 2 * t)

    @staticmethod
    def soon():
        """For pop_at: not yet, but when the window has been drawn."""
        return time.monotonic() + 60

    def start_turn(self, gid):
        """The clock starts once the window is drawn, so a slow computer doesn't miss the start of it."""
        self.pop_at = min(self.pop_at, time.monotonic())
        self.turn(gid)

    def turn(self, gid):
        """The picked case coming out while the last one goes back, a frame at a time."""
        if self.page is None and self.sel_id == gid and not self.dialogs and not self.stage.pending:
            done = self.turning() >= 1
            self.stage.touch("cases")
            if not done:
                self.root.after(8, self.turn, gid)

    def draw_cases(self, q, u, L, rows, g, out, hover=None):
        """Every case on the shelves. out: how far the picked one, g, has come out; the last one goes back as it does."""
        sharp, late = u["panel"]["sharp"], []
        for r, line in enumerate(rows):
            amount = [out if t is g else 1 - out if t.id == self.last_id else 0 for t in line]
            for t, o, (x, w) in zip(line, amount, L.places(r, amount)):
                if o:
                    late.append((o, t, x, w, r))
                    continue
                y, h = L.tall(r, 1)
                self.put_shadow(q, x + 3, y + h * .05, w - 6, h * .9, 7, 7, .45)
                if hover == "tile:" + t.id:         # pointed at: it starts to turn
                    late.append((0, t, x, w, r))
                    continue
                im = self.turned(t, h * q.s, sharp)
                q.img.paste(im, q.px(x, y), im)
                self.put_tag(q, u, t, x, y, w, h)
        for o, t, x, w, r in sorted(late, key=lambda i: i[0]):
            y, h = L.tall(r, 1 + (L.grow - 1) * o)
            if o < 1:
                if o:
                    im, m = self.spinning(t, h * q.s, sharp, shelf.TURN * (1 - o), L.h * q.s)
                else:
                    im = m = self.turned(t, h * q.s, sharp, shelf.TURN - 14)
                q.img.paste(im, q.px(x, y), m)
                if not o:
                    self.put_tag(q, u, t, x, y, w, h)
                continue
            w = L.w * L.grow
            self.put_shadow(q, x, y, w, h, 15, 12, .6)
            e = 5 if self.was_on else 2
            q.poly(ui.outline("chip" if sharp else "row", x - e, y - e, w + e * 2, h + e * 2, sharp),
                   u["tag"][0] if sharp else "#ffffff")
            self.put_case(q, t, x, y, w, h)
            self.put_tag(q, u, t, x, y, w, h, True)

    def put_tag(self, q, u, t, x, y, w, h, facing=False):
        """The sticker: words on the cover, or across the foot of the spine. An arrow where words don't fit."""
        text = self.tag(t)
        if not text:
            return
        fill, ink = u["tag"]
        size = 15 if facing and w >= 170 else 13
        tw, th = q.width(text, size, "bold") + (16 if facing else 12), size + 9
        if facing:
            right, low = x + w - 14 * w / 236, y + h * 254 / 332
        elif tw <= w + 2:
            right, low = x + w / 2 + tw / 2, y + h - 14
        else:
            r, cx, cy = 10, x + w * .36, y + h - 22
            q.fill("chip", cx - r, cy - r, r * 2, r * 2, fill)
            d = -1 if t.new else 1              # up: an update. Down: to install
            q.poly([(cx - 1.5, cy - 6 * d), (cx + 1.5, cy - 6 * d), (cx + 1.5, cy), (cx + 5.5, cy), (cx, cy + 6 * d),
                    (cx - 5.5, cy), (cx - 1.5, cy)], ink)
            return
        q.fill("chip", right - tw, low - th, tw, th, fill)
        q.text(right - tw / 2, low - th / 2, text, size, ink, "bold", "c")

    def main_action(self, g):
        """What A does: (words, what it calls, whether it can)."""
        if self.job and self.job["g"] is g:
            return "Show progress", self.show_progress, True
        if not g.inst:
            return "Install", lambda: self.open_game(g), not self.busy
        ls = self.launch_state(g)
        if ls:
            return ("Starting" if ls == "busy" else "Playing"), lambda: None, True
        return "Play", lambda: self.play(g), True

    def draw_info(self, st, p, g, L):
        c, x, w = p.pal, L.PX + 26, L.P1 - L.PX - 50
        facts = self.facts.get(g.id, {})
        # The name, on as few lines as it fits at a good size
        size, lines = 46, [g.short]
        while size > 30 and p.big_width(g.short, size) > w:
            size -= 2
        if p.big_width(g.short, size) > w:
            size, words, lines = 32, g.short.split(), [""]
            for word in words:
                t = (lines[-1] + " " + word).strip()
                if lines[-1] and p.big_width(t, size) > w:
                    lines.append(word)
                else:
                    lines[-1] = t
        y = L.TOP + 22 + size / 2
        for l in lines:
            p.big(x, y, l, size)
            y += size
        y += 20 - size / 2

        low = L.BOT - 18
        # From the bottom up: the buttons, then how it stands
        half = (w - 8) / 2
        st.button("manage", x, low - 44, half, 44, "Manage", self.show_manage)
        st.button("notes", x + half + 8, low - 44, half, 44, "What's new", lambda: self.show_notes(g), enabled=bool(g.notes))
        by = low - 44 - 8
        mine = self.job and self.job["g"] is g
        if g.new and not mine:
            by -= 44
            st.button("update", x, by, w, 44, f"Update to {g.new}", lambda: self.open_game(g), enabled=not self.busy)
            by -= 8
        t, cb, on = self.main_action(g)
        by -= 56
        st.button("main", x, by, w, 56, t, cb, enabled=on, primary=True, working=None if mine else self.launch_state(g))
        say = p.wrap(self.status_line(g), 17, w)
        played = self.played(g)
        if played and not mine:
            say.append(f"Played for {played}")
        sy = by - 15 - len(say) * 23
        p.lines(x, sy + 12, say, 17, height=23)

        rows = [("Released in the US" if facts.get("us", True) else "First released", facts.get("released")), ("Released for", facts.get("platforms")),
                ("Made by", facts.get("developer")), ("Published by", facts.get("publisher")), ("Type", facts.get("type"))]
        rows = [r for r in rows if r[1]]
        chips = []                      # the consoles, on as many lines as they need
        cx = 0
        for t in facts.get("platforms") or []:
            cw = p.width(t, 15, "bold") + 24
            if not chips or cx + cw > w:
                chips.append([])
                cx = 0
            chips[-1].append((cx, cw, t))
            cx += cw + 6
        need = sum(18 + (len(chips) * 34 if isinstance(v, list) else 21) for _, v in rows)
        gap = min(16, (sy - y - need) / max(1, len(rows)))
        for label, v in rows:
            if gap < 0:                 # a small window with a long name: what doesn't fit is left out
                if y + 39 > sy:
                    break
            p.text(x, y + 8, label, 14.5, c["dim"])
            y += 18
            if isinstance(v, list):
                for line in chips:
                    for cx, cw, t in line:
                        p.fill("chip", x + cx, y + 2, cw, 29, c["button"])
                        p.text(x + cx + cw / 2, y + 16.5, t, 15, None, "bold", "c")
                    y += 34
            else:
                p.text(x, y + 11, p.fit(v, 18, w, "bold"), 18, None, "bold")
                y += 21
            y += max(1, gap)

    def set_filter(self, key):
        self.filter, self.up = key, 0
        games = self.shown()
        if games and self.sel not in games:
            self.last_id, self.sel_id = None, games[0].id
            self.pop_at = self.soon()
        self.stage.keys_used(self.stage.show_ring)
        on_filters = (self.stage.focus or "").startswith("filter:")
        self.stage.focus = "filter:" + key if on_filters or not games else "tile:" + self.sel.id
        self.stage.redraw()

    def next_sort(self):
        keys = [k for k, _ in self.SORTS]
        now = self.cfg.get("sort")
        self.cfg["sort"] = keys[(keys.index(now) + 1) % len(keys) if now in keys else 1]
        save_config(self.cfg)
        self.stage.redraw()

    def on_shelf(self):
        """Is the marker on the shelf? (Off it, the picked case settles back down.)"""
        return not self.stage.show_ring or (self.stage.focus or "").startswith("tile:")

    def focused(self, id):
        """Moving onto a case picks it."""
        if self.page is not None or self.dialogs or not self.L:
            return
        g = next((g for g in self.games if "tile:" + g.id == id), None)
        if g and g is not self.sel:
            self.select(g, id)
        elif self.on_shelf() != self.was_on:
            self.stage.redraw()

    def move_grid(self, a):
        """Up, down, left or right among the cases. False: not one of these."""
        games, st = self.shown(), self.stage
        i = next((i for i, t in enumerate(games) if "tile:" + t.id == st.focus), None)
        if i is None:
            return False
        st.keys_used(True)
        n = self.L.per
        if a == "up" and i < n:
            st.focus_on("filter:" + self.filter)
            return True
        if a == "right" and (i % n == n - 1 or i == len(games) - 1):
            st.focus_on("main")
            return True
        to = {"left": i - 1, "right": i + 1, "up": i - n, "down": i + n}[a]
        if a == "down" and to >= len(games) and i // n < (len(games) - 1) // n:
            to = len(games) - 1         # the last shelf isn't full
        if 0 <= to < len(games) and (a in ("up", "down") or to // n == i // n):
            self.select(games[to], "tile:" + games[to].id)
        return True

    def select(self, g, focus=None):
        if g.id != self.sel_id:
            self.last_id, self.pop_at = self.sel_id, self.soon()
        self.sel_id = g.id
        if focus:
            self.stage.focus = focus
        self.stage.redraw()

    def prefer(self, old, new):
        """Coming back to the shelf lands on the picked game."""
        return "tile:" + self.sel.id if new.startswith("tile:") and not old.startswith("tile:") else new

    def step_game(self, d):
        games = self.shown()
        if not games:
            return
        g = games[(games.index(self.sel) + d) % len(games)] if self.sel in games else games[0]
        self.select(g, "tile:" + g.id)

    # -- the other pages: the game's case and the page's name at the top, then panels

    TOP = 212               # where the panels start

    def draw_frame(self, st, p, g, title, sub, case=True):
        p.use("ground")
        x = 46
        if case:
            w, h = 118, 166
            self.put_shadow(p, x, 26, w, h, 8, 7, .45)
            self.put_case(p, g, x, 26, w, h)
            x += w + 28
        size = 62
        while p.big_width(title, size) > st.W - x - 220 and size > 30:
            size -= 2
        p.big(x - 2, 98, title, size)
        p.text(x, 148, p.fit(sub, 18, st.W - x - 46, middle=True), 18)
        self.put_mark(st, p, st.W - 116, 24, 40)

    def draw_manage(self, st, p, g):
        W, H = st.W, st.H
        self.draw_frame(st, p, g, "Manage " + g.short, self.status_line(g))
        w, h = (W - 92) / 2, (H - self.TOP - 128 - 12) / 2
        latest = (g.latest or "").lstrip("v")
        vb = [("notes", "What's new", lambda: self.show_notes(g), bool(g.notes))]
        if g.new:
            vb.insert(0, ("update", f"Update to {g.new}", lambda: self.open_game(g), not self.busy))
        if g.inst:
            vb.append(("rebuild", "Rebuild", lambda: self.open_game(g), not self.busy))
        else:
            vb.insert(0, ("install", "Install", lambda: self.open_game(g), not self.busy))
        room = f"{gb(g.free)} free on this drive" if g.free is not None else "Drive not found"
        fb = [("change", "Change", lambda: self.change_folder(g), not self.busy)]
        if os.path.isdir(g.folder):
            fb.insert(0, ("open", "Open", lambda: open_path(g.folder), True))
        if not self.steam_root:
            sl, ss, sb = "Steam not found", "Install Steam to add games", "Add to Steam"
        elif g.in_steam:
            sl, ss, sb = "In your library", "With its own artwork", "Refresh artwork"
        else:
            sl, ss, sb = "Not in your library", "Only if you want it there. Play works without" if g.inst else \
                "Install the game first", "Add to Steam"
        pics = artwork.found(CACHE_DIR, g.info, g.repo_dir)
        own = g.id in self.cfg.get("frames", {})
        parts = [("Version", f"{g.ver} to {g.new}" if g.new else (g.ver or latest or "Unknown"),
                  "Update ready" if g.new else "The latest release" if latest else "Can't check right now", vb, False),
                 ("Install folder", home_short(g.folder), room, fb, True),
                 ("Steam", sl, ss, [("steam", sb, lambda: self.steam(g),
                                     bool(g.inst and self.steam_root and not self.busy))], False),
                 ("Picture on the case", "Set by you" if own else "Chosen by ZoneLauncher",
                  f"{len(pics)} picture{'s' if len(pics) != 1 else ''} found in its repository" if pics else "None found yet",
                  [("adjust", "Adjust picture", lambda: self.show_adjust(g), bool(pics)),
                   ("scan", "Scanning..." if self.scanning else "Scan for new artwork", self.scan,
                    not (self.scanning or self.checking))], False)]
        for i, (title, line, sub, buttons, middle) in enumerate(parts):
            x, y = 40 + i % 2 * (w + 12), self.TOP + i // 2 * (h + 12)
            p.section(x, y, w, h, title)
            p.text(x + 22, y + 60, p.fit(line, 23, w - 44, "bold", middle), 23, None, "bold")
            p.text(x + 22, y + 90, p.fit(sub, 16, w - 44), 16, p.pal["dim"])
            bx = x + 22
            for id, t, cb, on in buttons:
                bw = p.width(t, 16, "bold") + 40
                st.button(id, bx, y + h - 70, bw, 48, t, cb, enabled=on)
                bx += bw + 10
        p.use("ground")
        self.main_button(st, p, "back", "Back to games", self.show_home, default=True)
        self.draw_foot(st, p, self.keys(("A", "Enter", "Select"), ("B", "Esc", "Back")))

    def main_button(self, st, p, id, text, cb, **k):
        """The big one at the bottom right; returns where it starts."""
        w = max(180, p.big_width(text + ("..." if k.get("working") else ""), 29) + 84)
        st.button(id, st.W - 40 - w, st.H - 112, w, 60, text, cb, primary=True, **k)
        return st.W - 40 - w

    # -- the picture on the case

    def show_adjust(self, g):
        pics = [i for i in artwork.found(CACHE_DIR, g.info, g.repo_dir)]
        got = artwork.choose(pics, self.open_picture, self.cfg.get("frames", {}).get(g.id))
        if not got:
            return self.info("No artwork", f"There's no picture in {g.short}'s repository yet.")
        self.adj = {"pics": pics, "i": pics.index(got[0]), "im": self.open_picture(got[0]), "frame": got[1], "n": 0}
        self.open_page("adjust", "in", g)

    def nudge(self, dx=0.0, dy=0.0, zoom=1.0):
        """Move the picture this much of what's showing, or go in or out."""
        a = self.adj
        l, t, r, b = artwork.box(a["im"].size, artwork.SHAPE, a["frame"])
        x, y, z = artwork.steady(a["im"].size, artwork.SHAPE, a["frame"])
        self.adj["frame"] = artwork.steady(a["im"].size, artwork.SHAPE, (
            x + dx * (r - l) / a["im"].width, y + dy * (b - t) / a["im"].height, min(6, max(1, z * zoom))))
        a["n"] += 1
        self.stage.touch("picture")

    def next_picture(self, d):
        a = self.adj
        for _ in a["pics"]:
            a["i"] = (a["i"] + d) % len(a["pics"])
            im = self.open_picture(a["pics"][a["i"]])
            if im:
                a["im"], a["frame"] = im, artwork.frame_for(a["pics"][a["i"]], a["pics"], self.open_picture)
                break
        self.stage.redraw()

    def save_frame(self, g, own=True):
        a, frames = self.adj, self.cfg.setdefault("frames", {})
        if own:
            pic = a["pics"][a["i"]]
            frames[g.id] = {"file": pic.path, "sha": pic.sha, "frame": [round(v, 5) for v in a["frame"]]}
        else:
            frames.pop(g.id, None)
        save_config(self.cfg)
        front = self.make_front(g, True)
        if front:
            self.fronts[g.id] = front
        self.open_page("manage", "adjust", g)

    def draw_adjust(self, st, p, g):
        W, H, a = st.W, st.H, self.adj
        self.draw_frame(st, p, g, "Picture for " + g.short, "Move it until it looks right on the case. It's never stretched")
        h = H - self.TOP - 128
        cw, lw = 236 * (h - 52) / 332, (W - 92) / 2
        p.section(40, self.TOP, lw, h, "")
        x, y = 40 + (lw - cw) / 2, self.TOP + 26
        k = cw / 236
        facts = self.facts.get(g.id, {})
        band = facts.get("band") or looks.mix(self.colours(g)[0], "#000000", .35)

        def draw(q, wd, hot, down, x=x, y=y):
            s = q.s
            ax, ay, aw, ah = (v * k for v in shelf.ART)
            shell = self.kept(("shell", g.id, round(cw * s), q.pal["sharp"]), lambda: shelf.case(
                None, g.short, band, facts.get("ink") or looks.on_colour(band), q.pal["sharp"], False).resize(
                    (round(cw * s), round(332 * k * s))))
            q.img.paste(shell, q.px(x, y), shell)
            q.img.paste(artwork.cut(a["im"], aw * s, ah * s, a["frame"]), q.px(x + ax, y + ay))
        st.add("picture", x, y, cw, 332 * k, draw, lambda: None, ring=None,
               drag=lambda dx, dy: self.nudge(-dx / (shelf.ART[2] * k), -dy / (shelf.ART[3] * k)))

        x, w = 52 + lw, lw
        pic, n = a["pics"][a["i"]], len(a["pics"])
        p.section(x, self.TOP, w, 128, "Picture")
        p.text(x + 22, self.TOP + 60, p.fit(pic.path, 21, w - 44, "bold", True), 21, None, "bold")
        p.text(x + 22, self.TOP + 92, f"{a['i'] + 1} of {n} in its repository", 16, p.pal["dim"])
        t = "Next picture"
        bw = p.width(t, 16, "bold") + 40
        st.button("next", x + w - 22 - bw, self.TOP + 68, bw, 46, t, lambda: self.next_picture(1), enabled=n > 1)
        y, h2 = self.TOP + 140, h - 140
        p.section(x, y, w, h2, "Position")
        bw, gap = 116, 10
        cy = y + 44 + max(0, (h2 - 58 - 162) / 2)
        for id, t, bx, by, args in (("up", "Up", 1, 0, (0, -.04)), ("left", "Left", 0, 1, (-.04, 0)),
                                    ("right", "Right", 2, 1, (.04, 0)), ("down", "Down", 1, 2, (0, .04)),
                                    ("in", "Closer", 3.3, 0, (0, 0, 1.06)), ("out", "Further", 3.3, 1, (0, 0, 1 / 1.06))):
            st.button("move:" + id if id not in ("in", "out") else id, x + 22 + bx * (bw + gap), cy + by * 58, bw, 46, t,
                      lambda args=args: self.nudge(*args), default=id == "in")
        p.use("ground")
        left = self.main_button(st, p, "save", "Save", lambda: self.save_frame(g))
        st.button("cancel", left - 122, H - 112, 110, 60, "Cancel", lambda: self.open_page("manage", "adjust", g))
        if g.id in self.cfg.get("frames", {}):
            st.button("auto", 40, H - 112, 220, 60, "Let ZoneLauncher choose", lambda: self.save_frame(g, False))
        self.draw_foot(st, p, self.keys(("A", "Enter", "Select"), ("B", "Esc", "Back")) +
                       [("Right stick" if self.pad.connected else "Wheel", "Closer or further")])

    # -- looking for new artwork

    def scan(self):
        if self.scanning or self.checking:
            return
        self.scanning, self.scan_n = True, 0
        self.set_status("Looking for new artwork...")

        def work():
            try:
                found = discover_games()
                if found:
                    done = threading.Event()
                    self.q.put(("games", (found, done)))
                    done.wait(5)
                changed = self.load_looks(network=True, force=True)
                self.q.put(("scan_done", (changed, len(self.missed), len(self.games))))
            except Exception:
                self.q.put(("scan_done", ([], 1, 1)))
        threading.Thread(target=work, daemon=True).start()
        self.stage.redraw()

    def scan_done(self, changed, missed, n):
        self.scanning = False
        self.cfg["scanned"] = time.time() if missed < n else self.cfg.get("scanned", 0)
        try:
            save_config(self.cfg)
        except OSError:
            pass
        if missed >= n:
            t = "Couldn't reach GitHub. Check the internet connection"
        elif changed:
            t = "New artwork for " + ", ".join(g.short for g in changed)
        else:
            t = f"No new artwork in {n - missed} repositories"
        self.set_status(t)

    # -- parts of the other pages

    def choice(self, st, id, x, y, w, title, sub, on, cb, default=False, h=60, swatch=None):
        def draw(p, wd, hot, down):
            c = p.pal
            if wd.focused:
                c = dict(c, text=c["focus_ink"], dim=c["focus_ink"])
            p.fill("row", x, y, w, h, c["focus"] if wd.focused else
                   looks.mix(c["picked"] if on else c["button"], c["text"], .08 if hot else 0))
            if on and not wd.focused:
                p.ring("row", x, y, w, h, c["top"])
            p.radio(x + 16, y + h / 2 - 9, 18, on, c["text"], c["dim"])
            room = w - 62 - (len(swatch) * 24 + 12 if swatch else 0)
            p.text(x + 48, y + h / 2 - (10 if sub else 0), p.fit(title, 16.5, room, "bold", True), 16.5, c["text"], "bold")
            if sub:
                p.text(x + 48, y + h / 2 + 12, p.fit(sub, 14.5, room, middle=True), 14.5, c["dim"])
            for i, s in enumerate(swatch or []):
                p.fill("chip", x + w - 16 - (len(swatch) - i) * 24, y + h / 2 - 10, 20, 20, s)
        st.add(id, x, y, w, h, draw, cb, default=default, ring="row").label = "Choose this"

    def checkbox(self, st, id, x, y, text, on, cb):
        w = ui.font("medium", 16.5 * st.s).getlength(text) / st.s + 36

        def draw(p, wd, hot, down):
            c = p.pal
            p.fill("small", x, y + 11, 24, 24, c["top"] if on else looks.mix(c["button"], c["text"], .1 if hot else 0))
            if on:
                p.tick(x + 4, y + 15, 16, c["on"], .16)
            p.text(x + 36, y + 23, text, 16.5, None, "medium")
        st.add(id, x, y, w + 6, 46, draw, cb).label = "Untick" if on else "Tick"
        return w

    # -- settings

    def show_settings(self):
        self.open_page("settings", "style:" + self.style)

    def draw_settings(self, st, p, g):
        W, H = st.W, st.H
        p.big(44, 50, "Settings", 54)
        p.text(46 + p.big_width("Settings", 54) + 20, 56, "ZoneLauncher " + VERSION, 17)
        self.put_mark(st, p, W - 116, 24, 40)

        # The styles, each as a little picture of the shelf in it
        n = len(styles.STYLES)
        w, h, top = (W - 80 - 12 * (n - 1)) / n, 200, 92
        for i, (key, name, sub) in enumerate(styles.STYLES):
            self.add_style(st, g, key, name, sub, 40 + i * (w + 12), top, w, h)

        y, w = top + h + 12, (W - 92) / 2
        room = H - y - 128
        p.section(40, y, w, room, "Colours")
        now = self.cfg.get("look") if self.cfg.get("look") in styles.THEMES else None
        opts = [(None, "Match the game", self.facts.get(g.id, {}).get("colours") or styles.PLAIN)] + \
               [(n, n, c) for n, c in styles.THEMES.items()]
        n = 5
        step = (room - 44 - 14) / n
        for i, (key, title, c) in enumerate(opts):
            self.choice(st, f"look:{key or 'match'}", 62, y + 44 + i * step, w - 44, title, "", key == now,
                        lambda k=key: self.set_look(k), h=step - 7, swatch=c[:3])
        x, k = 52 + w, len(self.games)
        if self.self_update:
            up = (f"ZoneLauncher {self.self_update[0].lstrip('v')} is out", "selfup", "Update", self.update_self, not self.busy)
        else:
            up = (f"{k} games found", "check", "Checking..." if self.checking else "Check now",
                  lambda: (self.check(tell=True), self.stage.redraw()), not (self.checking or self.scanning))
        logs = os.path.join(CACHE_DIR, "logs")
        rows = [("Games and updates",) + up,
                ("Artwork", f"Looking in {k} repositories, {min(self.scan_n, k)} done" if self.scanning else
                 self.ago(self.cfg.get("scanned")), "scan", "Scanning..." if self.scanning else "Scan now",
                 self.scan, not (self.scanning or self.checking)),
                ("ZoneLauncher in Steam", "In your library" if self.self_in_steam else "Not in your library", "selfsteam",
                 "Refresh artwork" if self.self_in_steam else "Add to Steam", self.steam_self,
                 bool(FROZEN and self.steam_root and not self.busy)),
                ("Install logs", "Send the latest with a bug report", "logs", "Open folder",
                 lambda: (os.makedirs(logs, exist_ok=True), open_path(logs)), True)]
        rh = (room - 24) / 4
        for i, (title, line, id, t, cb, on) in enumerate(rows):
            ry = y + i * (rh + 8)
            c = p.use("box")
            p.fill("row", x, ry, w, rh, c["bg"])
            bw = p.width(t, 16, "bold") + 36
            st.button(id, x + w - 16 - bw, ry + rh / 2 - 22, bw, 44, t, cb, enabled=on)
            p.text(x + 22, ry + rh / 2 - 12, title, 15, c["head"], "bold")
            p.text(x + 22, ry + rh / 2 + 12, p.fit(line, 17, w - bw - 60, "medium"), 17, None, "medium")
        p.use("ground")
        self.main_button(st, p, "back", "Back to games", self.show_home)
        full = self.root.attributes("-fullscreen")
        st.button("full", 40, H - 112, 190, 60, "Leave full screen" if full else "Full screen", self.toggle_full)
        st.button("quit", 242, H - 112, 110, 60, "Quit", self.on_close)
        self.draw_foot(st, p, self.keys(("A", "Enter", "Select"), ("B", "Esc", "Back")))

    @staticmethod
    def ago(when):
        if not when:
            return "Not looked for yet"
        m = max(0, time.time() - when) / 60
        for n, word in ((m / 1440, "day"), (m / 60, "hour"), (m, "minute")):
            if n >= 1:
                return f"Looked for {int(n)} {word}{'s' if int(n) != 1 else ''} ago"
        return "Looked for just now"

    def add_style(self, st, g, key, name, sub, x, y, w, h):
        from PIL import Image
        on = key == self.style

        def picture(pw, ph):
            """The shelf itself, small, in that style."""
            u, s = self.pals(g, key), pw / 1280
            big = Image.new("RGB", (pw * 2, ph * 2), u["ground"]["bg"])
            q = ui.Painter(big, s * 2, u["ground"])
            q.pals = u
            shelf.backdrop(q, u, 1280, 800)                 # the top of it: as much as there's room for
            L = shelf.Layout(1280, 800, 15)
            shelf.shelves(q, u, L, 0)
            games = self.ordered()[:L.per * 2]
            self.draw_cases(q, u, L, [games[:L.per], games[L.per:]], games[min(3, len(games) - 1)], 1)
            q.use("panel")
            for i, k in enumerate((.8, .5, .62, .42)):
                q.fill("button", L.PX + 30, L.TOP + 34 + i * 54, 280 * k, 22 if i else 34, u["panel"]["text"])
            q.fill("button", L.PX + 30, L.TOP + 270, 288, 64, u["panel"]["top"])
            return big.resize((pw, ph), Image.LANCZOS)

        def draw(p, wd, hot, down):
            c = p.use("box")
            if wd.focused:
                c = dict(c, bg=c["focus"], text=c["focus_ink"], dim=c["focus_ink"])
            p.fill("row", x, y, w, h, looks.mix(c["bg"], c["text"], .1 if hot else 0))
            iw, ih = w - 20, h - 72
            pw, ph = round(iw * p.s), round(ih * p.s)
            stamp = (key, g.id, pw, ph, tuple(self.colours(g)), tuple(t.id for t in self.ordered()[:15]),
                     sum(1 for t in self.games if t.id in self.fronts), tuple(t.inst for t in self.games))
            im = self.kept(("style",) + stamp, lambda: picture(pw, ph))
            p.within("row", x + 10, y + 10, iw, ih,
                     lambda q: q.img.paste(im, q.px(x + 10, y + 10)))
            p.radio(x + 20, y + h - 41, 20, on, c["text"], c["dim"])
            p.text(x + 52, y + h - 40, name, 18, c["text"], "bold")
            p.text(x + 52, y + h - 18, p.fit(sub, 14.5, w - 66), 14.5, c["dim"])
            if on and not wd.focused:
                p.ring("row", x, y, w, h, c["top"] if looks.contrast(c["top"], p.pals["ground"]["bg"]) > 1.6 else c["text"], 4)
        st.add("style:" + key, x, y, w, h, draw, lambda: self.set_style(key), default=on, ring="row").label = "Use " + name

    def set_style(self, key):
        self.cfg["style"] = key
        save_config(self.cfg)
        self.stage.redraw()

    def set_look(self, name):
        self.cfg["look"] = name
        save_config(self.cfg)
        self.stage.redraw()

    # -- dialogs (drawn in the window, so they look right and work with a controller)

    def draw_dialog(self, st, p, d):
        c = p.pal
        w = d.get("width", 600)
        if d["notes"] is not None:
            lines = []
            for kind, l in d["notes"]:
                for n, part in enumerate(p.wrap(l, 16, w - 60 - (18 if l.lstrip().startswith("•") else 0),
                                                "bold" if kind == "head" else "body")):
                    ind = 18 if n and l.lstrip().startswith("•") else 0
                    lines.append((kind, ind, part))
            room = max(6, int((st.H - 330) // 24))
            d["max"] = max(0, len(lines) - room)
            d["up"] = max(0, min(d["up"], d["max"]))
            show = lines[d["up"]:d["up"] + room]
            body = min(len(lines), room) * 24
        else:
            lines = p.wrap(d["text"], 17, w - 60)
            body = len(lines) * 25
        h = 78 + body + 28 + 48 + 26
        x, y = (st.W - w) / 2, max(20, (st.H - h) / 2 - 20)
        c = p.use("box")
        p.ring("panel", x - 3, y - 3, w + 6, h + 6, c["edge"], 4)
        p.fill("panel", x, y, w, h, c["bg"])
        p.big(x + 30, y + 44, p.fit(d["title"], 32, w - 60, "title"), 32, c["bad"] if d["bad"] else None)
        ty = y + 84
        if d["notes"] is not None:
            for i, (kind, ind, l) in enumerate(show):
                p.text(x + 30 + ind, ty + i * 24, l, 16, c["head"] if kind == "head" else None,
                       "bold" if kind == "head" else "body")
            if d["max"]:
                hh = room * 24
                p.fill("chip", x + w - 18, ty - 10, 6, hh, c["button"])
                p.fill("chip", x + w - 18, ty - 10 + hh * d["up"] / len(lines), 6, hh * room / len(lines), c["text"])
        else:
            p.lines(x + 30, ty, lines, 17, height=25)
        bx, by = x + w - 30, y + h - 26 - 48
        for i, (label, value) in reversed(list(enumerate(d["buttons"]))):
            size = 23 if i == 0 else 16
            text = label
            bw = max(110, (p.big_width(text, size) if i == 0 else p.width(text, size, "bold")) + 52)
            bx -= bw
            st.button(f"dlg{len(self.dialogs)}:{i}", bx, by, bw, 48, text, lambda v=value: d["pick"](v),
                      primary=i == 0, size=size, default=i == 0)
            bx -= 12

    def dialog(self, title, text="", buttons=(("OK", True),), bad=False, notes=None, width=600, back=None):
        """A box over the window. buttons: (label, value) pairs, the first one highlighted;
        B/Escape gives back (or the last one's value). Returns the value picked."""
        back = buttons[-1][1] if back is None else back
        var = tk.BooleanVar(self.root, False)
        d = dict(title=title, text=text, buttons=buttons, bad=bad, notes=notes, up=0, max=0, width=width,
                 value=back)

        def pick(v):
            d["value"] = v
            var.set(True)

        d["pick"], d["cancel"] = pick, lambda: pick(back)
        before = self.stage.focus
        self.dialogs.append(d)
        self.stage.focus = None
        self.stage.redraw()
        self.root.wait_variable(var)
        self.dialogs = [x for x in self.dialogs if x is not d]
        self.stage.focus = before
        self.stage.redraw()
        return d["value"]

    def info(self, title, text):
        self.dialog(title, text)

    def error(self, title, text):
        self.dialog(title, text, bad=True)

    def ask(self, title, text, yes="Yes", no="No"):
        return bool(self.dialog(title, text, ((yes, True), (no, False))))

    def show_notes(self, g):
        if self.dialog(f"What's new in {(g.latest or '').lstrip('v')}", notes=plain_notes(g.notes), width=780,
                       buttons=(("Close", False), ("Open on GitHub", True)), back=False) and g.latest:
            open_path(f"{PAGES}/{g.info['repo']}/releases/tag/{g.latest}")

    # -- controller / keyboard

    def action(self, a):
        st = self.stage
        if a in ("up", "down", "left", "right"):
            d = self.dialogs[-1] if self.dialogs else None
            if d and d["max"] and a in ("up", "down"):
                return self.wheel(-1 if a == "up" else 1)
            if not d and self.page is None and (st.focus or "").startswith("tile:") and self.move_grid(a):
                return
            if self.page is None and st.focus in ("main", "manage", "update") and a == "left" and not d:
                return st.focus_on("tile:" + self.sel.id)
            st.move(a)
        elif a == "a":
            if st.focus:
                st.show_ring = True
                st.refresh_states()
                if not self.dialogs and st.focus == "tile:" + self.sel_id:
                    return self.main_action(self.sel)[1]() if self.main_action(self.sel)[2] else None
                st.invoke()
        elif a == "b":
            if self.dialogs:
                self.dialogs[-1]["cancel"]()
            elif self.page == "adjust":
                self.open_page("manage", "adjust", self.page_game)
            elif self.page:
                self.show_home()
        elif a == "full":
            self.toggle_full()
        elif a in ("scroll-", "scroll+"):
            self.wheel(-1 if a == "scroll-" else 1)
        elif self.dialogs or self.page:
            return
        elif a in ("lb", "rb"):
            self.step_game(-1 if a == "lb" else 1)
        elif a == "x":
            self.show_manage()
        elif a == "y":
            keys = [f[0] for f in self.FILTERS]
            self.set_filter(keys[(keys.index(self.filter) + 1) % len(keys)])
        elif a == "start":
            self.show_settings()

    def show_manage(self):
        self.open_page("manage", "notes" if self.sel.notes else "back")

    def wheel(self, d):
        if self.dialogs:
            top = self.dialogs[-1]
            up = max(0, min(top["max"], top["up"] + d * 2))
            if up != top["up"]:
                top["up"] = up
                self.stage.redraw()
        elif self.page in ("progress", "finish"):
            self.log_up = max(0, min(max(0, len(self.log_lines) - 8), self.log_up - d * 3))
            self.stage.touch("log")
        elif self.page == "adjust":
            self.nudge(zoom=1.06 ** -d)
        elif self.page is None and not self.job_hold():
            games = self.shown()
            i = games.index(self.sel) + d if self.sel in games else 0
            if 0 <= i < len(games):
                self.select(games[i], "tile:" + games[i].id)

    def job_hold(self):
        """A wheel turn is many small ones: take one game at a time."""
        now = time.monotonic()
        if now - getattr(self, "_wheel_at", 0) < .14:
            return True
        self._wheel_at = now
        return False

    def poll_pad(self):
        # Next read first: an action can open a dialog, which waits here until it's closed.
        self.root.after(16, self.poll_pad)
        try:
            acts = self.pad.poll()
        except Exception:
            acts = []
        if any(a in ("connected", "disconnected") for a in acts):
            self.stage.redraw_soon()
        # Only when ZoneLauncher is the window in front.
        if self.root.focus_get() is not None:
            for a in acts:
                if a not in ("connected", "disconnected"):
                    self.action(a)
                    if a in ("a", "b"):
                        break          # a dialog may have opened or closed: the rest belong to the next poll

    # -- pages

    def open_page(self, name, focus="go", g=None):
        self.page, self.page_game = name, g or self.sel
        self.stage.focus = focus
        self.log_up = 0
        self.stage.redraw()

    def show_home(self):
        was = self.page
        if self.page_game is not None:
            self.sel_id = self.page_game.id
        self.page, self.page_game = None, None
        if self.sel not in self.shown():
            self.filter = "all"
        self.stage.focus = "manage" if was == "manage" else "settings" if was == "settings" else \
            "main" if was in ("install", "progress") else "tile:" + self.sel_id
        self.refresh(draw=False)
        self.stage.redraw()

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
        self.set_folder(g, d)
        self.refresh()

    def set_folder(self, g, folder):
        g.folder = folder
        self.cfg.setdefault("dirs_win" if WIN else "dirs", {})[g.id] = folder
        save_config(self.cfg)

    # -- install / update

    def open_game(self, g):
        if self.job and self.job["g"] is g:
            return self.show_progress()
        if self.busy:
            return self.info("One at a time", "Something else is still running. Try again when it's done.")
        self.inst = sel = self.choices(g)
        if not sel["update"] and not sel["disc"]:
            def look():
                self.q.put(("isos", (sel, find_isos(g.info["name"]))))
            threading.Thread(target=look, daemon=True).start()
        self.open_page("install", "go", g)

    def choices(self, g):
        """What an install or update starts out with."""
        g.refresh(self.steam_root)
        update = g.has_source() or g.installed()
        name = os.path.basename(default_folder(g.info).rstrip("\\/"))
        sel = {"iso": None, "base": None, "folder": g.folder, "steam": bool(self.steam_root), "desktop": WIN,
               "delete_iso": False, "update": update, "disc": g.has_disc(), "isos": None, "name": name}
        sel["need"] = 6 << 30 if update or sel["disc"] else 14 << 30
        sel["locs"] = list_locations()
        here = os.path.normcase(os.path.dirname(g.folder.rstrip("\\/"))).rstrip("\\/")
        for _, base, _, _ in sel["locs"]:
            if os.path.normcase(base).rstrip("\\/") == here:
                sel["base"] = base
        if sel["base"] is None and sel["locs"] and not os.path.isdir(g.folder):
            sel["base"] = sel["locs"][0][1]
            sel["folder"] = os.path.join(sel["base"], name)
        return sel

    # -- update all: one after the other

    def update_all(self):
        games = [g for g in self.ordered() if g.new]
        if self.busy or not games:
            return
        names = [g.short for g in games]
        if len(games) > 1 and not self.ask(
                "Update all?", "\n".join(names) + "\n\nThey're updated one after the other, about 10 to 30 minutes "
                "each. You can use ZoneLauncher meanwhile.", "Update all", "Not now"):
            return
        self.line, self.line_n, self.line_bad = games, len(games), []
        self.next_update()

    def next_update(self):
        """Start the next one in the line; False if there's none left that starts."""
        while self.line:
            g = self.line.pop(0)
            self.inst = self.choices(g)
            self.inst.update(steam=False, desktop=False)        # those were settled when it was installed
            page, on, focus = self.page, self.page_game, self.stage.focus
            self.start_install(g)
            if self.job:
                if page != "progress":                          # leave them on the page they were on
                    self.page, self.page_game, self.stage.focus = page, on, focus
                    self.stage.redraw()
                return True
            self.line_bad.append(g.short)
        return False

    def draw_install(self, st, p, g):
        W, sel = st.W, self.inst
        update, disc = sel["update"], sel["update"] or sel["disc"]
        self.draw_frame(st, p, g, ("Update " if update else "Install ") + g.short,
                        "Gets the latest version and rebuilds it. Your saves and settings stay" if update else
                        f"Goes to {home_short(sel['folder'])}")
        w = (W - 92) / 2
        x2, top, ph = 52 + w, self.TOP, 262 if not update else 128

        p.section(40, top, w, ph, "Your disc" if disc else "1. Your disc image")
        c = p.pal
        if disc:
            p.text(62, top + 62, "Not needed this time", 18, None, "bold")
            p.lines(62, top + 90, p.wrap("The game's files are already in this install.", 16, w - 44), 16, c["dim"])
        else:
            isos, y = sel["isos"], top + 40
            if isos is None:
                p.text(62, y + 26, "Looking for disc images...", 16, c["dim"])
                y += 136
            elif not isos:
                p.lines(62, y + 22, p.wrap("No disc images (.iso) found in your home folder, Downloads, Games or on "
                                           "other drives.", 16, w - 44), 16, c["dim"])
                y += 136
            for i, (path, size, score) in enumerate((isos or [])[:2]):
                self.choice(st, f"iso{i}", 62, y, w - 44, os.path.basename(path),
                            f"{home_short(os.path.dirname(path))}, {gb(size)}" +
                            (". Looks like the right one" if score else ""), path == sel["iso"],
                            lambda f=path: self.pick(iso=f))
                y += 68
            st.button("browse", 62, top + ph - 64, 216, 44, "Browse for a disc image", lambda: self.browse_iso(g))
            if isos and len(isos) > 2:
                t = f"Show {len(isos) - 2} more"
                st.button("isomore", 288, top + ph - 64, p.width(t, 16, "medium") + 36, 44, t,
                          lambda: (sel.__setitem__("isos", isos[2:] + isos[:2]), st.redraw()))

        p.section(x2, top, w, ph, "Installed in" if update else "Where to install it" if disc else "2. Where to install it")
        if update:
            p.text(x2 + 22, top + 62, p.fit(home_short(g.folder), 18, w - 44, "bold", True), 18, None, "bold")
            if g.ver and g.latest:
                new = g.latest.lstrip("v")
                p.text(x2 + 22, top + 90, f"Version {g.ver} now, {new} after this" if g.new else
                       f"Version {g.ver}, rebuilt from the latest release", 16, c["dim"])
        else:
            locs, y = list(sel["locs"]), top + 40
            pos = next((i for i, l in enumerate(locs) if l[1] == sel["base"]), 0)
            first = max(0, min(sel.get("loc_at", max(0, pos - 1)), len(locs) - 2))
            rows = locs[first:first + 2]
            own = sel["base"] is None or sel["base"] not in [l[1] for l in locs]
            if own:
                rows = [("Your own choice", None, free_space(sel["folder"]) or 0, 0)] + rows[:1]
            for label, base, free, total in rows:
                label = re.sub(r"\s{2,}", " ", label)
                self.choice(st, f"loc:{base}", x2 + 22, y, w - 44, label,
                            f"{gb(free)} free of {gb(total)}" if total else f"{home_short(sel['folder'])}, {gb(free)} free",
                            base == sel["base"] or (base is None and own),
                            (lambda b=base: self.pick(base=b, folder=os.path.join(b, sel["name"]))) if base else
                            (lambda: None))
                y += 68
            st.button("folder", x2 + 22, top + ph - 64, 212, 44, "Choose another folder", lambda: self.browse_folder(g))
            if len(locs) > 2 - own:
                st.button("locmore", x2 + 244, top + ph - 64, 130, 44, "More drives",
                          lambda: (sel.__setitem__("loc_at", (first + 2) % len(locs) if first + 2 < len(locs) else 0),
                                   st.redraw()))

        oy = top + ph + 12
        p.section(40, oy, W - 80, 98, "When it is done" if disc else "3. When it is done")
        x = 62
        opts = [("steam", "Add to Steam")] if self.steam_root and not g.in_steam else []
        if WIN:
            opts.append(("desktop", "Desktop shortcut"))
        if not disc:
            opts.append(("delete_iso", "Delete the disc image"))
        for k, t in opts:
            x += self.checkbox(st, "opt:" + k, x, oy + 42, t, sel[k], lambda k=k: self.pick(**{k: not sel[k]})) + 46
        if not opts:
            p.text(62, oy + 64, "It is already in your Steam library, so there is nothing else to do.", 16, c["dim"])

        free, problem = free_space(sel["folder"]), None
        if not disc and not sel["iso"]:
            problem = "Pick your disc image first"
        elif free is None:
            problem = "That drive isn't there"
        elif free < sel["need"]:
            problem = f"Not enough space: {gb(free)} free, about {sel['need'] >> 30} GB needed"
        c = p.use("ground")
        by = st.H - 112
        left = self.main_button(st, p, "go", "Update" if update else "Install", lambda: self.start_install(g),
                                default=True, enabled=(disc or bool(sel["iso"])) and free is not None)
        st.button("cancel", left - 122, by, 110, 60, "Cancel", self.show_home)
        text = problem or (f"Needs about {sel['need'] >> 30} GB. You have {gb(free)} free. "
                           f"Takes {'2 to 30' if update else '10 to 30'} minutes.")
        for i, l in enumerate(p.wrap(text, 17, left - 122 - 70, "bold" if problem else "body")):
            p.text(46, by + 30 + i * 24, l, 17, c["bad"] if problem else None, "bold" if problem else "body")
        self.draw_foot(st, p, self.keys(("A", "Enter", "Select"), ("B", "Esc", "Back")))

    def pick(self, **k):
        self.inst.update(k)
        self.stage.redraw()

    def browse_iso(self, g):
        f = filedialog.askopenfilename(
            title=f"Your {g.short} disc image", initialdir=self.cfg.get("iso_dir") or os.path.expanduser("~"),
            filetypes=[("Xbox 360 disc images", "*.iso *.ISO"), ("All files", "*")])
        if f:
            f = os.path.normpath(f)
            self.cfg["iso_dir"] = os.path.dirname(f)
            save_config(self.cfg)
            rest = [i for i in self.inst["isos"] or [] if i[0] != f]
            self.pick(iso=f, isos=[(f, os.path.getsize(f), 0)] + rest, browsed=True)

    def browse_folder(self, g):
        sel = self.inst
        d = filedialog.askdirectory(title=f"Where to install {g.short}", mustexist=False,
                                    initialdir=os.path.dirname(sel["folder"]) or os.path.expanduser("~"))
        if d:
            d = os.path.normpath(d)
            same = os.path.basename(d).lower() == sel["name"].lower()
            base = next((b for _, b, _, _ in sel["locs"] if same_path(b, d)), None)
            self.pick(base=base, folder=d if same else os.path.join(d, sel["name"]))

    def start_install(self, g):
        sel = self.inst
        update = sel["update"]
        if self.busy:
            return
        if not WIN:
            for tool in ("python3", "git"):
                if not shutil.which(tool, path=child_env().get("PATH")):
                    return self.error(f"{tool} is missing", f"{tool} isn't installed. It comes with SteamOS and Bazzite; "
                                                            "elsewhere install it with your package manager.")
        folder = sel["folder"]
        free = free_space(folder)
        if free is not None and free < sel["need"] and not self.ask(
                "Low on space", f"There's {gb(free)} free and it needs about {sel['need'] >> 30} GB. It may stop part way.",
                "Try anyway", "Go back"):
            return
        if not update:
            repo = os.path.join(folder, g.info.get("sub", g.info["repo"]))
            if os.path.isdir(repo) and os.listdir(repo) and not os.path.isdir(os.path.join(repo, ".git")):
                return self.error("Folder in use", f"{repo} already has other files in it. Choose another place.")
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as e:
            return self.error("Can't use that folder", f"{folder}: {e.strerror or e}")
        if os.path.normcase(folder) != os.path.normcase(g.folder):
            self.set_folder(g, folder)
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
        self.show_progress()
        self.root.after(500, self.tick)

    STEPS = [("tools", "Get the build tools"), ("source", "Download the source code"),
             ("disc", "Read the game files"), ("recompile", "Recompile the game"),
             ("build", "Build")]
    STEP_RANGE = [(0, 8), (8, 18), (18, 34), (34, 46), (46, 99)]

    def show_progress(self):
        if self.job:
            self.open_page("progress", "home", self.job["g"])

    def draw_log(self, st, x, y, w, h):
        """The end of the log (or further up, once scrolled)."""
        def draw(p, wd, hot, down):
            n = int(h // 24)
            lines = self.log_lines[:]
            while lines and not lines[-1].strip():
                lines.pop()
            self.log_up = min(self.log_up, max(0, len(lines) - n))
            end = len(lines) - self.log_up
            for i, l in enumerate(lines[max(0, end - n):end]):
                l = l.replace("\t", "    ")[:400]
                p.text(x, y + 12 + i * 24, p.fit(l, 14, w, "mono", True), 14, p.pal["text"],
                       "mono")
        st.add("log", x, y, w, h, draw)

    def draw_progress(self, st, p, g):
        W, j = st.W, self.job or self.job_done
        self.draw_frame(st, p, g, f"{j['verb']} {g.short}", "You can go back to your games while this runs")
        show = self.cfg.get("details", True)

        def percent(q, wd, hot, down):
            q.big(W - 44, 124, f"{int(j['pct'])}%", 72, None, "r")

        def bar(q, wd, hot, down):
            c = q.pal
            q.fill("chip", 40, 214, W - 80, 20, c["button"])
            n = (W - 80) * j["pct"] / 100
            q.within("chip", 40, 214, W - 80, 20, lambda t: t.rect(40, 214, n, 20, c["top"]))
            mins, secs = divmod(int(time.time() - j["started"]), 60)
            t = f"{mins}:{secs:02d} so far"
            q.text(W - 46, 254, t, 15.5, None, "medium", "r")
            q.text(46, 254, q.fit(j["last"].strip(), 15.5, W - 92 - q.width(t, 15.5) - 40), 15.5)

        st.add("percent", W - 230, 80, 190, 88, percent)
        st.add("bar", 40, 212, W - 80, 56, bar)
        top, h = 282, st.H - 282 - 128
        sw = (W - 92) * 5 / 12 if show else W - 80
        p.section(40, top, sw, h, "Steps")
        st.add("steps", 62, top + 44, sw - 44, 230, lambda q, wd, hot, down: self.draw_steps(q, 62, top + 44, sw - 44, j))
        if show:
            p.section(52 + sw, top, W - 92 - sw, h, "Details")
            self.draw_log(st, 74 + sw, top + 44, W - 92 - sw - 44, h - 62)
        p.use("ground")
        by = st.H - 112
        st.button("details", 40, by, 140, 60, "Hide details" if show else "Show details", self.toggle_details)
        left = self.main_button(st, p, "home", "Back to games", self.show_home, default=True)
        st.button("cancel", left - 122, by, 110, 60, "Cancel", self.cancel)
        self.draw_foot(st, p, self.keys(("A", "Enter", "Select"), ("B", "Esc", "Back to games")))

    def draw_steps(self, p, x, y, w, j):
        c = p.pal
        for i, (_, label) in enumerate(self.STEPS):
            cy = y + 23 + i * 46
            done, on = i < j["stage"] or j["rc"] == 0, i == j["stage"] and j["rc"] != 0
            failed = on and j["rc"] is not None
            p.fill("chip", x, cy - 13, 26, 26, c["top"] if done or on and not failed else c["button"])
            if done:
                p.tick(x + 5, cy - 8, 16, c["on"], .16)
            elif failed:
                p.cross(x + 4, cy - 9, 18, c["bad"], .16)
            elif on:
                p.fill("chip", x + 3, cy - 10, 20, 20, c["bg"])
                if int(time.time() * 2) % 2:
                    p.fill("chip", x + 7, cy - 6, 12, 12, c["top"])
            p.text(x + 40, cy, label, 17, c["text"] if done or on else c["dim"], "bold" if on else "medium")
            state = "Done" if done else "Stopped" if failed and j["cancel"] else "Failed" if failed else \
                "In progress" if on else ""
            p.text(x + w, cy, state, 15.5, c["bad"] if failed else c["dim"], anchor="r")

    def toggle_details(self):
        self.cfg["details"] = not self.cfg.get("details", True)
        save_config(self.cfg)
        self.stage.redraw()

    def tick(self):
        """Twice a second while something installs."""
        if self.job is None or self.job["rc"] is not None:
            return
        if not self.dialogs:
            if self.page == "progress":
                self.stage.touch("percent", "bar", "steps", "log")
            elif self.page is None:
                pct = int(self.job["pct"])
                if pct != self.job.get("shown"):
                    self.job["shown"] = pct
                    self.stage.redraw()
        self.root.after(500, self.tick)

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
        j["ok"], j["took"] = ok, max(1, round((time.time() - j["started"]) / 60))
        if not ok and j["rc"] == 0:
            j["rc"] = 1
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
        self.refresh(draw=False)
        for d in self.dialogs:          # "Stop?" has nothing to stop any more
            if d["title"] == "Stop?":
                d["cancel"]()
        if self.line_n:
            if j["cancel"]:
                self.line = []          # stopping one stops the rest
            elif not ok:
                self.line_bad.append(g.short)
            if self.next_update():
                return
            n, self.line_n = self.line_n, 0
            if n > 1 and not j["cancel"]:
                self.set_status(f"Updated {n - len(self.line_bad)} of {n} games" +
                                (". Didn't work: " + ", ".join(self.line_bad) if self.line_bad else ""))
        self.open_page("finish", "go", g)
        if ok and j["opts"].get("steam") and self.steam_root and not g.in_steam:
            self.root.after(400, lambda: self.steam(g))

    def draw_finish(self, st, p, g):
        W, j = st.W, self.job_done
        ok, stopped, up = j["ok"], j["cancel"], j["verb"] == "Updating"
        mins = f"{j['took']} minute{'s' if j['took'] != 1 else ''}"
        if ok:
            title = f"{g.short} is ready"
            sub = f"{'Updated' if up else 'Installed'}{' version ' + g.ver if g.ver else ''} in {mins}"
        elif stopped:
            title, sub = f"{g.short} stopped", "Nothing is lost: starting again carries on from what's already done"
        else:
            title, sub = f"{g.short} didn't {'update' if up else 'install'}", "Something went wrong. The details below say what"
        self.draw_frame(st, p, g, title, sub)
        top, h, by = self.TOP, st.H - self.TOP - 128, st.H - 112
        sw = (W - 92) * 5 / 12
        p.section(40, top, sw, h, "Steps")
        self.draw_steps(p, 62, top + 50, sw - 44, j)
        x, w = 52 + sw, W - 92 - sw
        if ok:
            p.section(x, top, w, h, "What's next")
            notes = ["Play starts the game's launcher. Its settings, mods and updates are all in there." if WIN else
                     "Play starts the game's launcher. It doesn't have to be in Steam for that."]
            if self.steam_root:
                notes.append(("It's in your Steam library too" + ("" if WIN else ", under Non-Steam") + ".") if g.in_steam else
                             "If you'd like it in your Steam library as well, press Add to Steam.")
            if j.get("deleted_iso"):
                notes.append("The disc image was deleted, as asked. The game's files are in the install now.")
            if WIN and j["opts"].get("desktop"):
                notes.append("There's a shortcut to it on the desktop.")
            notes.append("When there's an update, the game shows Update on the shelf.")
            y = top + 62
            for n in notes:
                y = p.lines(x + 22, y, p.wrap(n, 17, w - 44), 17, height=25) + 14
        else:
            p.section(x, top, w, h, "Details")
            y = top + 42
            if j.get("error"):
                y = p.lines(x + 22, y + 10, p.wrap(j["error"], 16, w - 44, "bold")[:4], 16, None, "bold", 23) + 8
            self.draw_log(st, x + 22, y, w - 44, top + h - y - 14)
        p.use("ground")
        ls = self.launch_state(g) if ok else None
        t, cb = ("Play", lambda: self.play(g)) if ok else ("Try again", lambda: self.open_game(g))
        if ls:
            t, cb = ("Starting" if ls == "busy" else "Playing"), (lambda: None)
        left = self.main_button(st, p, "go", t, cb, default=True, working=ls)
        st.button("home", left - 172, by, 160, 60, "Back to games", self.show_home)
        target = g.folder if ok else os.path.join(CACHE_DIR, "logs")
        st.button("open", 40, by, 170, 60, "Open folder" if ok else "Open log folder", lambda: open_path(target))
        if ok and self.steam_root and not g.in_steam:
            st.button("steam", 222, by, 170, 60, "Add to Steam", lambda: self.steam(g), enabled=not self.busy)
        self.draw_foot(st, p, self.keys(("A", "Enter", "Select"), ("B", "Esc", "Back to games")))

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
        if self.launch:         # already starting (or playing): a second press mustn't start it again
            return
        if not g.installed():
            return
        proc = None
        if WIN:
            spawn([g.launcher], cwd=os.path.dirname(g.launcher))
        else:
            roots = steam_roots()
            aid = find_shortcut(roots[0], g.launcher) if roots else None
            if aid is not None:         # it's in Steam: from there, with its overlay and controller settings
                open_path(f"steam://rungameid/{(aid << 32) | 0x02000000}")
            else:
                try:
                    how = proton_command(g)
                    if not how:
                        return self.no_proton()
                    log = self.play_log(g)
                    os.makedirs(os.path.dirname(log), exist_ok=True)
                    with open(log, "wb") as f:
                        f.write((" ".join(how[0]) + "\n").encode())
                        f.flush()
                        proc = spawn(how[0], env=how[1], cwd=os.path.dirname(g.launcher), stdout=f,
                                     stderr=subprocess.STDOUT)
                except OSError as e:
                    return self.error("Couldn't start it", str(e))
        self.launch = {"g": g, "at": time.time(), "seen": False, "proc": proc}
        self.cfg.setdefault("last", {})[g.id] = round(time.time())
        threading.Thread(target=self.watch_launch, args=(self.launch,), daemon=True).start()
        self.stage.redraw()
        self.root.after(80, self.launch_tick)

    def play_log(self, g):
        return os.path.join(CACHE_DIR, "logs", f"play-{g.id}.log")

    def no_proton(self):
        """Nothing here can run a Windows program yet."""
        if not self.steam_root:
            return self.error("Proton is needed", "The games run with Proton, which comes with Steam. Install Steam and "
                                                  "sign in once, then press Play again.")
        if self.ask("Get Proton?", "The games run with Proton, and it isn't on this computer yet. Steam can install it: "
                                   "it's free and only needed once.\n\nWhen Steam says it's done, press Play again.",
                    "Install Proton", "Not now"):
            open_path("steam://install/1493710")        # Proton Experimental

    def launch_state(self, g):
        """None, "busy" (starting) or "on" (running), for this game."""
        l = self.launch
        if not l or l["g"] is not g:
            return None
        return "on" if l["seen"] else "busy"

    def watch_launch(self, l):
        """Follow a game from Play until it closes. If it never shows up, give up after a while."""
        gone = 0
        while self.launch is l:
            time.sleep(1)
            proc = l["proc"]
            try:
                up = game_running(l["g"].repo_dir)
                if up and proc and not l["seen"] and time.time() - l["at"] < 90:
                    up = game_running(l["g"].repo_dir, windows=True)    # not while Proton is only getting ready
            except Exception:
                up = False
            if proc and proc.poll() is not None and not up and not l["seen"]:
                if proc.returncode:
                    self.q.put(("play_failed", l))
                break
            if up:
                gone = 0
                if not l["seen"]:
                    l["seen"], l["from"] = True, time.time()
                    self.q.put(("draw", None))
            elif l["seen"]:
                gone += 1
                if gone >= 3:           # closed (a launcher handing over to the game is only a moment)
                    break
            elif time.time() - l["at"] > 45 and not proc:
                break
        self.q.put(("launch_end", l))

    def play_failed(self, g):
        try:
            with open(self.play_log(g), encoding="utf-8", errors="replace") as f:
                last = [x.strip() for x in f.read().splitlines()[1:] if x.strip()][-1:]
        except OSError:
            last = []
        if self.dialog("It didn't start", f"Proton stopped before {g.short} opened." +
                       (f"\n\n{last[0][:200]}" if last else ""), (("Open log folder", True), ("Close", False)), bad=True):
            open_path(os.path.join(CACHE_DIR, "logs"))

    def launch_tick(self):
        """Moves the bar on the Play button while the game starts."""
        l = self.launch
        if not l or l["seen"]:
            return
        if not self.dialogs:
            self.stage.touch("main", "go")
        self.root.after(80, self.launch_tick)


    # -- log / status

    def write_log(self, text):
        if self.logfile:
            self.logfile.write(text.replace("\r", "\n"))
        self.track(text)
        lines = self.log_lines
        n = len(lines)
        for part in re.split(r"(\r\n|\r|\n)", text):
            if part in ("\n", "\r\n"):
                lines.append("")
            elif part == "\r":
                lines[-1] = ""
            elif part:
                lines[-1] += part
        if self.log_up:                 # scrolled up: stay on the same lines
            self.log_up += len(lines) - n
        if len(lines) > 5000:
            del lines[:1000]

    def set_status(self, text):
        """A message at the bottom left, for a little while."""
        self.status, self.status_at = text, time.time()
        self.stage.redraw_soon()
        self.root.after(12500, self.stage.redraw_soon)

    def pump(self):
        try:
            for _ in range(200):
                kind, val = self.q.get_nowait()
                if kind == "out":
                    self.write_log(val)
                elif kind == "games":
                    self.set_games(val[0])
                    val[1].set()
                elif kind == "refresh":
                    self.refresh()
                elif kind == "draw":
                    self.stage.redraw_soon(30)
                elif kind == "say":
                    self.set_status(val)
                elif kind == "scanned":
                    self.scan_n += 1
                    if self.scanning and self.page == "settings":
                        self.stage.redraw_soon(30)
                elif kind == "scan_done":
                    self.scan_done(*val)
                elif kind == "checked":
                    n = sum(bool(g.new) for g in self.games)
                    self.set_status(f"Checked {len(self.games)} games: " +
                                    (f"{n} update{'s' if n != 1 else ''} ready" if n else "all up to date") if val else
                                    "Couldn't reach GitHub. Check the internet connection")
                elif kind == "isos":
                    sel, isos = val
                    if not sel.get("browsed"):
                        sel["isos"] = isos
                        if isos and isos[0][2] > 0:
                            sel["iso"] = isos[0][0]
                        if self.page == "install" and self.inst is sel:
                            self.stage.redraw()
                elif kind == "launch_end":
                    self.count_play(val)
                    if self.launch is val:
                        self.launch = None
                        self.stage.redraw_soon()
                elif kind == "play_failed":
                    self.root.after(1, self.play_failed, val["g"])      # its box waits for an answer: not from in here
                elif kind == "done":
                    self.finished(*val)
                elif kind == "self_update":
                    self.self_update = val
                    self.stage.redraw_soon()
                elif kind == "progress":
                    if int(val) != getattr(self, "_shown", -1):
                        self._shown = int(val)
                        self.set_status(f"Downloading ZoneLauncher... {int(val)}%")
                elif kind == "self_ready":
                    self.self_ready()
                    return
                elif kind == "self_failed":
                    # Not from in here: its box waits for an answer, and this has to keep running.
                    self.root.after(1, self.self_failed, val)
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
        self.cfg["selected"] = self.sel_id
        if self.launch:
            self.count_play(self.launch)
        try:
            save_config(self.cfg)
        except OSError:
            pass
        for d in self.dialogs:
            d["cancel"]()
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


def check_window():
    """--check: draw every page at a few sizes and leave; fails if anything doesn't draw.
    The build runs this on the finished program."""
    import tempfile
    import traceback
    global CONFIG_DIR, CACHE_DIR, CONFIG_FILE, fetch
    CONFIG_DIR = CACHE_DIR = tempfile.mkdtemp()
    CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")

    def fetch(url, timeout=30):
        raise OSError("not while checking")

    try:
        root = tk.Tk(className=APP)
        app = App(root)
        st = app.stage
        from PIL import Image
        for g in app.games:             # any picture will do
            app.fronts[g.id] = (Image.open(asset("zonehammer_banner.png")).convert("RGB").resize((512, 535)), "check")
        app.job_done = {"g": app.sel, "verb": "Installing", "stage": 3, "pct": 40.0, "started": time.time(), "ok": False,
                        "last": "", "rc": 1, "cancel": False, "took": 1, "opts": {}}
        app.adj = {"pics": [artwork.Pic("docs/banner.jpg", asset("zonehammer_banner.png"), "0" * 40)], "i": 0, "n": 0,
                   "im": Image.open(asset("zonehammer_banner.png")).convert("RGB"), "frame": (.5, .4, 1.2)}
        for size in ((1280, 720), (1280, 800), (1920, 1080), (960, 600), (2560, 1440)):
            st.size = size
            st.s = min(size[0] / ui.WIDE, size[1] / ui.HIGH)
            st.W, st.H = size[0] / st.s, size[1] / st.s
            for style, _, _ in styles.STYLES:
                app.cfg["style"] = style
                for page in (None, "manage", "adjust", "settings", "progress", "finish"):
                    app.page, app.page_game = page, app.sel
                    st.base_photo = None
                    st.redraw()
                    root.update()
                    if st.base_photo is None or not st.canvas.find_all():
                        raise RuntimeError(f"{page or 'the shelf'} didn't draw at {size} in {style}")
        app.show_home()
        app.open_game(app.sel)
        root.update()
        root.destroy()
    except Exception:
        traceback.print_exc()
        return 1
    return 0


def main():
    if "--check" in sys.argv:
        code = check_window()
        sys.stdout and sys.stdout.flush()
        os._exit(code)
    if "--version" in sys.argv:
        print(f"{APP} {VERSION}")
        return
    if WIN:
        try:                                     # its own taskbar icon, not Python's
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)      # sharp on a scaled screen
        except Exception:
            pass
        try:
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
