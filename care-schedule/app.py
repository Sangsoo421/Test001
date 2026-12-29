"""서버 시작점. 실행: streamlit run app.py

첫 화면에 앱 이름과 아이콘 정보를 넣고, 실제 화면은 main.py가 그린다.
"""

import re
from contextlib import asynccontextmanager
from pathlib import Path

import streamlit as st
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.routing import Route

from core.config import get_config
from core.db import init_db

APP_NAME = "선우네 돌봄 스케쥴"
VIEWPORT = "width=device-width, initial-scale=1, viewport-fit=cover"
HEAD_TAGS = """<link rel="manifest" href="/manifest.webmanifest">
<link rel="apple-touch-icon" href="/app/static/apple-touch-icon.png">
<link rel="icon" href="/app/static/icon-192.png">
<meta name="robots" content="noindex, nofollow">
<meta name="theme-color" content="#FFFFFF">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="돌봄">"""
BUSY_SCRIPT = (Path(__file__).parent / "ui" / "busy.js").read_text(encoding="utf-8")
MANIFEST = {
    "name": APP_NAME, "short_name": "돌봄", "lang": "ko", "start_url": "/", "scope": "/",
    "display": "standalone", "background_color": "#FFFFFF", "theme_color": "#FFFFFF",
    "icons": [
        {"src": "/app/static/icon-192.png", "sizes": "192x192", "type": "image/png"},
        {"src": "/app/static/icon-512.png", "sizes": "512x512", "type": "image/png"},
        {"src": "/app/static/icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    ],
}

async def manifest(_request: Request) -> Response:
    return JSONResponse(MANIFEST, media_type="application/manifest+json")


async def old_login(_request: Request) -> Response:
    """예전 로그인 주소를 저장해 둔 휴대폰을 첫 화면으로 보낸다."""
    return RedirectResponse("/", 303)


def customize_html(html: bytes) -> bytes:
    """Streamlit 첫 화면에 앱 이름, 아이콘, 홈 화면 추가 정보, 버튼 대기 표시를 넣는다."""
    page = html.decode("utf-8")
    page = re.sub(r"<title>.*?</title>", f"<title>{APP_NAME}</title>", page, count=1)
    page = re.sub(r'<meta\s+name="viewport"[^>]*>', "", page, count=1)
    tags = f'<meta name="viewport" content="{VIEWPORT}">\n{HEAD_TAGS}\n<script>{BUSY_SCRIPT}</script>\n</head>'
    return page.replace("</head>", tags, 1).encode("utf-8")


class FrontPage:
    """첫 화면(/)의 HTML에 앱 정보를 넣는다."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or scope["path"] != "/":
            await self.app(scope, receive, send)
            return
        # 압축되거나 생략된(304) 응답은 고칠 수 없으므로 항상 원본 HTML을 받는다.
        skip = (b"accept-encoding", b"if-none-match", b"if-modified-since", b"range")
        scope = {**scope, "headers": [h for h in scope["headers"] if h[0] not in skip]}
        start, body = {}, b""

        async def send_custom(message) -> None:
            nonlocal start, body
            if message["type"] == "http.response.start":
                start = message
                return
            body += message.get("body", b"")
            if message.get("more_body"):
                return
            if start["status"] == 200 and scope["method"] == "GET":
                body = customize_html(body)
            drop = (b"content-length", b"etag", b"last-modified", b"cache-control")
            headers = [h for h in start["headers"] if h[0].lower() not in drop]
            headers += [(b"content-length", str(len(body)).encode()), (b"cache-control", b"no-store")]
            await send({**start, "headers": headers})
            await send({"type": "http.response.body", "body": body})

        await self.app(scope, receive, send_custom)


@asynccontextmanager
async def lifespan(_app):
    get_config()  # 환경변수가 빠졌으면 여기서 바로 멈춘다.
    await run_in_threadpool(init_db)
    yield


app = st.App(
    "main.py",
    lifespan=lifespan,
    routes=[Route("/session/login", old_login),
            Route("/manifest.webmanifest", manifest)],
    middleware=[Middleware(FrontPage)],
)
