"""Synthetic demo and durable organization memberships. No access grants come from a model."""

import hashlib, secrets, time, json, os, hmac
from typing import Literal
from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel, Field
import monitor as m
from engine import DATA, METRICS, Plan
import knowledge as kb
import providers as ai

router = APIRouter(prefix="/api")
SOURCES = {"sales": "ShopSphere", "saas": "CloudMetrics", "inventory": "StockFlow"}
ROLES = ["viewer", "business", "analyst", "admin"]


def init():
    kb.init()
    with m.db() as c:
        c.executescript(
            """
    create table if not exists users(name text primary key,salt blob,verifier blob);
    create table if not exists login(token text primary key, name text, org text);
    create table if not exists members(org text, name text, ds text, role text,primary key(org,name,ds));
    create table if not exists chat(owner text,ds text,question text,data text,ts real);
    create table if not exists audit(org text,actor text,action text,ds text,ts real);
    create table if not exists shared(org text, id text,version integer,ds text,data text,by_user text,primary key(org,id,version));
    """
        )
    with m.db() as c:
        c.execute("delete from login where token not in (select owner from sessions)")
        c.execute("delete from chat where ts<?", (time.time() - 30 * 86400,))
        c.execute("delete from audit where ts<?", (time.time() - 90 * 86400,))


def hash_id(s):
    return hashlib.sha256(s.encode()).hexdigest()


def note(c, org, user, action, ds=""):
    c.execute("insert into audit values(?,?,?,?,?)", (org, user, action, ds, time.time()))


def issue(user="", org=""):
    token = secrets.token_hex(32)
    ident = hash_id("Bearer " + token)
    with m.db() as c:
        c.execute(
            "insert into sessions values(?,?)",
            (ident, time.time() + (86400 if user else 30 * 86400)),
        )
        if user:
            c.execute("insert into login values(?,?,?)", (ident, user, org))
    return dict(token=token)


class Access:
    def __init__(self, req):
        import re

        hdr = req.headers.get("authorization", "")
        if not re.fullmatch("Bearer [0-9a-f]{64}", hdr):
            raise HTTPException(401, "Session required")
        self.id = hash_id(hdr)
        with m.db() as c:
            row = c.execute(
                "select name,org from sessions left join login on token=owner where owner=? and expires>?",
                (self.id, time.time()),
            ).fetchone()
            if not row:
                raise HTTPException(401, "Session expired")
            self.name, self.org = row
            if self.name:
                self.roles = dict(
                    c.execute(
                        "select ds,role from members where name=? and org=?", (self.name, self.org)
                    ).fetchall()
                )
                self.orgs = [
                    r[0]
                    for r in c.execute(
                        "select distinct org from members where name=?", (self.name,)
                    )
                ]
                self.owner = hash_id(self.org + ":" + self.name)
            else:
                if os.getenv("QC_DEMO", "1") != "1":
                    raise HTTPException(401, "Sign in required")
                self.orgs = []
                self.roles = dict.fromkeys(DATA, "business")
                self.owner = self.id
        self.allowed = [d for d in DATA if d in self.roles and self.roles[d] != "viewer"]

    def require(self, ds, minimum="business"):
        if ds not in self.roles or ROLES.index(self.roles[ds]) < ROLES.index(minimum):
            raise HTTPException(403, "Workspace permission required")

    def history(self):
        with m.db() as c:
            return [
                dict(question=r["question"], plan=json.loads(r["data"]), ts=r["ts"])
                for r in c.execute(
                    "select * from chat where owner=? order by ts desc limit 30", (self.owner,)
                )
                if r["ds"] in self.allowed
            ]

    def record(self, q, p):
        with m.db() as c:
            c.execute(
                "insert into chat values(?,?,?,?,?)",
                (self.owner, p.dataset, q, p.model_dump_json(), time.time()),
            )
            c.execute(
                "delete from chat where owner=? and rowid not in (select rowid from chat where owner=? order by ts desc limit 50)",
                (self.owner, self.owner),
            )
            if self.name:
                note(c, self.org, self.name, "question", p.dataset)


class Credentials(BaseModel):
    action: Literal["login", "register"]
    name: str = Field(pattern="^[a-z0-9_]{3,32}$")
    password: str = Field(min_length=12, max_length=128)


def derive(p, salt):
    return hashlib.scrypt(p.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64 * 1024**2, dklen=32)


@router.post("/account")
def account(req: Request, body: Credentials):
    host = req.client.host if req.client else "local"
    if not m.quota("auth-" + hash_id(host + body.name)):
        raise HTTPException(429, "Too many sign-in attempts")
    with m.db() as c:
        row = c.execute("select * from users where name=?", (body.name,)).fetchone()
        if body.action == "register":
            salt = secrets.token_bytes(16)
            if (
                row
                or not c.execute(
                    "insert or ignore into users values(?,?,?)",
                    (body.name, salt, derive(body.password, salt)),
                ).rowcount
            ):
                raise HTTPException(409, "Choose another username")
            c.executemany(
                "insert into members values(?,?,?,'admin')",
                [(body.name, body.name, d) for d in DATA],
            )
            note(c, body.name, body.name, "register")
        else:
            digest = derive(body.password, row["salt"] if row else bytes(16))
            if not row or not hmac.compare_digest(digest, row["verifier"]):
                raise HTTPException(401, "Invalid credentials")
            note(c, body.name, body.name, "login")
    return issue(body.name, body.name)


