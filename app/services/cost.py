import math

PRICE_PER_MILLION = 0.15
CPU_PER_SECOND = 0.000024


def tokens(texts: list[str]) -> int:
    return sum(math.ceil(len(t.encode()) / 4) for t in texts)


def cost(per_request_tokens: float, ms: float) -> float:
    return per_request_tokens * PRICE_PER_MILLION / 1000 + ms * CPU_PER_SECOND
