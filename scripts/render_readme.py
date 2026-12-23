"""Replace measured sections only. Keep hand-written documentation intact."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "eval/results/latest.json"
README = ROOT / "README.md"


def pct(rate: float) -> str:
    return f"{rate:.4%}"


def metrics(data: dict) -> str:
    b, h = data["baseline_regex"], data["dpdp_shield_hybrid"]
    slices = data["slices"]
    lines = [
        f"Seed **{data['seed']}** produces **{data['messages']} messages** with **{data['values']} labeled values**. The split includes {slices['hard_negative']} hard negatives, {slices['single']} single-value messages, {slices['mixed']} mixed messages and {slices['noisy']} noisy messages.",
        "",
        "| Exact span | Labels | Regex precision | Regex recall | Regex F1 | Shield precision | Shield recall | Shield F1 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for k, metric in b["span"].items():
        scores = [
            pct(run["span"][k][stat]) for run in (b, h) for stat in ("precision", "recall", "f1")
        ]
        lines.append(f"| {k} | {metric['tp'] + metric['fn']} | " + " | ".join(scores) + " |")
    lines.extend(["", "| Outbound check | Naive regex | DPDP Shield |", "|---|---:|---:|"])
    for label, key, rate, den in [
        ("Hard negatives flagged", "hard_negative_fp", "fpr", slices["hard_negative"]),
        ("Full raw values sent", "leaks", "leak_rate", data["values"]),
    ]:
        lines.append(
            f"| {label} | " + " | ".join(f"{d[key]}/{den} ({pct(d[rate])})" for d in (b, h)) + " |"
        )
    first = json.loads((REPORT.parent / "initial/latest.json").read_text())["dpdp_shield_hybrid"]
    lines += [
        "",
        f"The [first run](eval/results/initial/latest.json) leaked {first['leaks']} complete values and flagged {first['hard_negative_fp']} hard negatives. [Inspect the original errors](eval/results/initial/errors.json). Abbreviated account labels and an unfamiliar payment provider explained the misses. Bare tracking numbers explained the false positives. The revised rules recognize more account abbreviations and payment verbs, and use nearby reference labels to distinguish shipments from mobiles.",
    ]
    return "\n".join(lines)


def timing(data: dict) -> str:
    rates = data["assumptions"]
    shield = data["dpdp_shield_hybrid"]
    lines = [
        f"With the local mock, 95% of Shield requests finished within **{shield['proxy_ms']['p95']:.2f} ms**. "
        f"Estimated input change per 1,000 requests was **{shield['token_delta_per_1k']:+,.0f} tokens**.",
        "",
        "<details>",
        "<summary>Compare latency, token counts and estimated costs</summary>",
        "",
        "| Measurement | Naive regex | DPDP Shield |",
        "|---|---:|---:|",
    ]
    runs = [data[k] for k in ("baseline_regex", "dpdp_shield_hybrid")]
    for label, key in [("Masking", "latency_ms"), ("Local proxy", "proxy_ms")]:
        lines.append(
            f"| {label} p50 / p95 / p99 (ms) | "
            + " | ".join(" / ".join(f"{x:.6f}" for x in d[key].values()) for d in runs)
            + " |"
        )
    for key, label, fmt in [
        ("mean_proxy_ms", "Mean local proxy (ms)", ".6f"),
        ("tokens_before", "Estimated input tokens before masking", ","),
        ("tokens_after", "Estimated input tokens after masking", ","),
        ("delta_per_request", "Token change per request", "+.6f"),
        ("token_delta_per_1k", "Token change per 1,000", "+,.3f"),
        ("compute_usd_per_1k", "Compute USD per 1,000", ".9f"),
        ("cost_usd_per_1k", "Input + compute USD per 1,000", ".9f"),
        ("cost_delta_usd_per_1k", "Change vs. raw input USD per 1,000", "+.9f"),
    ]:
        lines.append("| " + label + " | " + " | ".join(format(d[key], fmt) for d in runs) + " |")
    lines += [
        "",
        f"**Timing.** {data['rounds']} warm masking passes and {data['proxy_rounds']} full proxy passes "
        "include local processing only. The proxy test covers consent, masking, SQLite and a mock upstream.",
        "",
        f"**Cost model.** Round each message up to one token per {rates['bytes_per_token']} UTF-8 bytes. "
        f"Assume USD {rates['input_usd_per_million']} per million input tokens and "
        f"USD {rates['compute_usd_per_second']:.6f} per second of mean proxy time. "
        "The baseline for cost changes is raw input alone. The mock incurs no API fees.",
        "",
        "</details>",
    ]
    return "\n".join(lines)


def render(source: str, report: dict) -> str:
    for name, fn in (("metrics", metrics), ("timing", timing)):
        start, end = f"<!-- {name} -->", f"<!-- /{name} -->"
        if source.count(start) != 1 or source.count(end) != 1:
            raise ValueError("README measurement markers missing")
        source = re.sub(
            start + ".*?" + end,
            start + "\n\n" + fn(report) + "\n\n" + end,
            source,
            flags=re.S,
        )
    return source


if __name__ == "__main__":
    README.write_text(
        render(README.read_text(encoding="utf-8"), json.loads(REPORT.read_text())), encoding="utf-8"
    )
