from smoke import *


async def race():
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel="chrome")
        p = await browser.new_page()
        await p.goto(url)
        await done(p)

        async def delay(route):
            body = route.request.post_data_json
            if body.get("base", {}).get("region") == "West":
                await asyncio.sleep(0.25)
            try:
                await route.continue_()
            except Exception:
                pass

        await p.route("**/api/dashboard", delay)
        for i in range(30):
            await p.evaluate("window.qcTiming=null")
            s = p.locator("[aria-label=region]")
            await s.select_option("West")
            target = "North" if i % 2 == 0 else "South"
            await s.select_option(target)
            await done(p)
            await asyncio.sleep(0.3)
            assert await s.input_value() == target
        print("30/30 rapid changes retained newest selection")
        await browser.close()


asyncio.run(race())
