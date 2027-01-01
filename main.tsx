import React, { useState as state, useRef, useEffect } from "react";
import { createRoot } from "react-dom/client";
import * as echarts from "echarts";
import {
  Layers,
  LayoutGrid,
  Bookmark,
  Database,
  CodeXml,
  Activity,
  ShoppingBag,
  Boxes,
  ChartNoAxesCombined,
  ArrowUpRight,
  ArrowDownRight,
  ArrowRight,
  RefreshCw,
  ChevronRight,
  Download,
  CalendarDays,
  MapPin,
  SlidersHorizontal,
  X,
  Sparkles,
  CircleHelp,
  ShieldCheck,
  FlaskConical,
  Menu,
  ChevronDown,
  Check,
  RotateCcw,
} from "lucide-react";
import "./style.css";
import { Workspace } from "./Workspace";
import { History, BookOpen, UserRound, PanelsTopLeft } from "lucide-react";
const names = {
  discount: "Discounts",
  profit: "Operating profit",
  cost: "Operating cost",
  returns: "Returned orders",
  margin: "Profit margin",
  aov: "Average order value",
  revenue: "Net revenue",
  orders: "Orders",
  units: "Units sold",
  mrr: "Monthly recurring revenue",
  subscribers: "Subscribers",
  churn: "Churned accounts",
  stock: "Stock on hand",
  received: "Units received",
  shipped: "Units shipped",
};
const sets = {
  sales: ["Sales", "revenue", ShoppingBag],
  saas: ["Subscriptions", "mrr", ChartNoAxesCombined],
  inventory: ["Inventory", "stock", Boxes],
};
const color = ["#087e71", "#7166d9", "#df8752", "#488dc5", "#a8bfb3"];
const month = (n) =>
  new Date(2024, n, 1).toLocaleDateString("en-US", { month: "short" });
const fmt = (n, k, compact = false) =>
  n == null
    ? "—"
    : k === "margin"
      ? (n / 100).toFixed(1) + "%"
      : new Intl.NumberFormat("en-US", {
          notation: compact ? "compact" : "standard",
          maximumFractionDigits: compact ? 1 : 0,
          ...(["revenue", "mrr", "discount", "profit", "cost", "aov"].includes(
            k,
          )
            ? { style: "currency", currency: "USD" }
            : {}),
        }).format(
          ["revenue", "mrr", "discount", "profit", "cost", "aov"].includes(k)
            ? n / 100
            : n,
        );