@router.post("/logout")
def logout(req: Request):
    token = hash_id(req.headers.get("authorization", ""))
    with m.db() as c:
        c.execute("delete from sessions where owner=?", (token,))
        c.execute("delete from login where token=?", (token,))
    return {}


@router.get("/workspace")
def workspace(req: Request):
    a = Access(req)
    with m.db() as c:
        shared = [
            dict(id=r["id"], version=r["version"], plan=json.loads(r["data"]), author=r["by_user"])
            for r in c.execute(
                "select * from shared where org=? order by rowid desc limit 50", (a.org,)
            )
            if r["ds"] in a.roles
        ]
        team = [
            dict(r)
            for r in c.execute("select name,ds,role from members where org=?", (a.org,))
            if a.roles.get(r["ds"]) == "admin"
        ]
        activity = [
            dict(r)
            for r in c.execute(
                "select * from audit where org=? order by ts desc limit 30", (a.org,)
            )
            if a.roles.get(r["ds"]) == "admin" or (not r["ds"] and a.org == a.name)
        ]
    return dict(
        name=a.name,
        org=a.org,
        orgs=a.orgs,
        roles=a.roles,
        allowed=a.allowed,
        history=a.history(),
        shared=shared,
        team=team,
        activity=activity,
        providers=ai.active(),
        sources=SOURCES,
    )


@router.post("/switch/{org}")
def switch(org: str, req: Request):
    a = Access(req)
    if org not in a.orgs:
        raise HTTPException(403)
    with m.db() as c:
        c.execute("update login set org=? where token=?", (org, a.id))
    return {}


class Grant(BaseModel):
    name: str = Field(pattern="^[a-z0-9_]{3,32}$")
    role: Literal["admin", "analyst", "business", "viewer", "remove"]


@router.post("/team/{ds}")
def grant(req: Request, ds: str, g: Grant):
    a = Access(req)
    a.require(ds, "admin")
    with m.db() as c:
        if (
            g.name in (a.org, a.name)
            or not c.execute("select 1 from users where name=?", (g.name,)).fetchone()
        ):
            raise HTTPException(400, "Select another registered user")
        if g.role == "remove":
            c.execute("delete from members where org=? and name=? and ds=?", (a.org, g.name, ds))
        else:
            c.execute("insert or replace into members values(?,?,?,?)", (a.org, g.name, ds, g.role))
        note(c, a.org, a.name, "grant " + g.role + " " + g.name, ds)
    return {}


@router.post("/share/{bid}/{version}")
def share(req: Request, bid: str, version: int, remove: bool = False):
    a = Access(req)
    if not a.name:
        raise HTTPException(403, "Sign in to share")
    with m.db() as c:
        row = c.execute(
            "select data from boards where id=? and owner=? and version=?", (bid, a.owner, version)
        ).fetchone()
        if not row:
            raise HTTPException(404)
        p = Plan.model_validate_json(row[0])
        a.require(p.dataset)
        if remove:
            c.execute(
                "delete from shared where org=? and id=? and version=?", (a.org, bid, version)
            )
        else:
            c.execute(
                "insert or replace into shared values(?,?,?,?,?,?)",
                (a.org, bid, version, p.dataset, row[0], a.name),
            )
        note(c, a.org, a.name, "unshare" if remove else "share", p.dataset)
    return {}


@router.get("/catalog/{ds}")
def catalog(req: Request, ds: str, refresh: bool = False):
    a = Access(req)
    a.require(ds, "analyst" if refresh else "business")
    try:
        info = kb.snapshot(a.org or "demo", ds, refresh)
    except Exception:
        raise HTTPException(503, "Connection or view contract failed") from None
    return dict(
        **info,
        metrics=kb.glossary(a.org, [ds]),
        profile="dedicated" if os.getenv("QC_" + ds.upper() + "_DSN") else "default",
    )


class Entry(BaseModel):
    metric: str
    alias: str = Field("", pattern="^[a-zA-Z0-9 ]{0,40}$")
    definition: str = Field("", max_length=160)
    example: str = Field("", max_length=140)


@router.post("/catalog/{ds}")
def update(req: Request, ds: str, e: Entry):
    a = Access(req)
    a.require(ds, "analyst")
    if e.metric not in METRICS[ds] or not ai.safe(e.definition + " " + e.example + " " + e.alias):
        raise HTTPException(422, "Invalid catalog entry")
    with m.db() as c:
        c.execute(
            "insert or replace into glossary values(?,?,?,?,?,?)",
            (a.org, ds, e.metric, e.alias.strip(), e.definition, e.example),
        )
        note(c, a.org, a.name, "review " + e.metric, ds)
    return {}


@router.post("/index/{ds}")
def build(req: Request, ds: str):
    a = Access(req)
    a.require(ds, "admin")
    if os.getenv("QC_EMBEDDINGS") != "gemini":
        raise HTTPException(409, "Enable Gemini embeddings on the server first.")
    t = m.Trace(a.owner)
    try:
        return {"indexed": kb.index_documents(a.org, ds, t)}
    except (ai.Unavailable, ai.Invalid):
        raise HTTPException(503, "Index paused. Retry to resume.") from None
    finally:
        t.finish("index")
