import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Protocol

from app.detection import validators as valid
from app.detection.hinglish_rules import BANK, PHONE, REFERENCE, UPI, Span, resolve
from app.detection.normalizer import View, normalize

KINDS = ("AADHAAR", "PAN", "PHONE", "UPI", "BANK")
BASE = {
    "AADHAAR": r"\b[0-9]{12}\b",
    "PAN": r"\b[A-Z]{5}[0-9]{4}[A-Z]\b",
    "PHONE": r"\b[6-9][0-9]{9}\b",
    "UPI": r"[\w.-]+@[\w.-]+",
    "BANK": r"\b(?:[A-Z]{4}0[A-Z0-9]{6}|[0-9]{9,18})\b",
}


class NER(Protocol):
    def __call__(self, text: str) -> Iterable[Span]: ...


def baseline_regex(text: str) -> list[Span]:
    return resolve(
        [
            Span(*m.span(), k, 10 - i)
            for i, (k, p) in enumerate(BASE.items())
            for m in re.finditer(p, text)
        ]
    )


ADDRESS = re.compile(
    r"(?<![a-z0-9._+-])([a-z0-9][a-z0-9._+-]{0,127})\s*@\s*([a-z][a-z0-9]{1,39})(?![a-z0-9_-]|\.[a-z0-9])"
)
TAX = re.compile(r"(?:(?<![a-z0-9])|(?<=\bpan))[a-z]{5}[\s.-]*\d{4}[\s.-]*[a-z](?![a-z0-9])")
BRANCH = re.compile(r"(?:(?<![a-z0-9])|(?<=\bifsc))[a-z]{4}[\s.-]*0[a-z0-9]{6}(?![a-z0-9])")
NUMBER = re.compile(r"(?<!\d)(?:\+\s*)?(\d{8,})(?!\d)")


def numeric_candidates(view: View, m: re.Match[str]) -> list[Span]:
    """Prefer whole validated IDs. Retry only at original digit-group boundaries."""
    start, end = m.span()
    s = view.text
    prefix = s[start] == "+"
    first = m.start(1)
    hits = []

    def check(i: int, j: int, whole: bool) -> None:
        a = start if i == first and prefix else i
        n = ("+" if a < i else "") + s[i:j]
        left = s[max(0, a - 50) : a]
        bounds = view.span(a, j)
        if valid.aadhaar(n):
            hits.append(Span(*bounds, "AADHAAR", 92))
        if valid.phone(n) and not (
            len(n) == 10 and REFERENCE.search(left) and not PHONE.search(left)
        ):
            hits.append(
                Span(*bounds, "PHONE", 98 if n.startswith("+") or PHONE.search(left) else 89)
            )
        if whole and 8 <= len(n) <= 18 and BANK.search(left) and n.isdigit():
            hits.append(Span(*bounds, "BANK", 96))

    check(first, end, True)
    if hits:
        return hits
    # Never carve identifiers out of a longer unbroken tracking number.
    for i in range(first, end - 9):
        if i != first and i not in view.breaks:
            continue
        for width in (10, 11, 12):
            j = i + width
            if j <= end and (j == end or j in view.breaks) and (i, j) != (first, end):
                check(i, j, False)
    return hits


def dpdp_shield_hybrid(text: str, ner: NER | None = None) -> list[Span]:
    view = normalize(text)
    s = view.text
    found = []

    def add(m: re.Match, kind: str, score: int) -> None:
        found.append(Span(*view.span(*m.span()), kind, score))

    for m in ADDRESS.finditer(s):
        if valid.upi(m[2], bool(UPI.search(s[max(0, m.start() - 32) : m.start()]))):
            add(m, "UPI", 110)
    for pattern, validator, kind in ((TAX, valid.pan, "PAN"), (BRANCH, valid.ifsc, "BANK")):
        for m in pattern.finditer(s):
            if validator(re.sub(r"[\s.-]", "", m[0])):
                add(m, kind, 100)
    for m in NUMBER.finditer(s):
        found.extend(numeric_candidates(view, m))
    if ner is not None:
        for hit in ner(text):
            if hit.kind not in KINDS or not 0 <= hit.start < hit.end <= len(text):
                raise ValueError("Invalid NER result")
            found.append(Span(hit.start, hit.end, hit.kind, 70))
    return resolve(found)


@dataclass
class Masked:
    texts: list[str]
    spans: list[list[Span]]
    mapping: dict[str, str]
    expires: float

    def restore(self, text: str) -> str:
        if time.monotonic() >= self.expires:
            self.mapping.clear()
            raise TimeoutError
        return re.sub(
            r"<(?:PAN|AADHAAR|UPI|PHONE|BANK)_\d+>", lambda m: self.mapping.get(m[0], m[0]), text
        )


def mask(
    texts: list[str], detector: Callable[[str], list[Span]] = dpdp_shield_hybrid, ttl: float = 30
) -> Masked:
    result = Masked([], [], {}, time.monotonic() + ttl)
    assigned = {}
    numbers = dict.fromkeys(KINDS, 0)
    forbidden = set(re.findall(r"<[A-Z]+_\d+>", "\n".join(texts)))
    for text in texts:
        hits = detector(text)
        result.spans.append(hits)
        cursor = 0
        pieces = []
        for h in hits:
            raw = text[h.start : h.end]
            key = (h.kind, raw)
            if key not in assigned:
                while True:
                    numbers[h.kind] += 1
                    token = f"<{h.kind}_{numbers[h.kind]}>"
                    if token not in forbidden:
                        break
                assigned[key] = token
                result.mapping[token] = raw
            pieces.extend((text[cursor : h.start], assigned[key]))
            cursor = h.end
        result.texts.append("".join([*pieces, text[cursor:]]))
    return result
