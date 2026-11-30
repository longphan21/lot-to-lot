import pandas as pd
import streamlit as st

from connection import get_spreadsheet
from database import (
    STAGE1_HEADERS,
    delete_specific_setup,
    import_stage1_from_dataframe,
    load_all_setups,
)
from ui_helpers import (
    _dialog_decorator,
    clean_lot_str,
    confirm_delete_setup_modal,
    queue_popup,
    render_html,
)


def _update_setup_active_status(id_to_status_map: dict):
    """Cập nhật trạng thái Active (1) / Inactive (0) trực tiếp lên Google Sheets (RAW mode)."""
    sh = get_spreadsheet()
    ws = sh.worksheet("stage1_setup")
    rows = ws.get_all_values()
    if not rows or len(rows) <= 1:
        return
    headers = rows[0]
    data = []
    for r in rows[1:]:
        if not any(str(cell).strip() for cell in r):
            continue
        row_dict = {h: (r[i] if i < len(r) else "") for i, h in enumerate(headers) if h}
        r_id = str(row_dict.get("id", "")).strip()
        if r_id in id_to_status_map:
            row_dict["is_selected"] = 1 if id_to_status_map[r_id] else 0
        data.append(row_dict)
    ws.clear()
    if data:
        df_to_save = pd.DataFrame(data).reindex(columns=STAGE1_HEADERS).fillna("")
        ws.update([STAGE1_HEADERS] + df_to_save.values.tolist(), value_input_option="RAW")
    else:
        ws.append_row(STAGE1_HEADERS, value_input_option="RAW")
    load_all_setups.clear()


