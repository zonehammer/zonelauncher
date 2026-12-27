"""What ZoneLauncher knows about each game: its colours and the facts beside the shelf.

A new recomp doesn't have to be added here: what isn't known is looked up online (lookup.py), by
the game's name. docs/game.json in its repo says otherwise, if that's missing or wrong:

  {"released": "25 March 2008", "platforms": ["PlayStation 3", "Xbox 360"], "developer": "...",
   "publisher": "...", "type": "Hack and slash", "colours": ["#cc0d1d", "#560616", "#ffd23f"]}

All of it is optional. colours are the main one, a deep one and a bright one; without
them they're made from the game's own launcher or its artwork. Dates are the US release.
"""
import json
import os
import time

import lookup


def _g(colours, band, ink, released, platforms, developer, publisher, kind):
    return dict(colours=colours.split(), band=band, ink=ink, released=released, platforms=platforms,
                developer=developer, publisher=publisher, type=kind)


PS3, X360, PC = "PlayStation 3", "Xbox 360", "PC"
SHOOTER, SLASH = "Third-person shooter", "Hack and slash"

# colours: main, deep, bright, and another bright one for the Bold style where the first is too like the main one.
# band, ink: the strip with the name on the case.
GAMES = {
    "wet-recomp": _g("#d10068 #650044 #ffe100", "#8f0f0d", "#ffe08a", "15 September 2009", [PS3, X360],
                     "Artificial Mind and Movement", "Bethesda Softworks", SHOOTER),
    "conan-recomp": _g("#c03a08 #651707 #ffc93c", "#7a5423", "#ffffff", "23 October 2007", [PS3, X360],
                       "Nihilistic Software", "THQ", "Action adventure"),
    "fightnight-recomp": _g("#dc0f2a #1b1f66 #ffcc2e", "#d9d4ca", "#7a0a1a", "1 March 2011", [PS3, X360, "iPhone"],
                            "EA Canada", "EA Sports", "Boxing"),
    "darksector-recomp": _g("#3f2fe0 #1b1179 #5de1ff", "#2f4468", "#ffffff", "25 March 2008", [PS3, X360, PC],
                            "Digital Extremes", "D3 Publisher", SHOOTER),
    "fracture-recomp": _g("#ff7a14 #08506a #ffcf33", "#d95d10", "#160a02", "7 October 2008", [PS3, X360],
                          "Day 1 Studios", "LucasArts", SHOOTER),
    "splatterhouse-recomp": _g("#cc0d1d #560616 #ffd23f", "#5e0e0e", "#ffffff", "23 November 2010", [PS3, X360],
                               "Namco Bandai Games", "Namco Bandai Games", "Beat 'em up"),
    "neverdead-recomp": _g("#ffc400 #5a18b8 #ffd21f #ff7ad9", "#ffc30c", "#1a1405", "31 January 2012", [PS3, X360],
                           "Rebellion", "Konami", SHOOTER),
    "stranglehold-recomp": _g("#d8240d #7d0d10 #ffc21a", "#c9201a", "#ffffff", "5 September 2007", [PS3, X360, PC],
                              "Midway Studios Chicago", "Midway Games", SHOOTER),
    "lostplanet2-recomp": _g("#0074b8 #003f73 #ff9a33", "#2a7fb0", "#ffffff", "11 May 2010", [PS3, X360, PC],
                             "Capcom", "Capcom", SHOOTER),
    "eatlead-recomp": _g("#437a0f #234907 #ffc21a", "#59603a", "#ffffff", "26 February 2009", [PS3, X360],
                         "Vicious Cycle Software", "D3 Publisher", SHOOTER),
    "dwgundam3-recomp": _g("#2142f0 #141b8c #ffd400", "#22408f", "#ffffff", "28 June 2011", [PS3, X360],
                           "Omega Force", "Namco Bandai Games", SLASH),
    "quantumtheory-recomp": _g("#b3124f #5e0b3c #ff8a4d", "#5b2733", "#ffffff", "28 September 2010", [PS3, X360],
                               "Team Tachyon", "Tecmo Koei", SHOOTER),
    "afrosamurai-recomp": _g("#c4001d #7d0014 #ffd23f", "#b3151b", "#ffffff", "27 January 2009", [PS3, X360],
                             "Namco Bandai Games", "Namco Bandai Games (Surge)", SLASH),
    "bladesoftime-recomp": _g("#0b55f5 #0a2790 #4df0ff", "#1f4a8c", "#ffffff", "6 March 2012",
                              [PS3, X360, PC, "Mac", "Switch"], "Gaijin Entertainment", "Konami", SLASH),
    "vickingsbfa-recomp": _g("#08758f #063f57 #ffb03a", "#46606f", "#ffffff", "25 March 2008", [PS3, X360, PC],
                             "Creative Assembly", "Sega", SLASH),
}


def _colour(c):
    return isinstance(c, str) and len(c) == 7 and c[0] == "#" and all(x in "0123456789abcdefABCDEF" for x in c[1:])


def about(repo, path=None):
    """The facts for a repo: the ones above, with anything its own docs/game.json says instead."""
    out = dict(GAMES.get(repo.lower(), {}))
    if path:
        try:
            with open(path, encoding="utf-8") as f:
                own = json.load(f)
            for k in ("released", "developer", "publisher", "type"):
                if isinstance(own.get(k), str) and own[k].strip():
                    out[k] = own[k].strip()[:60]
            if isinstance(own.get("platforms"), list):
                out["platforms"] = [str(x)[:24] for x in own["platforms"][:6]]
            c = own.get("colours") or own.get("colors")
            if isinstance(c, list) and len(c) >= 3 and all(_colour(x) for x in c):
                out["colours"] = c[:4]
        except (OSError, ValueError, AttributeError):
            pass
    return out


FACTS = ("released", "platforms", "developer", "publisher", "type")


def fill_in(facts, name, cache, fetch=None, now=False):
    """Add what's missing from what was found online. cache: the file that's kept in.
    fetch: None to only use that. It asks again after 30 days, or a day if it found nothing (now: straight away)."""
    if all(facts.get(k) for k in FACTS):
        return facts
    try:
        with open(cache, encoding="utf-8") as f:
            kept = json.load(f)
        if kept["name"] != name:
            kept = None
    except (OSError, ValueError, KeyError, TypeError):
        kept = None
    found = (kept or {}).get("facts")
    old = time.time() - (kept or {}).get("when", 0)
    if fetch and (old > (30 if found else 1) * 86400 or now and not found):
        try:
            found = lookup.look_up(name, fetch) or found
            os.makedirs(os.path.dirname(cache), exist_ok=True)
            with open(cache, "w", encoding="utf-8") as f:
                json.dump({"name": name, "when": time.time(), "facts": found}, f)
        except Exception:                   # offline, or an answer it doesn't understand: next time
            pass
    for k in FACTS:
        if not facts.get(k) and (found or {}).get(k):
            facts[k] = found[k]
            if k == "released":
                facts["us"] = bool(found.get("us"))
    return facts
