"""No provider network calls. PostgreSQL integration and mocked inference contracts."""

import os, json, threading
from unittest.mock import Mock
import httpx, pytest
import app, planner, monitor, knowledge, providers
from fastapi.testclient import TestClient
from engine import Plan, run


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    for k in (
        "QC_DEMO",
        "GROQ_API_KEY",
        "GEMINI_API_KEY",
        "QC_PROVIDERS",
        "LANGFUSE_SECRET_KEY",
        "QC_LOCAL_FALLBACK",
        "QC_EMBEDDINGS",
        "SMTP_HOST",
        "USE_PGVECTOR",
    ):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(monitor, "STATE", str(tmp_path / "test.sqlite"))
    providers.pause.clear()
    app.cache.clear()
    monitor.init()
    app.accounts.init()


def register(name):
    client = TestClient(app.app)
    r = client.post(
        "/api/account", json=dict(action="register", name=name, password="long synthetic test only")
    )
    assert r.status_code == 200
    client.headers["Authorization"] = "Bearer " + r.json()["token"]
    return client


def test_workspace_grants():
    admin = register("owner")
    viewer = register("guest")
    assert (
        admin.post("/api/team/sales", json={"name": "guest", "role": "viewer"}).status_code == 200
    )
    assert (
        admin.post("/api/dashboard", json={"question": "sales by region", "save": True}).status_code
        == 200
    )
    s = admin.get("/api/saved").json()[0]
    assert viewer.post("/api/switch/owner").status_code == 200
    assert viewer.get("/api/workspace").json()["history"] == []
    assert viewer.get("/api/catalog/sales").status_code == 403
    assert viewer.post("/api/dashboard", json={"question": "sales"}).status_code == 403
    b = {"saved": s["id"], "version": 1, "shared": True}
    assert viewer.post("/api/dashboard", json=b).status_code == 403
    assert admin.post("/api/share/" + s["id"] + "/1").status_code == 200
    assert viewer.post("/api/dashboard", json=b).json()["plan"] == s["plan"]
    assert viewer.post("/api/dashboard", json=dict(b, save=True)).status_code == 403
    admin.post("/api/team/sales", json={"name": "guest", "role": "business"})
    assert viewer.post("/api/dashboard", json=dict(question="MRR by plan")).status_code == 403
    assert viewer.post("/api/catalog/sales", json=dict(metric="profit")).status_code == 403
    admin.post("/api/team/sales", json={"name": "guest", "role": "analyst"})
    assert (
        viewer.post("/api/catalog/sales", json=dict(metric="profit", alias="surplus")).status_code
        == 200
    )
    assert (
        viewer.post("/api/dashboard", json={"question": "show surplus"}).json()["plan"]["metric"]
        == "profit"
    )
    assert (
        viewer.post("/api/team/sales", json={"name": "owner", "role": "remove"}).status_code == 403
    )
    admin.post("/api/team/sales", json={"name": "guest", "role": "remove"})
    assert viewer.post("/api/dashboard", json=b).status_code == 403
    assert viewer.get("/api/workspace").json()["history"] == []
    assert viewer.post("/api/switch/guest").status_code == 200
    assert viewer.post("/api/dashboard", json=b).status_code == 403
    assert viewer.get("/api/catalog/sales").json()["metrics"][0]["alias"] == ""


def test_private_login(monkeypatch):
    monkeypatch.setenv("QC_DEMO", "0")
    assert TestClient(app.app).post("/api/session").status_code == 401
    c = register("taylor")
    assert (
        c.post("/api/dashboard", json={"question": "revenue December 2026"}).json()["plan"][
            "months"
        ]
        == 1
    )
    c.post("/api/logout")
    assert c.get("/api/workspace").status_code == 401
    assert (
        c.post(
            "/api/account", json=dict(name="taylor", password="wrong password try", action="login")
        ).status_code
        == 401
    )
    token = c.post(
        "/api/account",
        json=dict(name="taylor", password="long synthetic test only", action="login"),
    ).json()["token"]
    c.headers["Authorization"] = "Bearer " + token
    assert c.get("/api/workspace").json()["history"][0]["plan"]["months"] == 1


