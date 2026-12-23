<p align="center"><img src="art/showcase/library-wet.jpg" alt="ZoneLauncher showing WET Recompiled, over the whole window, with every game's cover along the bottom" width="100%"></p>

<h1 align="center">ZoneLauncher</h1>

<p align="center">
  One app that installs, updates and plays all of zonehammer's Xbox 360 recomps.<br>
  <b>Windows</b> and <b>Linux</b> (Steam Deck, ROG Ally and Legion Go with Bazzite, desktop distros).
</p>

<p align="center">
  <a href="https://github.com/zonehammer/zonelauncher/releases/latest/download/ZoneLauncher.exe"><b>Download for Windows</b></a>
  &nbsp;&nbsp;|&nbsp;&nbsp;
  <a href="https://github.com/zonehammer/zonelauncher/releases/latest/download/ZoneLauncher"><b>Download for Linux</b></a>
  &nbsp;&nbsp;|&nbsp;&nbsp;
  <a href="https://github.com/zonehammer/zonelauncher/releases/latest">What's new</a>
</p>

- **Every game in its own colours.** The whole window takes on the look of the
  game you're on, from that game's own launcher.
- **New recomps add themselves.** Nothing to update: they appear first in the row.
- **Made for a controller** as well as a mouse, from Game Mode to a desktop.
- **Steam in one press**, with box art, logo and icon.
- **Update all**: every game with an update, one after the other, in one press.
- **Keeps itself up to date**, and shows you when a game has an update.

## Showcase

### Your games

<table>
  <tr>
    <td width="50%"><img src="art/showcase/library-darksector.jpg" alt="Dark Sector Recompiled, in gunmetal and blue" width="100%"></td>
    <td width="50%"><img src="art/showcase/library-neverdead.jpg" alt="NeverDead Recompiled, in yellow and purple" width="100%"></td>
  </tr>
  <tr>
    <td width="50%"><img src="art/showcase/library-fracture.jpg" alt="Fracture Recompiled, in orange" width="100%"></td>
    <td width="50%"><img src="art/showcase/library-splatterhouse.jpg" alt="Splatterhouse Recompiled, in black and blood red" width="100%"></td>
  </tr>
  <tr>
    <td width="50%"><img src="art/showcase/library-conan.jpg" alt="Conan Recompiled, in bronze" width="100%"></td>
    <td width="50%"><img src="art/showcase/library-fightnight.jpg" alt="Fight Night Champion Recompiled, in gold and red" width="100%"></td>
  </tr>
</table>

### The library, and managing a game

<table>
  <tr>
    <td width="50%"><img src="art/showcase/library.jpg" alt="The library: every game's cover at once, with filters and sorting" width="100%"></td>
    <td width="50%"><img src="art/showcase/manage.jpg" alt="Manage: a game's version, install folder and Steam" width="100%"></td>
  </tr>
  <tr>
    <td colspan="2"><img src="art/showcase/library-gundam.jpg" alt="Dynasty Warriors: Gundam 3 Recompiled, in navy and red" width="100%"></td>
  </tr>
</table>

### Installing one

It finds your disc image, lets you pick the drive, then shows each step as it
builds. You can go back to your games while it runs.

<table>
  <tr>
    <td width="50%"><img src="art/showcase/install.jpg" alt="The install page: disc image, drive and options" width="100%"></td>
    <td width="50%"><img src="art/showcase/progress.jpg" alt="The progress page: steps, percentage and log" width="100%"></td>
  </tr>
</table>

### Settings

Match the game, or keep one look: Lightning, Rage, Steel or Inferno.

<p align="center"><img src="art/showcase/settings.jpg" alt="Settings: colours, updates, Steam and logs" width="75%"></p>

## How it works

ZoneLauncher doesn't contain any games or game code. For each game it builds the game
from **your own disc image** on your machine, the same as doing it by hand:

- **Linux**: it runs the game's own `tools/setup_linux.py` from its latest
  release.
- **Windows**: it does what the game's `<Name>Setup.exe` does: gets Git, CMake,
  Ninja, Clang and Python into the game's folder, gets the source at the latest
  release, and runs `tools\build.py --iso <your disc>`. Doing it itself is what
  lets each game go in any folder, on any drive.

## Games

The list isn't fixed. Every public `zonehammer/*-recomp` repo (archived ones too) with a
`tools/setup_linux.py` shows up by itself, newest first, so a new recomp
appears as soon as it's pushed (ZoneLauncher looks when it starts, every two
hours, and with **Settings > Check now**). Today that's:

