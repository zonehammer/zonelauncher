"""The styles (Settings > Style) and the colours each one makes of a game's own.

  vivid:  the whole window in the game's main colour, what's picked in its deep one
  bold:   a deep window with bright shelves, what's picked in the bright colour
  sharp:  vivid's colours with hard angles: slanted shelves and buttons, cut corners, stripes
  dark:   deep shades of the game's colours, with the bright one for the buttons

focus, focus_ink and ring are the marker for where you are: it turns white, with a line round it.

A palette is what's behind the writing (bg), the writing (text, dim, head), and the buttons
on it. A window has four: "ground", "tray" (a shelf), "panel" (what's picked) and "box"
(the panels on the other pages).
"""
import colorsys

from looks import contrast, hexc, mix, rgb

STYLES = [("vivid", "Vivid", "All in the game's colour"),
          ("bold", "Bold", "Bright shelves, glowing pick"),
          ("sharp", "Sharp", "Strong colours, hard angles"),
          ("dark", "Dark", "Deep shades, easy on the eyes")]
DARK, WHITE = "#170f1c", "#ffffff"

# Settings > Colours: the same ones for every game.
THEMES = {"Lightning": ["#0b62f0", "#08246e", "#5de1ff"], "Rage": ["#cf1020", "#57060f", "#ffd23f"],
          "Steel": ["#5b6371", "#262a31", "#e4e8ef"], "Inferno": ["#d9480a", "#6b1d05", "#ffc93c"]}
PLAIN = THEMES["Lightning"]


def ink_on(c):
    return WHITE if contrast(WHITE, c) >= 2.8 else DARK


def from_accent(accent):
    """Main, deep and bright, for a game that nobody has picked colours for."""
    h, s, v = colorsys.rgb_to_hsv(*(x / 255 for x in rgb(accent)))
    if s < .18:
        return list(THEMES["Steel"])
    make = lambda hh, ss, vv: hexc(x * 255 for x in colorsys.hsv_to_rgb(hh % 1, ss, vv))
    s, v = max(.82, s), .92
    while v > .4 and contrast(WHITE, make(h, s, v)) < 4 and not .11 < h < .19:
        v -= .03
    warm = h < .22 or h > .9
    hot = "#4df0ff" if .5 < h < .72 else "#ffd23f" if not .08 < h < .22 else "#ff7ad9"
    return [make(h, s, v), make(h + (.04 if warm else 0), .9, .38), hot]


def _palette(bg, ink, buttons, sharp):
    btn, on = next(((b, i) for b, i in buttons if contrast(b, bg) >= 1.9), (ink, bg))
    dim = mix(ink, bg, .16)
    bright = buttons[0][0]
    return dict(bg=bg, text=ink, dim=dim if contrast(dim, bg) >= 4.5 else ink, top=btn, on=on, accent=btn,
                head=bright if ink == WHITE and contrast(bright, bg) >= 4.5 else ink,
                focus=WHITE, focus_ink=DARK, ring=ink,
                button=mix(bg, ink, .2 if ink == WHITE else .15), edge=mix(bg, ink, .4), picked=mix(bg, ink, .3),
                bad=next((c for c in ("#ff8a8d", "#ffd0d1", "#8c0010") if contrast(c, bg) >= 4.5), ink), sharp=sharp)


def paint(style, colours):
    main, deep, hot = colours[:3]
    sharp = style == "sharp"
    buttons = [(hot, ink_on(hot) if contrast(WHITE, hot) >= 4.5 else DARK), (deep, WHITE)]
    if style == "bold":
        glow = colours[3] if len(colours) > 3 else hot
        buttons[0] = (glow, buttons[0][1])
        u = dict(ground=_palette(deep, WHITE, buttons, sharp), tray=_palette(main, ink_on(main), buttons, sharp),
                 panel=_palette(glow, ink_on(glow) if contrast(WHITE, glow) >= 4.5 else DARK, buttons[1:], sharp),
                 tag=(WHITE, "#15171b"))
        u["box"] = u["tray"]
        return u
    if style == "dark":
        # What's picked keeps the game's colour: nothing goes black behind it.
        pick = deep if ink_on(main) == DARK else mix(deep, main, .3)
        ground, tray = mix(deep, "#07070b", .74), mix(deep, "#0b0b11", .46)
        u = dict(ground=_palette(ground, WHITE, buttons, sharp), tray=_palette(tray, WHITE, buttons, sharp),
                 panel=_palette(pick, WHITE, buttons, sharp), tag=(hot, "#15171b"))
        u["box"] = u["tray"]
        return u
    ink = ink_on(main)
    tray = mix(main, WHITE, .45 if ink == DARK else .2)
    u = dict(ground=_palette(main, ink, buttons, sharp), tray=_palette(tray, ink, buttons, sharp),
             panel=_palette(deep, WHITE, buttons, sharp), tag=(hot, "#15171b"))
    u["box"] = u["panel"]
    if sharp:
        u["stripes"] = mix(main, WHITE, .25) if ink == DARK else mix(main, "#000000", .15)
    return u
