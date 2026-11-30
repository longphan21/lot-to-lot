import pandas as pd
import streamlit as st

from database import permanently_delete_stage2_evaluation, restore_stage2_evaluation
from ui_helpers import clean_lot_str, queue_popup, render_html


def render_trash_workspace(trash_df_master: pd.DataFrame, is_mobile: bool = False):
    if trash_df_master.empty:
        with st.container(border=True):
            st.info("Thùng rác hiện đang trống.", icon=":material/info:")
        return

    trash_kw = st.text_input(
        "Tìm kiếm trong thùng rác:",
        placeholder="🔍 Lọc trong thùng rác (Ngày, Tên XN, Máy, Hóa chất, số LOT)...",
        key="search_trash_top",
        label_visibility="collapsed"
    ).strip().lower()

    trash_df = trash_df_master.copy()
    grouped_trash = list(trash_df.groupby('created_at', sort=False))
    search_tokens = trash_kw.split() if trash_kw else []

    shown_count = 0
    for c_at, group in grouped_trash:
        first = group.iloc[0]
        dt_parsed = pd.to_datetime(first['eval_date'], errors='coerce')
        disp_date = dt_parsed.strftime('%d/%m/%Y') if pd.notna(dt_parsed) else str(first.get('eval_date', ''))
        t_name = str(first.get('test_name', '')).strip()
        mach = str(first.get('machine', '')).strip()
        l_old_tr = clean_lot_str(first.get('lot_old', ''))
        l_new_tr = clean_lot_str(first.get('lot_new', ''))
        reagent = str(first.get('reagent_name', '')).strip()
        if reagent.lower() == 'nan':
            reagent = ''
        reagent_str = f" ({reagent})" if reagent else ""

        if search_tokens:
            blob = f"{disp_date} {t_name} {mach} {reagent} {l_old_tr} {l_new_tr}".lower()
            if not all(tok in blob for tok in search_tokens):
                continue

        shown_count += 1
        with st.container(border=True):
            if is_mobile:
                render_html(f"""
                <div class="m-card-head" style="margin-bottom:4px;">
                    <div class="m-card-title">🗑️ {t_name}{reagent_str}</div>
                    <span class="date-pill">{disp_date}</span>
                </div>
                <div class="m-card-meta" style="margin-bottom:8px;">
                    🖨️ <b>{mach}</b><br>
                    LOT: <span class="lot-pill">{l_old_tr} ➔ {l_new_tr}</span>
                </div>
                """)
                tc1, tc2 = st.columns(2)
                with tc1:
                    if st.button(":material/restore: Khôi phục", type="primary", key=f"restore_{c_at}", use_container_width=True):
                        restore_stage2_evaluation(c_at)
                        queue_popup(
                            "Khôi phục thành công!",
                            f"Đã khôi phục đợt đánh giá <b>{t_name}{reagent_str}</b> ngày <b>{disp_date}</b> (LOT: {l_old_tr} ➔ {l_new_tr}) về lại mục <b>2. Evaluation History</b>.",
                            "success"
                        )
                        st.rerun()
                with tc2:
                    if st.button(":material/delete_forever: Xóa hẳn", key=f"perm_del_{c_at}", use_container_width=True):
                        permanently_delete_stage2_evaluation(c_at)
                        queue_popup(
                            "Đã xóa vĩnh viễn!",
                            f"Đã xóa vĩnh viễn đợt đánh giá <b>{t_name}{reagent_str}</b> ngày <b>{disp_date}</b> khỏi Thùng rác.",
                            "error"
                        )
                        st.rerun()
            else:
                c_trash1, c_restore, c_delete = st.columns([3.2, 1, 1], vertical_alignment="center")
                with c_trash1:
                    render_html(f"""
                    <div style="font-size:0.84rem; color:#0A2540;">
                        <span class="date-pill">{disp_date}</span> &nbsp;|&nbsp;
                        <strong>{t_name}</strong>{reagent_str} &nbsp;|&nbsp;
                        <span style="color:#475569;">{mach}</span> &nbsp;|&nbsp;
                        LOT: <span class="lot-pill">{l_old_tr} ➔ {l_new_tr}</span>
                    </div>
                    """)
                with c_restore:
                    if st.button(":material/restore: Khôi phục", type="primary", key=f"restore_{c_at}", use_container_width=True):
                        restore_stage2_evaluation(c_at)
                        queue_popup(
                            "Khôi phục thành công!",
                            f"Đã khôi phục đợt đánh giá <b>{t_name}{reagent_str}</b> ngày <b>{disp_date}</b> (LOT: {l_old_tr} ➔ {l_new_tr}) về lại mục <b>2. Evaluation History</b>.",
                            "success"
                        )
                        st.rerun()
                with c_delete:
                    if st.button(":material/delete_forever: Xóa hẳn", key=f"perm_del_{c_at}", use_container_width=True):
                        permanently_delete_stage2_evaluation(c_at)
                        queue_popup(
                            "Đã xóa vĩnh viễn!",
                            f"Đã xóa vĩnh viễn đợt đánh giá <b>{t_name}{reagent_str}</b> ngày <b>{disp_date}</b> khỏi Thùng rác.",
                            "error"
                        )
                        st.rerun()

    if shown_count == 0:
        st.warning(f"Không tìm thấy bản ghi nào trong thùng rác khớp với từ khóa **'{trash_kw}'**.", icon=":material/search_off:")
