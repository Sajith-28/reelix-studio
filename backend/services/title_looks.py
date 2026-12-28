"""
REELIX — looks for the titles of a client edit. The client's own look is the default; the others change fonts, colours and
shadows, never the words, their timing or their place.

A look names a font for each kind of line (lead: the white one, accent: the coloured one under it, tech: models and specs)
and the colours that take the place of the client's. Fonts are "Family:weight[:i]" from the app's library, or "client:Role".

The client's own look is a mix: white and lime for a two-line title, slanted yellow for a model, pale gold for specs. Each of those
is also a look of its own ("yellow", "goldspec", "lime"), so any title can wear it.
"""

OWN = "ameen"

SNOW = ((255, 255, 255), (255, 255, 255), (222, 227, 235))
LIME = ((226, 255, 142), (182, 255, 72), (126, 222, 26))  # these three as in compositor.py
YELLOW, SPEC = ((255, 252, 150), (252, 240, 0), (246, 186, 0)), ((255, 252, 226), (254, 222, 134), (222, 152, 44))
PALE = ((255, 255, 246), (255, 246, 142), (245, 200, 44))
SILVER = ((255, 255, 255), (224, 230, 237), (128, 139, 153), (244, 247, 250))
ORANGE = ((255, 216, 98), (255, 150, 28), (238, 66, 0))
LUXE = ((255, 247, 210), (247, 201, 85), (188, 120, 18), (255, 224, 142))
PINK, BLUE = ((255, 196, 246), (255, 84, 208), (240, 24, 172)), ((255, 255, 255), (160, 222, 255), (38, 156, 255))
EMBER, LEMON = ((255, 243, 128), (255, 172, 28), (255, 50, 14)), ((255, 247, 130), (255, 214, 20), (255, 172, 0))
ROSE, CREAM = ((255, 236, 242), (255, 150, 184), (236, 56, 118)), ((255, 251, 230), (255, 216, 134), (244, 168, 58))
VIOLET, MINT = ((142, 188, 255), (122, 98, 255), (188, 72, 255)), ((206, 255, 243), (66, 240, 204), (0, 206, 158))


def _look(name, lead, accent, tech, color, **more):
    return {"name": name, "lead": lead, "accent": accent, "tech": tech, "fills": {"accent": color, "spec": color, "tech": color, **more.pop("fills", {})},
            "caps": (), "apart": 0.0, "big": 1.0, "glow": None, "shadow": None, "slant": {}, **more}


LOOKS = {
    OWN: None,
    "yellow": _look("Ameen Yellow", "client:Wide", "client:Wide", "client:Wide", YELLOW, apart=0.34, shadow="block", slant={"lead": 0.2, "accent": 0.2, "tech": 0.2}),
    "goldspec": _look("Ameen Gold", "client:ThinSerif", "client:Wide", "client:Wide", SPEC, apart=0.3, slant={"accent": 0.2, "tech": 0.2}, fills={"lead": PALE}),
    "lime": _look("Ameen Lime", "client:Heavy", "client:Italic", "client:Italic", LIME),
    "sunset": _look("Sunset", "DM Serif Display:400", "Anton:400", "Anton:400", ORANGE, caps=("accent", "tech"), apart=0.5, big=1.4),
    "gold": _look("Gold Luxe", "Montserrat:800", "Playfair Display:900:i", "Montserrat:900", LUXE, caps=("lead",), apart=0.12),
    "chrome": _look("Chrome", "Archivo Expanded:900", "Instrument Serif:400:i", "Archivo Expanded:900", SILVER, caps=("lead",), apart=0.1, fills={"lead": SILVER, "accent": SNOW}),
    "editorial": _look("Editorial", "Inter Tight:800", "Instrument Serif:400:i", "Inter Tight:800", CREAM, apart=0.1),
    "rose": _look("Rose", "Inter Tight:800", "Playfair Display:700:i", "Inter Tight:900", ROSE, caps=("lead",), apart=0.12),
    "poster": _look("Poster", "Barlow Condensed:800:i", "Barlow Condensed:800:i", "Barlow Condensed:800:i", LEMON, caps=("lead", "accent", "tech"), apart=0.5, big=1.3, shadow="block"),
    "fire": _look("Fire", "Anton:400", "Anton:400", "Anton:400", EMBER, caps=("lead", "accent", "tech"), apart=0.54, big=1.4, glow=(255, 74, 10)),
    "block": _look("Block Yellow", "Archivo Expanded:900", "Archivo Expanded:900", "Archivo Expanded:900", LEMON, apart=0.34, shadow="block"),
    "neon": _look("Neon", "Unbounded:800", "Unbounded:800", "Unbounded:800", PINK, apart=0.34, glow=(255, 18, 181)),
    "ice": _look("Ice", "Sora:800", "Sora:800", "Sora:800", BLUE, apart=0.34, glow=(15, 141, 255)),
    "violet": _look("Violet", "Saira Expanded:800:i", "Saira Expanded:800:i", "Saira Expanded:800:i", VIOLET, caps=("lead", "accent"), apart=0.34, glow=(91, 61, 255)),
    "mint": _look("Mint", "Saira Expanded:800", "Saira Expanded:800", "Saira Expanded:800", MINT, caps=("lead", "accent"), apart=0.34, glow=(0, 190, 150)),
}
KIND = {"Heavy": "lead", "ThinRoman": "lead", "Italic": "accent", "ThinSerif": "accent", "Wide": "tech"}


def chosen(element, options):
    """Name of the look a title wears: its own, else the one for the whole video, else the client's."""
    for name in (element.get("look"), (options or {}).get("look")):
        if name in LOOKS:
            return name
    return OWN


def special(element, key, look):
    """
    Does this line wear the special style of its title (the lime, gold, yellow or red one) by itself? A word of it with "em" in its
    settings wears the other style. frontend/src/lib/clientStage.js has the same rule.
    """
    if element["type"] in ("pair", "price"):
        return key == "bottom"
    return key != "top" or look != OWN  # "best": pale over gold in the client's look, one colour in the others


def names():
    return [{"id": k, "name": v["name"] if v else "Ameen Classic"} for k, v in LOOKS.items()]
