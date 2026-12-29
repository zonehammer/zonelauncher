<p align="center"><img src="art/styles/vivid-neverdead.jpg" alt="ZoneLauncher: a shelf of PC DVD cases standing side on, with NeverDead pulled out to show its cover, and its details beside it" width="100%"></p>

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

<p align="center">
  <a href="https://ko-fi.com/zonehammer"><img src="docs/ko-fi.svg" alt="Brought back a favourite? These ports are free. If you're having fun, buy me a coffee and help fuel the next one: ko-fi.com/zonehammer" width="100%"></a>
</p>

- **A shelf of your games**, PC DVD cases standing side on and slightly turned. The one you pick
  comes out and turns to show its cover, with when it came out, on what, and who made it beside it.
- **Four styles**: Vivid, Bold, Sharp and Dark, in the picked game's own colours.
- **New recomps add themselves**, facts and all, and the shelf grows to fit them.
- **New artwork is found by itself** in the games' repositories, and framed to fit the case.
- **Made for a controller** as well as a mouse, from Game Mode to a desktop.
- **Steam in one press**, with box art, logo and icon.
- **Update all**: every game with an update, one after the other, in one press.
- **Keeps itself up to date**, and shows you when a game has an update.

## Showcase

### Vivid

<img src="art/styles/vivid-wet.jpg" alt="The Vivid style, with WET in pink" width="100%">

### Bold

<table>
  <tr>
    <td width="50%"><img src="art/styles/bold-gundam.jpg" alt="The Bold style, with Gundam 3 in blue and yellow" width="100%"></td>
    <td width="50%"><img src="art/styles/bold-lostplanet2.jpg" alt="The Bold style, with Lost Planet 2 in blue and orange" width="100%"></td>
  </tr>
</table>

### Sharp

<table>
  <tr>
    <td width="50%"><img src="art/styles/sharp-darksector.jpg" alt="The Sharp style, with Dark Sector" width="100%"></td>
    <td width="50%"><img src="art/styles/sharp-splatterhouse.jpg" alt="The Sharp style, with Splatterhouse" width="100%"></td>
  </tr>
</table>

### Dark

<table>
  <tr>
    <td width="50%"><img src="art/styles/dark-wet.jpg" alt="The Dark style, with WET" width="100%"></td>
    <td width="50%"><img src="art/styles/dark-darksector.jpg" alt="The Dark style, with Dark Sector" width="100%"></td>
  </tr>
</table>

### Managing a game, its picture, and Settings

<table>
  <tr>
    <td width="50%"><img src="art/styles/manage.jpg" alt="Manage: version, install folder, Steam and the picture on the case" width="100%"></td>
    <td width="50%"><img src="art/styles/adjust.jpg" alt="Moving the picture on a case" width="100%"></td>
  </tr>
</table>

<p align="center"><img src="art/styles/settings.jpg" alt="Settings: the four styles, colours, updates, artwork, Steam and logs" width="75%"></p>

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

It opens on the shelf. Pick a case and it comes out and turns round, with the game's details and
buttons in the panel beside it. The shelf holds 16 big cases, then smaller ones from the 17th game on
(more in a wide window), and scrolls when even those don't fit. Along the top: show all, installed, updates
or not installed; sort by newest, last played or A to Z; and **Update all**.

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
- **Manage > Adjust picture**: move or zoom the picture on the case with the buttons, the mouse or the
  right stick, or use another picture from the game's repository. It's never stretched. **Let
  ZoneLauncher choose** goes back.
- **Settings**: the style (Vivid, Bold, Sharp or Dark), the colours (match the game, or always Lightning,
  Rage, Steel or Inferno), check for updates, scan for new artwork, add ZoneLauncher itself to Steam,
  install logs.
- **Update ZoneLauncher**: when there's a newer ZoneLauncher, a button at the
  top downloads it, swaps it in and restarts.

### Controller

| | |
|---|---|
| D-pad / left stick | move between cases and buttons |
| A | on a case: play, install or show progress. On a button: press it |
| B | back / cancel |
| LB / RB | previous / next game |
| X | manage the game |
| Y | next filter |
| Right stick | scroll, or zoom a picture |
| Start | settings |

Any controller SDL knows works: Xbox, PlayStation, Switch Pro, Steam Deck, ROG
Ally and others. The keyboard works the same way (arrows, Enter, Esc,
Page Up/Down, M for Manage, F for the filter, S for Settings). F11 is full screen.

It's laid out for a 720p screen exactly, and scales from there. A small screen (up to 800 lines) and
Game Mode are filled from the start; **Settings > Full screen** changes that and is remembered.

Wherever you are is white with a line round it, and the bottom line says what A does there. The picked
case stands forward while you're on the shelf, and settles back when you move to a button.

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

Everything else is optional, and comes from the repo too, with nothing to change in ZoneLauncher:

- **Artwork**: any picture in `docs/`, `docs/art/`, `art/`, `art/steam/` or `launcher/` with cover, hero, banner,
  poster, box, key art or capsule in its name. For the case it takes `docs/cover.*` first, then `docs/hero.*`,
  the launcher's banner, and `docs/banner.*`. ZoneLauncher looks again after every push to the repo, and
  **Scan now** looks straight away. The best one has no writing on it and the character clear to see.
- **Facts**: when it came out, on what, who made it and its type are looked up on
  [Wikidata](https://www.wikidata.org) by the game's name. If there's no sure match they're left out.
- **`docs/game.json`** is for anything that's missing or wrong, and for the colours. Leave out the rest:

  ```json
  {"released": "25 March 2008", "platforms": ["PlayStation 3", "Xbox 360"],
   "developer": "...", "publisher": "...", "type": "Hack and slash",
   "colours": ["#cc0d1d", "#560616", "#ffd23f"]}
  ```

  The colours are the main one, a deep one and a bright one. Without them they're made from the
  game's own launcher (`launcher/theme.h`), or from the artwork while that's still a copy of
  another game's.

The first 15 games' facts and colours are in `gameinfo.py`, and the framing of their artwork in `artwork.py`.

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
