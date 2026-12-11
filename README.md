<p align="center"><img src="art/screenshot.png" alt="ZoneLauncher" width="100%"></p>

# ZoneLauncher

One app that installs, updates and adds to Steam all of zonehammer's Xbox 360
recomps, on **Linux** (Steam Deck, ROG Ally / Legion Go with Bazzite, desktop
distros) and **Windows**. It updates itself and works with a controller.

It doesn't contain any games or game code. For each game it runs that game's
own installer from its latest release, which builds the game from **your own
disc image** on your machine, the same as doing it by hand:

- **Linux**: the game's `tools/setup_linux.py`
- **Windows**: the game's `<Name>Setup.exe` (and `<Name>Setup.exe --update
  <folder>` to update it, like the game launcher's Update button)

## Games

The list isn't fixed. Every public `zonehammer/*-recomp` repo (archived ones too) with a
`tools/setup_linux.py` shows up by itself, oldest first, so a new recomp
appears as soon as it's pushed. Today that's:

- [WET Recompiled](https://github.com/zonehammer/wet-recomp)
- [Conan Recompiled](https://github.com/zonehammer/conan-recomp)
- [Fight Night Champion Recompiled](https://github.com/zonehammer/fightnight-recomp)
- [Dark Sector Recompiled](https://github.com/zonehammer/darksector-recomp)

## Install

### Windows

Download **ZoneLauncher.exe** from the
[latest release](https://github.com/zonehammer/zonelauncher/releases/latest),
put it somewhere it can stay (for example `C:\ZoneLauncher\`) and run it. After
the first start it's in the Start menu as **ZoneLauncher**.

### Linux

In Desktop Mode, download **ZoneLauncher** from the
[latest release](https://github.com/zonehammer/zonelauncher/releases/latest),
then in a terminal (Konsole):

```sh
mkdir -p ~/Applications
mv ~/Downloads/ZoneLauncher ~/Applications/
chmod +x ~/Applications/ZoneLauncher
~/Applications/ZoneLauncher
```

After the first start it's in your app menu as **ZoneLauncher**.

## Using it

- **Install**: on Linux, pick your disc image (`.iso`) from the list (it looks
  in your home folder, Downloads, Games, SD cards and USB drives) or browse for
  it. On Windows, the game's own Setup opens: pick your disc there. The first
  build takes a while and needs about 14 GB free. Each game goes in its usual
  folder (`~/WET-Recomp` on Linux, `C:\WET-Recomp` on Windows); **change**
  picks another one.
- **Update**: shows **Update to vX** when there's a newer release. No disc
  needed after the first time.
- **Add to Steam**: adds the game as a non-Steam game (with Proton
  Experimental set, on Linux), **with its own artwork**: box art, wide capsule, the big picture at the
  top of its page, logo and icon. Steam is closed for a moment while it's added
  (otherwise it overwrites the change) and started again. Steam's files are
  backed up first (`*.zonelauncher.bak`). Do this in Desktop Mode.
- **Add ZoneLauncher to Steam** (top right): puts ZoneLauncher itself in your
  library with ZoneHammer artwork, so you can open it from Game Mode too.
- **Play**: on Linux it starts through Steam (in Game Mode it's under Library >
  Non-Steam); on Windows it starts the game's launcher.
- **Theme**: Lightning, Rage, Steel or Inferno.
- **Update ZoneLauncher**: when there's a newer ZoneLauncher, a button at the
  top downloads it, swaps it in and restarts.

### Controller

| | |
|---|---|
| D-pad / left stick | move between buttons |
| A | choose |
| B | back / cancel |
| LB / RB | change theme |
| Right stick | scroll the log |
| Start | update ZoneLauncher (when there's an update) |

Any controller SDL knows works: Xbox, PlayStation, Switch Pro, Steam Deck, ROG
Ally and others. The keyboard works the same way (arrows, Enter, Esc,
Page Up/Down).

Logs of each install are in `~/.cache/zonelauncher/logs` (Linux) or
`%LOCALAPPDATA%\ZoneLauncher\cache\logs` (Windows).

## Steam artwork

Made from what's in each game's own repo:

- `docs/banner.jpg` (or `.png`): box art, wide capsule and page header are made
  from it, with the game's name on the box art.
- `launcher/game.ico`: the icon.
- `art/steam/capsule.png` (600×900), `wide.png` (920×430), `hero.png`
  (1920×620), `logo.png` (transparent) and `icon.png` (256×256): optional.
  Any of these that exist are used exactly as they are, in place of the made
  ones.

A repo with no banner gets ZoneHammer artwork with the game's name on it.

## For a new recomp

To have ZoneLauncher pick it up, the repo needs to:

1. be public and named `<something>-recomp`,
2. have `tools/setup_linux.py` copied from one of the others with the names
   changed. ZoneLauncher reads the game's name from its first line
   (`Set up and build <Name> on Linux`), the install folder from the `--dir`
   default, and the launcher from the `"runtime", "<Name>Launcher.exe"` path.

## Building

```
python tools/build.py    # Linux:   dist/ZoneLauncher      (needs uv: pip install uv)
python tools\build.py    # Windows: dist\ZoneLauncher.exe  (needs Python 3.10+)
```

Publishing a release on GitHub builds both and attaches them to the release by
itself, as `ZoneLauncher` and `ZoneLauncher.exe`. ZoneLauncher's updater looks
for exactly those names, so keep them. Bump `VERSION` in `zonelauncher.py` and
tag the release `v<VERSION>`. `tools/make_assets.py` remakes
the header images and icon from `art/zonehammer.png`.

## Licence

MIT. See [LICENSE](LICENSE). The Inter font in `assets/` is under the SIL Open
Font License ([assets/Inter-LICENSE.txt](assets/Inter-LICENSE.txt)).
