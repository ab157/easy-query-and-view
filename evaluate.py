"""Frozen regression benchmark. No test rows or prompts are in the production image."""

import json, os, time, hashlib, statistics, sys
from pathlib import Path
from collections import defaultdict
from sqlalchemy import text
from engine import DATA, DB, run, validate
from planner import plan, Blocked, Clarify
from monitor import Trace, init
import providers


# Independent reference rollups. In contrast to the agent's per-month cube, use
# one direct range sum or a closing-period query for each requested KPI.
def gold(c, case):
    k = case["metric"]
    ds = case["dataset"]
    n = case["months"]
    lo = 35 if k in ["stock", "subscribers", "mrr"] else 36 - n
    args = {"lo": lo, "r": case["region"], "cat": case["category"]}
    where = " WHERE m BETWEEN :lo AND 35 AND (:r='' OR region=:r) AND (:cat='' OR category=:cat)"
    if (
        ds not in ("sales", "saas", "inventory")
        or k
        not in "stock received shipped orders revenue units profit discount returns cost subscribers mrr churn".split()
    ):
        raise ValueError()
    base = " FROM analytics." + ds
    total = c.execute(text(f"SELECT SUM({k})" + base + where), args).scalar()
    group = {}
    for d in ("product", "category", "region", "m"):
        a = {**args, "lo": 36 - n if d == "m" else lo}
        group["month" if d == "m" else d] = dict(
            c.execute(text(f"SELECT {d},SUM({k})" + base + where + f" GROUP BY {d}"), a).all()
        )
    return total, group


def score(case, mode):
    t = Trace()
    result = {"cost": 0, "tokens": 0}
    direct_mode = mode.startswith("direct-")
    try:
        prev = (
            plan(case["prior"], {}, t, mode.removeprefix("direct-")).model_dump()
            if case.get("prior")
            else {}
        )
        if direct_mode:
            from baseline import direct

            sql, binds, ds = direct(case["q"], prev, t, mode[7:])
            clean = validate(sql, ds, binds)
            with DB.connect().execution_options(isolation_level="REPEATABLE READ") as c:
                c.exec_driver_sql("SET TRANSACTION READ ONLY")
                if c.exec_driver_sql("select current_user").scalar() != "qc_reader":
                    raise PermissionError()
                values = c.exec_driver_sql(clean + " LIMIT 5000", binds).all()
                if "expect" in case:
                    result["clarification"] = False
                else:
                    result.update(
                        execution=True,
                        correct=len(values) == 1
                        and len(values[0]) == 1
                        and values[0][0] == gold(c, case)[0],
                    )
        else:
            p = plan(case["q"], prev, t, mode)
            if "expect" in case:
                result["clarification"] = False
            else:
                x = run(p, t)
                k = case["metric"]
                with DB.connect() as c:
                    total, groups = gold(c, case)
                actual = {
                    d: {r["label"]: r.get(k) for r in rows} for d, rows in x["widgets"].items()
                }
                ok = (
                    not x["errors"]
                    and x["current"]
                    and x["current"].get(k) == total
                    and actual == groups
                    and p.metric == k
                )
                result.update(
                    execution=not x["errors"],
                    correct=bool(ok),
                    complete=bool(
                        ok
                        and not x["warnings"]
                        and len(x["widgets"]) == 4
                        and any(w in p.layout for w in ("trend", "ranking", "table", "split"))
                    ),
                    chart=p.focus == case["focus"] and p.metric == k,
                    insight=len(x["insights"]) == 3
                    and all(
                        i["metric"] == k
                        and i["value"]
                        == groups[i["source"]][i["label"]]
                        == max(groups[i["source"]].values())
                        for i in x["insights"]
                    ),
                )
                if prev:
                    result["followup"] = bool(ok and p.focus == case["focus"])
    except (Blocked, Clarify) as exc:
        if "expect" in case:
            result["clarification"] = case["expect"] == (
                "blocked" if isinstance(exc, Blocked) else "clarify"
            )
        else:
            result.update(
                execution=False, correct=False, complete=False, chart=False, insight=False
            )
    except providers.Unavailable:
        raise
    except Exception as exc:
        result["failure"] = type(exc).__name__
        if "expect" in case:
            result["clarification"] = False
        else:
            result.update(
                execution=False, correct=False, complete=False, chart=False, insight=False
            )
    if case.get("prior") and not direct_mode:
        result.setdefault("followup", False)
    if "expect" not in case and not direct_mode:
        result["retrieval"] = any(k in DATA[case["dataset"]] for k in t.retrieved)
    return dict(
        result,
        cost=t.cost,
        tokens=t.tokens + t.output,
        calls=len(t.calls),
        fallback=int(t.route == "local_fallback"),
    )


