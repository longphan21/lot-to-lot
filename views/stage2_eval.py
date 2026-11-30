import re
from datetime import date

import pandas as pd
import streamlit as st

from clsi_engine import evaluate_stage2_level
from database import save_stage2_evaluation
from ui_helpers import (
    clean_lot_str,
    format_status_badge_html,
    persistent_date_input,
    persistent_selectbox,
    persistent_text_input,
    queue_popup,
    render_html,
    render_step_lock_header,
)


def _make_empty_samples_df(n_rows: int) -> pd.DataFrame:
    """Tạo bảng mẫu trống với đúng kiểu dữ liệu để mở bàn phím số gọn trên điện thoại."""
    n = max(1, int(n_rows))
    return pd.DataFrame({
        "SID (Mã mẫu)": pd.Series([""] * n, dtype="object"),
        "Kết quả LOT cũ": pd.Series([float("nan")] * n, dtype="float64"),
        "Kết quả LOT mới": pd.Series([float("nan")] * n, dtype="float64"),
    })


def _prepare_history_batches(hist_df: pd.DataFrame) -> pd.DataFrame:
    """Chuẩn hóa bảng lịch sử thành 1 dòng/đợt đánh giá, kèm trạng thái Đạt tổng thể, sắp xếp mới nhất lên đầu."""
    if hist_df is None or hist_df.empty:
        return pd.DataFrame()
    df = hist_df.copy()
    df["_reagent_clean"] = df["reagent_name"].fillna("").astype(str).str.strip()
    df.loc[df["_reagent_clean"].str.lower().isin(["nan", "none"]), "_reagent_clean"] = ""
    df["_test_clean"] = df["test_name"].fillna("").astype(str).str.strip()
    df["_mach_clean"] = df["machine"].fillna("").astype(str).str.strip()
    df["_eval_dt"] = pd.to_datetime(df["eval_date"], errors="coerce")
    df["_is_pass"] = df["status"].fillna("").astype(str).str.strip().str.upper() == "PASS"

    batch_pass = df.groupby("created_at", sort=False)["_is_pass"].all()
    batches = df.drop_duplicates(subset=["created_at"]).copy()
    batches["_overall_pass"] = batches["created_at"].map(batch_pass).fillna(False)
    batches = batches.sort_values(by=["_eval_dt", "created_at"], ascending=[False, False], na_position="last")
    return batches


def _get_saved_reagents_for_machine(hist_batches: pd.DataFrame, machine: str) -> list:
    """Lấy danh sách các loại hóa chất thay thế đã từng nhập cho dòng máy đang chọn."""
    if hist_batches.empty or not machine:
        return []
    m_key = str(machine).strip().lower()
    sub = hist_batches[
        (hist_batches["_mach_clean"].str.lower() == m_key) &
        (hist_batches["_reagent_clean"] != "")
    ]
    seen = set()
    result = []
    for val in sub["_reagent_clean"].tolist():
        k = val.lower()
        if k not in seen:
            seen.add(k)
            result.append(val)
    return result


def _lookup_latest_lot(hist_batches: pd.DataFrame, test_name: str, machine: str, reagent_name: str) -> str:
    """
    Tra cứu số LOT hiện tại đang sử dụng (lot_new của đợt đánh giá gần nhất):
    - Có loại hóa chất thay thế (Huyết học/HbA1c): tra theo (Dòng máy + Loại hóa chất).
    - Không có loại hóa chất thay thế (Sinh hóa/Miễn dịch): tra theo (Xét nghiệm + Dòng máy) với reagent_name trống.
    Ưu tiên đợt Đạt (PASS) gần nhất; nếu chưa có đợt Đạt nào thì lấy đợt gần nhất.
    """
    if hist_batches.empty or not machine:
        return ""
    m_key = str(machine).strip().lower()
    r_key = str(reagent_name or "").strip().lower()

    if r_key:
        sub = hist_batches[
            (hist_batches["_mach_clean"].str.lower() == m_key) &
            (hist_batches["_reagent_clean"].str.lower() == r_key)
        ]
    else:
        if not test_name:
            return ""
        t_key = str(test_name).strip().lower()
        sub = hist_batches[
            (hist_batches["_test_clean"].str.lower() == t_key) &
            (hist_batches["_mach_clean"].str.lower() == m_key) &
            (hist_batches["_reagent_clean"] == "")
        ]

    if sub.empty:
        return ""

    passed = sub[sub["_overall_pass"]]
    chosen_row = passed.iloc[0] if not passed.empty else sub.iloc[0]
    return clean_lot_str(chosen_row.get("lot_new", ""))


