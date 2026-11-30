import base64
import json
import os
import re
import subprocess
import tempfile
import urllib.request
from datetime import date

import streamlit as st

from database import delete_specific_setup, delete_stage2_evaluation
from report_generator import generate_report_docx

# 1. Link thư mục Google Drive lưu biên bản Word:
DRIVE_FOLDER_URL = "https://drive.google.com/drive/folders/1Bsrb3rxJNYFdAIFgaPm8nMSeEe5nk0km?usp=sharing"

# 2. Link Web App URL của Google Apps Script:
APPS_SCRIPT_URL = "https://script.google.com/macros/s/AKfycbycG9IcKnNAcnFxyFYQGeglISyKNya3dS4VX251seSpMm8gWyGKBzr2xE_hm9ADp-nwVQ/exec"

_dialog_decorator = getattr(st, "dialog", getattr(st, "experimental_dialog", None))


def render_html(html_str: str):
    """Xóa khoảng trắng đầu dòng để Streamlit luôn hiển thị đúng HTML."""
    clean_html = "\n".join(line.lstrip() for line in html_str.splitlines() if line.strip())
    st.markdown(clean_html, unsafe_allow_html=True)


def clean_lot_str(val) -> str:
    """Làm sạch mã LOT/SID nếu dữ liệu cũ trên Sheet bị dính đuôi .0 do ép kiểu số."""
    s = str(val).strip()
    if s.endswith(".0") and s[:-2].replace("-", "").isdigit():
        return s[:-2]
    return s


def build_report_filename(test_name: str, machine: str, reagent: str, display_date_str: str) -> str:
    """Đổi tên file: Tên XN - Tên máy - Loại hóa chất (nếu có) - Ngày đánh giá.docx"""
    def _clean(s: str) -> str:
        return re.sub(r'[\\/*?:"<>|]+', '-', str(s).strip())

    t_clean = _clean(test_name)
    m_clean = _clean(machine)
    d_clean = _clean(display_date_str)
    r_clean = _clean(reagent) if reagent and str(reagent).strip().lower() != "nan" else ""

    if r_clean:
        return f"{t_clean} - {m_clean} - {r_clean} - {d_clean}.docx"
    return f"{t_clean} - {m_clean} - {d_clean}.docx"


def upload_word_to_drive(docx_bytes: bytes, filename: str):
    """Tự động đẩy file Word lên thư mục Google Drive cá nhân qua Apps Script."""
    if "DÁN_LINK" in DRIVE_FOLDER_URL or "DÁN_LINK" in APPS_SCRIPT_URL:
        queue_popup(
            "Chưa cấu hình Google Drive",
            "Hãy dán link thư mục Drive và Apps Script vào đầu file <code>ui_helpers.py</code> để sử dụng tính năng lưu lên Drive.",
            "warning"
        )
        return
    try:
        payload = json.dumps({
            "folderUrl": DRIVE_FOLDER_URL,
            "fileName": filename,
            "mimeType": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "fileBase64": base64.b64encode(docx_bytes).decode("utf-8")
        }).encode("utf-8")
        req = urllib.request.Request(APPS_SCRIPT_URL, data=payload, headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=25)
        queue_popup(
            "Đã lưu lên Google Drive!",
            f"File <b>{filename}</b> đã được tải lên thư mục Google Drive của bạn thành công.",
            "success"
        )
    except Exception as e:
        queue_popup(
            "Lỗi lưu lên Google Drive",
            f"Không thể đẩy file <b>{filename}</b> lên Google Drive: {e}",
            "error"
        )


@st.cache_data(ttl=3600, show_spinner=False)
def get_cached_report_docx_bytes(
    eval_date_str, test_name, unit, machine, machine_id, reagent_name, lot_old, lot_new, setup_df, group_df
) -> bytes:
    """Lưu bộ nhớ đệm (cache) cho file Word đã tạo."""
    docx_io = generate_report_docx(
        eval_date_str, test_name, unit, machine, machine_id,
        reagent_name, lot_old, lot_new, setup_df, group_df
    )
    return docx_io.getvalue()


def convert_docx_to_pdf_bytes(docx_bytes):
    with tempfile.TemporaryDirectory() as tmpdir:
        docx_path = os.path.join(tmpdir, "report.docx")
        pdf_path = os.path.join(tmpdir, "report.pdf")
        with open(docx_path, "wb") as f:
            f.write(docx_bytes)
        try:
            subprocess.run(
                ['libreoffice', '--headless', '--convert-to', 'pdf', docx_path, '--outdir', tmpdir],
                check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE
            )
        except FileNotFoundError:
            try:
                subprocess.run(
                    ['soffice', '--headless', '--convert-to', 'pdf', docx_path, '--outdir', tmpdir],
                    check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE
                )
            except Exception:
                return None
        except Exception:
            return None
        if os.path.exists(pdf_path):
            with open(pdf_path, "rb") as f:
                return f.read()
    return None