def test_december_and_layout():
    p = planner.plan("Show December 2026 revenue", {}, monitor.Trace())
    d = run(p, monitor.Trace())
    assert (
        d["current"]["orders"] > d["previous"]["orders"]
        and d["current"]["revenue"] < d["previous"]["revenue"]
    )
    assert (
        d["current"]["discount"] > d["previous"]["discount"]
        and d["current"]["aov"] < d["previous"]["aov"]
    )
    assert not d["warnings"]
    p = planner.plan("remove the table", p.model_dump(), monitor.Trace())
    assert "table" not in p.layout and p.months == 1
    p = planner.plan("show profit margin for Q2 2025", {}, monitor.Trace())
    assert p.metric == "margin" and p.months == 3 and p.end == 17
    assert not run(p, monitor.Trace())["warnings"]


@pytest.mark.parametrize("ds", ["sales", "saas", "inventory"])
def test_discovery(ds):
    result = knowledge.discover(ds)
    assert result["links"] and "email" not in str(result)


def response(provider, fields):
    content = json.dumps(fields)
    data = (
        {
            "usageMetadata": {"promptTokenCount": 10, "totalTokenCount": 20},
            "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": content}]}}],
        }
        if provider == "gemini"
        else {
            "usage": {"prompt_tokens": 10, "completion_tokens": 10},
            "choices": [{"finish_reason": "stop", "message": {"content": content}}],
        }
    )
    return httpx.Response(200, json=data)


def setup(monkeypatch, values):
    monkeypatch.setenv("QC_PROVIDERS", "gemini,groq")
    monkeypatch.setenv("GEMINI_API_KEY", "fakekey")
    monkeypatch.setenv("GROQ_API_KEY", "fakekey")
    stub = Mock(side_effect=values)
    monkeypatch.setattr(providers.httpx, "post", stub)
    return stub


@pytest.mark.parametrize("name", ["gemini", "groq"])
def test_primary(monkeypatch, name):
    fields = dict(action="display", **Plan(metric="orders").model_dump())
    stub = setup(monkeypatch, [response(name, fields)])
    monkeypatch.setenv("QC_PROVIDERS", name)
    t = monitor.Trace()
    assert planner.plan("Orders", {}, t, allowed=["sales"]).metric == "orders"
    assert t.route == name and t.tokens == 10 and t.output == 10
    assert "mrr" not in json.dumps(stub.call_args.kwargs["json"])
    assert "fakekey" not in json.dumps(stub.call_args.kwargs["json"])


def test_fallback(monkeypatch):
    fields = dict(action="display", **Plan().model_dump())
    stub = setup(
        monkeypatch, [httpx.Response(429), response("groq", fields), httpx.ReadTimeout("test")]
    )
    t = monitor.Trace()
    planner.plan("sales", {}, t)
    assert t.route == "groq"
    t = monitor.Trace()
    planner.plan("sales", {}, t)
    assert t.route == "local_fallback" and stub.call_count == 3


def test_refusal(monkeypatch):
    stub = setup(
        monkeypatch, [httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}})]
    )
    with pytest.raises(planner.Blocked):
        planner.plan("revenue", {}, monitor.Trace())
    assert stub.call_count == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("sql", "not allowed"),
        ("metric", "unknown"),
        ("limit", 150),
        ("layout", []),
        ("action", "clarify"),
    ],
)
def test_invalid(monkeypatch, field, value):
    fields = dict(action="display", **Plan().model_dump())
    fields[field] = value
    stub = setup(monkeypatch, [response("gemini", fields)])
    with pytest.raises(planner.Clarify):
        planner.plan("orders", {}, monitor.Trace())
    assert stub.call_count == 1


def test_hybrid(monkeypatch):
    monkeypatch.setenv("QC_EMBEDDINGS", "gemini")
    sample = httpx.Response(200, json={"embedding": {"values": [1.0] * 768}})
    stub = setup(monkeypatch, [sample] * 4)
    t = monitor.Trace()
    assert knowledge.index_documents("org", "saas", t) == 3
    assert knowledge.index_documents("org", "saas", t) == 3
    docs = knowledge.glossary("org", ["saas"])
    assert knowledge.rank("mrr", docs, {}, t, "org", True)[0]["metric"] == "mrr"
    assert t.route == "hybrid" and stub.call_count == 4


def test_no_data_sent_on_filter_or_sensitive_request(monkeypatch):
    stub = setup(monkeypatch, [])
    c = register("alice")
    assert c.post("/api/dashboard", json={"base": Plan().model_dump()}).status_code == 200
    assert (
        c.post("/api/dashboard", json={"question": "sales for a@example.test"}).status_code == 403
    )
    assert not stub.called
