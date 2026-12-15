"""Builds ZoneLauncher as one file: dist/ZoneLauncher on Linux, dist\\ZoneLauncher.exe on Windows.

    python tools/build.py          (Windows:  python tools\\build.py)

Python, Tk, SDL2 (for controllers) and Pillow (for drawing the window and the Steam artwork) are all inside,
so it runs without installing anything.

Linux: needs uv (https://docs.astral.sh/uv/; `pip install uv` works too). It
builds with a standalone Python made for old glibc, so the result runs on any
recent distro, not just the one it was built on.
Windows: uses the Python running this script (3.10 or newer, from python.org).
"""
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WIN = os.name == "nt"
VENV = os.path.join(ROOT, ".venv-build")
PACKAGES = ["pyinstaller", "pillow", "pysdl2", "pysdl2-dll"]


def run(cmd, **kw):
    print("$ " + " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=ROOT, **kw)


def main():
    os.chdir(ROOT)
    shutil.rmtree(VENV, ignore_errors=True)
    env = dict(os.environ)
    if WIN:
        run([sys.executable, "-m", "venv", VENV])
        py = os.path.join(VENV, "Scripts", "python.exe")
        run([py, "-m", "pip", "install", "-q", "--upgrade", "pip"])
        run([py, "-m", "pip", "install", "-q"] + PACKAGES)
    else:
        uv = shutil.which("uv")
        if not uv:
            sys.exit("uv isn't installed: pip install uv (or see https://docs.astral.sh/uv/)")
        run([uv, "python", "install", "3.12"])
        base = subprocess.run([uv, "python", "find", "3.12"], check=True, capture_output=True,
                              text=True).stdout.strip()
        run([uv, "venv", "-q", "-p", base, VENV])
        py = os.path.join(VENV, "bin", "python")
        run([uv, "pip", "install", "-q", "-p", py] + PACKAGES)
        # PyInstaller has to find libtcl/libtk next to the standalone Python.
        env["LD_LIBRARY_PATH"] = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(base))), "lib")

    sep = ";" if WIN else ":"
    cmd = [py, "-m", "PyInstaller", "--onefile", "--windowed", "--name", "ZoneLauncher", "--clean", "--noconfirm",
           "--add-data", f"assets{sep}assets", "--collect-all", "sdl2dll", "--hidden-import", "sdl2",
           "--hidden-import", "PIL._tkinter_finder"]      # what shows Pillow's pictures in Tk
    if WIN:
        cmd += ["--icon", os.path.join("assets", "icon.ico")]
    run(cmd + ["zonelauncher.py"], env=env)

    out = os.path.join(ROOT, "dist", "ZoneLauncher.exe" if WIN else "ZoneLauncher")
    if WIN or os.environ.get("DISPLAY"):
        run([out, "--check"])           # opens it, draws every page, closes it
    else:
        run([out, "--version"])
    print(f"Built {out} ({os.path.getsize(out) >> 20} MB)")


if __name__ == "__main__":
    main()
