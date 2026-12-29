"""화면 시작점. 조작할 때마다 처음부터 다시 실행된다."""

import logging

import streamlit as st
from sqlalchemy.exc import SQLAlchemyError

from core import service
from ui import admin, calendar_view, home, style
from ui.components import logo
from ui.text import lines

st.set_page_config(page_title="선우네 돌봄 스케쥴", page_icon="static/icon-192.png", layout="centered",
                   initial_sidebar_state="collapsed")

style.apply()
if "opened" not in st.session_state:  # 화면을 새로 열거나 새로고침하면 항상 최신 데이터를 보여준다.
    st.session_state.opened = True
    admin.restore_device()
    service.refresh()

try:
    admin.show_flash()
    if logo():
        admin.open_pin_dialog()
    admin.admin_bar()

    home_tab, calendar_tab = st.tabs(["홈", "달력"], key="main_tab", on_change=calendar_view.show_today)
    if home_tab.open:
        with home_tab:
            home.render()
    if calendar_tab.open:
        with calendar_tab:
            calendar_view.render()
    admin.sync_device()
except SQLAlchemyError:
    logging.getLogger("care").exception("DB 오류")
    st.error(lines("데이터를 불러오지 못했어요. 잠시 후 새로고침해 주세요."))
