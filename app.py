import os
import re

import pandas as pd
import streamlit as st

# ==============================================================================
# TỰ ĐỘNG NHẬN DIỆN THIẾT BỊ (DESKTOP / MOBILE) NGAY KHI MỞ TRANG
# ==============================================================================
MOBILE_UA_PATTERN = re.compile(
    r"android|iphone|ipod|ipad|mobile|blackberry|iemobile|opera mini|windows phone",
    re.IGNORECASE,
)


def _detect_mobile_from_request() -> bool:
    """Nhận diện điện thoại từ User-Agent hoặc tham số ?view=mobile / ?view=desktop."""
    try:
        qp = st.query_params
        v_param = str(qp.get("view", "")).strip().lower()
        if v_param == "mobile":
            return True
        if v_param == "desktop":
            return False
    except Exception:
        pass

    try:
        headers = st.context.headers
        ua = ""
        if headers:
            ua = headers.get("User-Agent") or headers.get("user-agent") or ""
        return bool(MOBILE_UA_PATTERN.search(str(ua)))
    except Exception:
        return False


_INITIAL_IS_MOBILE = _detect_mobile_from_request()
_ICON_PATH = os.path.join(os.path.dirname(__file__), "icon.png")

st.set_page_config(
    page_title="Lot to Lot",
    page_icon=_ICON_PATH if os.path.exists(_ICON_PATH) else "🔬",
    layout="wide",
    initial_sidebar_state="collapsed" if _INITIAL_IS_MOBILE else "expanded"
)

from database import init_db, load_all_setups, load_stage2_history, load_trash_history
from ui_helpers import (
    inject_custom_css,
    persistent_selectbox,
    render_html,
    render_page_banner,
    render_pending_popup,
)
from views.directory import render_directory_workspace
from views.history import render_history_workspace
from views.overview import render_overview_workspace
from views.stage1_setup import render_stage1_workspace
from views.stage2_eval import render_stage2_workspace
from views.trash import render_trash_workspace


# ==============================================================================
# KHỞI TẠO CHẾ ĐỘ GIAO DIỆN (AUTO DETECT + MANUAL OVERRIDE), DỮ LIỆU & SIDEBAR
# ==============================================================================
if "ui_mode_override" not in st.session_state:
    st.session_state["ui_mode_override"] = "auto"

if st.session_state["ui_mode_override"] == "mobile":
    IS_MOBILE = True
elif st.session_state["ui_mode_override"] == "desktop":
    IS_MOBILE = False
else:
    IS_MOBILE = _detect_mobile_from_request()

inject_custom_css(is_mobile=IS_MOBILE)
init_db()
render_pending_popup()

trash_df_master = load_trash_history()
trash_count = (
    int(trash_df_master["created_at"].nunique())
    if (not trash_df_master.empty and "created_at" in trash_df_master.columns)
    else 0
)

MENU_ITEMS = [
    ("1. Lot Evaluation", ":material/science:", "🧪 Đánh giá LOT"),
    ("2. Evaluation History", ":material/history:", "🕒 Lịch sử đánh giá"),
    ("3. Lot Overview", ":material/dashboard:", "📊 Tổng quan LOT"),
    ("4. Parameter Setup", ":material/tune:", "⚙️ Cấu hình Stage 1"),
    ("5. Test Directory", ":material/folder_managed:", "📂 Danh mục XN"),
    ("6. Trash", ":material/delete_outline:", f"🗑️ Thùng rác ({trash_count})" if trash_count > 0 else "🗑️ Thùng rác"),
]

valid_menu_keys = [m[0] for m in MENU_ITEMS]
if "active_menu_page" not in st.session_state or st.session_state["active_menu_page"] not in valid_menu_keys:
    st.session_state["active_menu_page"] = "1. Lot Evaluation"


def _switch_menu_page(target_page: str):
    st.session_state["active_menu_page"] = target_page


with st.sidebar:
    render_html("""
    <div class="sidebar-brand">
        <div class="sidebar-brand-title">🔬 CLSI EP26-Ed2</div>
        <div class="sidebar-brand-sub">Lot-to-Lot Evaluation System</div>
    </div>
    <div class="sidebar-section-label">MAIN MENU</div>
    """)

    for item_key, item_icon, _mob_lbl in MENU_ITEMS:
        is_active = (st.session_state["active_menu_page"] == item_key)
        disp_label = f"{item_key} ({trash_count})" if (item_key == "6. Trash" and trash_count > 0) else item_key
        st.button(
            f"{item_icon}  {disp_label}",
            key=f"nav_btn_{item_key}",
            type="primary" if is_active else "secondary",
            use_container_width=True,
            on_click=_switch_menu_page,
            args=(item_key,)
        )

    st.divider()
    render_html('<div class="sidebar-section-label">GIAO DIỆN HIỂN THỊ</div>')
    mode_choice_map = {
        "auto": f"🔄 Tự động ({'Mobile' if _detect_mobile_from_request() else 'Desktop'})",
        "desktop": "💻 Giao diện Máy tính",
        "mobile": "📱 Giao diện Điện thoại",
    }
    mode_keys = ["auto", "desktop", "mobile"]
    cur_mode_idx = mode_keys.index(st.session_state["ui_mode_override"]) if st.session_state["ui_mode_override"] in mode_keys else 0
    picked_mode = st.selectbox(
        "Chế độ hiển thị:",
        options=mode_keys,
        index=cur_mode_idx,
        format_func=lambda k: mode_choice_map[k],
        key="_w_ui_mode_sel",
        label_visibility="collapsed",
    )
    if picked_mode != st.session_state["ui_mode_override"]:
        st.session_state["ui_mode_override"] = picked_mode
        st.rerun()