def render_stage2_workspace(active_setups: pd.DataFrame, hist_df_master: pd.DataFrame, is_mobile: bool = False):
    if "_persist_l2l_samples" not in st.session_state:
        st.session_state["_persist_l2l_samples"] = {}
    if "_seed_l2l_samples" not in st.session_state:
        st.session_state["_seed_l2l_samples"] = {}
    if "_l2l_row_ver" not in st.session_state:
        st.session_state["_l2l_row_ver"] = {}
    if "_l2l_clear_cnt" not in st.session_state:
        st.session_state["_l2l_clear_cnt"] = 0

    hist_batches = _prepare_history_batches(hist_df_master)

    def _sync_lot_fields(eval_test: str, eval_machine: str, reagent_choice: str, reagent_name: str, info_locked: bool):
        cur_sig = (eval_test, eval_machine, reagent_choice, reagent_name)
        if "_last_l2l_lookup_sig" not in st.session_state:
            st.session_state["_last_l2l_lookup_sig"] = cur_sig
            if "_persist_l2l_lot_old" not in st.session_state:
                st.session_state["_persist_l2l_lot_old"] = ""
            if "_persist_l2l_lot_new" not in st.session_state:
                st.session_state["_persist_l2l_lot_new"] = ""
            return

        if not info_locked and cur_sig != st.session_state["_last_l2l_lookup_sig"]:
            prev_t, prev_m, prev_rc, _prev_rn = st.session_state["_last_l2l_lookup_sig"]
            auto_old_lot = _lookup_latest_lot(hist_batches, eval_test, eval_machine, reagent_name)
            if reagent_choice == "__NEW__":
                if prev_rc != "__NEW__" or prev_t != eval_test or prev_m != eval_machine:
                    st.session_state["_persist_l2l_lot_old"] = auto_old_lot
                    st.session_state["_persist_l2l_lot_new"] = ""
                elif auto_old_lot:
                    st.session_state["_persist_l2l_lot_old"] = auto_old_lot
            else:
                st.session_state["_persist_l2l_lot_old"] = auto_old_lot
                if (prev_t, prev_m, prev_rc) != (eval_test, eval_machine, reagent_choice):
                    st.session_state["_persist_l2l_lot_new"] = ""
            st.session_state["_last_l2l_lookup_sig"] = cur_sig

    with st.container(border=True):
        info_locked = render_step_lock_header(
            title_md="#### :material/assignment: 1. Thông tin đợt đánh giá",
            lock_key="_lock_l2l_step1",
            step_label="Thông tin",
            is_mobile=is_mobile,
        )

        test_opts = active_setups["test_name"].unique().tolist()
        test_select_opts = [""] + test_opts

        def _fmt_test(x):
            return "-- Chọn xét nghiệm --" if x == "" else x

        def _fmt_mach(x):
            return "-- Chọn dòng máy --" if x == "" else x

        if is_mobile:
            eval_test = persistent_selectbox(
                st,
                label="Chọn Xét nghiệm:",
                options=test_select_opts,
                persist_key="_persist_l2l_test",
                default_value="",
                format_func=_fmt_test,
                disabled=info_locked,
            )
            if eval_test:
                mach_opts = active_setups[active_setups["test_name"] == eval_test]["machine"].unique().tolist()
                mach_select_opts = mach_opts if len(mach_opts) == 1 else ([""] + mach_opts)
                mach_default = mach_opts[0] if len(mach_opts) == 1 else ""
                mach_persist_key = f"_persist_l2l_mach::{eval_test}"
            else:
                mach_select_opts = [""]
                mach_default = ""
                mach_persist_key = "_persist_l2l_mach::__empty__"

            eval_machine = persistent_selectbox(
                st,
                label="Dòng máy:",
                options=mach_select_opts,
                persist_key=mach_persist_key,
                default_value=mach_default,
                format_func=_fmt_mach,
                disabled=info_locked or (not eval_test),
            )
            eval_date = persistent_date_input(
                st,
                label="Ngày thực hiện:",
                persist_key="_persist_l2l_date",
                default_value=date.today(),
                disabled=info_locked,
            )

            prev_mach = st.session_state.get("_last_l2l_machine", "")
            if not info_locked and eval_machine != prev_mach:
                st.session_state["_persist_l2l_reagent_sel"] = ""
                st.session_state["_persist_l2l_reagent_custom"] = ""
            st.session_state["_last_l2l_machine"] = eval_machine

            reagent_opts = _get_saved_reagents_for_machine(hist_batches, eval_machine)
            reagent_select_opts = ([""] + reagent_opts + ["__NEW__"]) if eval_machine else [""]

            def _fmt_reagent(x):
                if x == "":
                    return "-- Chọn hóa chất (Bỏ trống nếu Sinh hóa) --" if reagent_opts else "-- Không có (Bỏ trống nếu Sinh hóa) --"
                if x == "__NEW__":
                    return "➕ Nhập loại hóa chất mới..."
                return x

            reagent_choice = persistent_selectbox(
                st,
                label="Loại hóa chất thay thế (Huyết học/HbA1c):",
                options=reagent_select_opts,
                persist_key="_persist_l2l_reagent_sel",
                default_value="",
                format_func=_fmt_reagent,
                disabled=info_locked or (not eval_machine),
            )
            if reagent_choice == "__NEW__":
                reagent_name = persistent_text_input(
                    st,
                    label="Nhập tên loại hóa chất mới:",
                    persist_key="_persist_l2l_reagent_custom",
                    default_value="",
                    placeholder="VD: CELL-DYN Diluent/Sheath, Eluent 90A...",
                    disabled=info_locked,
                )
            else:
                reagent_name = reagent_choice

            _sync_lot_fields(eval_test, eval_machine, reagent_choice, reagent_name, info_locked)

            mc1, mc2 = st.columns(2)
            lot_old = persistent_text_input(
                mc1,
                label="Số LOT cũ:",
                persist_key="_persist_l2l_lot_old",
                default_value="",
                placeholder="Tự động tra hoặc nhập tay...",
                disabled=info_locked,
            )
            lot_new = persistent_text_input(
                mc2,
                label="Số LOT mới:",
                persist_key="_persist_l2l_lot_new",
                default_value="",
                placeholder="Nhập số LOT mới...",
                disabled=info_locked,
            )
        else:
            c1, c2, c3 = st.columns([1.5, 1.5, 1])
            eval_test = persistent_selectbox(
                c1,
                label="Chọn Xét nghiệm:",
                options=test_select_opts,
                persist_key="_persist_l2l_test",
                default_value="",
                format_func=_fmt_test,
                disabled=info_locked,
            )
            if eval_test:
                mach_opts = active_setups[active_setups["test_name"] == eval_test]["machine"].unique().tolist()
                mach_select_opts = mach_opts if len(mach_opts) == 1 else ([""] + mach_opts)
                mach_default = mach_opts[0] if len(mach_opts) == 1 else ""
                mach_persist_key = f"_persist_l2l_mach::{eval_test}"
            else:
                mach_select_opts = [""]
                mach_default = ""
                mach_persist_key = "_persist_l2l_mach::__empty__"

            eval_machine = persistent_selectbox(
                c2,
                label="Dòng máy:",
                options=mach_select_opts,
                persist_key=mach_persist_key,
                default_value=mach_default,
                format_func=_fmt_mach,
                disabled=info_locked or (not eval_test),
            )
            eval_date = persistent_date_input(
                c3,
                label="Ngày thực hiện:",
                persist_key="_persist_l2l_date",
                default_value=date.today(),
                disabled=info_locked,
            )

            prev_mach = st.session_state.get("_last_l2l_machine", "")
            if not info_locked and eval_machine != prev_mach:
                st.session_state["_persist_l2l_reagent_sel"] = ""
                st.session_state["_persist_l2l_reagent_custom"] = ""
            st.session_state["_last_l2l_machine"] = eval_machine

            reagent_opts = _get_saved_reagents_for_machine(hist_batches, eval_machine)
            reagent_select_opts = ([""] + reagent_opts + ["__NEW__"]) if eval_machine else [""]

            def _fmt_reagent(x):
                if x == "":
                    return "-- Chọn hóa chất (Bỏ trống nếu Sinh hóa) --" if reagent_opts else "-- Không có (Bỏ trống nếu Sinh hóa) --"
                if x == "__NEW__":
                    return "➕ Nhập loại hóa chất mới..."
                return x

            c4, c5, c6 = st.columns([2, 1, 1])
            reagent_choice = persistent_selectbox(
                c4,
                label="Loại hóa chất thay thế (Huyết học/HbA1c):",
                options=reagent_select_opts,
                persist_key="_persist_l2l_reagent_sel",
                default_value="",
                format_func=_fmt_reagent,
                disabled=info_locked or (not eval_machine),
            )
            if reagent_choice == "__NEW__":
                reagent_name = persistent_text_input(
                    c4,
                    label="Nhập tên loại hóa chất mới:",
                    persist_key="_persist_l2l_reagent_custom",
                    default_value="",
                    placeholder="VD: CELL-DYN Diluent/Sheath, Eluent 90A...",
                    disabled=info_locked,
                )
            else:
                reagent_name = reagent_choice

            _sync_lot_fields(eval_test, eval_machine, reagent_choice, reagent_name, info_locked)

            lot_old = persistent_text_input(
                c5,
                label="Số LOT cũ:",
                persist_key="_persist_l2l_lot_old",
                default_value="",
                placeholder="Tự động tra hoặc nhập tay...",
                disabled=info_locked,
            )
            lot_new = persistent_text_input(
                c6,
                label="Số LOT mới:",
                persist_key="_persist_l2l_lot_new",
                default_value="",
                placeholder="Nhập số LOT mới...",
                disabled=info_locked,
            )

        if not eval_test or not eval_machine:
            st.info(
                "Vui lòng chọn **Xét nghiệm** và **Dòng máy** ở trên để tra cứu số LOT đang dùng và hiển thị bảng nhập mẫu.",
                icon=":material/info:",
            )
            return

        eval_machine_id = ""
        mach_df = active_setups[
            (active_setups["test_name"] == eval_test) & (active_setups["machine"] == eval_machine)
        ]
        if not mach_df.empty and "machine_id" in mach_df.columns and pd.notna(mach_df["machine_id"].iloc[0]):
            eval_machine_id = str(mach_df["machine_id"].iloc[0])

    test_levels_df = mach_df.sort_values("target_conc").reset_index(drop=True)
    unit_s2 = str(test_levels_df["unit"].iloc[0]) if not test_levels_df.empty else "mmol/L"

    def _clear_current_samples():
        for idx_c in range(len(test_levels_df)):
            sig_c = f"{eval_test}::{eval_machine}::{idx_c + 1}"
            st.session_state["_persist_l2l_samples"].pop(sig_c, None)
            st.session_state["_seed_l2l_samples"].pop(sig_c, None)
            st.session_state["_l2l_row_ver"][sig_c] = st.session_state["_l2l_row_ver"].get(sig_c, 0) + 1
        st.session_state["_l2l_clear_cnt"] += 1

    if is_mobile:
        st.markdown("### :material/biotech: 2. Nhập kết quả mẫu")
        st.button(
            ":material/restart_alt: Làm trống bảng mẫu (Đợt mới)",
            type="secondary",
            use_container_width=True,
            key="btn_clear_s2_samples_m",
            on_click=_clear_current_samples,
        )
    else:
        s2_h1, s2_h2 = st.columns([3.6, 1.4], vertical_alignment="center")
        with s2_h1:
            st.markdown("### :material/biotech: 2. Nhập kết quả mẫu")
        with s2_h2:
            st.button(
                ":material/restart_alt: Làm trống bảng mẫu",
                type="secondary",
                use_container_width=True,
                key="btn_clear_s2_samples_d",
                on_click=_clear_current_samples,
            )

    flat_records_to_save = []
    summary_table_rows = []
    clear_ver = st.session_state["_l2l_clear_cnt"]
    safe_sig_prefix = re.sub(r"[^a-zA-Z0-9_]", "_", f"{eval_test}_{eval_machine}")

    for idx, lv_row in test_levels_df.iterrows():
        level_num = idx + 1
        target_val = float(lv_row["target_conc"])
        rl_pct_db = float(lv_row["rejection_limit"])
        k_db = float(lv_row["k_factor"])
        n_req = max(3, int(lv_row["n_samples"]))

        sample_sig = f"{eval_test}::{eval_machine}::{level_num}"
        row_ver = st.session_state["_l2l_row_ver"].get(sample_sig, 0)
        editor_key = f"s2_tbl_{safe_sig_prefix}_L{level_num}_c{clear_ver}_r{row_ver}"

        if editor_key not in st.session_state:
            saved_df_lv = st.session_state["_persist_l2l_samples"].get(sample_sig)
            if isinstance(saved_df_lv, pd.DataFrame) and not saved_df_lv.empty:
                st.session_state["_seed_l2l_samples"][sample_sig] = saved_df_lv.copy().reset_index(drop=True)
            else:
                st.session_state["_seed_l2l_samples"][sample_sig] = _make_empty_samples_df(n_req)

        seed_df = st.session_state["_seed_l2l_samples"].get(sample_sig, _make_empty_samples_df(n_req))

        def _add_table_row_cb(sig=sample_sig):
            cur_df = st.session_state["_persist_l2l_samples"].get(sig)
            if not isinstance(cur_df, pd.DataFrame) or cur_df.empty:
                cur_df = _make_empty_samples_df(1)
            new_row_df = _make_empty_samples_df(1)
            merged = pd.concat([cur_df.reset_index(drop=True), new_row_df], ignore_index=True)
            st.session_state["_persist_l2l_samples"][sig] = merged
            st.session_state["_seed_l2l_samples"][sig] = merged.copy()
            st.session_state["_l2l_row_ver"][sig] = st.session_state["_l2l_row_ver"].get(sig, 0) + 1

        def _del_table_row_cb(sig=sample_sig):
            cur_df = st.session_state["_persist_l2l_samples"].get(sig)
            if isinstance(cur_df, pd.DataFrame) and len(cur_df) > 1:
                trimmed = cur_df.iloc[:-1].copy().reset_index(drop=True)
                st.session_state["_persist_l2l_samples"][sig] = trimmed
                st.session_state["_seed_l2l_samples"][sig] = trimmed.copy()
                st.session_state["_l2l_row_ver"][sig] = st.session_state["_l2l_row_ver"].get(sig, 0) + 1

        col_config_lv = {
            "SID (Mã mẫu)": st.column_config.TextColumn("SID", width="small"),
            "Kết quả LOT cũ": st.column_config.NumberColumn("LOT cũ", format="%.3f", width="small"),
            "Kết quả LOT mới": st.column_config.NumberColumn("LOT mới", format="%.3f", width="small"),
        }

        with st.container(border=True):
            st.markdown(f"#### :material/target: Mức nồng độ: `{target_val:.3f} {unit_s2}`")
            render_html(f"""
            <div class="s2-level-meta">
                <span>📋 <b>Yêu cầu:</b> <code>{int(lv_row['n_samples'])} mẫu</code></span>
                <span>🎯 <b>Giới hạn RL:</b> <code>{rl_pct_db:.3f}%</code></span>
                <span>🧪 <b>LOT:</b> <span class="lot-pill">{lot_old or '-'} ➔ {lot_new or '-'}</span></span>
            </div>
            """)

            if is_mobile:
                edited_samples = st.data_editor(
                    seed_df,
                    num_rows="fixed",
                    hide_index=True,
                    use_container_width=True,
                    column_config=col_config_lv,
                    key=editor_key,
                )
                st.session_state["_persist_l2l_samples"][sample_sig] = edited_samples.copy()

                b_add, b_del = st.columns(2)
                b_add.button(
                    ":material/add: Thêm dòng",
                    key=f"s2_btn_add_m_{safe_sig_prefix}_L{level_num}",
                    type="secondary",
                    use_container_width=True,
                    on_click=_add_table_row_cb,
                )
                b_del.button(
                    ":material/remove: Bớt dòng",
                    key=f"s2_btn_del_m_{safe_sig_prefix}_L{level_num}",
                    type="secondary",
                    use_container_width=True,
                    disabled=(len(edited_samples) <= 1),
                    on_click=_del_table_row_cb,
                )

                eval_res = evaluate_stage2_level(samples_df=edited_samples, rl_pct=rl_pct_db)

                if not eval_res["has_data"]:
                    st.info("Nhập ít nhất 1 cặp kết quả (> 0) để xem đánh giá.", icon=":material/info:")
                else:
                    render_html(f"""
                    <div class="m-kpi-grid">
                        <div class="m-kpi-card">
                            <div class="m-kpi-lbl">TB |d|</div>
                            <div class="m-kpi-val">{eval_res['mean_d']:.4f}</div>
                        </div>
                        <div class="m-kpi-card">
                            <div class="m-kpi-lbl">TB |d| (%)</div>
                            <div class="m-kpi-val">{eval_res['mean_d_pct']:.3f}%</div>
                        </div>
                        <div class="m-kpi-card">
                            <div class="m-kpi-lbl">RL (%)</div>
                            <div class="m-kpi-val">{eval_res['rl_pct']:.3f}%</div>
                        </div>
                    </div>
                    """)
                    if eval_res["result"] == "PASS":
                        render_html(f"""
                        <div class="eval-result-box eval-result-pass">
                            <div><strong>Kết luận:</strong> <span class="tabular-nums">{eval_res['mean_d_pct']:.3f}% &lt; {eval_res['rl_pct']:.3f}%</span></div>
                            {format_status_badge_html('PASS')}
                        </div>
                        """)
                    else:
                        render_html(f"""
                        <div class="eval-result-box eval-result-fail">
                            <div><strong>Kết luận:</strong> <span class="tabular-nums">{eval_res['mean_d_pct']:.3f}% &ge; {eval_res['rl_pct']:.3f}%</span></div>
                            {format_status_badge_html('FAIL')}
                        </div>
                        """)
            else:
                in_col, out_col = st.columns([2.25, 1.75], gap="medium")
                with in_col:
                    edited_samples = st.data_editor(
                        seed_df,
                        num_rows="fixed",
                        hide_index=True,
                        use_container_width=True,
                        column_config=col_config_lv,
                        key=editor_key,
                    )
                    st.session_state["_persist_l2l_samples"][sample_sig] = edited_samples.copy()

                    ba1, ba2, _ = st.columns([1.2, 1.2, 1.6])
                    ba1.button(
                        ":material/add: Thêm dòng",
                        key=f"s2_btn_add_d_{safe_sig_prefix}_L{level_num}",
                        type="secondary",
                        use_container_width=True,
                        on_click=_add_table_row_cb,
                    )
                    ba2.button(
                        ":material/remove: Bớt dòng",
                        key=f"s2_btn_del_d_{safe_sig_prefix}_L{level_num}",
                        type="secondary",
                        use_container_width=True,
                        disabled=(len(edited_samples) <= 1),
                        on_click=_del_table_row_cb,
                    )

                eval_res = evaluate_stage2_level(samples_df=edited_samples, rl_pct=rl_pct_db)

                with out_col:
                    if not eval_res["has_data"]:
                        st.info("Nhập ít nhất 1 cặp kết quả (> 0) để xem đánh giá.", icon=":material/info:")
                    else:
                        m1, m2, m3 = st.columns(3)
                        m1.metric("Trung bình |d|", f"{eval_res['mean_d']:.4f}")
                        m2.metric("TB độ chệch (%)", f"{eval_res['mean_d_pct']:.3f}%")
                        m3.metric("Giới hạn RL", f"{eval_res['rl_pct']:.3f}%")

                        if eval_res["result"] == "PASS":
                            render_html(f"""
                            <div class="eval-result-box eval-result-pass">
                                <div><strong>Kết luận:</strong> <span class="tabular-nums">{eval_res['mean_d_pct']:.3f}% &lt; {eval_res['rl_pct']:.3f}%</span></div>
                                {format_status_badge_html('PASS')}
                            </div>
                            """)
                        else:
                            render_html(f"""
                            <div class="eval-result-box eval-result-fail">
                                <div><strong>Kết luận:</strong> <span class="tabular-nums">{eval_res['mean_d_pct']:.3f}% &ge; {eval_res['rl_pct']:.3f}%</span></div>
                                {format_status_badge_html('FAIL')}
                            </div>
                            """)

            if eval_res["has_data"]:
                for _, d_row in eval_res["details"].iterrows():
                    flat_records_to_save.append({
                        "eval_date": str(eval_date), "test_name": eval_test, "machine": eval_machine,
                        "machine_id": eval_machine_id,
                        "unit": unit_s2, "lot_old": lot_old, "lot_new": lot_new,
                        "level_name": f"Level {level_num}", "target_conc": target_val,
                        "sid": d_row["SID"], "val_old": d_row["LOT_old_val"], "val_new": d_row["LOT_new_val"],
                        "diff_d": d_row["d"],
                        "mean_d": eval_res["mean_d"], "mean_d_pct": eval_res["mean_d_pct"],
                        "rl_pct": eval_res["rl_pct"], "k_factor": k_db,
                        "status": eval_res["result"], "reagent_name": reagent_name
                    })
                summary_table_rows.append({"Kết quả": eval_res["result"]})

    if summary_table_rows:
        st.write("")
        if st.button(":material/save: Lưu kết quả vào lịch sử", type="primary", use_container_width=True):
            save_stage2_evaluation(flat_records_to_save)
            queue_popup(
                "Lưu kết quả thành công!",
                f"Đã lưu biên bản đánh giá <b>{eval_test}</b> ({eval_machine}) — LOT: <b>{lot_old} ➔ {lot_new}</b> vào lịch sử.<br>Toàn bộ thông tin đã nhập vẫn được giữ nguyên để bạn tiếp tục đối chiếu hoặc sang mục <b>2. Evaluation History</b> xuất file Word.",
                "success"
            )
            st.rerun()
