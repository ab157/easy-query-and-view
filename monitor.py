"""Store allowlisted telemetry only. No automatic HTTP/LLM instrumentation."""

import os, time, uuid, sqlite3, json, threading, statistics, math, smtplib, ssl, logging
from contextlib import contextmanager
from datetime import datetime, timezone
from email.message import EmailMessage
from collections import Counter
import httpx

STATE = os.getenv("QC_STATE", "app.sqlite")
INFRA = max(0, float(os.getenv("INFRA_USD", 0)))
env = os.getenv


def db():
    c = sqlite3.connect(STATE, timeout=3)
    c.row_factory = sqlite3.Row
    return c


def init():
    with db() as c:
        c.executescript(
            """
        pragma journal_mode=WAL;
        create table if not exists sessions(owner text primary key, expires real);
        create table if not exists boards(id text, owner text, version integer, data text, ts real, primary key(id,version));
        create table if not exists events(id text primary key, ts real, actor text, status text, data text, first real, complete real);
        create table if not exists daily(day text primary key,requests int, failures int, cost real);
        create table if not exists ledger(id text primary key, month text, cost real);
        create table if not exists quotas(actor text,ts real);
        create table if not exists alarms(name text primary key, ts real, sent int);
        """
        )


def month():
    return datetime.now(timezone.utc).strftime("%Y-%m")


def spend(c):
    return (
        INFRA
        + c.execute(
            "select coalesce(sum(cost),0) from ledger where month=?", (month(),)
        ).fetchone()[0]
    )


def reserve(t, n):
    key = uuid.uuid4().hex
    with db() as c:
        c.execute("begin immediate")
        if t.cost + n > 0.15 or spend(c) + n > 40:
            raise RuntimeError("budget")
        c.execute("insert into ledger values(?,?,?)", (key, month(), n))
    t.cost += n
    return key


def settle(t, key, held, actual):
    with db() as c:
        c.execute("update ledger set cost=? where id=?", (actual, key))
    t.cost += actual - held


def quota(actor):
    with db() as c:
        c.execute("begin immediate")
        c.execute("delete from quotas where ts<?", (time.time() - 3600,))
        if c.execute("select count(*) from quotas where actor=?", (actor,)).fetchone()[0] >= 10:
            return False
        c.execute("insert into quotas values(?,?)", (actor, time.time()))
    return True


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


def export(i, ts, payload):
    if not env("LANGFUSE_SECRET_KEY"):
        return

    def event(kind, **body):
        return dict(id=uuid.uuid4().hex, type=kind, timestamp=iso(time.time()), body=body)

    try:
        batch = [
            event(
                "trace-create",
                id=i,
                name="dashboard",
                timestamp=iso(ts),
                metadata={k: v for k, v in payload.items() if k != "stages"},
            )
        ]
        for name, start, duration in payload["stages"]:
            batch.append(
                event(
                    "span-create",
                    id=uuid.uuid4().hex,
                    traceId=i,
                    name=name,
                    startTime=iso(start),
                    endTime=iso(start + duration / 1000),
                )
            )
        httpx.post(
            env("LANGFUSE_HOST", "https://cloud.langfuse.com").rstrip("/")
            + "/api/public/ingestion",
            json={"batch": batch},
            auth=(env("LANGFUSE_PUBLIC_KEY", ""), env("LANGFUSE_SECRET_KEY")),
            timeout=3,
        ).raise_for_status()
    except Exception:
        logging.warning('{"event":"export_failed"}')


class Trace:
    def __init__(self, actor="test"):
        self.id = uuid.uuid4().hex
        self.actor = actor[:16]
        self.start = time.time()
        self.stages = []
        self.queries = self.repairs = self.rows = self.cost = self.tokens = self.output = 0
        self.model = "local"
        self.calls = []
        self.route = "local"
        self.embedding_cost = 0
        self.retrieved = []
        self.reason = ""
        self.cache = False
        self.fingerprints = []

    def remaining(self):
        return self.start + 30 - time.time()

    @contextmanager
    def stage(self, name):
        start = time.time()
        try:
            yield
        finally:
            self.stages.append([name, start, round((time.time() - start) * 1000, 2)])

    def finish(self, status):
        try:
            d = dict(
                stages=self.stages,
                cost=round(self.cost, 7),
                embeddingCost=self.embedding_cost,
                providers=self.calls,
                route=self.route,
                reason=self.reason,
                retrieved=self.retrieved,
                repairCost=0,
                model=self.model,
                promptVersion=2,
                inputTokens=self.tokens,
                outputTokens=self.output,
                queries=self.queries,
                repairs=self.repairs,
                rows=self.rows,
                fingerprints=self.fingerprints,
                cache=self.cache,
                ms=round((time.time() - self.start) * 1000),
                status=status,
            )
            with db() as c:
                c.execute(
                    "insert into events values(?,?,?,?,?,null,null)",
                    (self.id, self.start, self.actor, status, json.dumps(d)),
                )
                c.execute(
                    """insert into daily values(date('now'),1,?,?) on conflict(day) do update set
                     requests=requests+1, failures=failures+excluded.failures,cost=cost+excluded.cost""",
                    (int(status in ("error", "partial")), self.cost),
                )
            print(json.dumps(dict(trace=self.id, status=status, ms=d["ms"])), flush=True)
            if env("LANGFUSE_SECRET_KEY"):
                threading.Thread(
                    target=export,
                    args=(self.id, self.start, dict(d, session=self.actor)),
                    daemon=True,
                ).start()
        except Exception:
            logging.warning('{"event":"telemetry_dropped"}')


