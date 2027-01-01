import os, json, time, uuid, hashlib, secrets, asyncio, threading, re, copy
from contextlib import asynccontextmanager, suppress
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from engine import Plan, VERSION, run, DB
from planner import plan, Blocked, Clarify
import monitor as mon
import accounts
import providers
from fastapi.exceptions import RequestValidationError

cache = {}
lock = threading.Lock()


def probe():
    with DB.connect() as c:
        return c.exec_driver_sql("SELECT current_user").scalar() == "qc_reader"


async def watchdog():
    failures = 0
    while True:
        try:
            failures = 0 if await asyncio.to_thread(probe) else failures + 1
        except Exception:
            failures += 1
        with suppress(Exception):
            await asyncio.to_thread(mon.inspect, failures, True)
        await asyncio.sleep(60)


@asynccontextmanager
async def lifespan(app):
    mon.init()
    accounts.init()
    task = asyncio.create_task(watchdog())
    yield
    task.cancel()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


app.include_router(accounts.router)


@app.exception_handler(RequestValidationError)
async def validation_error(req, exc):
    return JSONResponse(
        {
            "message": "Check the requested filters and fields. Usernames require 3–32 lowercase letters, digits or underscores. Passwords require 12–128 characters."
        },
        422,
    )


def digest(v):
    return hashlib.sha256(v.encode()).hexdigest()


def actor(req):
    return accounts.Access(req).owner


@app.middleware("http")
async def privacy(req, call_next):
    size = req.headers.get("content-length", "0")
    if (
        not size.isdigit()
        or len(size) > 5
        or int(size) > 12000
        or "transfer-encoding" in req.headers
    ):
        return JSONResponse({}, 413)
    result = await call_next(req)
    result.headers["Referrer-Policy"] = "no-referrer"
    result.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'"
    )
    if req.url.path.startswith("/api"):
        result.headers["Cache-Control"] = "no-store"
    return result


@app.post("/api/session")
def session():
    if os.getenv("QC_DEMO", "1") != "1":
        raise HTTPException(401, "Sign in required")
    return accounts.issue()


@app.get("/api/health")
def health():
    return {"ok": probe()}


@app.get("/api/ops")
def ops(request: Request):
    token = os.getenv("ADMIN_TOKEN", "")
    if not token or not secrets.compare_digest(
        request.headers.get("x-admin", "").encode(), token.encode()
    ):
        raise HTTPException(403)
    return mon.inspect()


@app.get("/api/saved")
def saved(request: Request):
    access = accounts.Access(request)
    owner = access.owner
    with mon.db() as c:
        return [
            dict(id=r["id"], version=r["version"], plan=json.loads(r["data"]))
            for r in c.execute(
                "select id,version,data from boards where owner=? order by ts desc limit 40",
                (owner,),
            )
            if json.loads(r["data"])["dataset"] in access.allowed
        ]


class Job(BaseModel):
    question: str = Field("", max_length=500)
    base: Plan | None = None
    saved: str = ""
    version: int = 0
    shared: bool = False
    save: bool = False
    refresh: bool = False
    fault: bool = False