# Thanh điều hướng nhanh đầu trang khi đang mở trên giao diện Điện thoại
if IS_MOBILE:
    render_html("""
    <div class="mobile-topbar">
        <div class="mobile-topbar-title">🔬 CLSI EP26 — Lot-to-Lot</div>
        <span class="mobile-topbar-badge">📱 Mobile</span>
    </div>
    """)
    mobile_label_map = {m[0]: m[2] for m in MENU_ITEMS}
    page = persistent_selectbox(
        st,
        label="Chọn chức năng:",
        options=valid_menu_keys,
        persist_key="active_menu_page",
        default_value="1. Lot Evaluation",
        format_func=lambda k: mobile_label_map.get(k, k),
        label_visibility="collapsed",
    )
else:
    page = st.session_state["active_menu_page"]


# ==============================================================================
# ĐIỀU HƯỚNG 6 TRANG (CHỈ NẠP SHEET CẦN THIẾT CHO TỪNG TRANG)
# ==============================================================================
if page == "1. Lot Evaluation":
    render_page_banner(
        "Đánh giá Mẫu thực tế (Stage 2)",
        "Nhập kết quả chạy mẫu song song trên lô hóa chất cũ và mới để kiểm tra độ tương đồng theo tiêu chuẩn CLSI EP26-Ed2.",
        is_mobile=IS_MOBILE,
    )
    all_setups = load_all_setups()
    active_setups = all_setups[all_setups["is_selected"] == 1] if not all_setups.empty else pd.DataFrame()
    if active_setups.empty:
        st.warning("Chưa có cấu hình xét nghiệm nào. Vui lòng chọn mục **4. Parameter Setup** để thiết lập thông số ban đầu!", icon=":material/warning:")
    else:
        hist_df_master = load_stage2_history()
        render_stage2_workspace(active_setups, hist_df_master, is_mobile=IS_MOBILE)

elif page == "2. Evaluation History":
    render_page_banner(
        "Lịch sử Đánh giá Mẫu thực tế",
        "Tra cứu hồ sơ đánh giá Lot-to-Lot theo từng tháng và xuất biên bản báo cáo Word/PDF.",
        is_mobile=IS_MOBILE,
    )
    hist_df_master = load_stage2_history()
    all_setups = load_all_setups()
    render_history_workspace(hist_df_master, all_setups, is_mobile=IS_MOBILE)

elif page == "3. Lot Overview":
    render_page_banner(
        "Tổng quan LOT (Lot Overview)",
        "Tra cứu ngay số LOT mới nhất đang chạy trên từng máy, hoặc bấm vào từng phân hệ để xem danh sách.",
        is_mobile=IS_MOBILE,
    )
    hist_df_master = load_stage2_history()
    render_overview_workspace(hist_df_master, is_mobile=IS_MOBILE)

elif page == "4. Parameter Setup":
    render_page_banner(
        "Cấu hình Thông số (Stage 1)",
        "Thiết lập nồng độ đích, TEa%, Swrl% và Sr% để hệ thống tra bảng tính số lượng mẫu (n), lực thống kê (Power) và giới hạn từ chối (RL).",
        is_mobile=IS_MOBILE,
    )
    all_setups = load_all_setups()
    render_stage1_workspace(all_setups, is_mobile=IS_MOBILE)

elif page == "5. Test Directory":
    render_page_banner(
        "Danh mục Xét nghiệm đã lưu (Test Directory)",
        "Quản lý thông số cấu hình Stage 1: Dòng ở trạng thái Active sẽ được sử dụng ở mục 1. Lot Evaluation, dòng Inactive sẽ tạm ngưng sử dụng.",
        is_mobile=IS_MOBILE,
    )
    all_setups = load_all_setups()
    render_directory_workspace(all_setups, is_mobile=IS_MOBILE)

elif page == "6. Trash":
    render_page_banner(
        f"Thùng rác ({trash_count} đợt đã xóa)",
        "Khôi phục các biên bản đánh giá Lot-to-Lot đã xóa về lại Lịch sử hoặc xóa vĩnh viễn khỏi cơ sở dữ liệu.",
        is_mobile=IS_MOBILE,
    )
    render_trash_workspace(trash_df_master, is_mobile=IS_MOBILE)