def p95(a):
    return sorted(a)[math.ceil(0.95 * len(a)) - 1] if a else 0


def rules(rows, spent, down, now, cost_window=None):
    alerts = []
    recent = [r for r in rows if now - r["ts"] <= 900 and r["status"] in ("ok", "error", "partial")]
    if len(recent) >= 20 and sum(r["status"] != "ok" for r in recent) / len(recent) > 0.05:
        alerts.append("High failure rate")
    if p95([r["complete"] for r in recent if r["complete"] is not None]) > 20000:
        alerts.append("Slow dashboards")
    n = sum(r["queries"] for r in rows)
    if len(rows) >= 20 and n and sum(r["repairs"] for r in rows) / n > 0.2:
        alerts.append("Frequent SQL repairs")
    costs = cost_window if cost_window is not None else [r["cost"] for r in rows[:50]]
    if len(costs) >= 50 and statistics.mean(costs) > 0.05:
        alerts.append("High model cost")
    if spent >= 36:
        alerts.append("Budget critical")
    elif spent >= 30:
        alerts.append("Budget warning")
    if (
        max(
            Counter(
                r["actor"] for r in rows if now - r["ts"] < 600 and r["status"] == "blocked"
            ).values(),
            default=0,
        )
        >= 5
    ):
        alerts.append("Blocked requests")
    if down >= 3:
        alerts.append("Database unavailable")
    return alerts


def send(name):
    if not env("SMTP_HOST"):
        return False
    m = EmailMessage()
    m["Subject"] = "QueryCanvas • " + name
    m["From"] = env("SMTP_USER")
    m["To"] = env("ALERT_TO")
    m.set_content("Review the private operations dashboard.")
    with smtplib.SMTP(env("SMTP_HOST"), 587, timeout=4) as s:
        s.starttls(context=ssl.create_default_context())
        s.login(env("SMTP_USER"), env("SMTP_PASSWORD"))
        s.send_message(m)
    return True


def inspect(down=0, tick=False):
    now = time.time()
    with db() as c:
        rows = [
            dict(
                **json.loads(r["data"]),
                **{k: r[k] for k in ("ts", "actor", "first", "complete", "id")},
            )
            for r in c.execute("select * from events where ts>? order by ts desc", (now - 3600,))
        ]
        spent = spend(c)
        if tick:
            c.execute("delete from sessions where expires<?", (now,))
            c.execute("delete from events where ts<?", (now - 14 * 86400,))
            c.execute("delete from daily where day<date('now','-90 days')")
            c.execute("delete from ledger where month<strftime('%Y-%m','now','-2 months')")
            costs = [
                json.loads(r[0])["cost"]
                for r in c.execute(
                    "select data from events where status in ('ok','partial','error') order by ts desc limit 50"
                )
            ]
            active = rules(rows, spent, down, now, costs)
            for name in active:
                c.execute("insert or ignore into alarms values(?,?,0)", (name, now))
            for item in c.execute("select name from alarms").fetchall():
                if item[0] not in active:
                    c.execute("delete from alarms where name=?", tuple(item))
        alarms = [dict(r) for r in c.execute("select * from alarms")]
        daily = [dict(r) for r in c.execute("select * from daily order by day")]
    if tick:
        for a in alarms:
            try:
                if not a["sent"] and send(a["name"]):
                    with db() as c:
                        c.execute("update alarms set sent=1 where name=?", (a["name"],))
            except Exception:
                logging.warning('{"event":"mail_failed"}')
    return dict(
        rows=rows[:100],
        daily=daily,
        spent=spent,
        infra=INFRA,
        alerts=alarms,
        total=len(rows),
        p95=p95([r["complete"] for r in rows if r["complete"] is not None]),
    )