- [WET Recompiled](https://github.com/zonehammer/wet-recomp)
- [Conan Recompiled](https://github.com/zonehammer/conan-recomp)
- [Fight Night Champion Recompiled](https://github.com/zonehammer/fightnight-recomp)
- [Dark Sector Recompiled](https://github.com/zonehammer/darksector-recomp)
- [Fracture Recompiled](https://github.com/zonehammer/Fracture-recomp)
- [Splatterhouse Recompiled](https://github.com/zonehammer/Splatterhouse-recomp)
- [NeverDead Recompiled](https://github.com/zonehammer/neverdead-recomp)
- [Stranglehold Recompiled](https://github.com/zonehammer/Stranglehold-recomp)
- [Lost Planet 2 Recompiled](https://github.com/zonehammer/LostPlanet2-Recomp)
- [Eat Lead: The Return of Matt Hazard Recompiled](https://github.com/zonehammer/eatlead-recomp)
- [Dynasty Warriors: Gundam 3 Recompiled](https://github.com/zonehammer/DWGundam3-Recomp)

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

There are two pages, and it opens on the one you used last:

- **Showcase**: one game over the whole window, in the colours of its own
  launcher, with every game's cover along the bottom. It shows how long you've
  played it (counted from 2.1.0 on).
- **Library**: every game's cover at once. Filter it by installed, updates or not
  installed, and sort it by newest, last played or A to Z. Choosing a game opens
  it in the showcase.

What you can do with a game:

- **Install**: opens the game's install page:
  1. **Your disc image**: the `.iso` files it found in your home folder,
     Downloads, Games and other drives, best match first, or browse for it.
  2. **Where to install it**: each drive with its free space, or another
     folder. Each game can go somewhere different.
  3. **When it is done**: add to Steam, desktop shortcut (Windows), delete the
     disc image.

  Then a progress page shows each step, how far it is and the log. **Back to
  games** leaves it running. The first build takes 10 to 30 minutes and needs
  about 14 GB free.
- **Update to X**: shows when there's a newer release. No disc needed after the
  first time; your saves and settings stay. **What's new** shows the release
  notes.
- **Update all**: updates every game that has an update, one after the other. If
  one doesn't work it goes on with the next and says which; stopping one stops the
  rest.
- **Manage**: the game's version, install folder and Steam. **Rebuild** builds the
  same version again.
- **Manage > Install folder > Change** points ZoneLauncher at a game that's already
  installed somewhere else.
- **Manage > Add to Steam**, if you want it there: adds the game as a non-Steam game (with Proton
  Experimental set, on Linux), **with its own artwork**. Steam is closed for a
  moment while it's added (otherwise it overwrites the change) and started
  again. Steam's files are backed up first (`*.zonelauncher.bak`). Do this in
  Desktop Mode.
- **Play**: starts the game's launcher. The game doesn't have to be in Steam. On Linux
  it runs with the Proton that Steam has installed (Proton Experimental if it's
  there); with none, Play offers to have Steam install it. A game that you've added
  to Steam starts through Steam. If one doesn't start, the log is
  `logs/play-<game>.log`, beside the install logs.
- **Settings**: colours (match the game, or always Lightning, Rage, Steel or
  Inferno), check for updates, add ZoneLauncher itself to Steam, install logs.
- **Update ZoneLauncher**: when there's a newer ZoneLauncher, a button at the
  top downloads it, swaps it in and restarts.

### Controller

| | |
|---|---|
| D-pad / left stick | move between buttons and games |
| A | choose |
| B | back / cancel |
| LB / RB | previous / next game (in the library: the filter) |
| X | manage the game (in the library: play it) |
| Y | showcase / library |
| Right stick | scroll |
| Start | update ZoneLauncher (when there's an update) |

Any controller SDL knows works: Xbox, PlayStation, Switch Pro, Steam Deck, ROG
Ally and others. The keyboard works the same way (arrows, Enter, Esc,
Page Up/Down, M for Manage, L for the library). F11 is full screen.

Logs of each install are in `~/.cache/zonelauncher/logs` (Linux) or
`%LOCALAPPDATA%\ZoneLauncher\cache\logs` (Windows).

## Steam artwork

Made from what's in each game's own repo:

- `docs/banner.jpg` (or `.png`): box art and wide capsule are made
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

Its look comes from the repo too, with nothing to change in ZoneLauncher:

- **Colours**: from `launcher/theme.h` (the `kBg`, `kPanel`, `kText`... lines and
  the Play button's gradient). While that's still a copy of another game's, the
  colours come from the banner.
- **Picture**: `docs/hero.jpg` (or `.png`) if there is one: a wide picture with
  **no writing on it** and the character right of the middle, 1920x800 or so. If
  not, `docs/banner.jpg` without its bottom part. A banner with its title on the
  left looks better with a `hero.jpg`.
- **Cover**: `docs/cover.jpg` (or `.png`) if there is one: tall, 600x900 or so, best
  with no writing on it. If not, it's cut from the picture by itself.

## Building

```
python tools/build.py    # Linux:   dist/ZoneLauncher      (needs uv: pip install uv)
python tools\build.py    # Windows: dist\ZoneLauncher.exe  (needs Python 3.10+)
```

Publishing a release on GitHub builds both and attaches them to the release by
itself, as `ZoneLauncher` and `ZoneLauncher.exe`. ZoneLauncher's updater looks
for exactly those names, so keep them. Bump `VERSION` in `zonelauncher.py` and
tag the release `v<VERSION>`. `tools/make_assets.py` remakes
the icon and Steam artwork from `art/zonehammer.png`.

## Licence

MIT. See [LICENSE](LICENSE). The Barlow, Roboto Mono and Inter fonts in `assets/`
are under the SIL Open Font License (`assets/*-LICENSE.txt`).
