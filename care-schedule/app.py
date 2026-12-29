"""서버 시작점. 실행: streamlit run app.py

로그인 화면과 쿠키는 여기서 처리하고, 실제 화면은 main.py가 그린다.
"""

import re
from contextlib import asynccontextmanager
from html import escape
from urllib.parse import parse_qs

import streamlit as st
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Route

from core import auth
from core.config import get_config
from core.db import init_db
from ui.style import HOLIDAY, PRIMARY, TEXT

LOGIN_PATH = "/session/login"
FORM_MAX_BYTES = 4096

APP_NAME = "우리집 돌봄 스케줄"
VIEWPORT = "width=device-width, initial-scale=1, viewport-fit=cover"
HEAD_TAGS = """<link rel="manifest" href="/manifest.webmanifest">
<link rel="apple-touch-icon" href="/app/static/apple-touch-icon.png">
<link rel="icon" href="/app/static/icon-192.png">
<meta name="theme-color" content="#FFFFFF">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="돌봄">"""
MANIFEST = {
    "name": APP_NAME, "short_name": "돌봄", "lang": "ko", "start_url": "/", "scope": "/",
    "display": "standalone", "background_color": "#FFFFFF", "theme_color": "#FFFFFF",
    "icons": [
        {"src": "/app/static/icon-192.png", "sizes": "192x192", "type": "image/png"},
        {"src": "/app/static/icon-512.png", "sizes": "512x512", "type": "image/png"},
        {"src": "/app/static/icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    ],
}

LOGIN_HTML = """<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="{viewport}">
<title>우리집 돌봄 스케줄</title>
{tags}
<style>
@font-face {{ font-family: Pretendard; font-weight: 400; src: url(/app/static/Pretendard-Regular.subset.woff2); }}
@font-face {{ font-family: Pretendard; font-weight: 700; src: url(/app/static/Pretendard-Bold.subset.woff2); }}
body {{ font-family: Pretendard, sans-serif; color: {text}; max-width: 360px; margin: 14vh auto 0; padding: 0 24px; }}
img {{ display: block; margin: 0 auto; }}
h1 {{ font-size: 24px; text-align: center; margin: 16px 0 32px; }}
label {{ font-size: 14px; }}
input, button {{ display: block; width: 100%; box-sizing: border-box; min-height: 52px; margin-top: 8px;
                 padding: 0 14px; border-radius: 12px; font: inherit; font-size: 16px; }}
input {{ border: 1px solid #C9D2DE; }}
button {{ border: 0; margin-top: 12px; background: {primary}; color: #fff; font-weight: 700; }}
[role=alert] {{ color: {red}; text-align: center; }}
</style>
</head>
<body>
<img src="/app/static/icon-192.png" alt="" width="80" height="80">
<h1>우리집 돌봄 스케줄</h1>
<form method="post" action="{path}">
<label for="password">비밀번호</label>
<input id="password" name="password" type="password" autocomplete="current-password" required autofocus>
<button type="submit">들어가기</button>
</form>
{error}
</body>
</html>"""


def set_login_cookie(response: Response) -> None:
    response.set_cookie(
        auth.COOKIE_NAME, auth.make_cookie(), max_age=auth.COOKIE_MAX_AGE,
        httponly=True, samesite="lax", secure=not get_config().is_test,
    )


def login_page(message: str = "", status: int = 200) -> HTMLResponse:
    error = f'<p role="alert">{escape(message)}</p>' if message else ""
    return HTMLResponse(LOGIN_HTML.format(
        path=LOGIN_PATH, error=error, tags=HEAD_TAGS, viewport=VIEWPORT, text=TEXT, primary=PRIMARY, red=HOLIDAY), status, {"Cache-Control": "no-store"})


async def login(request: Request) -> Response:
    if request.method == "GET":
        if auth.is_valid_cookie(request.cookies.get(auth.COOKIE_NAME)):
            return RedirectResponse("/", 303)
        return login_page()

    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > FORM_MAX_BYTES:
            return login_page("입력값이 너무 길어요.", 413)
    password = parse_qs(body.decode("utf-8", "replace")).get("password", [""])[0]
    if not password:
        return login_page("비밀번호를 입력해 주세요.", 400)
    result = await run_in_threadpool(auth.check_secret, auth.ACCESS, password)
    if not result.ok:
        return login_page(result.message, 401)
    response = RedirectResponse("/", 303)
    set_login_cookie(response)
    return response


async def manifest(_request: Request) -> Response:
    return JSONResponse(MANIFEST, media_type="application/manifest+json")


def customize_html(html: bytes) -> bytes:
    """Streamlit 첫 화면에 앱 이름, 아이콘, 홈 화면 추가 정보를 넣는다."""
    page = html.decode("utf-8")
    page = re.sub(r"<title>.*?</title>", f"<title>{APP_NAME}</title>", page, count=1)
    page = re.sub(r'<meta\s+name="viewport"[^>]*>', "", page, count=1)
    tags = f'<meta name="viewport" content="{VIEWPORT}">\n{HEAD_TAGS}\n</head>'
    return page.replace("</head>", tags, 1).encode("utf-8")


class FrontPage:
    """첫 화면(/)에 로그인 확인을 건다. 로그인되어 있으면 쿠키 기간을 다시 90일로 늘린다."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or scope["path"] != "/":
            await self.app(scope, receive, send)
            return
        if not auth.is_valid_cookie(Request(scope).cookies.get(auth.COOKIE_NAME)):
            await RedirectResponse(LOGIN_PATH, 303)(scope, receive, send)
            return

        renewed = Response()
        set_login_cookie(renewed)
        cookie = [(k, v) for k, v in renewed.raw_headers if k == b"set-cookie"]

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
            headers += [(b"content-length", str(len(body)).encode()), (b"cache-control", b"no-store"), *cookie]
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
    routes=[Route(LOGIN_PATH, login, methods=["GET", "POST"]),
            Route("/manifest.webmanifest", manifest)],
    middleware=[Middleware(FrontPage)],
)
