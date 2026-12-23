import re

# Verhoeff multiplication in D5 and successive positional permutations.
D = (
    "0123456789",
    "1234067895",
    "2340178956",
    "3401289567",
    "4012395678",
    "5987604321",
    "6598710432",
    "7659821043",
    "8765932104",
    "9876543210",
)
P = (
    "0123456789",
    "1576283094",
    "5803796142",
    "8916043527",
    "9453126870",
    "4286573901",
    "2793806415",
    "7046913258",
)


def verhoeff(s: str) -> bool:
    if not s or not s.isascii() or not s.isdigit():
        return False
    state = 0
    for i, ch in enumerate(reversed(s)):
        state = int(D[state][int(P[i % 8][int(ch)])])
    return state == 0


def aadhaar(s: str) -> bool:
    return len(s) == 12 and s[0] in "23456789" and verhoeff(s)


def pan(s: str) -> bool:
    return bool(re.fullmatch("[a-z]{3}[abcfghljpt][a-z][0-9]{4}[a-z]", s.lower()))


def ifsc(s: str) -> bool:
    return bool(re.fullmatch("[a-z]{4}0[a-z0-9]{6}", s.lower()))


def phone(s: str) -> bool:
    return bool(re.fullmatch(r"(?:(?:\+?91)|0)?[6-9][0-9]{9}", s))


PSPS = set(
    "ybl ibl axl apl paytm ptsbi ptyes ptaxis pthdfc okaxis okicici oksbi okhdfcbank upi fam superyes sbi hdfcbank icici axisbank kotak yesbank pingpay freecharge bhim airTel gpay amazonpay indus".lower().split()
)


def upi(psp: str, context: bool) -> bool:
    return psp in PSPS or (
        context and psp not in {"gmail", "yahoo", "hotmail", "outlook", "mail", "email"}
    )
