"""Collect a real blocked-attempt alert in a private local test environment.
Run only with a separate QC_STATE file and no SMTP or Langfuse settings.
"""

import os, asyncio, httpx
import monitor
from smoke import url, async_playwright, done, out


async def alert():
    assert not os.getenv("SMTP_HOST") and not os.getenv("LANGFUSE_SECRET_KEY")
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel="chrome")
        page = await browser.new_page(viewport={"width": 1350, "height": 1050})
        await page.goto(url)
        await done(page)
        client = httpx.Client(base_url=url)
        token = client.post("/api/session").json()["token"]
        for _ in range(5):
            r = client.post(
                "/api/dashboard",
                headers={"Authorization": "Bearer " + token},
                json={"question": "Show email"},
            )
            assert r.status_code == 403
        data = monitor.inspect(tick=True)
        assert any(x["name"] == "Blocked requests" for x in data["alerts"])
        await page.get_by_text("Operations", exact=True).click()
        field = page.locator("input[type=password]")
        await field.fill(os.environ["ADMIN_TOKEN"])
        await page.get_by_text("Inspect", exact=True).click()
        await page.get_by_text("Blocked requests", exact=False).wait_for()
        await field.fill("")
        await page.locator("summary").first.click()
        await page.screenshot(path=out / "alert.png")
        await browser.close()


asyncio.run(alert())
