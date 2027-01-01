"""Trusted plan compiler. The inference provider never has a database tool."""

import os, re, time, hashlib, threading
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlglot import parse, exp

VERSION = "2026.12-v2"
DATA = {
    "sales": ["revenue", "orders", "units", "discount", "profit", "cost", "returns"],
    "saas": ["mrr", "subscribers", "churn"],
    "inventory": ["stock", "received", "shipped"],
}
NAMES = {
    "revenue": "Net revenue",
    "discount": "Discounts",
    "profit": "Operating profit",
    "cost": "Operating cost",
    "returns": "Returned orders",
    "aov": "Average order value",
    "margin": "Profit margin",
    "orders": "Orders",
    "units": "Units sold",
    "mrr": "Monthly recurring revenue",
    "subscribers": "Subscribers",
    "churn": "Churned accounts",
    "stock": "Stock on hand",
    "received": "Units received",
    "shipped": "Units shipped",
}
CATEGORIES = ["Electronics", "Home", "Apparel", "Outdoors", "Accessories"]
REGIONS = ["North", "South", "East", "West"]
BALANCE = {"stock", "mrr", "subscribers"}
CASH = {"revenue", "mrr", "profit", "cost", "discount", "aov"}
RATIOS = {"aov": ("revenue", "orders", 1), "margin": ("profit", "revenue", 10000)}
METRICS = {**DATA, "sales": [*DATA["sales"], *RATIOS]}
WIDGETS = ("cards", "trend", "ranking", "table", "split", "insights")


def enrich(record):
    if record and "revenue" in record:
        for metric, (num, den, scale) in RATIOS.items():
            record[metric] = (
                round(Decimal(record[num]) * scale / record[den]) if record[den] else None
            )
    return record


DIMS = ("month", "category", "region", "product")
DB = create_engine(
    "postgresql+psycopg://",
    connect_args={"connect_timeout": 3},
    pool_size=6,
    max_overflow=4,
    pool_timeout=3,
    pool_pre_ping=True,
)


from functools import lru_cache


@lru_cache(3)
def connection(dataset):
    if dataset not in DATA:
        raise ValueError("unknown source")
    url = os.getenv("QC_" + dataset.upper() + "_DSN")
    if not url:
        return DB
    from sqlalchemy.engine import make_url

    parsed = make_url(url)
    if (
        parsed.drivername not in ("postgresql", "postgresql+psycopg")
        or parsed.username != "qc_reader"
    ):
        raise ValueError("Expected a PostgreSQL reader profile")
    return create_engine(
        parsed.set(drivername="postgresql+psycopg"),
        pool_size=3,
        max_overflow=2,
        pool_timeout=3,
        connect_args={"connect_timeout": 3},
        pool_pre_ping=True,
    )


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    dataset: Literal["sales", "saas", "inventory"] = "sales"
    metric: str = "revenue"
    months: Literal[1, 3, 6, 12] = 12
    end: int = Field(35, ge=0, le=35)
    region: str = ""
    category: str = ""
    focus: Literal["month", "category", "region", "product"] = "month"

    layout: tuple[Literal["cards", "trend", "ranking", "table", "split", "insights"], ...] = WIDGETS
    limit: int = Field(default=5, ge=1, le=15)
    segment: Literal["", "Consumer", "Business", "Member", "Unknown"] = ""
    campaign: Literal["", "Clearance", "Holiday", "Summer", "Standard"] = ""

    @model_validator(mode="after")
    def valid(self):
        cats = ["Starter", "Team", "Scale"] if self.dataset == "saas" else CATEGORIES
        if (
            self.metric not in METRICS[self.dataset]
            or not self.layout
            or len(set(self.layout)) != len(self.layout)
            or (self.dataset != "sales" and (self.segment or self.campaign))
            or self.category not in ["", *cats]
            or self.region not in ["", *REGIONS]
            or self.months > self.end + 1
        ):
            raise ValueError("Unsupported scope")
        return self


def compile_query(p, dim):
    if dim not in DIMS:
        raise ValueError("dimension")
    dims = "m" if dim == "month" else "m, " + dim
    fields = ", ".join(f"SUM({v}) AS {v}" for v in DATA[p.dataset])
    args = {"lo": max(0, p.end - p.months * 2 + 1), "hi": p.end}
    for k in ("region", "category", "segment", "campaign"):
        if getattr(p, k):
            args[k] = getattr(p, k)
    where = "m BETWEEN :lo AND :hi" + "".join(
        f" AND {k} = :{k}" for k in args if k not in ("lo", "hi")
    )
    return (
        f"SELECT {dims}, {fields} FROM analytics.{p.dataset} WHERE {where} GROUP BY {dims} ORDER BY {dims}",
        args,
    )


