"""서버 시작점. 실행: streamlit run app.py

로그인 화면과 쿠키는 여기서 처리하고, 실제 화면은 main.py가 그린다.
"""

from contextlib import asynccontextmanager
from html import escape
from urllib.parse import parse_qs

import streamlit as st
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response
from starlette.routing import Route

from core import auth
from core.config import get_config
from core.db import init_db

LOGIN_PATH = "/session/login"
FORM_MAX_BYTES = 4096

LOGIN_HTML = """<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>우리집 돌봄 스케줄</title>
<style>
body {{ font-family: sans-serif; max-width: 360px; margin: 15vh auto 0; padding: 0 20px; }}
label, input, button {{ display: block; width: 100%; box-sizing: border-box; font-size: 16px; }}
input, button {{ min-height: 48px; margin-top: 8px; padding: 0 12px; }}
[role=alert] {{ color: #C81E1E; }}
</style>
</head>
<body>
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
    return HTMLResponse(LOGIN_HTML.format(path=LOGIN_PATH, error=error), status, {"Cache-Control": "no-store"})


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


class LoginRequired:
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

        async def send_with_cookie(message) -> None:
            if message["type"] == "http.response.start":
                message = {**message, "headers": [*message.get("headers", []), *cookie]}
            await send(message)

        await self.app(scope, receive, send_with_cookie)


@asynccontextmanager
async def lifespan(_app):
    get_config()  # 환경변수가 빠졌으면 여기서 바로 멈춘다.
    await run_in_threadpool(init_db)
    yield


app = st.App(
    "main.py",
    lifespan=lifespan,
    routes=[Route(LOGIN_PATH, login, methods=["GET", "POST"])],
    middleware=[Middleware(LoginRequired)],
)
