"""Workspace-scoped metric definitions and hybrid retrieval over reviewed metadata."""

import hashlib, json, os, re, time
from collections import Counter
from sqlalchemy import text
from engine import DATA, METRICS, NAMES, connection, VERSION, Plan
import monitor as m
import providers as ai

TERMS = {
    "revenue": "sales|revenue|income|turnover",
    "orders": "orders?|purchases",
    "units": "units sold|units",
    "cost": "operating costs?|costs?",
    "discount": "discounts?|markdowns?",
    "returns": "returns?|refunded orders",
    "margin": "profit margin|margin",
    "profit": "profits?|earnings",
    "aov": "average order value|aov|average basket",
    "mrr": "mrr|recurring revenue",
    "subscribers": "subscribers|active accounts",
    "churn": "churn|cancellations|churned accounts",
    "stock": "stock|inventory|on hand",
    "received": "received|receipts|inbound",
    "shipped": "shipped|outbound|shipments",
}
DEFS = dict(
    revenue="Payments after discounts, excluding returned orders.",
    orders="Non-returned orders.",
    units="Quantity of items on retained orders.",
    cost="Product and fulfilment costs on retained orders.",
    discount="List price less payment on retained orders.",
    returns="Count of returned orders.",
    profit="Net revenue less operating cost.",
    aov="Net revenue divided by retained orders.",
    margin="Operating profit divided by net revenue.",
    mrr="Monthly recurring fees of active subscribers at period end.",
    subscribers="Active accounts at the end of the period.",
    churn="Count of subscriptions cancelled in period.",
    stock="Physical stock at period end.",
    received="Units received during period.",
    shipped="Units dispatched during period.",
)


def init():
    with m.db() as c:
        c.executescript(
            """
    create table if not exists glossary(org text,ds text,metric text,alias text,definition text,example text,primary key(org,ds,metric));
    create table if not exists embeddings(key text primary key, vector text);
    create table if not exists metadata(org text,ds text,info text,ts real,primary key(org,ds));
    """
        )


def discover(ds):
    if ds not in DATA:
        raise ValueError()
    with connection(ds).connect() as c:
        if c.exec_driver_sql("select current_user").scalar() != "qc_reader":
            raise PermissionError()
        cols = dict(
            c.execute(
                text(
                    """select attname,format_type(atttypid,atttypmod) from pg_attribute
         where attrelid=to_regclass(:name) and attnum>0 and not attisdropped order by attnum"""
                ),
                {"name": "analytics." + ds},
            ).all()
        )
        wanted = ["m", "category", "region", "product", *DATA[ds]] + (
            ["segment", "campaign"] if ds == "sales" else []
        )
        if not set(wanted) <= set(cols):
            raise ValueError("Schema mismatch")
        c.exec_driver_sql("SELECT " + ",".join(wanted) + " FROM analytics." + ds + " LIMIT 0")
        links = [
            dict(r)
            for r in c.execute(
                text(
                    "SELECT source_table,source_key,target_table,target_key FROM analytics.links WHERE dataset=:d ORDER BY 1,2"
                ),
                {"d": ds},
            ).mappings()
        ]
    return dict(view="analytics." + ds, columns={k: cols[k] for k in wanted}, links=links)


def snapshot(org, ds, force=False):
    with m.db() as c:
        row = c.execute("select info,ts from metadata where org=? and ds=?", (org, ds)).fetchone()
        if row and not force and time.time() - row[1] < 3600:
            return json.loads(row[0])
        info = discover(ds)
        c.execute(
            "insert or replace into metadata values(?,?,?,?)",
            (org, ds, json.dumps(info), time.time()),
        )
        return info


def glossary(org, allowed):
    docs = {}
    if org:
        with m.db() as c:
            for r in c.execute("select * from glossary where org=?", (org,)):
                if r["ds"] in allowed:
                    docs[r["metric"]] = dict(r)
    return [
        dict(
            metric=k,
            dataset=ds,
            name=NAMES[k],
            formula=DEFS[k],
            alias=docs.get(k, {}).get("alias", ""),
            definition=docs.get(k, {}).get("definition", ""),
            example=docs.get(k, {}).get("example", "") or "Show " + NAMES[k] + " by region",
        )
        for ds in allowed
        for k in METRICS[ds]
    ]


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def index_documents(org, ds, t):
    docs = glossary(org, [ds])
    for d in docs:
        words = json.dumps(d, sort_keys=True)
        key = digest(org + VERSION + words)
        with m.db() as c:
            if c.execute("select 1 from embeddings where key=?", (key,)).fetchone():
                continue
        vector = ai.embed("Represent this metric for retrieval: " + words, t)
        with m.db() as c:
            c.execute("insert or ignore into embeddings values(?,?)", (key, json.dumps(vector)))
    return len(docs)


def rank(q, docs, prev, t, org="", semantic=False):
    words = set(re.findall(r"[a-z]+", q))
    scores = []
    for d in docs:
        k = d["metric"]
        tokens = set(re.findall(r"[a-z]+", json.dumps(d).lower()))
        score = len(words & tokens) / max(1, len(tokens) ** 0.5)
        if re.search(r"\b(" + TERMS[k] + r")\b", q) or (d["alias"] and d["alias"].lower() in q):
            score += 4
        if prev.get("metric") == k:
            score += 0.65
        scores.append(score)
    if semantic and org and os.getenv("QC_EMBEDDINGS") == "gemini" and "gemini" in ai.active():
        with m.db() as c:
            vectors = [
                c.execute(
                    "select vector from embeddings where key=?",
                    (digest(org + VERSION + json.dumps(d, sort_keys=True)),),
                ).fetchone()
                for d in docs
            ]
        if any(vectors):
            try:
                vec = ai.embed("Find the business metric for: " + q, t)
                indexes = [i for i, v in enumerate(vectors) if v]
                if os.getenv("USE_PGVECTOR") == "1":
                    from engine import DB

                    with DB.connect() as c:
                        sims = (
                            c.exec_driver_sql(
                                "SELECT -(x::analytics.vector OPERATOR(analytics.<#>) %s::analytics.vector) FROM unnest(%s::text[]) t(x)",
                                (json.dumps(vec), [vectors[i][0] for i in indexes]),
                            )
                            .scalars()
                            .all()
                        )
                else:
                    sims = [
                        sum(x * y for x, y in zip(vec, json.loads(vectors[i][0]))) for i in indexes
                    ]
                for i, sim in zip(indexes, sims):
                    scores[i] += 3 * sim
                t.route = "hybrid"
            except (ai.Unavailable, ai.Invalid):
                t.reason = "embedding_unavailable"
    ranked = [docs[i] for i in sorted(range(len(scores)), key=lambda j: -scores[j])[:4]]
    t.retrieved = [d["metric"] for d in ranked]
    return ranked
