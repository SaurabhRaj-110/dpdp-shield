"""Run from the project root with python -m eval.run_eval."""

import json
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from secrets import token_hex
from statistics import mean, quantiles
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.config import Settings
from app.detection.hinglish_rules import Span
from app.detection.pipeline import KINDS, baseline_regex, dpdp_shield_hybrid, mask
from app.main import create_app
from app.services.cost import CPU_PER_SECOND, PRICE_PER_MILLION, cost, tokens
from app.services.upstream import Spy
from eval.generate_dataset import SEED, Sample, generate

RESULTS = Path(__file__).parent / "results"
ROUNDS = 5
PROXY_ROUNDS = 2


def compare(
    text: str, truth: list[Span], hits: list[Span], mode: str
) -> tuple[list[Span], list[Span]]:
    remaining = list(hits)
    misses = []
    for g in truth:
        for h in remaining:
            if h.kind != g.kind:
                continue
            if (
                (mode == "span" and (h.start, h.end) == (g.start, g.end))
                or (mode == "value" and text[h.start : h.end] == text[g.start : g.end])
                or (mode == "containment" and h.start <= g.start and g.end <= h.end)
            ):
                remaining.remove(h)
                break
        else:
            misses.append(g)
    return misses, remaining


def score(count: Counter) -> dict:
    tp, fp, fn = (count[k] for k in ("tp", "fp", "fn"))

    def div(a: int, b: int) -> float:
        return round(a / b, 6) if b else 0.0

    return dict(
        tp=tp,
        fp=fp,
        fn=fn,
        precision=div(tp, tp + fp),
        recall=div(tp, tp + fn),
        f1=div(2 * tp, 2 * tp + fp + fn),
    )


def run(rows: list[Sample], detector: Callable[[str], list[Span]], errors: list) -> dict:
    metrics = {k: {t: Counter() for t in KINDS} for k in ("span", "value", "containment")}
    proxy_times = []
    leaks = neg_fp = before = after = 0
    with TemporaryDirectory() as folder:
        cfg = Settings(
            database_url=f"sqlite:///{folder}/bench.db",
            shield_secret=SecretStr(token_hex(32)),
            upstream_url=None,
            allowed_model="demo",
            detector_timeout_ms=1000,
        )
        spy = Spy()
        app = create_app(cfg, spy)
        app.state.detector = detector
        with TestClient(app) as client:
            client.post(
                "/v1/users/bench/consent", json={"purpose": "kyc_intake"}
            ).raise_for_status()
            for idx, row in enumerate(rows):
                if not row.is_synthetic:
                    raise ValueError("Synthetic inputs only")
                pred = mask([row.text], detector)
                hits = pred.spans[0]
                client.post(
                    "/v1/chat/completions",
                    headers={"X-User-Id": "bench", "X-Purpose": "kyc_intake"},
                    json={"model": "demo", "messages": [{"role": "user", "content": row.text}]},
                ).raise_for_status()
                if len(spy.sent) != idx + 1:
                    raise RuntimeError("Missing outbound call")
                sent = spy.sent[-1]["messages"][0]["content"]
                if sent != pred.texts[0]:
                    raise RuntimeError("Proxy differs from scorer")
                before += tokens([row.text])
                after += tokens([sent])
                leaks += sum(row.text[g.start : g.end] in sent for g in row.truth)
                neg_fp += int(row.category == "hard_negative" and bool(hits))
                for mode, counts in metrics.items():
                    missed, extra = compare(row.text, row.truth, hits, mode)
                    for g in row.truth:
                        counts[g.kind]["fn" if g in missed else "tp"] += 1
                    for h in extra:
                        counts[h.kind]["fp"] += 1
                    if mode == "span":
                        for label, spans in (("fn", missed), ("fp", extra)):
                            for span in spans:
                                errors.append(
                                    dict(
                                        detector=detector.__name__,
                                        index=idx,
                                        category=row.category,
                                        error=label,
                                        kind=span.kind,
                                        start=span.start,
                                        end=span.end,
                                        value=row.text[span.start : span.end],
                                        text=row.text,
                                        is_synthetic=True,
                                    )
                                )
            # The scored pass warmed the DB, HTTP test client and worker pool.
            for _ in range(PROXY_ROUNDS):
                spy.sent.clear()
                for row in rows:
                    payload = {"model": "demo", "messages": [{"role": "user", "content": row.text}]}
                    start = perf_counter_ns()
                    client.post(
                        "/v1/chat/completions",
                        headers={"X-User-Id": "bench", "X-Purpose": "kyc_intake"},
                        json=payload,
                    ).raise_for_status()
                    proxy_times.append((perf_counter_ns() - start) / 1e6)
        app.state.db.engine.dispose()
    times = []
    for _ in range(ROUNDS):
        for row in rows:
            start = perf_counter_ns()
            mask([row.text], detector)
            times.append((perf_counter_ns() - start) / 1e6)
    full = quantiles(proxy_times, n=100, method="inclusive")
    percs = quantiles(times, n=100, method="inclusive")
    n = len(rows)
    hard = sum(r.category == "hard_negative" for r in rows)
    total = sum(len(r.truth) for r in rows)
    return {
        **{mode: {k: score(v) for k, v in counts.items()} for mode, counts in metrics.items()},
        "hard_negative_fp": neg_fp,
        "fpr": round(neg_fp / hard, 6),
        "leaks": leaks,
        "leak_rate": round(leaks / total, 6),
        "latency_ms": {f"p{i}": round(percs[i - 1], 6) for i in (50, 95, 99)},
        "proxy_ms": {f"p{i}": round(full[i - 1], 6) for i in (50, 95, 99)},
        "mean_proxy_ms": round(mean(proxy_times), 6),
        "mean_ms": round(mean(times), 6),
        "tokens_before": before,
        "tokens_after": after,
        "delta_per_request": round((after - before) / n, 6),
        "token_delta_per_1k": round(1000 * (after - before) / n, 3),
        "compute_usd_per_1k": round(mean(proxy_times) * CPU_PER_SECOND, 9),
        "cost_usd_per_1k": round(cost(after / n, mean(proxy_times)), 9),
        "cost_delta_usd_per_1k": round(cost((after - before) / n, mean(proxy_times)), 9),
    }


def main() -> None:
    rows = generate()
    errors = []
    result = dict(
        seed=SEED,
        messages=len(rows),
        values=sum(len(r.truth) for r in rows),
        slices=dict(Counter(r.category for r in rows)),
        rounds=ROUNDS,
        proxy_rounds=PROXY_ROUNDS,
        assumptions=dict(
            input_usd_per_million=PRICE_PER_MILLION,
            compute_usd_per_second=CPU_PER_SECOND,
            bytes_per_token=4,
        ),
        baseline_regex=run(rows, baseline_regex, errors),
        dpdp_shield_hybrid=run(rows, dpdp_shield_hybrid, errors),
    )
    RESULTS.mkdir(exist_ok=True)
    for name, obj in [("errors", errors), ("latest", result)]:
        tmp = RESULTS / (name + ".tmp")
        tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(RESULTS / (name + ".json"))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