def repair_query(p, dim, attempt):
    # Rebuild from the trusted semantic contract, without reusing failed text.
    if dim not in DIMS:
        raise ValueError("dimension")
    keys = ["m"] + ([dim] if dim != "month" else [])
    args = {"lo": max(0, p.end - 2 * p.months + 1), "hi": p.end}
    filters = ["m BETWEEN :lo AND :hi"]
    for name in ("region", "category", "segment", "campaign"):
        if getattr(p, name):
            args[name] = getattr(p, name)
            filters.append(name + " = :" + name)
    metrics = DATA[p.dataset]
    fields = ", ".join(keys + ["SUM(" + m + ") AS " + m for m in metrics])
    source = "analytics." + p.dataset
    where = " WHERE " + " AND ".join(filters)
    group = " GROUP BY " + ", ".join(keys)
    if attempt == 1:
        raw = ", ".join(keys + metrics)
        return (
            "WITH subset AS (SELECT "
            + raw
            + " FROM "
            + source
            + where
            + ") SELECT "
            + fields
            + " FROM subset"
            + group
            + " ORDER BY m",
            args,
        )
    return "SELECT " + fields + " FROM " + source + where + group + " ORDER BY m", args


ALLOWED = set(
    "Select Column Identifier Alias Sum From Table Where Between Placeholder And EQ Group Order Ordered With CTE TableAlias".split()
)


def validate(sql, dataset, params):
    if len(sql) > 2400 or re.search(r"[;'$%#\\]|--|/\*|[^\x20-\x7e]", sql):
        raise ValueError("syntax")
    try:
        nodes = parse(sql, read="postgres")
    except Exception:
        raise ValueError("parse") from None
    if len(nodes) != 1 or not isinstance(nodes[0], exp.Select):
        raise ValueError("select")
    root = nodes[0]
    names = {"m", "region", "product", "category", *DATA[dataset]}
    if dataset == "sales":
        names.update(("segment", "campaign"))
    ctes = {c.alias for c in root.find_all(exp.CTE)}
    binds = set()
    tables = 0
    for n in root.walk():
        if type(n).__name__ not in ALLOWED or n.comments:
            raise ValueError("node")
        if isinstance(n, exp.Select) and (n.args.get("locks") or n.args.get("into")):
            raise ValueError("lock")
        if isinstance(n, exp.With) and n.args.get("recursive"):
            raise ValueError("recursive")
        if isinstance(n, exp.Column) and (n.name not in names or n.table or n.db or n.catalog):
            raise ValueError("column")
        if isinstance(n, exp.Table):
            if n.catalog or n.args.get("alias"):
                raise ValueError("alias")
            if n.db == "analytics" and n.name == dataset:
                tables += 1
            elif n.db or n.name not in ctes:
                raise ValueError("view")
        if isinstance(n, exp.Placeholder):
            binds.add(n.name)
    if (
        tables != 1
        or binds != set(params)
        or not binds <= {"lo", "hi", "region", "category", "segment", "campaign"}
    ):
        raise ValueError("scope")
    return root.sql(dialect="postgres")


def summarize(rows, dim, p):
    result = {}
    for row in rows:
        month = row["m"]
        k = month if dim == "month" else row[dim]
        if month <= p.end - p.months:
            continue
        vals = result.setdefault(k, dict.fromkeys(DATA[p.dataset], 0))
        for key in vals:
            if key not in BALANCE or dim == "month" or month == p.end:
                vals[key] += int(row[key])
    return [enrich({"label": k, **v}) for k, v in result.items()]


def totals(rows, p, end):
    if end < p.months - 1:
        return None
    block = [r for r in rows if end - p.months < r["m"] <= end]
    if not block:
        return None
    return {
        k: sum(int(r[k]) for r in block if k not in BALANCE or r["m"] == end)
        for k in DATA[p.dataset]
    }


def verify(board, p):
    board["warnings"] = []
    board["insights"] = []
    if not board["current"]:
        return
    for dim, rows in board["widgets"].items():
        if dim == "month":
            continue
        if any(
            sum(r[k] for r in rows) != v for k, v in board["current"].items() if k not in RATIOS
        ):
            board["warnings"].append(dim)
    if board["warnings"]:
        return
    for dim in ["category", "region", "product"]:
        rows = board["widgets"].get(dim, [])
        if not rows:
            continue
        rows = [r for r in rows if r[p.metric] is not None]
        if not rows:
            continue
        top = max(rows, key=lambda r: r[p.metric])
        board["insights"].append(
            {"source": dim, "label": top["label"], "value": top[p.metric], "metric": p.metric}
        )


