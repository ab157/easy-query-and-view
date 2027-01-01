import React, { useEffect, useState } from "react";
import { ArrowUp, Check, Database, Share2 } from "lucide-react";

export function Workspace({
  api,
  ws,
  go,
  section,
  p,
  update,
  session,
  names,
  saved,
}: any) {
  const [message, msg] = useState(""),
    [catalog, set] = useState<any>(),
    [metric, pick] = useState(p.metric),
    [refresh, bump] = useState(0),
    [layout, order] = useState(p.layout || []);
  const [working, busy] = useState(false);
  async function task(fn) {
    busy(true);
    msg("");
    try {
      await fn();
    } catch (e) {
      msg(e.message);
    } finally {
      busy(false);
    }
  }
  useEffect(() => {
    if (section === "Catalog")
      task(async () => set(await api("catalog/" + p.dataset)));
  }, [section, p.dataset]);
  const edits = ["analyst", "admin"].includes(ws?.roles?.[p.dataset]);
  const entry = catalog?.metrics.find((d) => d.metric === metric);
  const action = (fn) => (e) => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.currentTarget));
    task(() => fn(data));
  };
  const labels = {
    cards: "Key metrics",
    trend: "Trend and comparison",
    ranking: "Ranked bars",
    table: "Product table",
    split: "Regional split",
    insights: "Highlights",
  };
  return (
    <div className="settings">
      <h1>{section}</h1>
      {message && (
        <p role="status" className="warn">
          {message}
        </p>
      )}
      {working && <p>Working…</p>}
      {section === "Account" &&
        (!ws?.name ? (
          <form
            onSubmit={action(async (data) => {
              const res = await api("account", data);
              session(res.token);
            })}
          >
            <p>
              Register to keep your work and share versions with a team. A new
              organization starts with three synthetic datasets.
            </p>
            <select name="action" aria-label="Account action">
              <option value="login">Sign in</option>
              <option value="register">Create account</option>
            </select>
            <input
              name="name"
              required
              placeholder="Username"
              pattern="[a-z0-9_]{3,32}"
              autoComplete="username"
            />
            <input
              name="password"
              type="password"
              required
              minLength={12}
              placeholder="Password · 12 characters minimum"
            />
            <button disabled={working} className="primary">
              Continue
            </button>
          </form>
        ) : (
          <>
            <p>
              Signed in as {ws.name}. Your organization controls access to
              shared dashboards and catalog edits.
            </p>
            <div className="box">
              <h3>Switch organization</h3>
              {ws.orgs.map((x) => (
                <button
                  key={x}
                  className="insight"
                  onClick={() =>
                    task(async () => {
                      await api("switch/" + x, {});
                      location.reload();
                    })
                  }
                >
                  {x} {ws.org === x ? " · Active" : "↗"}
                </button>
              ))}
            </div>
            {ws.roles[p.dataset] === "admin" && (
              <>
                <h3>Manage access · {ws.sources[p.dataset]}</h3>
                <form
                  onSubmit={action(async (data) => {
                    await api("team/" + p.dataset, data);
                    await update();
                    msg("Access updated.");
                  })}
                >
                  <input
                    required
                    name="name"
                    placeholder="Registered username"
                  />
                  <select name="role">
                    {["viewer", "business", "analyst", "admin", "remove"].map(
                      (x) => (
                        <option key={x}>{x}</option>
                      ),
                    )}
                  </select>
                  <button className="primary">Update access</button>
                </form>
                {ws.team
                  .filter((x) => x.ds === p.dataset)
                  .map((x) => (
                    <p key={x.name}>
                      {x.name} · {x.role}
                    </p>
                  ))}
                <details>
                  <summary>Access history</summary>
                  {ws.activity.map((r, i) => (
                    <p key={i}>
                      {new Date(r.ts * 1000).toLocaleString()} · {r.actor} ·{" "}
                      {r.action}
                    </p>
                  ))}
                </details>
              </>
            )}
            <button
              className="btn mt-4"
              onClick={() =>
                task(async () => {
                  await api("logout", {});
                  session(null);
                })
              }
            >
              Sign out
            </button>
          </>
        ))}
      {section === "Catalog" && catalog && (
        <>
          <p>
            {ws?.sources[p.dataset]} · PostgreSQL · {catalog.profile} profile
          </p>
          <div className="box">
            <h3>{catalog.view}</h3>
            <p>
              Read-only connection verified · {catalog.links.length}{" "}
              relationships
            </p>
            <details>
              <summary>Approved columns and relationships</summary>
              {Object.entries(catalog.columns).map(([k, v]) => (
                <p key={k}>
                  {k} · {String(v)}
                </p>
              ))}
              {catalog.links.map((l, i) => (
                <p key={i}>
                  {l.source_table}.{l.source_key} → {l.target_table}.
                  {l.target_key}
                </p>
              ))}
            </details>
            {edits && (
              <button
                className="btn"
                onClick={() =>
                  task(async () => {
                    set(await api("catalog/" + p.dataset + "?refresh=true"));
                    msg("Metadata refreshed.");
                  })
                }
              >
                Test and refresh schema
              </button>
            )}
          </div>
          <h3>Metric definitions</h3>
          <select value={metric} onChange={(e) => pick(e.target.value)}>
            {catalog.metrics.map((d) => (
              <option value={d.metric} key={d.metric}>
                {d.name}
              </option>
            ))}
          </select>
          {entry && (
            <>
              <p>{entry.formula}</p>
              <button
                className="insight"
                onClick={() => go({ question: entry.example, base: null })}
              >
                {entry.example} ↗
              </button>
              {edits ? (
                <form
                  key={metric}
                  onSubmit={action(async (data) => {
                    await api("catalog/" + p.dataset, { metric, ...data });
                    set(await api("catalog/" + p.dataset));
                    msg("Catalog saved.");
                  })}
                >
                  <input
                    name="alias"
                    placeholder="Business synonym"
                    defaultValue={entry.alias}
                  />
                  <input
                    name="definition"
                    placeholder="Business description"
                    defaultValue={entry.definition}
                  />
                  <input
                    name="example"
                    placeholder="Reviewed example question"
                    defaultValue={entry.example}
                  />
                  <button className="primary">Save definition</button>
                </form>
              ) : (
                <p>
                  {entry.alias} {entry.definition}
                </p>
              )}
            </>
          )}
          {ws?.roles[p.dataset] === "admin" && (
            <button
              className="btn"
              onClick={() =>
                task(async () => {
                  const r = await api("index/" + p.dataset, {});
                  msg(r.indexed + " metrics indexed with Gemini.");
                })
              }
            >
              Index reviewed metrics
            </button>
          )}
          <p>
            Indexing sends the selected catalog to Gemini when enabled. Never
            include confidential data.
          </p>
        </>
      )}
      {section === "Layout" && (
        <>
          <p>
            Choose and order widgets. Each metric card counts toward the
            eight-widget maximum.
          </p>
          {[
            ...layout,
            ...Object.keys(labels).filter((x) => !layout.includes(x)),
          ].map((x, i) => (
            <div key={x} className="flex items-center gap-3">
              <button
                className="insight"
                onClick={() =>
                  order(
                    layout.includes(x)
                      ? layout.filter((y) => y !== x)
                      : [...layout, x],
                  )
                }
              >
                {layout.includes(x) ? "✓" : "＋"} {labels[x]}
              </button>
              {i > 0 && layout.includes(x) && (
                <button
                  title="Move up"
                  onClick={() => {
                    let a = layout.slice();
                    a.splice(i, 1);
                    a.splice(i - 1, 0, x);
                    order(a);
                  }}
                >
                  <ArrowUp size={15} />
                </button>
              )}
            </div>
          ))}
          <button
            disabled={!layout.length}
            className="primary mt-4"
            onClick={() => go({ base: { ...p, layout } })}
          >
            Apply layout
          </button>
        </>
      )}
      {section === "History" && (
        <>
          <p>Recent questions · private to this account and organization</p>
          {!ws?.history.length && <p>Ask a question to start your history.</p>}
          {ws?.history.map((v, i) => (
            <button
              key={i}
              className="insight"
              onClick={() => go({ base: v.plan })}
            >
              {v.question}
              <p>
                {names[v.plan.metric]} ·{" "}
                {new Date(v.ts * 1000).toLocaleString()}
              </p>
            </button>
          ))}
        </>
      )}
      {section === "Saved views" && (
        <>
          <h3>Shared with this organization</h3>
          {!ws?.shared.length && <p>No shared versions yet.</p>}
          {ws?.shared.map((v) => (
            <div key={v.id + v.version} className="flex items-center">
              <button
                className="insight"
                onClick={() =>
                  go({ shared: true, saved: v.id, version: v.version })
                }
              >
                {names[v.plan.metric]} · {v.author} · v{v.version}
              </button>
              {v.author === ws.name && (
                <button
                  className="btn"
                  onClick={() =>
                    task(async () => {
                      await api(
                        "share/" + v.id + "/" + v.version + "?remove=true",
                        {},
                      );
                      await update();
                    })
                  }
                >
                  Unshare
                </button>
              )}
            </div>
          ))}
          <h3>My versions</h3>
          {!saved.length && (
            <p>Save a dashboard to create your first version.</p>
          )}
          {saved.map((v) => (
            <div className="flex items-center" key={v.id + v.version}>
              <button
                className="insight"
                onClick={() => go({ saved: v.id, version: v.version })}
              >
                {names[v.plan.metric]} · {v.plan.months} months ·{" "}
                {v.plan.region || "All regions"} · v{v.version}
              </button>
              {ws?.name && (
                <button
                  title="Share with this workspace"
                  className="btn"
                  onClick={() =>
                    task(async () => {
                      await api("share/" + v.id + "/" + v.version, {});
                      await update();
                      msg("Shared with workspace members.");
                    })
                  }
                >
                  <Share2 size={14} />
                  Share
                </button>
              )}
            </div>
          ))}
        </>
      )}
    </div>
  );
}
