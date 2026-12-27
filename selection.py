"""Resolve a closed set of references against the current visible list, never the menu."""

import re

ORDINALS = {
    "first": 0,
    "one": 0,
    "1": 0,
    "pehla": 0,
    "pehli": 0,
    "pahla": 0,
    "पहला": 0,
    "మొదటిది": 0,
    "second": 1,
    "two": 1,
    "2": 1,
    "dusra": 1,
    "doosra": 1,
    "dusri": 1,
    "दूसरा": 1,
    "రెండోది": 1,
    "third": 2,
    "three": 2,
    "3": 2,
    "teesra": 2,
    "तीसरा": 2,
    "మూడోది": 2,
}
REFERENCES = {
    "it",
    "that",
    "this",
    "that one",
    "this one",
    "wahi",
    "wahi chahiye",
    "wo wala",
    "yes",
    "yes please",
    "haan",
    "ha",
    "okay",
    "go ahead",
    "that's fine go ahead",
    "that's fine",
    "sounds good",
    "అదే",
    "वही",
}
PHASES = {"AWAITING_SELECTION", "AWAITING_CLARIFICATION", "SHOWING_OPTIONS"}


def corrections(t):
    t = re.sub(
        r"^(?:(?:hey|hi|hello|okay) )?(?:genie|jenny|jeannie|geni|jennie|jeeni)[, ]+",
        "",
        t,
    )
    return re.sub(r"\b(?:doso|dosha)\b", "dosa", re.sub(r"\bbriyani\b", "biryani", t))


def simple(t):
    return " ".join(re.sub(r"[,()!.?]", " ", t.lower()).split())


def resolve(t, s):
    options = s.get("options") or []
    if not options:
        return None
    phrase = simple(t.replace("’", "'"))
    # Strip only complete request wrappers. Leave restrictions and negatives
    # in the phrase so they cannot resolve as a plain positional selection.
    phrase = re.sub(r"^(?:(?:can you|could you|please) )+", "", phrase)
    phrase = phrase.removesuffix(" please")
    phrase = re.sub(
        r"^(?:place (?:the |my )?order (?:with|for)|order) (?:option )?(?:the )?",
        "add ", phrase,
    )
    phrase = re.sub(
        r"^(?:the )?((?:first|second|third|1st|2nd|3rd) (?:one|option)) "
        r"(?:to |and )?place (?:the |my )?order$", r"add \1", phrase
    )
    phrase = re.sub(
        r"^(?:(?:i want|i would like|i'd like) to (?:order|add|take|choose)|"
        r"i(?:'ll| will) go with|go ahead with|put|place (?:my |the )?order (?:of|for)) ",
        "add ", phrase,
    )
    phrase = re.sub(r" (?:add )?(?:in|into|to) (?:my |the )?cart$", "", phrase)
    phrase = re.sub(r" (?:cart (?:mein|me) add karo|cart lo add cheyyi)$", "", phrase)
    phrase = re.sub(r"\b(?:option|item|dish) number ", "option ", phrase)
    if phrase in ("cheapest", "fastest", "highest rated"):
        return None
    if re.fullmatch(r"pick d\d{4}", phrase):
        return [d for d in options if d["id"].lower() == phrase[5:]]
    if phrase in ("which one", "show more", "more", "more options"):
        return None
    phrase = re.sub(
        r"^(?:yes|okay|haan) (?=that|this|the |i |place |add |go )", "", phrase
    )
    phrase = re.sub(
        r"^(?:i would like to (?:have|save)|i'd like to (?:have|save)|i would like|i'd like|i want|i will take|i'll take|i ll take|let's go with|go with|give me|get me|take|choose|select|add|place the order (?:of|for)|order|of) ",
        "",
        phrase,
    )
    phrase = re.sub(r"^(?:the |a |an )", "", phrase)
    phrase = re.sub(
        r" (?:please|to (?:my |the )?cart|add karo|chahiye|add cheyyi)$", "", phrase
    )
    phrase = re.sub(r"^(?:option|number|dish) ", "", phrase)
    phrase = re.sub(r" (?:wala|wali|one|option|dish|item)$", "", phrase)
    phrase = {
        "aakhri": "last",
        "akhri": "last",
        "आखिरी": "last",
        "చివరిది": "last",
        "one with highest rating": "highest rated",
        "one with the highest rating": "highest rated",
        "highest rating": "highest rated",
    }.get(phrase, phrase)
    if phrase in ("last", "second last", "second to last"):
        n = 1 if phrase == "last" else 2
        return [options[-n]] if len(options) >= n else []
    if phrase in ("other", "previous", "one you mentioned earlier"):
        focus = s.get("focus") or {}
        if phrase == "other":
            return [x for x in options if x["id"] != focus.get("id")]
        if phrase == "previous":
            idx = next(
                (i for i, x in enumerate(options) if x["id"] == focus.get("id")), 0
            )
            return [options[idx - 1]] if idx else []
        return [
            x for x in options if x["id"] == (s.get("prior_focus") or focus).get("id")
        ]
    if phrase.startswith("one from "):
        return [x for x in options if simple(x["restaurant"]) == phrase[9:]]
    price = re.fullmatch(r"(?:₹\s*|rs )?(\d{2,5})(?: rupees)?", phrase)
    if price:
        return [x for x in options if x["price"] == int(price[1])]
    if phrase in ORDINALS:
        i = ORDINALS[phrase]
        return options[i : i + 1]
    if phrase in REFERENCES:
        focus = s.get("focus") or {}
        return [d for d in options if d["id"] == focus.get("id")] or options
    if phrase in ("cheapest", "fastest", "highest rated"):
        field = {
            "cheapest": "price",
            "fastest": "eta_minutes",
            "highest rated": "rating",
        }[phrase]
        value = (max if field == "rating" else min)(d[field] for d in options)
        return [d for d in options if d[field] == value]
    # Match whole names and complete portions. Never fuzzy-match free-form restrictions.
    matches = []
    for d in options:
        raw = d["name"].lower()
        base = raw.split(" (")[0]
        size = raw[len(base) :].strip(" ()")
        if phrase in {simple(raw), simple(size + " " + base), base} or (
            size and phrase == size
        ):
            matches.append(d)
    if matches:
        return matches
    return None


def clarify(items):
    if not items:
        return "That option isn't on the list. Which number would you like?"
    names = [x["name"] for x in items]
    labels = [
        x["name"] + (" from " + x["restaurant"] if names.count(x["name"]) > 1 else "")
        for x in items
    ]
    return "Would you like " + ", ".join(labels[:-1]) + " or " + labels[-1] + "?"


def phase(s, name):
    if name != s.get("phase"):
        s["previous_phase"] = s.get("phase", "IDLE")
        s["phase"] = name