# ==============================================================================
# STATE PERSISTENCE & STEP-BY-STEP LOCKING HELPERS
# ==============================================================================
def persistent_selectbox(
    container,
    label: str,
    options: list,
    persist_key: str,
    default_value=None,
    format_func=None,
    disabled: bool = False,
    on_value_change=None,
    label_visibility: str = "visible",
):
    """Selectbox có State Persistence — không bao giờ reset về dòng đầu khi Save hay đổi tab."""
    if not options:
        return None

    saved_val = st.session_state.get(persist_key)
    if saved_val not in options:
        if default_value is not None and default_value in options:
            saved_val = default_value
        else:
            saved_val = options[0]
        st.session_state[persist_key] = saved_val

    w_key = f"_w_{persist_key}"
    st.session_state[w_key] = saved_val

    def _handle_change():
        new_val = st.session_state.get(w_key)
        if new_val in options:
            st.session_state[persist_key] = new_val
            if on_value_change is not None:
                on_value_change(new_val)

    kwargs = {
        "label": label,
        "options": options,
        "key": w_key,
        "disabled": disabled,
        "on_change": _handle_change,
        "label_visibility": label_visibility,
    }
    if format_func is not None:
        kwargs["format_func"] = format_func

    val = container.selectbox(**kwargs)
    if val in options:
        st.session_state[persist_key] = val
    return val


def persistent_text_input(
    container,
    label: str,
    persist_key: str,
    default_value: str = "",
    placeholder: str = "",
    disabled: bool = False,
) -> str:
    """Text input có State Persistence — giữ nguyên giá trị khi Save, đóng popup hoặc đổi tab."""
    if persist_key not in st.session_state:
        st.session_state[persist_key] = default_value

    w_key = f"_w_{persist_key}"
    st.session_state[w_key] = str(st.session_state[persist_key] or "")

    def _handle_change():
        st.session_state[persist_key] = str(st.session_state.get(w_key, ""))

    val = container.text_input(
        label,
        placeholder=placeholder,
        key=w_key,
        disabled=disabled,
        on_change=_handle_change,
    )
    st.session_state[persist_key] = str(val or "")
    return str(val or "").strip()


def persistent_date_input(
    container,
    label: str,
    persist_key: str,
    default_value: date = None,
    disabled: bool = False,
) -> date:
    """Date input có State Persistence."""
    fallback = default_value if isinstance(default_value, date) else date.today()
    if persist_key not in st.session_state or not isinstance(st.session_state[persist_key], date):
        st.session_state[persist_key] = fallback

    w_key = f"_w_{persist_key}"
    st.session_state[w_key] = st.session_state[persist_key]

    def _handle_change():
        picked = st.session_state.get(w_key)
        if isinstance(picked, date):
            st.session_state[persist_key] = picked

    val = container.date_input(
        label,
        key=w_key,
        format="DD/MM/YYYY",
        disabled=disabled,
        on_change=_handle_change,
    )
    if isinstance(val, date):
        st.session_state[persist_key] = val
        return val
    return fallback


def render_step_lock_header(
    title_md: str,
    lock_key: str,
    step_label: str = "Thông tin",
    is_mobile: bool = False,
) -> bool:
    """Thanh tiêu đề bước kèm nút Khóa / Mở khóa (Step-by-Step Locking)."""
    if lock_key not in st.session_state:
        st.session_state[lock_key] = False

    is_locked = bool(st.session_state[lock_key])

    def _toggle_lock():
        st.session_state[lock_key] = not bool(st.session_state.get(lock_key, False))

    lock_suffix = " &nbsp; `🔒 Đã khóa`" if is_locked else ""
    btn_label = (
        f":material/lock_open: Mở khóa {step_label}"
        if is_locked
        else f":material/lock: Khóa {step_label}"
    )

    if is_mobile:
        st.markdown(f"{title_md}{lock_suffix}")
        st.button(
            btn_label,
            key=f"_btn_lock_{lock_key}",
            type="primary" if is_locked else "secondary",
            use_container_width=True,
            on_click=_toggle_lock,
        )
    else:
        hdr_l, hdr_r = st.columns([3.6, 1.4], vertical_alignment="center")
        with hdr_l:
            st.markdown(f"{title_md}{lock_suffix}")
        with hdr_r:
            st.button(
                btn_label,
                key=f"_btn_lock_{lock_key}",
                type="primary" if is_locked else "secondary",
                use_container_width=True,
                on_click=_toggle_lock,
            )

    return is_locked


