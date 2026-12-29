"""Shared offline web server and restricted browser fixtures."""

import threading

import pytest
from playwright.sync_api import expect, sync_playwright
from server import WebServer


@pytest.fixture()
def service(tmp_path):
    server = WebServer(tmp_path, 0)
    worker = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
    worker.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        worker.join(3)


@pytest.fixture()
def ui(service):
    errors = []
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="chrome", headless=True)
        page = b.new_page(
            viewport={"width": 1200, "height": 780},
            service_workers="block",
            reduced_motion="reduce",
        )
        page.set_default_timeout(7500)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route(
            "**/*",
            lambda r: (
                r.continue_()
                if r.request.url.startswith(service.origin + "/")
                else r.abort()
            ),
        )
        page.goto(service.origin + "/")
        expect(page.locator("[data-act=demo]").first).to_be_visible()
        yield page
        b.close()
    assert not errors