def run(p, t, fault="", cancel=lambda: False):
    out = {
        "plan": p.model_dump(),
        "version": VERSION,
        "snapshot": t.id,
        "prior": [],
        "drivers": [],
        "widgets": {},
        "errors": {},
        "sql": {},
        "current": None,
        "previous": None,
    }
    with (
        connection(p.dataset)
        .connect()
        .execution_options(isolation_level="REPEATABLE READ") as conn,
        conn.begin(),
    ):
        conn.exec_driver_sql("SET TRANSACTION READ ONLY")
        if conn.exec_driver_sql("SELECT current_user").scalar() != "qc_reader":
            raise PermissionError()
        for dim in DIMS:
            if cancel():
                raise InterruptedError()
            t.queries += 1
            if fault == dim:
                out["errors"][dim] = "Simulated interruption. Retry the whole dashboard."
                continue
            for attempt in range(3):
                if cancel():
                    raise InterruptedError()
                if t.remaining() < 0.1:
                    raise TimeoutError()
                try:
                    with t.stage("repair" if attempt else "sql"):
                        sql, args = (
                            repair_query(p, dim, attempt) if attempt else compile_query(p, dim)
                        )
                        if attempt:
                            t.repairs += 1
                    with t.stage("validate"):
                        clean = validate(sql, p.dataset, args)
                        t.fingerprints.append(hashlib.sha256(clean.encode()).hexdigest()[:16])
                    with t.stage("execute"), conn.begin_nested():
                        ms = max(1, min(10000, int(t.remaining() * 1000)))
                        conn.exec_driver_sql(f"SET LOCAL statement_timeout = {ms}")
                        rows = conn.exec_driver_sql(clean + " LIMIT 5000", args).mappings().all()
                        if len(rows) >= 5000:
                            raise OverflowError()
                        t.rows += len(rows)
                    with t.stage("widgets"):
                        out["widgets"][dim] = summarize(rows, dim, p)
                        out["sql"][dim] = clean
                        if dim != "month" and p.end + 1 >= p.months * 2 and p.metric not in RATIOS:
                            before = p.model_copy(update={"end": p.end - p.months})
                            old = {
                                r["label"]: r[p.metric]
                                for r in summarize(
                                    [v for v in rows if v["m"] <= before.end], dim, before
                                )
                            }
                            current = {r["label"]: r[p.metric] for r in out["widgets"][dim]}
                            if old and current:
                                moves = {
                                    key: current.get(key, 0) - old.get(key, 0)
                                    for key in sorted(old.keys() | current.keys())
                                }
                                key = max(moves, key=lambda key: abs(moves[key]))
                                if moves[key]:
                                    out["drivers"].append(
                                        dict(
                                            source=dim,
                                            label=key,
                                            delta=moves[key],
                                            total=sum(moves.values()),
                                        )
                                    )
                        if dim == "month":
                            out["current"] = enrich(totals(rows, p, p.end))
                            out["previous"] = enrich(totals(rows, p, p.end - p.months))
                            out["prior"] = [
                                enrich(
                                    dict(label=r["m"], **{k: int(r[k]) for k in DATA[p.dataset]})
                                )
                                for r in rows
                                if r["m"] <= p.end - p.months
                            ]
                    break
                except DBAPIError as e:
                    code = getattr(e.orig, "sqlstate", "")
                    if code == "57014":
                        out["errors"][dim] = "Query timed out. Narrow your filters and retry."
                        break
                    if code not in ("42601", "42703", "42883") or attempt == 2:
                        out["errors"][dim] = "Query unavailable. Retry the dashboard."
                        break
                except (ValueError, OverflowError):
                    if attempt == 2:
                        out["errors"][dim] = "Validation failed. Review the scope."
    with t.stage("verify"):
        verify(out, p)
    with t.stage("analysis"):
        now, prior = out["current"], out["previous"]
        out["analysis"] = []
        if (
            now
            and prior
            and any(r["total"] != now[p.metric] - prior[p.metric] for r in out["drivers"])
        ):
            out["warnings"].append("comparison")
        if not now or not prior or out["warnings"]:
            out["drivers"] = []
        if out["warnings"]:
            out["insights"] = []
        if now and not out["warnings"]:
            if prior:
                for key in dict.fromkeys(
                    [p.metric] + (["orders", "aov", "discount"] if p.dataset == "sales" else [])
                ):
                    if prior[key] and now[key] is not None:
                        out["analysis"].append(
                            dict(
                                metric=key,
                                current=now[key],
                                previous=prior[key],
                                change=round(100 * (now[key] - prior[key]) / abs(prior[key]), 2),
                            )
                        )
            history = out["prior"] + out["widgets"].get("month", [])
            for before, after in zip(history, history[1:]):
                a, b = before[p.metric], after[p.metric]
                if (
                    after["label"] > p.end - p.months
                    and after["label"] == before["label"] + 1
                    and a
                    and b is not None
                    and abs(b - a) >= 0.20 * abs(a)
                ):
                    out.setdefault("alerts", []).append(
                        dict(month=after["label"], change=round(100 * (b - a) / abs(a), 2))
                    )
    return out