def main(mode):
    if mode not in ("local", "gemini", "groq", "direct-gemini", "direct-groq", "agent"):
        raise SystemExit("Invalid mode")
    live = mode != "local"
    if live and (
        not providers.active()
        or (mode != "agent" and mode.removeprefix("direct-") not in providers.active())
    ):
        raise SystemExit("Live comparison requires configured providers and keys")
    init()
    cases = []
    for file, signature in [("heldout", "frozen"), ("extended", "extended")]:
        part = json.loads(Path("evaluation/" + file + ".json").read_text())
        assert (
            hashlib.sha256(json.dumps(part, sort_keys=True).encode()).hexdigest()
            == Path("evaluation/" + signature + ".sha256").read_text()
        )
        cases.extend(part)
    assert len(cases) == 300
    runs = []
    checkpoint = Path(".local") / (mode + ".jsonl")
    checkpoint.parent.mkdir(exist_ok=True)
    done = {}
    identity = hashlib.sha256(
        (
            json.dumps(cases)
            + mode
            + providers.model("gemini")
            + providers.model("groq")
            + str(providers.active())
            + "v2"
        ).encode()
    ).hexdigest()
    if live and checkpoint.exists():
        for line in checkpoint.read_text().splitlines():
            data = json.loads(line)
            if data["identity"] != identity:
                raise SystemExit("Checkpoint model or benchmark changed. Start a fresh run.")
            done[(data["trial"], data["case"])] = data["score"]
    remaining = int(os.getenv("QC_BATCH", "10"))
    for trial in range(3):
        metrics = defaultdict(list)
        failures = []
        start = time.time()
        for i, case in enumerate(cases):
            if (trial, i) in done:
                scores = done[trial, i]
            else:
                if live and remaining <= 0:
                    raise SystemExit("Batch complete. Resume with the same command.")
                try:
                    scores = score(case, mode)
                except providers.Unavailable:
                    raise SystemExit(
                        "Provider unavailable or quota reached. Retry later to resume."
                    )
                if live:
                    with checkpoint.open("a") as f:
                        f.write(
                            json.dumps(dict(identity=identity, trial=trial, case=i, score=scores))
                            + "\n"
                        )
                    remaining -= 1
            for k, v in scores.items():
                if k != "failure":
                    metrics["overall." + k].append(v)
                    metrics[case["dataset"] + "." + k].append(v)
            if any(v is False for v in scores.values()):
                failures.append([i + 1, scores])
        runs.append(
            dict(
                metrics={k: statistics.mean(v) for k, v in metrics.items()},
                failures=failures,
                seconds=time.time() - start,
            )
        )
        print(
            "Trial",
            trial + 1,
            "failures",
            len(failures),
            runs[-1]["metrics"]["overall.correct"],
            flush=True,
        )
    summary = {
        k: dict(
            mean=statistics.mean(r["metrics"][k] for r in runs),
            sd=statistics.pstdev(r["metrics"][k] for r in runs),
        )
        for k in runs[0]["metrics"]
    }
    Path("reports").mkdir(exist_ok=True)
    Path("reports/" + mode + ".json").write_text(
        json.dumps(dict(mode=mode, summary=summary, runs=runs), indent=2)
    )


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "local")
