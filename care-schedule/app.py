"""서버 시작점. 실행: streamlit run app.py

첫 화면에 앱 이름과 아이콘 정보를 넣고, 실제 화면은 main.py가 그린다.
"""

import gc
import re
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

import streamlit as st
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.routing import Route

from core import auth, service
from core.clock import today_kst
from core.config import get_config
from core.db import init_db
from core.holidays_kr import holidays_between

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


def _remember(response: Response) -> None:
    response.set_cookie(auth.COOKIE, auth.issue_device_token(), max_age=auth.REMEMBER_SECONDS,
                        httponly=True, samesite="lax", secure=not get_config().is_test)


async def remember_device(request: Request) -> Response:
    """방금 PIN을 맞힌 화면이 보낸 표식을 확인하고, 이 기기를 기억하는 쿠키를 준다."""
    if not auth.is_valid_ticket((await request.body())[:200].decode("ascii", "ignore")):
        return Response(status_code=403)
    response = Response(status_code=204)
    _remember(response)
    return response


async def forget_device(_request: Request) -> Response:
    response = Response(status_code=204)
    response.delete_cookie(auth.COOKIE)
    return response


def customize_html(html: bytes) -> bytes:
    """Streamlit 첫 화면에 앱 이름, 아이콘, 홈 화면 추가 정보, 버튼 대기 표시를 넣는다."""
    page = html.decode("utf-8")
    page = re.sub(r"<title>.*?</title>", f"<title>{APP_NAME}</title>", page, count=1)
    page = re.sub(r'<meta\s+name="viewport"[^>]*>', "", page, count=1)
    tags = f'<meta name="viewport" content="{VIEWPORT}">\n{HEAD_TAGS}\n<script>{BUSY_SCRIPT}</script>\n</head>'
    return page.replace("</head>", tags, 1).encode("utf-8")


class FrontPage:
    """첫 화면(/)의 HTML에 앱 정보를 넣고, 기억한 기기의 기간을 연장한다."""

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
            if auth.is_known_device(Request(scope).cookies.get(auth.COOKIE, "")):  # 쓰는 동안은 기간을 연장한다.
                renewed = Response()
                _remember(renewed)
                headers += [h for h in renewed.raw_headers if h[0] == b"set-cookie"]
            await send({**start, "headers": headers})
            await send({"type": "http.response.body", "body": body})

        await self.app(scope, receive, send_custom)


def warm_up() -> None:
    """첫 방문자가 기다리지 않도록, 처음 한 번만 필요한 일을 서버를 켤 때 미리 한다."""
    # Streamlit이 화면을 처음 그릴 때에야 불러오는 큰 라이브러리
    import pandas  # noqa: F401
    import PIL.Image  # noqa: F401
    import streamlit.emojis  # noqa: F401
    import streamlit.material_icon_names  # noqa: F401
    import streamlit.runtime.scriptrunner.magic_funcs  # noqa: F401

    from ui import calendar_view, home  # noqa: F401

    year = today_kst().year
    holidays_between(date(year - 1, 1, 1), date(year + 1, 12, 31))
    service.get_settings()
    # 지금까지 불러온 코드는 서버가 꺼질 때까지 쓰므로 메모리 정리 때 다시 검사하지 않게 한다.
    gc.collect()
    gc.freeze()


@asynccontextmanager
async def lifespan(_app):
    get_config()  # 환경변수가 빠졌으면 여기서 바로 멈춘다.
    await run_in_threadpool(init_db)
    await run_in_threadpool(warm_up)
    yield


app = st.App(
    "main.py",
    lifespan=lifespan,
    routes=[Route("/session/login", old_login),
            Route("/session/remember", remember_device, methods=["POST"]),
            Route("/session/forget", forget_device, methods=["POST"]),
            Route("/manifest.webmanifest", manifest)],
    middleware=[Middleware(FrontPage)],
)
