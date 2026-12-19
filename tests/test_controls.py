import httpx
from playwright.sync_api import expect, sync_playwright

BASE = "http://proxy:5173"


def test_connected(api, monkeypatch):
    for key in ("GOOGLE_MODE", "AGENCYFLOW_MODE"):
        with monkeypatch.context() as env:
            env.setenv(key, "connected")
            assert api.post("/v1/demo/replay", json={"mode": "full"}).status_code == 403
            assert api.post("/v1/demo/reset", json={}).status_code == 403


def test_walkthrough(stack):
    assert stack.ready("dashboard")
    with httpx.Client(base_url=BASE, timeout=60) as api, sync_playwright() as pw:
        assert api.post("/v1/demo/reset").status_code == 403
        assert api.post("/v1/demo/reset", json={}).is_success
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.goto(BASE)
        button = lambda name: page.get_by_role("button", name=name, exact=True)
        button("Walkthrough").click()
        button("Correct intake").click()
        button("Import twice").click(timeout=60000)
        expect(page.get_by_text("Cedar Grove 001", exact=False).first).to_be_visible(timeout=60000)
        approve = button("Approve and enroll")
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        draft = api.get("/v1/clients").json()["clients"][0]["id"]
        base = f"http://api:8000/v1/clients/{draft}/drafts"
        row = api.get(base).json()[0]
        assert api.patch(base + "/" + row["id"], json={"version": 1, "content": "Changed."}).is_success
        approve.click()
        expect(page.get_by_role("alert")).to_contain_text("Refresh")
        expect(page.get_by_text("Changed.", exact=True)).to_be_visible()
        approve.dblclick()
        expect(page.locator("main")).to_contain_text("1 enrollment", timeout=30000)
        button("Replay reply and opt-out").click()
        expect(page.locator("main")).to_contain_text("blocked", timeout=30000)
        run = api.get(f"/v1/clients/{draft}/runs").json()[0]
        assert api.post(f"/v1/runs/{run['id']}/retry?client_id={draft}", json={},
                        headers={"Idempotency-Key": "unsafe"}).status_code == 409
        button("Reset demo").click()
        expect(page.locator("main")).to_contain_text("blocked")
        page.route("**/clients", lambda r: r.fulfill(json={"mode": "connected", "clients": []}))
        page.reload()
        expect(page.get_by_text("Connected", exact=True)).to_be_visible()
        expect(button("Walkthrough")).to_have_count(0)
        browser.close()
        assert api.post("/v1/demo/reset", json={}).is_success
