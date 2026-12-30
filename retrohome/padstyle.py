"""Controller families and the names printed on their buttons.

Actions use Xbox-style positions (a = bottom face button, b = right, x = left, y = top,
start = the right-hand centre button, select = the left-hand one, guide = home/PS button).
"""


def family_from_name(name: str, on_deck=False) -> str:
    n = (name or "").lower()
    if on_deck and ("x-box 360 pad" in n or "steam virtual gamepad" in n):
        return "steam"      # Steam presents the Deck's own controls as an Xbox 360 pad
    if any(k in n for k in ("dualsense", "ps5", "playstation 5")):
        return "ps5"
    if "xbox" in n or "xinput" in n or "x-box" in n:
        return "xbox360" if "360" in n else "xbox"
    if any(k in n for k in ("ps4", "ps3", "dualshock", "playstation", "sony")) or n.strip() == "wireless controller":
        return "playstation"     # a PS4 pad on its own often reports just "Wireless Controller"
    if "stadia" in n:
        return "stadia"
    if any(k in n for k in ("nintendo", "switch", "pro controller", "joy-con", "joycon")):
        return "nintendo"
    if "360" in n:
        return "xbox360"
    if any(k in n for k in ("steam deck", "steam controller", "valve")):
        return "steam"
    return "xbox"   # Xbox One / Series and anything unknown (XInput)


# label for each action, per family. Face buttons on PlayStation are drawn as shapes.
LABELS = {
    "xbox": dict(a="A", b="B", x="X", y="Y", lb="LB", rb="RB", start="Start", select="View"),
    "xbox360": dict(a="A", b="B", x="X", y="Y", lb="LB", rb="RB", start="Start", select="Back"),
    "playstation": dict(a="cross", b="circle", x="square", y="triangle", lb="L1", rb="R1", start="Options",
                        select="Share"),
    "ps5": dict(a="cross", b="circle", x="square", y="triangle", lb="L1", rb="R1", start="Options",
                select="Create"),
    "nintendo": dict(a="B", b="A", x="Y", y="X", lb="L", rb="R", start="+", select="−"),
    "stadia": dict(a="A", b="B", x="X", y="Y", lb="L1", rb="R1", start="Menu", select="Options"),
    "steam": dict(a="A", b="B", x="X", y="Y", lb="L1", rb="R1", start="Menu", select="View"),
}

# Buttons that only matter in combos
_COMMON = dict(lt="LT", rt="RT", ls="left stick", rs="right stick", guide="Home", up="up", down="down", left="left",
               right="right")
_SONY = {**_COMMON, "lt": "L2", "rt": "R2", "ls": "L3", "rs": "R3", "guide": "PS"}
for _family, _names in LABELS.items():
    _names.update(_SONY if _family in ("playstation", "ps5") else
                  {**_COMMON, "lt": "L2", "rt": "R2", "ls": "L3", "rs": "R3"} if _family in ("steam", "stadia") else
                  {**_COMMON, "lt": "ZL", "rt": "ZR"} if _family == "nintendo" else _COMMON)

# Settings > Button names ("" follows the controller)
CHOICES = {"": "Automatic", "steam": "Steam Deck", "xbox": "Xbox", "playstation": "PlayStation 4",
           "ps5": "PlayStation 5", "nintendo": "Nintendo Switch", "stadia": "Stadia"}


def label(family: str, action: str) -> str:
    return LABELS.get(family, LABELS["xbox"]).get(action, action.upper())


def text_label(family: str, action: str) -> str:
    """Plain-text name, for places that can't draw shapes (e.g. the browser's hint bar)."""
    lab = label(family, action)
    return {"cross": "✕", "circle": "○", "square": "□", "triangle": "△"}.get(lab, lab)


def combo_label(family: str, buttons) -> str:
    """"View + R1": the button you hold comes first."""
    first = ("select", "guide", "start", "lt", "lb", "ls", "rs")
    return " + ".join(text_label(family, b) for b in sorted(
        buttons, key=lambda b: (first.index(b) if b in first else len(first), b)))
