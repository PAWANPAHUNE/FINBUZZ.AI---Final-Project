"""What a report says about itself, in both languages. All of it is written here by hand."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from finbuzz.services.reports.found import Found
from finbuzz.services.reports.hindi import Hindi
from finbuzz.services.words import exact

EMPTY = "This list is empty."
"""Not "none": what could not be checked stands in the notes."""
_WARN = {
    "synthetic": (
        "Made-up data. This report is a test and says nothing about a real market or person.",
        "बनावटी डेटा। यह रिपोर्ट एक परीक्षण है और किसी असली बाज़ार या व्यक्ति के बारे में कुछ नहीं कहती।",
    ),
    "security_opinion": (
        "Part of this is a model's opinion for your own use. It is not a fact and not advice from "
        "a registered adviser.",
        "इसका कुछ हिस्सा एक मॉडल की राय है, सिर्फ़ आपके अपने इस्तेमाल के लिए। यह तथ्य नहीं है और "
        "किसी पंजीकृत सलाहकार की सलाह नहीं है।",
    ),
    "partial": (
        "This result is not complete. What is missing is said beside it.",
        "यह नतीजा पूरा नहीं है। क्या छूटा है, यह साथ में लिखा है।",
    ),
    "stale": (
        "This result rests on old data.",
        "यह नतीजा पुराने डेटा पर टिका है।",
    ),
    "unqualified": (
        "A model that has not passed Finbuzz's exam for this kind of work wrote part of this.",
        "इसका कुछ हिस्सा ऐसे मॉडल ने लिखा है जिसने इस तरह के काम की Finbuzz की परीक्षा पास नहीं की है।",
    ),
    "removed": (
        "Figures without proof were removed from the text of the model.",
        "मॉडल के लेख से वे अंक हटा दिए गए जिनका प्रमाण नहीं था।",
    ),
    "charts": (
        "Not every chart of this result is in the report. All of them are in the run.",
        "इस नतीजे के सभी चार्ट रिपोर्ट में नहीं हैं। वे सब रन में हैं।",
    ),
    "hindi": (
        "",
        "वाक्यों के शब्द हिन्दी में हैं; अंक और नाम प्रोग्राम ने रखे हैं और अंग्रेज़ी रिपोर्ट के बराबर हैं। "
        "शक हो तो अंग्रेज़ी रिपोर्ट मान्य है।",
    ),
}
_STAY = "कुछ वाक्य या नाम अंग्रेज़ी में ही हैं: उनका हिन्दी अनुवाद अभी नहीं है।"
_VOID = {
    "version": ("Portfolio {name} gets a version after {number}.",
                "पोर्टफ़ोलियो {name} का संस्करण {number} के बाद कोई नया संस्करण बने।"),
    "prices": ("There are prices after {day}.", "{day} के बाद के भाव आ जाएँ।"),
    "old": ("What was old here gets newer data.", "यहाँ जो डेटा पुराना था, उसका नया डेटा आ जाए।"),
    "gap": ("What was missing becomes known.", "जो छूटा था वह पता चल जाए।"),
}  # fmt: skip
_CHECK = (
    ("Every figure links to how it was worked out, and from there to the sources of its part.",
     "हर अंक पर दबाने से दिखता है कि वह कैसे निकाला गया, और वहाँ से उस हिस्से के स्रोत।"),
    ("The proof file has the inputs, the sources with their dates, the whole saved result and a "
     "fingerprint of each file. In Finbuzz, the check of a report compares it with the saved run.",
     "प्रमाण फ़ाइल में दिया गया इनपुट, तारीख़ के साथ स्रोत, पूरा सहेजा नतीजा और हर फ़ाइल का फ़िंगरप्रिंट है। "
     "Finbuzz में रिपोर्ट की जाँच उसे सहेजे गए रन से मिलाती है।"),
)  # fmt: skip


@dataclass(frozen=True)
class Head:
    label: str
    text: str


@dataclass(frozen=True)
class About:
    """What stands around the result. The lists are by language."""

    heads: dict[str, list[Head]]
    warnings: dict[str, list[str]]
    void_when: dict[str, list[str]]
    checking: dict[str, list[str]]
    sources: list[tuple[str, str, str, str]]


def codes(found: Found, charts: int) -> list[str]:
    """Which warnings this result needs."""
    result = found.result
    texts = [p.payload for p in found.parts]
    held = {
        "synthetic": result["provenance_kind"] == "synthetic",
        "security_opinion": result["output_class"] == "security_opinion",
        "partial": "partial" in found.states, "stale": "stale" in found.states,
        "unqualified": any(s["kind"] == "model" and s["qualified"] is not True
                           for s in found.steps),
        "removed": any(t.get("removed") for t in texts), "charts": charts > 0,
    }  # fmt: skip
    return [code for code, on in held.items() if on]


def _seen(condition: dict) -> dict:
    return {k: exact(v) for k, v in condition.items()}


def about(found: Found, warned: list[str], void: list[dict], made_at: datetime, proof: str,
          stayed: int) -> About:  # fmt: skip
    both = ("en", "hi")
    warnings = {c: [_WARN[w][n] for w in warned] for n, c in enumerate(both)}
    warnings["hi"].append(_WARN["hindi"][1])
    if stayed:
        warnings["hi"].append(_STAY)
    heads = (("Values as of", found.day),
             ("Made at", made_at.astimezone().strftime("%Y-%m-%d %H:%M")),
             ("Run", str(found.run["id"])), ("Proof file", proof))  # fmt: skip
    return About(
        heads={"en": [Head(a, b) for a, b in heads],
               "hi": [Head(Hindi().label(a), b) for a, b in heads]},
        warnings=warnings,
        void_when={c: [_VOID[v["code"]][n].format(**_seen(v)) for v in void]
                   for n, c in enumerate(both)},
        checking={c: [line[n] for line in _CHECK] for n, c in enumerate(both)},
        sources=[
            (exact(s.provider), exact(s.dataset),
             f"{s.retrieved_at.astimezone(UTC):%Y-%m-%d %H:%M} UTC", exact(s.licence_id))
            for s in found.sources
        ],
    )  # fmt: skip
