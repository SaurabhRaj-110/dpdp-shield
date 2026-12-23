"""Fold input while retaining inclusive start and exclusive end per output character."""

import re
import unicodedata as ud
from dataclasses import dataclass

WORDS = {
    word: str(i)
    for i, group in enumerate(
        (
            "zero shunya suna",
            "one ek",
            "two do",
            "three teen tin",
            "four char chaar",
            "five panch paanch",
            "six chhe che chhah",
            "seven saat",
            "eight aath ath",
            "nine nau",
        )
    )
    for word in group.split()
}
ATOM = r"(?:\d+|(?<![a-z])(?:" + "|".join(WORDS) + r")(?![a-z]))"
RUN = re.compile(ATOM + r"(?:[\s._-]{1,8}" + ATOM + r"){1,}")
PART = re.compile(ATOM)
GAP = re.compile(r"(?<=\d)[\s._()-]+(?=\d)")


@dataclass(frozen=True)
class View:
    text: str
    start: list[int]
    end: list[int]
    breaks: set[int]

    def span(self, i: int, j: int) -> tuple[int, int]:
        return self.start[i], self.end[j - 1]


def normalize(text: str) -> View:
    chars = []
    for i, c in enumerate(text):
        if ud.category(c) == "Cf" or c in "\ufe0f\u034f":
            continue
        for ch in ud.normalize("NFKC", c).casefold():
            if ch.isdecimal():
                ch = str(ud.decimal(ch))
            elif ud.category(ch) == "Pd" or ch == "−":
                ch = "-"
            chars.append((ch, i, i + 1))
    folded = "".join(c[0] for c in chars)
    # Only convert number words in plausible identifier runs.
    for match in RUN.finditer(folded):
        parts = list(PART.finditer(folded, *match.span()))
        # Keep conversational "do" and "ek" outside complete digit strings.
        if len(parts) > 1 and parts[0][0] in WORDS and len(parts[1][0]) >= 10:
            parts = parts[1:]
        if len(parts) > 1 and parts[-1][0] in WORDS and len(parts[-2][0]) >= 10:
            parts = parts[:-1]
        if sum(len(WORDS.get(m[0], m[0])) for m in parts) < 8:
            continue
        for m in parts:
            if m[0] in WORDS:
                chars[m.start()] = (WORDS[m[0]], chars[m.start()][1], chars[m.end() - 1][2])
                for i in range(m.start() + 1, m.end()):
                    chars[i] = ("", 0, 0)
    chars = [c for c in chars if c[0]]
    folded = "".join(c[0] for c in chars)
    # Preserve candidate boundaries. A gap can be internal punctuation,
    # or separate two independent numbers such as a phone and a price.
    breaks = set()
    removed = 0
    for match in GAP.finditer(folded):
        breaks.add(match.start() - removed)
        removed += match.end() - match.start()
        for i in range(*match.span()):
            chars[i] = ("", 0, 0)
    return View(
        "".join(c[0] for c in chars),
        [c[1] for c in chars if c[0]],
        [c[2] for c in chars if c[0]],
        breaks,
    )