# ==============================================================================
# HỆ THỐNG POP-UP DIALOG HIỂN THỊ GIỮA MÀN HÌNH
# ==============================================================================
def queue_popup(title: str, message: str, status_type: str = "success"):
    """Lưu thông tin Pop-up vào session_state trước khi st.rerun() để không bị mất thông báo."""
    st.session_state["pending_popup"] = {
        "title": title,
        "message": message,
        "status_type": status_type
    }


if _dialog_decorator is not None:
    @_dialog_decorator("Thông báo hệ thống")
    def _show_notification_modal(title: str, message: str, status_type: str):
        icon_map = {
            "success": ("✅", "#15803D", "#DCFCE7", "#86EFAC"),
            "warning": ("⚠️", "#B45309", "#FEF3C7", "#FDE68A"),
            "error": ("🗑️", "#B91C1C", "#FEE2E2", "#FCA5A5"),
            "info": ("ℹ️", "#0369A1", "#E0F2FE", "#BAE6FD")
        }
        ic, color_text, bg_box, border_box = icon_map.get(status_type, icon_map["success"])

        render_html(f"""
        <div style="background-color:{bg_box}; border:1.5px solid {border_box}; border-radius:10px; padding:16px; text-align:center; margin-bottom:14px;">
            <div style="font-size:2rem; line-height:1.1; margin-bottom:8px;">{ic}</div>
            <div style="color:{color_text}; font-size:1.02rem; font-weight:800; margin-bottom:6px;">{title}</div>
            <div style="color:#0A2540; font-size:0.86rem; font-weight:500; line-height:1.45;">{message}</div>
        </div>
        """)
        if st.button("OK", type="primary", use_container_width=True, key="popup_ok_btn"):
            st.rerun()

    @_dialog_decorator("Tùy chọn Xuất file Word")
    def export_word_modal(docx_bytes: bytes, filename: str, key_suffix: str = ""):
        render_html(f"""
        <div style="background-color:#F4FBF6; border:1.5px solid #C8E6C9; border-radius:8px; padding:12px 16px; margin-bottom:16px; color:#0A2540; font-size:0.9rem;">
            📄 <strong>Tên file chuẩn:</strong><br>
            <code style="font-size:0.84rem; color:#1B5E20; word-break:break-all;">{filename}</code>
        </div>
        <div style="font-size:0.86rem; font-weight:600; color:#0A2540; margin-bottom:10px; text-align:center;">
            Vui lòng chọn thao tác xuất file bên dưới:
        </div>
        """)

        c1, c2, c3 = st.columns(3)
        with c1:
            if st.download_button(
                label="📥 Tải về máy",
                data=docx_bytes,
                file_name=filename,
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                use_container_width=True,
                key=f"modal_dl_word_{key_suffix}"
            ):
                queue_popup(
                    "Đã tải file về máy!",
                    f"File <b>{filename}</b> đã được tải xuống máy tính của bạn.",
                    "success"
                )
                st.rerun()
        with c2:
            if st.button("☁️ Up lên Drive", type="primary", use_container_width=True, key=f"modal_up_drive_{key_suffix}"):
                with st.spinner("Đang tải file lên Google Drive..."):
                    upload_word_to_drive(docx_bytes, filename)
                st.rerun()
        with c3:
            if st.button("❌ Hủy", use_container_width=True, key=f"modal_cancel_word_{key_suffix}"):
                st.rerun()

    @_dialog_decorator("Xác nhận xóa đợt đánh giá")
    def confirm_delete_eval_modal(created_at: str, t_name: str, display_date_str: str, l_old: str, l_new: str):
        render_html(f"""
        <div style="background-color:#FEF3C7; border:1.5px solid #FDE68A; border-radius:10px; padding:14px 16px; margin-bottom:14px;">
            <div style="color:#B45309; font-size:0.95rem; font-weight:800; margin-bottom:6px;">⚠️ Bạn có chắc chắn muốn xóa đợt đánh giá này?</div>
            <div style="color:#0A2540; font-size:0.84rem; line-height:1.5;">
                • <strong>Xét nghiệm:</strong> {t_name}<br>
                • <strong>Ngày thực hiện:</strong> {display_date_str}<br>
                • <strong>Chuyển đổi LOT:</strong> <code>{l_old} ➔ {l_new}</code><br>
                <span style="color:#475569; font-size:0.78rem;">(Dữ liệu sau khi xóa sẽ được chuyển vào mục <b>6. Trash</b> ở thanh menu bên trái để khôi phục khi cần)</span>
            </div>
        </div>
        """)
        c_yes, c_no = st.columns(2)
        with c_yes:
            if st.button(":material/check: Xác nhận xóa", type="primary", use_container_width=True, key=f"modal_yes_{created_at}"):
                delete_stage2_evaluation(created_at)
                queue_popup(
                    "Đã chuyển vào Thùng rác",
                    f"Đợt đánh giá <b>{t_name}</b> ngày <b>{display_date_str}</b> (LOT: {l_old} ➔ {l_new}) đã được chuyển vào mục <b>6. Trash</b>.",
                    "warning"
                )
                st.rerun()
        with c_no:
            if st.button(":material/close: Hủy", use_container_width=True, key=f"modal_no_{created_at}"):
                st.rerun()

    @_dialog_decorator("Xác nhận xóa cấu hình Stage 1")
    def confirm_delete_setup_modal(del_test: str, del_mach: str):
        render_html(f"""
        <div style="background-color:#FEE2E2; border:1.5px solid #FCA5A5; border-radius:10px; padding:14px 16px; margin-bottom:14px;">
            <div style="color:#B91C1C; font-size:0.95rem; font-weight:800; margin-bottom:6px;">⚠️ Xác nhận xóa cấu hình xét nghiệm?</div>
            <div style="color:#0A2540; font-size:0.84rem; line-height:1.5;">
                Bạn đang chuẩn bị xóa cấu hình <strong>{del_test}</strong> trên máy <strong>{del_mach}</strong> khỏi cơ sở dữ liệu.
            </div>
        </div>
        """)
        c_yes, c_no = st.columns(2)
        with c_yes:
            if st.button(":material/delete: Xác nhận xóa", type="primary", use_container_width=True, key="modal_del_setup_yes"):
                delete_specific_setup(del_test, del_mach)
                queue_popup(
                    "Đã xóa cấu hình",
                    f"Đã xóa cấu hình xét nghiệm <b>{del_test}</b> ({del_mach}) khỏi Database.",
                    "error"
                )
                st.rerun()
        with c_no:
            if st.button(":material/close: Hủy", use_container_width=True, key="modal_del_setup_no"):
                st.rerun()


