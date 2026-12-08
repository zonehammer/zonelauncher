<p align="center"><img src="art/screenshot.png" alt="ZoneLauncher" width="100%"></p>

# ZoneLauncher

One app that installs, updates and adds to Steam all of zonehammer's Xbox 360
recomps on Linux: Steam Deck, ROG Ally / Legion Go with Bazzite, and desktop
distros.

It doesn't contain any games or game code. For each game it downloads that
game's own `tools/setup_linux.py` from its latest release and runs it, which
builds the game from **your own disc image** on your machine, the same as doing
it by hand.

## Games

The list isn't fixed. Every public `zonehammer/*-recomp` repo (archived ones too) with a
`tools/setup_linux.py` shows up by itself, oldest first, so a new recomp
appears as soon as it's pushed. Today that's:

- [WET Recompiled](https://github.com/zonehammer/wet-recomp)
- [Conan Recompiled](https://github.com/zonehammer/conan-recomp)
- [Fight Night Champion Recompiled](https://github.com/zonehammer/fightnight-recomp)
- [Dark Sector Recompiled](https://github.com/zonehammer/darksector-recomp)

## Install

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

- **Install**: pick your disc image (`.iso`). The first build takes a while and
  needs about 14 GB free. Each game goes in its usual folder (`~/WET-Recomp`
  etc.); **change** picks another one.
- **Update**: shows **Update to vX** when there's a newer release. No disc
  needed after the first time.
- **Add to Steam**: adds the game as a non-Steam game with Proton Experimental
  set, **with its own artwork**: box art, wide capsule, the big picture at the
  top of its page, logo and icon. Steam is closed for a moment while it's added
  (otherwise it overwrites the change) and started again. Steam's files are
  backed up first (`*.zonelauncher.bak`). Do this in Desktop Mode.
- **Add ZoneLauncher to Steam** (top right): puts ZoneLauncher itself in your
  library with ZoneHammer artwork, so you can open it from Game Mode too.
- **Play**: starts it through Steam. In Game Mode it's under Library >
  Non-Steam.
- **Theme**: Lightning, Rage, Steel or Inferno.

Logs of each install are in `~/.cache/zonelauncher/logs`.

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

```sh
sh tools/build.sh        # -> dist/ZoneLauncher
```

Needs [uv](https://docs.astral.sh/uv/). Publishing a release on GitHub builds
it and attaches it to the release by itself. `tools/make_assets.py` remakes
the header images and icon from `art/zonehammer.png`.

## Licence

MIT. See [LICENSE](LICENSE). The Inter font in `assets/` is under the SIL Open
Font License ([assets/Inter-LICENSE.txt](assets/Inter-LICENSE.txt)).
