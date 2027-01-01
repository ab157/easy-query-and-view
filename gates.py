"""Mechanical regression gates. External service checks remain manual."""

import json, pathlib

path = pathlib.Path("reports")
data = json.loads((path / "local.json").read_text())
for r in data["runs"]:
    for name, threshold in {
        "overall.execution": 0.95,
        "overall.correct": 0.9,
        "overall.retrieval": 0.95,
        "sales.correct": 0.85,
        "saas.correct": 0.85,
        "inventory.correct": 0.85,
        "overall.complete": 0.90,
        "overall.chart": 0.90,
        "overall.followup": 0.90,
        "overall.clarification": 0.9,
        "overall.insight": 1,
    }.items():
        assert r["metrics"][name] >= threshold, name
    assert r["metrics"]["overall.cost"] <= 0.05
assert len(data["runs"]) == 3
for name in ("gemini", "groq", "agent"):
    file = path / (name + ".json")
    if file.exists():
        report = json.loads(file.read_text())["summary"]
        print(
            name,
            "correct",
            report["overall.correct"]["mean"],
            "estimated cost",
            report["overall.cost"]["mean"],
            "fallback",
            report["overall.fallback"]["mean"],
        )
    else:
        print("Pending live comparison:", name)
print("Offline evaluation gates passed")