const blank = (dataset = "sales") => ({
  dataset,
  metric: sets[dataset][1],
  months: 12,
  end: 35,
  layout: ["cards", "trend", "ranking", "table", "split", "insights"],
  limit: 5,
  segment: "",
  campaign: "",
  region: "",
  category: "",
  focus: "month",
});
let session = localStorage.getItem("qc-token");
async function api(path, body = null, signal = null, admin = "") {
  if (!session && path !== "account") {
    session = (await (await fetch("/api/session", { method: "POST" })).json())
      .token;
    localStorage.setItem("qc-token", session);
  }
  const r = await fetch("/api/" + path, {
    method: body ? "POST" : "GET",
    headers: {
      Authorization: "Bearer " + session,
      "Content-Type": "application/json",
      "X-Admin": admin,
    },
    body: body ? JSON.stringify(body) : undefined,
    signal,
  });
  if (r.status === 401 && path !== "account") {
    localStorage.removeItem("qc-token");
    session = null;
    throw Error("Session expired. Retry to start a fresh workspace.");
  }
  const d = await r.json();
  if (!r.ok)
    throw Error(
      d.message || d.detail || "Access unavailable. Check your session.",
    );
  return d;
}
function Chart({ option, click = null, height = 230 }) {
  const ref = useRef(null);
  useEffect(() => {
    const c = echarts.init(ref.current, null, { renderer: "svg" });
    c.setOption({
      animation: false,
      textStyle: { fontFamily: "inherit" },
      ...option,
    });
    if (click) c.on("click", (e) => click(e.name));
    const obs = new ResizeObserver(() => c.resize());
    obs.observe(ref.current);
    return () => {
      obs.disconnect();
      c.dispose();
    };
  }, [option]);
  return <div ref={ref} style={{ width: "100%", height }} />;
}
const axes = {
  axisTick: { show: false },
  axisLine: { show: false },
  axisLabel: { color: "#74818e", fontSize: 11, margin: 14 },
};
function line(data, prior, k, i = 0, tiny = false) {
  const c = color[i],
    values = data.map((r) => r[k]);
  if (data.length === 1) {
    const list = [...(prior?.slice(-1) || []), data[0]];
    return {
      grid: tiny
        ? { left: 2, top: 2, bottom: 0, right: 2 }
        : { left: 67, right: 15, top: 27, bottom: 35 },
      xAxis: {
        ...axes,
        type: "category",
        show: !tiny,
        data: list.map(
          (x) => month(x.label) + " " + (2024 + Math.floor(x.label / 12)),
        ),
      },
      yAxis: {
        ...axes,
        show: !tiny,
        type: "value",
        axisLabel: { ...axes.axisLabel, formatter: (n) => fmt(n, k, true) },
      },
      series: [
        {
          type: "bar",
          barWidth: "46%",
          label: {
            show: !tiny,
            position: "top",
            formatter: (e) => fmt(e.value, k),
          },
          data: list.map((x, j) => ({
            value: x[k],
            itemStyle: {
              borderRadius: [5, 5, 0, 0],
              color: j === list.length - 1 ? c : "#acb9c5",
            },
          })),
        },
      ],
    };
  }
  return {
    grid: tiny
      ? { left: 1, right: 1, top: 5, bottom: 2 }
      : { left: 62, right: 18, top: 16, bottom: 33 },
    tooltip: tiny
      ? undefined
      : {
          trigger: "axis",
          renderMode: "richText",
          valueFormatter: (v) => fmt(v, k),
        },
    xAxis: {
      ...axes,
      show: !tiny,
      type: "category",
      boundaryGap: false,
      data: data.map((r) => month(r.label)),
    },
    yAxis: {
      ...axes,
      show: !tiny,
      scale: true,
      splitNumber: 4,
      splitLine: { lineStyle: { color: "#e7ecee", type: "dashed" } },
      axisLabel: { ...axes.axisLabel, formatter: (v) => fmt(v, k, true) },
    },
    series: [
      {
        name: "Current period",
        type: "line",
        smooth: 0.27,
        data: values,
        symbolSize: values.length === 1 ? 9 : 5,
        showSymbol: values.length === 1,
        lineStyle: { width: tiny ? 2 : 2.8 },
        color: c,
        areaStyle: {
          color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: c + "44" },
            { offset: 1, color: c + "01" },
          ]),
        },
      },
      ...(!tiny && prior?.length
        ? [
            {
              type: "line",
              name: "Previous period",
              data: prior.map((r) => r[k]),
              smooth: 0.27,
              showSymbol: false,
              color: "#acb9c5",
              lineStyle: { type: "dashed", width: 2 },
            },
          ]
        : []),
    ],
  };
}
function Ops() {
  const [d, set] = state<any>(),
    [token, key] = state(""),
    [error, msg] = state("");
  function load() {
    api("ops", null, null, token)
      .then((x) => {
        set(x);
        msg("");
      })
      .catch((e) => msg(e.message));
  }
  return (
    <section>
      <h1>Operations</h1>
      <p>Last hour · Private telemetry</p>
      <div className="flex gap-2 my-4">
        <input
          type="password"
          placeholder="Administrator token"
          value={token}
          onChange={(e) => key(e.target.value)}
        />
        <button className="primary" onClick={load}>
          Inspect
        </button>
      </div>
      {error}
      {d && (
        <>
          <div className="grid grid-cols-2 gap-2">
            {[
              ["Requests", d.total],
              ["Browser p95", d.p95.toFixed(0) + " ms"],
              ["Monthly spend", "$" + d.spent.toFixed(3)],
              ["Active alerts", d.alerts.length],
            ].map(([k, v]) => (
              <div className="box" key={k}>
                {k}
                <h2>{v}</h2>
              </div>
            ))}
          </div>
          {d.alerts.map((a) => (
            <p className="warn" key={a.name}>
              {a.name} · {a.sent ? "Sent" : "Pending email"}
            </p>
          ))}
          <h3>Server latency · ms</h3>
          <Chart
            height={150}
            option={{
              grid: { left: 45, right: 10, bottom: 25, top: 10 },
              xAxis: { type: "category", show: false },
              yAxis: { ...axes, type: "value" },
              series: [
                {
                  type: "bar",
                  color: color[0],
                  data: d.rows.map((r) => r.ms).reverse(),
                },
              ],
            }}
          />
          <h3>Recent traces</h3>
          {d.rows.map((r) => (
            <details key={r.id}>
              <summary>
                {r.id.slice(0, 8)} · {r.status} · {r.ms} ms ·{" "}
                {r.cache ? "cached" : r.model}
              </summary>
              <p>
                {r.route} · {r.reason} · {r.rows} rows · {r.repairs} repairs ·{" "}
                {r.inputTokens + r.outputTokens} tokens · ${r.cost}
              </p>
              {r.stages.map(([n, _, ms], i) => (
                <div className="flex justify-between" key={i}>
                  {n}
                  <span>{ms.toFixed(1)} ms</span>
                </div>
              ))}
            </details>
          ))}
        </>
      )}
    </section>
  );
}
const examples = [
  "Show sales by region for the last six months",
  "Compare electronics revenue by product",
  "Show orders in the West for 3 months",
  "Show MRR by plan",
  "Show stock by category",
];
function App() {
  const [ws, setWorkspace] = state<any>(null);
  async function update() {
    const x = await api("workspace");
    setWorkspace(x);
    return x;
  }
  function changeSession(token) {
    if (token) localStorage.setItem("qc-token", token);
    else localStorage.removeItem("qc-token");
    location.reload();
  }
  const [d, set] = state<any>(),
    [q, ask] = state(""),
    [panel, open] = state(""),
    [busy, loading] = state(false),
    [err, error] = state(""),
    [saved, store] = state([]),
    [menu, toggle] = state(false),
    [notice, note] = state(""),
    [history, remember] = state<any[]>([]);
  const seq = useRef(0),
    controller = useRef<AbortController>(null);
  let p = d?.plan || blank(),
    k = p.metric,
    w = d?.widgets || {},
    rows = w.month || [],
    cats =
      p.dataset === "saas"
        ? ["Starter", "Team", "Scale"]
        : ["Electronics", "Home", "Apparel", "Outdoors", "Accessories"];
  const breakdown =
    p.focus === "region"
      ? "region"
      : p.focus === "product"
        ? "product"
        : "category";
  const ranked = (dim) => [...(w[dim] || [])].sort((a, b) => b[k] - a[k]);
  async function go(options: any = {}, undo = false) {
    const start = performance.now(),
      id = ++seq.current;
    controller.current?.abort();
    const ctrl = (controller.current = new AbortController());
    loading(true);
    error("");
    note("");
    open("");
    toggle(false);
    try {
      const x = await api("dashboard", { base: p, ...options }, ctrl.signal);
      if (id !== seq.current) return;
      if (!undo && d && JSON.stringify(d.plan) !== JSON.stringify(x.plan))
        remember((a) => [...a.slice(-9), d.plan]);
      set(x);
      if (options.question) {
        ask("");
        update().catch(() => {});
        if (x.route === "local_fallback")
          note("Provider unavailable. This answer used local rules.");
      }
      if (options.save) note("View saved to this browser.");
      loading(false);
      requestAnimationFrame(() =>
        requestAnimationFrame(() => {
          if (seq.current !== id) return;
          const first = performance.now() - start;
          requestAnimationFrame(() => {
            if (seq.current === id) {
              const complete = performance.now() - start;
              (window as any).qcTiming = { first, complete, trace: x.trace };
              api("timing", { trace: x.trace, first, complete }).catch(
                () => {},
              );
            }
          });
        }),
      );
    } catch (e) {
      if (seq.current === id) {
        loading(false);
        error(e.message);
      }
    }
  }
  useEffect(() => {
    update()
      .then((x) => {
        if (x.allowed.length)
          go({ base: x.history[0]?.plan || blank(x.allowed[0]) });
        else if (x.shared.length)
          go({
            shared: true,
            saved: x.shared[0].id,
            version: x.shared[0].version,
          });
        else open("Saved views");
      })
      .catch(() => open("Account"));
  }, []);
  function filter(v) {
    if (d?.shared) return;
    go({ base: { ...p, ...v } });
  }
  function select(dim) {
    return (
      <button className="icon" title="Inspect query" onClick={() => open(dim)}>
        <CodeXml size={17} />
      </button>
    );
  }
  function retry(dim) {
    return d.errors[dim] ? (
      <div className="warn">
        {d.errors[dim]}
        <button onClick={() => go({ refresh: true })}>Retry all</button>
      </div>
    ) : !w[dim]?.length ? (
      <p className="my-8">No data for these filters.</p>
    ) : null;
  }
  function csv() {
    const text = [
      "dimension,label," + Object.keys(d.current || {}).join(","),
      ...Object.entries(w).flatMap(([dim, list]: any) =>
        list.map((r) => [dim, ...Object.values(r)].join(",")),
      ),
    ].join("\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type: "text/csv" }));
    a.download = "querycanvas.csv";
    a.click();
    URL.revokeObjectURL(a.href);
  }
  const keys = Array.from(new Set([k, ...Object.keys(d?.current || {})])).slice(
    0,
    3,
  );
  const layout = p.layout || blank().layout;
  const box = (key, wide = false) => ({
    display: layout.includes(key) ? "block" : "none",
    order: layout.indexOf(key),
    gridColumn: wide ? "1/-1" : undefined,
  });
  const top = ranked(breakdown).slice(0, p.limit || 5),
    part = ranked("region"),
    catTitle = p.dataset === "saas" ? "plan" : "category";
  const nav = (name, I, fn, active = false) => (
    <button key={name} className={"nav " + (active ? "on" : "")} onClick={fn}>
      <I size={17} />
      {name}
    </button>
  );
  return (
    <div>
      <aside className={menu ? "mobile" : ""}>
        <div className="brand">
          <span>
            <Layers size={21} />
          </span>
          QueryCanvas
        </div>
        <small>Workspace</small>
        {nav(
          "Overview",
          LayoutGrid,
          () => {
            open("");
            toggle(false);
          },
          !panel,
        )}
        {nav("Saved views", Bookmark, async () => {
          open("Saved views");
          await update();
          store(await api("saved"));
        })}
        {nav("Query inspector", CodeXml, () => open("month"))}
        {nav("History", History, () => {
          update();
          open("History");
        })}
        {!d?.shared && nav("Layout", PanelsTopLeft, () => open("Layout"))}
        {!d?.shared && nav("Catalog", BookOpen, () => open("Catalog"))}
        <small>Datasets</small>
        {Object.entries(sets)
          .filter(([key]) => ws?.allowed?.includes(key))
          .map(([key, [label, _, I]]) =>
            nav(label, I, () => go({ base: blank(key) }), key === p.dataset),
          )}
        <div className="grow" />
        {nav(ws?.name || "Account", UserRound, () => {
          update().catch(() => {});
          open("Account");
        })}
        {nav("Operations", Activity, () => open("Operations"))}
        {nav("Demo guide", CircleHelp, () => open("Demo guide"))}
        <div className="foot">
          <span>QC</span>
          <div>
            {ws?.org || "Demo workspace"}
            <p className="flex gap-2 items-center">
              <i />
              Synthetic data
            </p>
          </div>
        </div>
      </aside>
      <main>
        <header>
          <button className="icon hamburger" onClick={() => toggle(!menu)}>
            <Menu />
          </button>
          <span className="crumb">
            Workspace <ChevronRight size={14} />
          </span>
          Overview
          <div className="grow" />
          <button
            className="icon"
            title="Undo"
            disabled={!history.length}
            onClick={() => {
              go({ base: history.at(-1) }, true);
              remember(history.slice(0, -1));
            }}
          >
            <RotateCcw size={16} />
          </button>
          <button
            className="icon"
            disabled={d?.shared}
            title="Refresh dashboard"
            onClick={() => go({ refresh: true })}
          >
            <RefreshCw size={16} className={busy ? "animate-spin" : ""} />
          </button>
          <button
            className="btn"
            disabled={!d || d.shared}
            onClick={() => go({ save: true })}
          >
            <Bookmark size={15} />
            Save view
          </button>
          <button className="btn" disabled={!d} onClick={csv}>
            <Download size={15} />
            CSV
          </button>
        </header>
        <article>
          <div className="flex justify-between flex-wrap gap-3 items-center mb-5">
            <div>
              <h1>{sets[p.dataset][0]} overview</h1>
              <p className="flex items-center gap-1.5 mt-1">
                <Database size={13} />{" "}
                {p.dataset === "sales" ? "E-commerce" : sets[p.dataset][0]} ·{" "}
                {month(p.end - p.months + 1)}{" "}
                {2024 + Math.floor((p.end - p.months + 1) / 12)} –{" "}
                {month(p.end)} {2024 + Math.floor(p.end / 12)}
              </p>
            </div>
            <div
              className="flex gap-2 flex-wrap"
              style={{ pointerEvents: d?.shared ? "none" : "auto" }}
            >
              {[
                [
                  "months",
                  CalendarDays,
                  [1, 3, 6, 12].filter((n) => n <= p.end + 1),
                  "",
                ],
                [
                  "region",
                  MapPin,
                  ["", "North", "South", "East", "West"],
                  "All regions",
                ],
                [
                  "category",
                  SlidersHorizontal,
                  ["", ...cats],
                  p.dataset === "saas" ? "All plans" : "All categories",
                ],
              ].map(([key, I, opts, label]: any) => (
                <label className="btn" key={key}>
                  <I size={14} />
                  <select
                    disabled={d?.shared}
                    aria-label={key}
                    value={p[key]}
                    onChange={(e) =>
                      filter({
                        [key]:
                          key === "months" ? +e.target.value : e.target.value,
                      })
                    }
                  >
                    {opts.map((v) => (
                      <option key={v} value={v}>
                        {key === "months"
                          ? "Last " + v + " month" + (v === 1 ? "" : "s")
                          : v || label}
                      </option>
                    ))}
                  </select>
                  <ChevronDown size={13} />
                </label>
              ))}
            </div>
          </div>
          {p.dataset === "sales" && !d?.shared && (
            <div className="flex gap-2 mb-3 flex-wrap">
              <select
                aria-label="Sales measure"
                className="btn"
                value={k}
                onChange={(e) => filter({ metric: e.target.value })}
              >
                {[
                  "revenue",
                  "orders",
                  "units",
                  "aov",
                  "discount",
                  "profit",
                  "margin",
                  "returns",
                  "cost",
                ].map((v) => (
                  <option key={v} value={v}>
                    {names[v]}
                  </option>
                ))}
              </select>
              {[
                ["segment", "Consumer", "Business", "Member", "Unknown"],
                ["campaign", "Clearance", "Summer", "Holiday", "Standard"],
              ].map(([field, ...values]) => (
                <select
                  key={field}
                  aria-label={field}
                  className="btn"
                  value={p[field]}
                  onChange={(e) => filter({ [field]: e.target.value })}
                >
                  <option value="">All {field}s</option>
                  {values.map((x) => (
                    <option key={x}>{x}</option>
                  ))}
                </select>
              ))}
            </div>
          )}
          {d?.shared ? (
            <p className="mb-4">Shared version · Read only</p>
          ) : (
            <>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  if (q.trim()) go({ question: q });
                }}
              >
                <Sparkles color={color[0]} size={21} />
                <input
                  aria-label="Ask about your data"
                  maxLength={500}
                  placeholder="Ask about your data, e.g. Show revenue by region for the last 6 months"
                  value={q}
                  onChange={(e) => ask(e.target.value)}
                />
                <button className="primary" disabled={busy}>
                  {busy ? "Working…" : ws?.providers.length ? "Ask AI" : "Ask"}
                  <ArrowRight size={16} />
                </button>
              </form>
              <p className="context">
                {!ws?.providers.length
                  ? "Local planner"
                  : ws.providers.join(" → ") +
                    " · Synthetic questions only"}{" "}
                · {ws?.sources[p.dataset]}{" "}
                {d?.route && d.route !== "filters"
                  ? "· Last answer via " + d.route
                  : ""}
              </p>
            </>
          )}
          {err && (
            <div role="alert" className="warn">
              {err}{" "}
              <button
                onClick={() => go(q ? { question: q } : { refresh: true })}
              >
                Retry
              </button>
            </div>
          )}
          {notice && <p className="mb-3">{notice}</p>}
          {d ? (
            <div data-run={d.trace} className={busy ? "opacity-60" : ""}>
              {!!d.warnings.length && (
                <div className="warn">
                  Totals disagree. Insights paused. Refresh the dashboard.
                </div>
              )}
              <div className="blocks">
                <div style={box("cards", true)}>
                  {retry("month") || (
                    <div className="kpis">
                      {keys.map((v, i) => {
                        const change = d.previous?.[v]
                          ? 100 * (d.current[v] / d.previous[v] - 1)
                          : null;
                        return (
                          <button
                            className={"box kpi " + (k === v ? "active" : "")}
                            key={v}
                            onClick={() => filter({ metric: v })}
                          >
                            <div>
                              <strong>{names[v]}</strong>
                              <h2>{fmt(d.current[v], v)}</h2>
                              {change != null ? (
                                <div className="change">
                                  <b className={change < 0 ? "down" : ""}>
                                    {change < 0 ? (
                                      <ArrowDownRight size={13} />
                                    ) : (
                                      <ArrowUpRight size={13} />
                                    )}
                                    {Math.abs(change).toFixed(1)}%
                                  </b>{" "}
                                  vs prior
                                </div>
                              ) : (
                                <p>No comparison</p>
                              )}
                            </div>
                            <div className="spark">
                              <Chart
                                option={line(rows, d.prior, v, i, true)}
                                height={48}
                              />
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
                <section style={box("trend")} className="box">
                  <div className="title">
                    <h3>
                      {names[k]} {rows.length === 1 ? "comparison" : "trend"}
                    </h3>
                    {select("month")}
                  </div>
                  <p className="legend">
                    <i />
                    Current period <i />
                    Previous period
                  </p>
                  {retry("month") || <Chart option={line(rows, d.prior, k)} />}
                </section>
                <section className="box" style={box("ranking")}>
                  <div className="title">
                    <h3>
                      {names[k]} by{" "}
                      {breakdown === "category" ? catTitle : breakdown}
                    </h3>
                    {select(breakdown)}
                  </div>
                  {retry(breakdown) || (
                    <div className="bars">
                      {top.map((r, i) => (
                        <button
                          key={i}
                          disabled={breakdown === "product"}
                          onClick={() => filter({ [breakdown]: r.label })}
                        >
                          <div className="flex justify-between">
                            <span>{r.label}</span>
                            <b>{fmt(r[k], k, true)}</b>
                          </div>
                          <div className="rail">
                            <div
                              style={{
                                width:
                                  (100 * Math.abs(r[k])) /
                                    Math.max(
                                      1,
                                      ...top.map((x) => Math.abs(x[k])),
                                    ) +
                                  "%",
                                backgroundColor: color[0],
                              }}
                            />
                          </div>
                        </button>
                      ))}
                    </div>
                  )}
                </section>
                <section className="box" style={box("table")}>
                  <div className="title">
                    <h3>
                      {p.dataset === "saas" ? "Plan" : "Product"} performance
                    </h3>
                    {select("product")}
                  </div>
                  {retry("product") || (
                    <div className="overflow-auto">
                      <table>
                        <thead>
                          <tr>
                            <th>Name</th>
                            {keys.map((x) => (
                              <th key={x}>
                                <button onClick={() => filter({ metric: x })}>
                                  {names[x]} {k === x ? "↓" : ""}
                                </button>
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {ranked("product")
                            .slice(0, p.focus === "product" ? p.limit : 10)
                            .map((r) => (
                              <tr key={r.label}>
                                <td>{r.label}</td>
                                {keys.map((x) => (
                                  <td key={x}>{fmt(r[x], x)}</td>
                                ))}
                              </tr>
                            ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </section>
                <section className="box" style={box("split")}>
                  <div className="title">
                    <h3>Regional split</h3>
                    {select("region")}
                  </div>
                  {retry("region") ||
                    (["aov", "margin"].includes(k) ||
                    part.some((r) => r[k] < 0) ? (
                      <div>
                        {part.map((r) => (
                          <p key={r.label}>
                            {r.label} · {fmt(r[k], k)}
                          </p>
                        ))}
                      </div>
                    ) : (
                      <Chart
                        height={190}
                        click={(region) => filter({ region })}
                        option={{
                          color,
                          tooltip: {
                            trigger: "item",
                            renderMode: "richText",
                            valueFormatter: (v) => fmt(v, k),
                          },
                          legend: {
                            orient: "vertical",
                            right: 10,
                            top: "center",
                            icon: "circle",
                            itemHeight: 9,
                            itemGap: 16,
                          },
                          series: [
                            {
                              type: "pie",
                              center: ["32%", "50%"],
                              radius: ["54%", "85%"],
                              itemStyle: {
                                borderWidth: 3,
                                borderColor: "#fff",
                                borderRadius: 4,
                              },
                              label: { show: false },
                              data: part.map((r) => ({
                                name: r.label,
                                value: r[k],
                              })),
                            },
                          ],
                        }}
                      />
                    ))}
                </section>
                {!!d.insights.length && (
                  <section className="box" style={box("insights", true)}>
                    <h3 className="flex gap-2 items-center">
                      <Sparkles size={17} />
                      Highlights
                    </h3>
                    <div className="evidence">
                      {d.analysis?.map((a) => (
                        <div key={a.metric}>
                          <strong>
                            {names[a.metric]} {a.change > 0 ? "+" : ""}
                            {a.change}%
                          </strong>
                          <p>
                            {fmt(a.previous, a.metric)} →{" "}
                            {fmt(a.current, a.metric)}
                          </p>
                        </div>
                      ))}
                    </div>
                    {d.alerts?.slice(-3).map((a) => (
                      <p key={a.month}>
                        {month(a.month)} {2024 + Math.floor(a.month / 12)} ·{" "}
                        {a.change}% month over month. Change exceeds the 20%
                        review threshold.
                      </p>
                    ))}
                    {k === "revenue" &&
                      d.current?.orders > d.previous?.orders &&
                      d.current?.revenue < d.previous?.revenue && (
                        <p className="my-3">
                          Orders increased, but lower average order value more
                          than offset the extra volume. Review discounts and
                          product mix before inferring a cause.
                        </p>
                      )}
                    {d.drivers?.map((x) => (
                      <button
                        className="insight"
                        key={"move" + x.source}
                        onClick={() => open(x.source)}
                      >
                        Largest {x.source} movement · {x.label}{" "}
                        {x.delta > 0 ? "+" : ""}
                        {fmt(x.delta, k)} vs prior ↗
                      </button>
                    ))}
                    {d.insights.map((a) => (
                      <button
                        key={a.source}
                        onClick={() => open(a.source)}
                        className="insight"
                      >
                        {a.label} leads by{" "}
                        {a.source === "category" ? catTitle : a.source} with{" "}
                        {fmt(a.value, k)} in {names[k].toLowerCase()}. ↗
                      </button>
                    ))}
                  </section>
                )}
              </div>
              {!d.shared && (
                <div className="flex flex-wrap gap-2 mb-4">
                  {[
                    "Show a monthly trend",
                    "Break it down by region",
                    p.dataset === "sales"
                      ? "Show December 2026 revenue"
                      : "Top 5 products",
                  ].map((x) => (
                    <button
                      key={x}
                      className="btn"
                      onClick={() => go({ question: x })}
                    >
                      {x} ↗
                    </button>
                  ))}
                </div>
              )}
              <p className="flex gap-2 items-center">
                <ShieldCheck size={14} />
                Read-only · {d.model === "local"
                  ? "Local planner"
                  : d.model} · {d.cache ? "Cached snapshot" : "PostgreSQL"} ·{" "}
                {d.trace.slice(0, 8)}
              </p>
            </div>
          ) : (
            <p>{busy ? "Loading dashboard…" : "No dashboard loaded"}</p>
          )}
        </article>
      </main>
      {panel && (
        <div className="shade" onClick={() => open("")}>
          <div className="drawer" onClick={(e) => e.stopPropagation()}>
            <button className="icon float-right" onClick={() => open("")}>
              <X size={20} />
            </button>
            {panel === "Operations" ? (
              <Ops />
            ) : [
                "Saved views",
                "Layout",
                "Catalog",
                "History",
                "Account",
              ].includes(panel) ? (
              <Workspace
                {...{
                  api,
                  ws,
                  go,
                  section: panel,
                  p,
                  update,
                  session: changeSession,
                  names,
                  saved,
                }}
              />
            ) : panel === "Demo guide" ? (
              <>
                <h1>Demo guide</h1>
                <p>
                  When configured, Gemini or Groq receives your question and
                  approved metadata. Use synthetic data only.
                </p>
                <p>
                  Three years of synthetic data ending December 2026. Ask a
                  question or select an example. Click a KPI to switch metrics,
                  or a bar to filter.
                </p>
                {examples.map((x) => (
                  <button
                    className="insight"
                    key={x}
                    onClick={() => go({ question: x, base: null })}
                  >
                    {x} ↗
                  </button>
                ))}
                <button
                  className="btn mt-5"
                  onClick={() => go({ fault: true })}
                >
                  <FlaskConical size={16} />
                  Simulate regional failure
                </button>
              </>
            ) : (
              <>
                <h1>Query inspector</h1>
                <p>
                  Read-only · {d?.version} · {d?.snapshot.slice(0, 8)}
                </p>
                <p className="my-4">
                  Revenue excludes returns. Money is stored in cents. Stock,
                  subscribers and MRR use closing balances. Months start at 0 in
                  January 2024.
                </p>
                <pre>{JSON.stringify(p, null, 2)}</pre>
                {Object.keys(d?.sql || {}).map((dim) => (
                  <details key={dim} open={panel === dim}>
                    <summary>{dim}</summary>
                    <pre>{d.sql[dim]}</pre>
                  </details>
                ))}
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
createRoot(document.getElementById("root")).render(<App />);
