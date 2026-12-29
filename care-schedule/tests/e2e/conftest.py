"""실제 앱을 테스트 DB에 연결해 띄우고, 휴대폰 크기의 브라우저로 조작한다."""

import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright
from sqlalchemy import create_engine, text

from core.config import normalize_database_url
from tests.conftest import free_port

ROOT = Path(__file__).resolve().parents[2]


class Server:
    def __init__(self, env: dict[str, str]) -> None:
        self.env, self.port, self.process = env, free_port(), None
        self.url = f"http://localhost:{self.port}"

    def start(self) -> None:
        self.process = subprocess.Popen(
            [sys.executable, "-m", "streamlit", "run", "app.py", "--server.port", str(self.port)],
            cwd=ROOT, env={**os.environ, **self.env},
        )
        for _ in range(100):
            try:
                urllib.request.urlopen(f"{self.url}/_stcore/health", timeout=1)
                return
            except OSError:
                time.sleep(0.2)
        raise RuntimeError("앱이 시작되지 않았습니다.")

    def stop(self) -> None:
        self.process.terminate()
        self.process.wait(20)


@pytest.fixture
def db(database_url):
    engine = create_engine(normalize_database_url(database_url))
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    yield engine
    engine.dispose()


@pytest.fixture
def server(request, app_env, db):
    marker = request.node.get_closest_marker("now")
    app = Server({**app_env, "APP_FAKE_NOW": marker.args[0]} if marker else app_env)
    app.start()
    yield app
    app.stop()


@pytest.fixture
def page(server):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 360, "height": 800}, has_touch=True, is_mobile=True,
                                      locale="ko-KR")
        page = context.new_page()
        page.set_default_timeout(15000)
        page.browser_errors = []
        page.on("pageerror", lambda error: page.browser_errors.append(str(error)))
        yield page
        browser.close()
