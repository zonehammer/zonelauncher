"""Finds out about a game online: when it came out, on what, who made it, who published it, its type.

It asks Wikidata, the facts behind Wikipedia, which is free and needs no key. Only games that came
out on the consoles that get recompiled are looked at, and only one with the same name counts: with
no sure match there are no facts, rather than another game's. gameinfo.py says when it's used.

  python lookup.py "Dark Sector"      shows what it finds
"""
import json
import re
import unicodedata
import urllib.parse

API = "https://www.wikidata.org/w/api.php?format=json&"
CONSOLES = ["Q48263", "Q10680", "Q10683"]           # Xbox 360, PlayStation 2, PlayStation 3
PLATFORM, DATE, PLACE, MAKER, PUBLISHER, GENRE = "P400", "P577", "P291", "P178", "P123", "P136"
AMERICA = {"Q30", "Q49", "Q2017699"}                # the United States, North America
MONTHS = "January February March April May June July August September October November December".split()
SHORT = {"microsoft windows": "PC", "windows": "PC", "personal computer": "PC", "macos": "Mac", "mac os x": "Mac",
         "classic mac os": "Mac", "nintendo switch": "Switch", "ios": "iPhone"}


def plain(name):
    """A name without what's written differently from place to place."""
    t = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower().replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def words(item):
    """(its name, every name it goes by)"""
    labels, aliases = item.get("labels") or {}, item.get("aliases") or {}
    pick = lambda d: d.get("en") or d.get("mul")
    label = (pick(labels) or {}).get("value", "") if labels else ""
    also = [a["value"] for lang in ("en", "mul") for a in (aliases.get(lang, []) if aliases else [])]
    return label, [label] + also


def fits(name, item):
    """How sure it is that this is the game: 2 the same name, 1 the same before a subtitle, 0 no."""
    want, best = plain(name), 0
    for n in words(item)[1]:
        if n and plain(n) == want:
            return 2
        if n and plain(re.split(r":| [-\u2013\u2014] ", n)[0]) == want:
            best = 1
    return best


def claims(item, prop):
    """What it says for a property, the preferred ones if some are."""
    all_ = [c for c in (item.get("claims") or {}).get(prop, [])
            if c.get("rank") != "deprecated" and c["mainsnak"].get("snaktype") == "value"]
    return [c for c in all_ if c.get("rank") == "preferred"] or all_


def ids(item, prop):
    return [c["mainsnak"]["datavalue"]["value"]["id"] for c in claims(item, prop)]


def released(item):
    """(when, whether that's the US date): the US one if it has one, or the first."""
    found = []
    for c in (item.get("claims") or {}).get(DATE, []):
        if c.get("rank") == "deprecated" or c["mainsnak"].get("snaktype") != "value":
            continue
        v = c["mainsnak"]["datavalue"]["value"]
        m = re.match(r"\+(\d{4})-(\d\d)-(\d\d)", v["time"])
        if not m or v["precision"] < 9:
            continue
        y, mo, d = (int(x) for x in m.groups())
        mo, d = mo if v["precision"] >= 10 else 0, d if v["precision"] >= 11 else 0
        where = {q["datavalue"]["value"]["id"] for q in c.get("qualifiers", {}).get(PLACE, [])
                 if q.get("snaktype") == "value"}
        text = " ".join(str(x) for x in (d, MONTHS[mo - 1] if mo else 0, y) if x)
        found.append((not where & AMERICA, y, mo or 13, d or 32, text))
    if not found:
        return None, False
    best = min(found)
    return best[4], not best[0]


def look_up(name, fetch):
    """The facts, or None if it isn't sure which game it is. fetch(url) gives bytes; it raises when offline."""
    def ask(**k):
        got = json.loads(fetch(API + urllib.parse.urlencode(k)))
        if "error" in got:
            raise OSError(got["error"].get("info", "Wikidata said no"))
        return got

    if not plain(name):
        return None
    on = "|".join(f"{PLATFORM}={c}" for c in CONSOLES)
    got = ask(action="query", list="search", srsearch=f"{plain(name)} haswbstatement:{on}", srlimit=15)
    hits = [h["title"] for h in got.get("query", {}).get("search", []) if re.fullmatch(r"Q\d+", h["title"])]
    if not hits:
        return None
    got = ask(action="wbgetentities", ids="|".join(hits), props="labels|aliases|claims", languages="en|mul")
    items = [i for i in got.get("entities", {}).values() if "missing" not in i]
    for sure in (2, 1):
        found = [i for i in items if fits(name, i) == sure]
        if len(found) > 1:                  # two with the same name: the one on the Xbox 360, or neither
            found = [i for i in found if CONSOLES[0] in ids(i, PLATFORM)]
        if len(found) == 1:
            item = found[0]
            break
        if found:
            return None
    else:
        return None

    parts = {p: ids(item, p) for p in (PLATFORM, MAKER, PUBLISHER, GENRE)}
    need = list(dict.fromkeys(q for v in parts.values() for q in v))[:50]
    names = {}
    if need:
        got = ask(action="wbgetentities", ids="|".join(need), props="labels", languages="en|mul")
        names = {q: words(i)[0] for q, i in got.get("entities", {}).items()}
    say = {p: [names[q] for q in v if names.get(q)] for p, v in parts.items()}

    out = {}
    when, us = released(item)
    if when:
        out["released"], out["us"] = when, us
    consoles = [SHORT.get(n.lower(), n) for n in say[PLATFORM]
                if not re.search(r"network|live|cloud|store|geforce|stadia|luna", n, re.I)]
    consoles = sorted(dict.fromkeys(consoles), key=lambda n: 0 if n.startswith("PlayStation") else 1 if n.startswith("Xbox") else 2)
    if consoles:
        out["platforms"] = consoles[:6]
    for key, prop in (("developer", MAKER), ("publisher", PUBLISHER)):
        if say[prop]:
            out[key] = " and ".join(say[prop][:2])
    if say[GENRE]:
        t = re.sub(r"\s+(video )?game$", "", say[GENRE][0])
        out["type"] = t[:1].upper() + t[1:]
    return out or None


if __name__ == "__main__":
    import sys
    import urllib.request

    def get(url):
        agent = {"User-Agent": "ZoneLauncher/3.1 (https://github.com/zonehammer/zonelauncher)"}
        return urllib.request.urlopen(urllib.request.Request(url, headers=agent), timeout=30).read()
    for k, v in (look_up(" ".join(sys.argv[1:]), get) or {"No sure match for": " ".join(sys.argv[1:])}).items():
        print(f"{k}: {', '.join(v) if isinstance(v, list) else v}")
