"""Run against a private, disposable, loopback-only demo with QC_BENCHMARK=1."""

import os, asyncio, json, time, sys, statistics
from pathlib import Path
from playwright.async_api import async_playwright
from monitor import p95

out = Path("reports")
out.mkdir(exist_ok=True)
url = "http://127.0.0.1:58090"
questions = [
    "Sales by region",
    "Orders by category",
    "MRR by plan",
    "Stock by product",
    "Subscriptions MRR over the last six months",
]


async def done(p):
    for _ in range(240):
        if await p.evaluate(
            "!!window.qcTiming && document.querySelector('[data-run]')?.dataset.run===window.qcTiming.trace"
        ):
            return
        await asyncio.sleep(0.08)
    raise AssertionError((await p.locator("body").inner_text())[:400])


async def main(load=False):
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel="chrome", headless=True)

        async def page():
            p = await browser.new_page(viewport={"width": 1440, "height": 1000})
            p.on("pageerror", lambda e: print("Browser error", str(e)[:100]))
            await p.goto(url)
            await done(p)
            return p

        async def action(p, coro):
            await p.evaluate("window.qcTiming=null")
            await coro
            await done(p)
            return await p.evaluate("window.qcTiming")

        if not load:
            p = await page()
            await p.screenshot(path=out / "dashboard.png", full_page=True)
            await p.get_by_text("Demo guide", exact=True).click()
            await action(p, p.get_by_text("Simulate regional failure").click())
            await p.screenshot(path=out / "recovery.png", full_page=True)
            await action(p, p.get_by_text("Retry all", exact=True).click())
            await p.get_by_text("Operations", exact=True).click()
            await p.locator("input[type=password]").fill(os.environ["ADMIN_TOKEN"])
            await p.get_by_text("Inspect", exact=True).click()
            await p.locator("summary").first.click()
            await p.locator("input[type=password]").fill("")
            await p.screenshot(path=out / "operations.png")
            await p.locator(".drawer >button").first.click()
            await p.set_viewport_size({"width": 390, "height": 844})
            await p.screenshot(path=out / "mobile.png", full_page=True)
            print("Dashboard, recovery and private trace rendered", flush=True)
        else:
            pages = await asyncio.gather(*(page() for _ in range(5)))
            report = {}
            for mode in ["generation", "cold", "filter", "cache"]:

                async def batch(p, j):
                    samples = []
                    for i in range(20):
                        if mode == "generation":
                            await p.locator("form input").fill(questions[(i + j) % 5])
                            trigger = p.locator("form button").click()
                        elif mode == "cold":
                            trigger = p.locator('[title="Refresh dashboard"]').click()
                        elif mode == "filter":
                            trigger = p.locator("[aria-label=region]").select_option(
                                ["West", "North", "South", "East", ""][i % 5]
                            )
                        else:
                            trigger = p.get_by_text("Save view", exact=True).click()
                        samples.append(await action(p, trigger))
                    return samples

                start = time.time()
                group = await asyncio.gather(*(batch(p, j) for j, p in enumerate(pages)))
                total = time.time() - start
                records = sum(group, [])
                report[mode] = dict(
                    n=len(records),
                    seconds=round(total, 3),
                    perSecond=round(len(records) / total, 2),
                    **{k: round(p95([r[k] for r in records]), 2) for k in ("first", "complete")},
                )
                print(mode, report[mode], flush=True)
                (out / "latency.json").write_text(json.dumps(report, indent=2))
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main("--load" in sys.argv))