def render_directory_workspace(all_setups: pd.DataFrame, is_mobile: bool = False):
    with st.expander(":material/upload_file: Khôi phục / Import dữ liệu từ file (.csv, .xlsx)", expanded=False):
        uploaded_file = st.file_uploader("Kéo thả file dữ liệu đã xuất từ hệ thống vào đây", type=["csv", "xlsx"])
        if uploaded_file is not None:
            try:
                df_import = pd.read_csv(uploaded_file) if uploaded_file.name.endswith(".csv") else pd.read_excel(uploaded_file)
                if "test_name" in df_import.columns and "target_conc" in df_import.columns:
                    st.info(f"Phát hiện **{len(df_import)}** dòng cấu hình hợp lệ.", icon=":material/info:")
                    if st.button(":material/check_circle: Bắt đầu Import Dữ liệu", type="primary", use_container_width=True):
                        imported_cnt = import_stage1_from_dataframe(df_import)
                        queue_popup(
                            "Import dữ liệu thành công!",
                            f"Đã khôi phục và cập nhật thành công <b>{imported_cnt}</b> dòng cấu hình Stage 1 vào cơ sở dữ liệu.",
                            "success"
                        )
                        st.rerun()
                else:
                    st.error("File không đúng định dạng!", icon=":material/error:")
            except Exception as e:
                st.error(f"Lỗi đọc file: {e}", icon=":material/error:")

    if all_setups.empty:
        st.info("Chưa có cấu hình xét nghiệm nào được lưu.", icon=":material/info:")
        return

    with st.container(border=True):
        if is_mobile:
            st.markdown("#### :material/table_chart: Stage 1 Parameter Directory")
            dir_kw = st.text_input(
                "Tìm kiếm cấu hình:",
                placeholder="🔍 Tìm theo tên XN hoặc máy...",
                key="dir_search_m",
                label_visibility="collapsed",
            ).strip().lower()
            df_dir_view = all_setups.copy()
            if dir_kw:
                df_dir_view = df_dir_view[
                    df_dir_view["test_name"].astype(str).str.lower().str.contains(dir_kw, na=False)
                    | df_dir_view["machine"].astype(str).str.lower().str.contains(dir_kw, na=False)
                ]
            cards_dir = []
            for _, r in df_dir_view.iterrows():
                t_name = str(r.get("test_name", "")).strip()
                mach = str(r.get("machine", "")).strip()
                unit_val = str(r.get("unit", "")).strip()
                target_val = f"{float(r.get('target_conc', 0)):g}"
                tea_val = f"{float(r.get('tea_pct', 0)):g}%"
                rl_val = f"{float(r.get('rejection_limit', 0)):g}%"
                n_samp = int(float(r.get("n_samples", 0)))
                is_sel = int(float(r.get("is_selected", 1))) == 1
                st_badge = '<span class="status-badge badge-pass">✓ Active</span>' if is_sel else '<span class="status-badge badge-warn">⏸ Inactive</span>'
                cards_dir.append(f"""
                <div class="m-card" style="{'opacity:0.6;' if not is_sel else ''}">
                    <div class="m-card-head">
                        <div class="m-card-title">{t_name} • {target_val} {unit_val}</div>
                        {st_badge}
                    </div>
                    <div class="m-card-meta">
                        🖨️ <b>{mach}</b> &nbsp;|&nbsp; TEa: <b>{tea_val}</b> &nbsp;|&nbsp; RL: <b style="color:#1B5E20;">{rl_val}</b> &nbsp;|&nbsp; n = <b>{n_samp}</b>
                    </div>
                </div>
                """)
            render_html("".join(cards_dir) if cards_dir else '<div class="search-result-pill">Không tìm thấy cấu hình phù hợp.</div>')
        else:
            c_title, c_export = st.columns([3.5, 1])
            with c_title:
                st.markdown("#### :material/table_chart: Stage 1 Parameter Directory")
            with c_export:
                csv_backup = all_setups.to_csv(index=False).encode("utf-8-sig")
                st.download_button(
                    label=":material/download: Export CSV",
                    data=csv_backup,
                    file_name="Stage1_Parameter_Setup_Backup.csv",
                    mime="text/csv",
                    use_container_width=True
                )

            dir_rows_html = []
            for _, r in all_setups.iterrows():
                t_name = str(r.get("test_name", "")).strip()
                mach = str(r.get("machine", "")).strip()
                mach_id = clean_lot_str(r.get("machine_id", ""))
                unit_val = str(r.get("unit", "")).strip()
                target_val = f"{float(r.get('target_conc', 0)):g}"

                tea_val = f"{float(r.get('tea_pct', 0)):g}%"
                swrl_val = f"{float(r.get('swrl_pct', 0)):g}%"
                sr_val = f"{float(r.get('sr_pct', 0)):g}%"
                cd_swrl_val = f"{float(r.get('cd_swrl', 0)):g}"
                sr_swrl_val = f"{float(r.get('sr_swrl', 0)):g}"
                k_val = f"{float(r.get('k_factor', 0)):g}"
                power_val = f"{float(r.get('power_achieve', 0)):.3f}".rstrip("0").rstrip(".")
                rl_val = f"{float(r.get('rejection_limit', 0)):g}%"

                n_samp = int(float(r.get("n_samples", 0)))
                is_sel = int(float(r.get("is_selected", 1))) == 1

                if is_sel:
                    status_badge = '<span class="status-badge badge-pass">✓ Active</span>'
                    row_style = ""
                else:
                    status_badge = '<span class="status-badge badge-warn">⏸ Inactive</span>'
                    row_style = 'style="opacity: 0.55; background-color: #F8FAFC;"'

                cell_bold_center = 'class="text-center" style="font-weight:700; color:#0A2540; vertical-align:middle;"'
                cell_rl_highlight = 'class="text-center" style="font-weight:800; color:#1B5E20; background-color:#F1F8F3; vertical-align:middle;"'

                dir_rows_html.append(f"""
                <tr {row_style}>
                    <td class="text-center" style="font-weight:700; color:#0A2540; vertical-align:middle;">{t_name}</td>
                    <td class="text-center" style="vertical-align:middle;">{mach}</td>
                    <td class="text-center" style="vertical-align:middle; color:#475569;">{mach_id}</td>
                    <td class="text-center" style="font-weight:600; vertical-align:middle;">{target_val}</td>
                    <td class="text-center" style="vertical-align:middle; color:#475569;">{unit_val}</td>
                    <td {cell_bold_center}>{tea_val}</td>
                    <td {cell_bold_center}>{swrl_val}</td>
                    <td {cell_bold_center}>{sr_val}</td>
                    <td {cell_bold_center}>{cd_swrl_val}</td>
                    <td {cell_bold_center}>{sr_swrl_val}</td>
                    <td {cell_bold_center}>{k_val}</td>
                    <td {cell_bold_center}>{power_val}</td>
                    <td {cell_rl_highlight}>{rl_val}</td>
                    <td class="text-center" style="font-weight:600; vertical-align:middle;">{n_samp}</td>
                    <td class="text-center" style="vertical-align:middle;">{status_badge}</td>
                </tr>
                """)

            th_style = 'class="text-center" style="font-weight:700; color:#0A2540; vertical-align:middle;"'
            th_key_style = 'class="text-center" style="font-weight:800; color:#1B5E20; background-color:#DCFCE7; vertical-align:middle;"'

            render_html(f"""
            <div class="lab-table-wrapper" style="max-height: 460px;">
                <table class="lab-table">
                    <thead>
                        <tr>
                            <th {th_style}>Test Name</th>
                            <th {th_style}>Analyzer</th>
                            <th {th_style}>Machine ID</th>
                            <th {th_style}>Target Conc.</th>
                            <th {th_style}>Unit</th>
                            <th {th_key_style}>TEa%</th>
                            <th {th_key_style}>Swrl</th>
                            <th {th_key_style}>Sr</th>
                            <th {th_key_style}>CD/Swrl</th>
                            <th {th_key_style}>Sr/Swrl</th>
                            <th {th_key_style}>K</th>
                            <th {th_key_style}>Power Achieve</th>
                            <th {th_key_style}>Rejection Limit</th>
                            <th {th_style}>Samples (n)</th>
                            <th {th_style}>Status</th>
                        </tr>
                    </thead>
                    <tbody>
                        {"".join(dir_rows_html)}
                    </tbody>
                </table>
            </div>
            """)

    col_toggle_box, col_del_box = (st.container(), st.container()) if is_mobile else st.columns(2)

    with col_toggle_box:
        with st.container(border=True):
            st.markdown("#### :material/toggle_on: Bật / Tắt trạng thái sử dụng (Active / Inactive)")
            t_col1, t_col2 = st.columns(2)
            with t_col1:
                tg_test = st.selectbox("Chọn Xét nghiệm:", all_setups["test_name"].unique(), key="tg_test_sel")
            with t_col2:
                tg_mach_list = all_setups[all_setups["test_name"] == tg_test]["machine"].unique()
                tg_mach = st.selectbox("Chọn Máy:", tg_mach_list, key="tg_mach_sel")

            sub_rows_tg = all_setups[
                (all_setups["test_name"] == tg_test) & (all_setups["machine"] == tg_mach)
            ].reset_index(drop=True)

            level_options = ["Tất cả các mức nồng độ"]
            level_id_map = {"Tất cả các mức nồng độ": sub_rows_tg["id"].astype(str).tolist()}

            for _, sr in sub_rows_tg.iterrows():
                st_txt = "Active" if int(float(sr.get("is_selected", 1))) == 1 else "Inactive"
                lbl = f"Mức {float(sr['target_conc']):g} {sr['unit']} (Đang: {st_txt})"
                level_options.append(lbl)
                level_id_map[lbl] = [str(sr["id"])]

            tg_level_choice = st.selectbox("Phạm vi áp dụng:", level_options, key="tg_level_sel")
            target_ids = level_id_map[tg_level_choice]

            btn_act, btn_inact = st.columns(2)
            with btn_act:
                if st.button(":material/check_circle: Bật Active", type="primary", use_container_width=True, key="btn_set_active"):
                    _update_setup_active_status({rid: True for rid in target_ids})
                    queue_popup(
                        "Đã bật trạng thái Active!",
                        f"Cấu hình <b>{tg_test}</b> ({tg_mach}) — <i>{tg_level_choice}</i> đã được kích hoạt và sẵn sàng sử dụng ở mục <b>1. Lot Evaluation</b>.",
                        "success"
                    )
                    st.rerun()
            with btn_inact:
                if st.button(":material/pause_circle: Tắt Inactive", use_container_width=True, key="btn_set_inactive"):
                    _update_setup_active_status({rid: False for rid in target_ids})
                    queue_popup(
                        "Đã chuyển sang Inactive!",
                        f"Cấu hình <b>{tg_test}</b> ({tg_mach}) — <i>{tg_level_choice}</i> đã tạm ngưng sử dụng và được ẩn khỏi mục <b>1. Lot Evaluation</b>.",
                        "warning"
                    )
                    st.rerun()

    with col_del_box:
        with st.container(border=True):
            st.markdown("#### :material/delete_sweep: Xóa vĩnh viễn cấu hình khỏi Database")
            d_col1, d_col2 = st.columns(2)
            with d_col1:
                del_test = st.selectbox("Chọn XN cần xóa:", all_setups["test_name"].unique(), key="d_t1")
            with d_col2:
                del_mach_list = all_setups[all_setups["test_name"] == del_test]["machine"].unique()
                del_mach = st.selectbox("Chọn Máy cần xóa:", del_mach_list, key="d_m1")

            st.markdown(
                "<div style='font-size:0.78rem; color:#64748B; margin-bottom:10px;'>Lưu ý: Nếu chỉ muốn ẩn tạm thời dòng máy cũ, bạn nên dùng chức năng <b>Tắt Inactive</b> thay vì xóa.</div>",
                unsafe_allow_html=True,
            )

            if st.button(":material/delete: Xóa vĩnh viễn cấu hình này", use_container_width=True, key="btn_del_setup_perm"):
                if _dialog_decorator is not None:
                    confirm_delete_setup_modal(del_test, del_mach)
                else:
                    delete_specific_setup(del_test, del_mach)
                    queue_popup("Đã xóa cấu hình", f"Đã xóa cấu hình {del_test} - {del_mach}.", "error")
                    st.rerun()
