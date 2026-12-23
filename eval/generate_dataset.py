"""Labels are constructed while joining fragments, independent of detector offsets."""

from dataclasses import dataclass
from random import Random
from string import ascii_uppercase, digits

from app.detection.hinglish_rules import Span
from app.detection.pipeline import KINDS
from app.detection.validators import verhoeff

SEED = 74219


@dataclass(frozen=True)
class Sample:
    text: str
    truth: list[Span]
    category: str
    is_synthetic: bool = True


class Generator:
    def __init__(self, seed: int):
        self.r = Random(seed)

    def num(self, n: int) -> str:
        return "".join(self.r.choices(digits, k=n))

    def alpha(self, n: int) -> str:
        return "".join(self.r.choices(ascii_uppercase, k=n))

    def invalid_id(self) -> str:
        s = "4" + self.num(11)
        return s if not verhoeff(s) else s[:-1] + str((int(s[-1]) + 1) % 10)

    def negative(self, i: int) -> Sample:
        take = self.r.choice
        value = [
            f"Order ID {self.invalid_id()} ka refund kahan hai?",
            f"Tracking no. {take('6789')}{self.num(9)} dispatch hua kya?",
            f"timestamp {self.num(13)} par app hang hua",
            f"₹{self.num(2)},{self.num(3)}.00 ka bill kyun?",
            f"UPI receipt mail karna demo{self.num(3)}@example.org pe",
            f"Pin code {self.num(6)}, delivery milegi?",
            f"batch {self.invalid_id()} ko recheck kro",
            f"pantry coupon {self.alpha(3)}ZX{self.num(4)}R kaam nahi karta",
            f"INR {self.num(8)} balance kaise dikha raha hai?",
            f"AWB-{self.num(15)} status please",
        ][i % 10]
        return Sample(value, [], "hard_negative")

    def entity(self, k: str, noisy: bool, variant: int) -> tuple[str, str]:
        r = self.r
        take = r.choice

        def mess(s: str) -> str:
            if not noisy:
                return s
            sep = take([".", " - ", "\u200b", "–", " ", "-", ". "])
            val = sep.join(s[i : i + 2] for i in range(0, len(s), 2))
            if variant % 5 == 0:
                words = "zero ek do teen chaar paanch chhe saat aath nau".split()
                val = " ".join(words[int(d)] for d in s)
            zero = take(("०", "０", "0"))
            return "".join(chr(ord(zero) + int(c)) if c.isdigit() else c for c in val)

        if k == "AADHAAR":
            stem = take("23456789") + self.num(10)
            v = stem + next(str(i) for i in range(10) if verhoeff(stem + str(i)))
            return take(["aadhaar ", "KYC id: ", "mera aadhr#", "UID hai "]), mess(v)
        if k == "PHONE":
            v = take("6789") + self.num(9)
            return take(["mobile: ", "phn no ", "call kro ", "whatsapp pe "]), take(
                ["+91 ", "0", "", "", "91-"]
            ) + mess(v)
        if k == "PAN":
            v = self.alpha(3) + take("ABCFGHJLPT") + self.alpha(1) + self.num(4) + self.alpha(1)
            if noisy:
                v = v[:5] + take([" ", "-", "\u200d", "."]) + v[5:].lower()
            return take(["PAN ", "tax id: ", "pan no.", "pan="]), v
        if k == "UPI":
            psp = take(["ybl", "okaxis", "paytm", "ibl", "okicici", "trialbank"])
            v = (
                take(["sample.", "test-", "demo"])
                + self.num(5)
                + take([" @ ", "\u200b@", "@"] if noisy else ["@"])
                + psp
            )
            return take(
                ["upi id ", "VPA: ", "gpay karo ", "payment bhejo "]
            ), v.upper() if noisy else v
        if variant % 2:
            v = self.alpha(4) + "0" + "".join(r.choices(digits + ascii_uppercase, k=6))
            return take(["IFSC ", "branch code: ", "ifsc="]), v[:4].lower() + take(
                ["-", "\u200b", " "]
            ) + v[4:] if noisy else v
        return take(
            ["a/c no. ", "bank account ", "khata sankhya ", "acct #", "khaata num ", "acnt no "]
        ), mess(self.num(take([10, 11, 13, 14, 16, 18])))

    def positive(self, category: str, kinds: list[str], index: int) -> Sample:
        r = self.r
        text = r.choice(
            [
                "pls check, ",
                "Bhai ",
                "नमस्ते, ",
                "refund nhi mila! ",
                "kyc update krdo: ",
                "sir ji ",
                "urgent!! ",
                "",
            ]
        )
        spans = []
        for j, k in enumerate(kinds):
            label, value = self.entity(k, category == "noisy", index + j)
            if category == "noisy":
                if r.random() < 0.5:
                    label = label.rstrip() + "="
                if r.random() < 0.5:
                    label = label.swapcase()
            text += label
            spans.append(Span(len(text), len(text) + len(value), k))
            text += value
            if j < len(kinds) - 1:
                text += r.choice([" aur ", ", ", "; ", " / ", " | ", " bhi, "])
        text += r.choice(
            [
                " hai.",
                " pls verify!",
                " sahi hai na?",
                " ko update krna",
                " 🙏",
                "..",
                " nhi chal rha",
            ]
        )
        return Sample(text, spans, category)


def generate(seed: int = SEED) -> list[Sample]:
    g = Generator(seed)
    rows = [g.negative(i) for i in range(60)]
    rows.extend(g.positive("single", [k], i) for k in KINDS for i in range(20))
    rows.extend(g.positive("mixed", g.r.sample(KINDS, g.r.randint(2, 4)), i) for i in range(60))
    rows.extend(g.positive("noisy", [k], i) for k in KINDS for i in range(16))
    g.r.shuffle(rows)
    return rows
