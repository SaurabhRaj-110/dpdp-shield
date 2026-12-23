import re
from dataclasses import dataclass

BANK = re.compile(
    r"(?<![a-z])(?:bank(?:ing)?(?:\s*(?:a/c|acct|acc|account))?|a\s*/\s*c|acct?|ac{1,2}(?:ount|nt|ct)|ac|khata|khaata|खाता)(?![a-z])(?:[\s.:#=_-]*(?:ka|ki|ke|mera|meri|hai|number|num|no|n[oau]mber|nambar|nmbr|id|details|sankhya|mein|me))*[\s.:#=_-]*$"
)
UPI = re.compile(
    r"(?<![a-z])(?:upi|vpa|gpay|phonepe|paytm|bhim|pay(?:ment)?|transfer|bhugtan|paise|rupaye)(?![a-z])"
)
PHONE = re.compile(r"(?:mob(?:ile)?|phone|call|whatsapp|contact|fone|phn|sampark)[\w :.#=-]{0,16}$")
REFERENCE = re.compile(
    r"(?<![a-z])(?:tracking|shipment|order|awb|invoice|ticket|consignment|reference|transaction)(?:[\s.#:_-]*(?:id|num(?:ber)?|no|ref))?[\s.#:_-]*$"
)


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    kind: str
    confidence: int = 0


def resolve(candidates: list[Span]) -> list[Span]:
    occupied = set()
    chosen = []
    for hit in sorted(candidates, key=lambda h: (-h.confidence, h.start - h.end, h.start, h.kind)):
        indices = range(hit.start, hit.end)
        if occupied.isdisjoint(indices):
            chosen.append(hit)
            occupied.update(indices)
    return sorted(chosen, key=lambda h: h.start)
