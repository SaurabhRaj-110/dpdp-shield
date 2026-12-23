from collections import Counter

from app.detection.hinglish_rules import Span
from eval.generate_dataset import generate
from eval.run_eval import compare, score


def test_reproducible():
    data = generate()
    assert data == generate() and len(data) == 300
    assert Counter(r.category for r in data) == dict(
        mixed=60, single=100, noisy=80, hard_negative=60
    )
    for row in data:
        assert row.is_synthetic
        assert all(0 <= s.start < s.end <= len(row.text) for s in row.truth)


def test_matching():
    g = Span(1, 3, "PHONE")
    hit = Span(0, 3, "PHONE")
    assert compare("abc", [g], [hit], "span") == ([g], [hit])
    assert compare("abc", [g], [hit], "containment") == ([], [])
    assert compare("abc", [g, g], [g], "value") == ([g], [])
    assert score(Counter(tp=1, fp=1, fn=1))["f1"] == 0.5


def test_published_report():
    import json

    from scripts.render_readme import README, REPORT, render

    data = json.loads(REPORT.read_text())
    assert render(README.read_text(), data) == README.read_text()
    errors = json.loads(REPORT.with_name("errors.json").read_text())
    assert all(e["is_synthetic"] and e["text"][e["start"] : e["end"]] == e["value"] for e in errors)
    for key in ("baseline_regex", "dpdp_shield_hybrid"):
        run = data[key]
        assert sum(m["tp"] + m["fn"] for m in run["span"].values()) == data["values"]
        assert sum(m["fp"] + m["fn"] for m in run["span"].values()) == sum(
            e["detector"] == key for e in errors
        )
        assert run["leak_rate"] == round(run["leaks"] / data["values"], 6)