def execute(job, owner, host, t, stop, access=None):
    if job.shared and (not job.saved or job.save or job.question or job.fault):
        raise Blocked()
    if job.saved:
        with mon.db() as c:
            row = c.execute(
                "select data from boards where owner=? and id=? and version=?",
                (owner, job.saved, job.version),
            ).fetchone()
            if job.shared and access:
                row = c.execute(
                    "select data from shared where org=? and id=? and version=?",
                    (access.org, job.saved, job.version),
                ).fetchone()
        if not row:
            raise Blocked()
        p = Plan(**json.loads(row[0]))
    elif job.question:
        if os.getenv("QC_BENCHMARK") != "1" and not mon.quota(host):
            raise HTTPException(429, "Ten questions per hour. You can still use the filters.")
        opts = {}
        if access:
            if not access.allowed:
                raise Blocked()
            opts = dict(
                org=access.org,
                allowed=access.allowed,
                history=[r["plan"] for r in access.history()[:2]],
            )
        p = plan(job.question, job.base.model_dump() if job.base else {}, t, **opts)
    else:
        p = job.base or Plan()
    if access:
        access.require(p.dataset, "viewer" if job.shared else "business")
    if stop.is_set():
        raise InterruptedError()
    key = (owner, "qc_reader", VERSION, p)
    with lock:
        cached = cache.get(key)
    if cached and time.time() - cached[0] < 120 and not job.refresh and not job.fault:
        with t.stage("cache"):
            out = copy.deepcopy(cached[1])
            t.cache = True
    else:
        out = run(p, t, "region" if job.fault else "", stop.is_set)
        if not out["errors"] and not out["warnings"] and not stop.is_set():
            with lock:
                if len(cache) >= 128:
                    cache.pop(next(iter(cache)))
                cache[key] = (time.time(), copy.deepcopy(out))
    if not out["widgets"]:
        raise RuntimeError("unavailable")
    if job.save and not stop.is_set():
        with mon.db() as c:
            c.execute("begin immediate")
            bid = digest(owner + p.dataset)[:24]
            v = c.execute(
                "select coalesce(max(version),0)+1 from boards where id=? and owner=?", (bid, owner)
            ).fetchone()[0]
            c.execute(
                "insert into boards values(?,?,?,?,?)",
                (bid, owner, v, p.model_dump_json(), time.time()),
            )
    if access and job.question and not job.saved and not stop.is_set():
        access.record(job.question, p)
    return dict(
        **out,
        trace=t.id,
        cache=t.cache,
        model=t.model,
        route=t.route if job.question else "filters",
        reason=t.reason,
        providers=providers.active(),
        shared=job.shared,
    )


@app.post("/api/dashboard")
async def dashboard(job: Job, request: Request):
    access = accounts.Access(request)
    owner = access.owner
    host = digest(request.client.host if request.client else owner)
    t = mon.Trace(owner)
    flag = threading.Event()

    async def disconnect():
        while not flag.is_set():
            await asyncio.sleep(0.1)
            if await request.is_disconnected():
                flag.set()

    watcher = asyncio.create_task(disconnect())
    status = "error"
    try:
        result = await asyncio.wait_for(
            asyncio.to_thread(execute, job, owner, host, t, flag, access), 30
        )
        status = "partial" if result["errors"] or result["warnings"] else "ok"
        return result
    except Blocked:
        status = "blocked"
        return JSONResponse(
            dict(trace=t.id, message="Only approved dashboard metrics are available."), 403
        )
    except Clarify as ex:
        status = "clarify"
        return JSONResponse(dict(trace=t.id, message=str(ex)), 422)
    except HTTPException as ex:
        status = "limited"
        return JSONResponse(dict(trace=t.id, message=ex.detail), ex.status_code)
    except Exception:
        return JSONResponse(
            dict(
                trace=t.id,
                message="Analysis unavailable. Your previous view is preserved. Please retry.",
            ),
            503,
        )
    finally:
        flag.set()
        watcher.cancel()
        await asyncio.to_thread(t.finish, status)


class Timing(BaseModel):
    trace: str = Field(pattern="^[a-f0-9]{32}$")
    first: float = Field(ge=0, le=120000)
    complete: float = Field(ge=0, le=120000)


@app.post("/api/timing")
def timing(v: Timing, request: Request):
    user = actor(request)
    with mon.db() as c:
        row = c.execute(
            "select ts,data from events where id=? and actor=? and complete is null",
            (v.trace, user[:16]),
        ).fetchone()
        if row and v.first <= v.complete:
            d = json.loads(row["data"])
            span = ["render", row["ts"] + d["ms"] / 1000, max(0, v.complete - d["ms"])]
            d["stages"].append(span)
            c.execute(
                "update events set first=?,complete=?,data=? where id=?",
                (v.first, v.complete, json.dumps(d), v.trace),
            )
            if os.getenv("LANGFUSE_SECRET_KEY"):
                threading.Thread(
                    target=mon.export, args=(v.trace, row["ts"], {"stages": [span]}), daemon=True
                ).start()
    return {}


if os.path.isdir("dist"):
    app.mount("/", StaticFiles(directory="dist", html=True))
