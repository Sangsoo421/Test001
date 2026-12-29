"""화면 시작점. 조작할 때마다 처음부터 다시 실행된다."""

import logging

import streamlit as st
from sqlalchemy.exc import SQLAlchemyError

from core import auth
from ui import admin, calendar_view, home, style
from ui.components import logo

st.set_page_config(page_title="우리집 돌봄 스케줄", page_icon="static/icon-192.png", layout="centered",
                   initial_sidebar_state="collapsed")

style.apply()

# 첫 화면을 거치지 않고 WebSocket으로 바로 연결해도 데이터를 볼 수 없게 한다.
if not auth.is_valid_cookie(st.context.cookies.get(auth.COOKIE_NAME)):
    st.warning("로그인이 필요해요.")
    st.markdown("[로그인하러 가기](/session/login)")
    st.stop()

try:
    admin.show_flash()
    if logo():
        admin.open_pin_dialog()
    admin.admin_bar()

    home_tab, calendar_tab = st.tabs(["홈", "달력"], key="main_tab", on_change="rerun")
    if home_tab.open:
        with home_tab:
            home.render()
    if calendar_tab.open:
        with calendar_tab:
            calendar_view.render()
except SQLAlchemyError:
    logging.getLogger("care").exception("DB 오류")
    st.error("데이터를 불러오지 못했어요. 잠시 후 새로고침해 주세요.")