def render_pending_popup():
    """Kiểm tra và bật Pop-up hoặc Toast ngay khi trang vừa tải lại sau thao tác."""
    if "pending_toast" in st.session_state and st.session_state["pending_toast"]:
        toast_msg = st.session_state.pop("pending_toast")
        if hasattr(st, "toast"):
            st.toast(toast_msg)
    if "pending_popup" in st.session_state and st.session_state["pending_popup"] is not None:
        data = st.session_state.pop("pending_popup")
        if _dialog_decorator is not None:
            _show_notification_modal(data["title"], data["message"], data["status_type"])
        else:
            st.success(f"**{data['title']}**: {data['message']}")


# ==============================================================================
# CSS & THÀNH PHẦN GIAO DIỆN DÙNG CHUNG
# ==============================================================================
@st.cache_data(show_spinner=False)
def _load_css_parts(css_path: str, file_mtime: float) -> tuple[str, str]:
    with open(css_path, "r", encoding="utf-8") as f:
        raw = f.read()
    marker = "/* === MOBILE_OVERRIDE === */"
    if marker in raw:
        base_css, mobile_css = raw.split(marker, 1)
        return base_css, mobile_css
    return raw, ""


def inject_custom_css(is_mobile: bool = False):
    css_path = os.path.join(os.path.dirname(__file__), "styles.css")
    if not os.path.exists(css_path):
        return
    base_css, mobile_css = _load_css_parts(css_path, os.path.getmtime(css_path))
    full_css = f"{base_css}\n{mobile_css}" if is_mobile else base_css
    render_html(f"<style>\n{full_css}\n</style>")


def render_page_banner(title: str, desc: str, is_mobile: bool = False):
    desc_html = f'<div class="page-banner-desc">{desc}</div>' if (desc and not is_mobile) else ""
    render_html(f"""
    <div class="page-banner">
        <div class="page-banner-title">{title}</div>
        {desc_html}
    </div>
    """)


def format_status_badge_html(status_val: str) -> str:
    s = str(status_val).strip().upper()
    if s in ("PASS", "ĐẠT", "✅ ĐẠT"):
        return '<span class="status-badge badge-pass">✓ Đạt</span>'
    if s in ("FAIL", "TRƯỢT", "KHÔNG ĐẠT", "❌ TRƯỢT"):
        return '<span class="status-badge badge-fail">✕ Không đạt</span>'
    return f'<span class="status-badge badge-warn">! {status_val}</span>'
