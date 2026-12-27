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


# Parse request framing separately from the target. Never drop arbitrary
# words from inside a target (quantities, negations and allergens matter).
_REQUEST = re.compile(
    r"^(?:(?:i want|i need|i would like|i'd like) to "
    r"(?:go with|order|add|take|choose|have|get|save|say)|"
    r"(?:i'll|i will|i ll|let me) (?:go with|have|take|get)|"
    r"can i (?:have|get|take)|could i (?:have|get)|"
    r"place (?:my |the )?order (?:of|with|for)|"
    r"let's go with|go ahead with|go with|go for|"
    r"i would like|i'd like|i want|i need|give me|get me|bring me|"
    r"take|choose|select|add|put|order|get|of) "
)
_END = re.compile(
    r" (?:please|now|that's it|that is it|for me|(?:and |to )?place (?:the |my )?order|"
    r"(?:in|into|to) (?:my |the )?cart|(?:please )?add(?: it)?|"
    r"(?:cart (?:mein|me) )?add karo|chahiye|(?:cart lo )?add cheyyi)$"
)


def target_words(text):
    phrase = simple(text.replace("’", "'"))
    phrase = re.sub(r"^(?:yes|okay|haan) (?=please |that|this|the |i |place |add |go )", "", phrase)
    phrase = re.sub(r"^(?:(?:can you|could you|would you|please) )+", "", phrase)
    phrase = _REQUEST.sub("", phrase)
    # A short bounded chain permits “third one, add it to my cart please”.
    for _ in range(4):
        shorter = _END.sub("", phrase)
        if shorter == phrase:
            break
        phrase = shorter
    phrase = re.sub(r"^(?:the |a |an )", "", phrase)
    phrase = re.sub(r"^(?:(?:option|item|dish) (?:number )?|number )", "", phrase)
    phrase = re.sub(r"^(first|second|third|last|1st|2nd|3rd) 1$", r"\1", phrase)
    phrase = re.sub(r" (?:wala|wali|one|option|dish|item)$", "", phrase)
    return {
        "1st": "first", "2nd": "second", "3rd": "third",
        "aakhri": "last", "akhri": "last", "आखिरी": "last", "చివరిది": "last",
        "one with highest rating": "highest rated",
        "one with the highest rating": "highest rated",
        "highest rating": "highest rated",
    }.get(phrase, phrase)


def resolve(t, s):
    options = s.get("options") or []
    if not options:
        return None
    raw = simple(t)
    if raw in ("cheapest", "fastest", "highest rated", "which one", "show more", "more", "more options"):
        return None
    if re.fullmatch(r"pick d\d{4}", raw):
        return [d for d in options if d["id"].lower() == raw[5:]]
    if raw in ("yes please do", "yes do it", "that is fine go ahead"):
        # A general acknowledgement cannot choose among multiple dishes.
        return options
    phrase = target_words(t)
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
    # Singular articles in a named request never imply an ordinal.
    if s.get("option_units", 1) == 1:
        phrase = re.sub(r"^(?:one|1) (?=[a-z])", "", phrase)
    # The catalogue has both unlabelled and explicitly sized dishes.
    # Only interpret "regular" as the unlabelled entry in a size clarification.
    if s.get("clarification") and phrase in ("regular", "normal", "standard", "original"):
        bases = {simple(d["name"].split(" (")[0]) for d in options}
        explicit = [d for d in options if d["name"].lower().endswith(" (regular)")]
        if len(bases) == 1 and not explicit:
            return [d for d in options if " (" not in d["name"]]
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
