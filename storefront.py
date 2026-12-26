"""Display names for the fixed challenge catalogue. MCP keeps the supplied names."""

import re
from commerce import R

# Bind names to stable IDs, never to ranking, profile, location or result position.
_GROUPS = {
    "South Indian": {
        1: "Tiffin Hub",
        2: "Dosa Express",
        10: "Morning Tiffins",
        18: "Southern Junction",
        26: "Banana Leaf Kitchen",
        29: "Dakshin Cafe",
        34: "Tiffin Darbar",
        42: "Southern Spice",
        58: "Dosa Darbar",
        64: "Curry Leaf Cafe",
        66: "Mysore Kitchen",
        71: "Tiffin Cafe",
        74: "Southern Table",
        82: "The Tiffin Room",
        85: "Dosa Corner",
        90: "Tiffin Junction",
        98: "Dosa Junction",
        114: "Southern Tiffins",
    },
    "Desserts": {
        7: "Mithai Junction",
        23: "Sweet Point",
        31: "Mithai Express",
        39: "Sweet Kitchen",
        47: "Dessert Lane",
        55: "Mithai Cafe",
        63: "Mithai Darbar",
        79: "The Dessert Room",
        87: "Dessert Studio",
        95: "Sweet Express",
        103: "Sugar Garden",
        111: "Mithai House",
        119: "Sweet Corner",
    },
    "Biryani": {
        4: "Royal Biryani",
        12: "Desi Biryani House",
        20: "Biryani Garden",
        28: "Biryani Express",
        36: "Biryani Kitchen",
        44: "Biryani Corner",
        52: "Biryani Junction",
        60: "Dum Biryani House",
        68: "Biryani Cafe",
        76: "Dum Biryani Express",
        84: "Biryani Point",
        100: "Biryani Palace",
        108: "Biryani Darbar",
        116: "The Biryani Room",
    },
    "Chinese": {
        3: "Wok Point",
        11: "Golden Wok",
        19: "Royal Wok",
        27: "Jade Kitchen",
        35: "Wok House",
        51: "Wok Junction",
        59: "Red Lantern Cafe",
        67: "Dragon Hub",
        75: "Wok Corner",
        83: "Dragon Point",
        91: "Dragon Junction",
        92: "Bamboo Wok",
        107: "Wok Express",
        115: "Urban Wok",
        120: "Dragon Kitchen",
    },
    "Healthy": {
        6: "Green Bowl House",
        14: "Urban Bowls",
        30: "Green Express",
        38: "Harvest Bowls",
        46: "Garden Kitchen",
        54: "Fresh Bowl Corner",
        57: "Green Table",
        62: "Salad Garden",
        70: "Bowl Hub",
        86: "Fresh Leaf Kitchen",
        94: "Green House",
        102: "Bowl Express",
        106: "The Salad Room",
        110: "Green Kitchen",
        118: "Harvest Kitchen",
    },
    "North Indian": {
        9: "Punjab Express",
        17: "Masala Kitchen",
        25: "Dhaba Central",
        33: "Tadka Express",
        41: "Punjabi House",
        43: "The Copper Kadai",
        49: "Dhaba House",
        65: "Desi Darbar",
        73: "Tadka Cafe",
        78: "Tadka Junction",
        81: "Delhi Kitchen",
        89: "Spice Express",
        97: "Dhaba Junction",
        105: "Spice Junction",
        113: "Northern Kitchen",
    },
    "Seafood": {
        15: "Coastal Spice",
        16: "Harbour Kitchen",
        22: "Coastal Express",
        24: "Coastal Darbar",
        32: "Fisherman's Kitchen",
        40: "Harbour Express",
        48: "Coastal House",
        56: "Seaside Cafe",
        72: "Coastal Cafe",
        80: "Coastal Point",
        88: "Ocean Spice",
        96: "Harbour Hub",
        99: "Coastal Kitchen",
        104: "Seaside Kitchen",
        112: "Coastal Corner",
    },
    "Street Food": {
        5: "Street Junction",
        8: "Chaat Cafe",
        13: "Chaat Junction",
        21: "Street Cafe",
        37: "Urban Chaat",
        45: "Chaat Corner",
        50: "Chaat Point",
        53: "Gully Cafe",
        61: "Chaat Darbar",
        69: "Gully Kitchen",
        77: "Chaat Hub",
        93: "Chaat Express",
        101: "Street Bites",
        109: "Urban Junction",
        117: "Street Corner",
    },
}
NAMES = {f"R{i:03}": name for group in _GROUPS.values() for i, name in group.items()}
_LOOKUP = {
    name.casefold(): rid for rid, r in R.items() for name in (r["name"], NAMES[rid])
}
_PATTERN = re.compile(
    r"\b(?:" + "|".join(map(re.escape, sorted(_LOOKUP, key=len, reverse=True))) + r")\b"
)


def split_shop(text):
    """Remove the shop name before parsing dish, diet and quantity words."""
    match = _PATTERN.search(text)
    if not match:
        return "", text
    return _LOOKUP[match[0]], (
        text[: match.start()] + " " + text[match.end() :]
    ).strip()


def display(data):
    """Copy only restaurant labels in web responses, preserving MCP data and receipts."""
    if isinstance(data, list):
        return [display(x) for x in data]
    if not isinstance(data, dict):
        return data
    out = dict(data)
    for key in ("restaurants", "dishes", "items", "cart"):
        if key in out:
            out[key] = display(out[key])
    if out.get("id") in NAMES and "name" in out:
        out["name"] = NAMES[out["id"]]
    if out.get("restaurant_id") in NAMES and "restaurant" in out:
        out["restaurant"] = NAMES[out["restaurant_id"]]
    return out
