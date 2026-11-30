import pandas as pd
import streamlit as st

from clsi_engine import get_candidate_options_for_row
from database import load_specific_setup, save_test_setup
from ui_helpers import queue_popup

DEFAULT_SAMPLES = {
    ("CHOLESTEROL", "Alinity C"): pd.DataFrame([
        {
            "Chọn chạy (Vàng)": True,
            "Target concentration": 6.37,
            "TEa%": 12.9,
            "Swrl = CVwrl %": 0.5,
            "Sr = CVr %": 0.3
        },
    ])
}


def render_stage1_workspace(all_setups_for_dropdown: pd.DataFrame, is_mobile: bool = False):
    with st.container(border=True):
        st.markdown("#### :material/tune: Thông tin xét nghiệm & thiết bị")
        db_tests = all_setups_for_dropdown["test_name"].unique().tolist() if not all_setups_for_dropdown.empty else []
        test_list = list(dict.fromkeys(
            db_tests + ["CHOLESTEROL", "GLUCOSE", "TSH", "GGT", "AST", "CREATININ", "ALT", "TRIGLYXERIDE", "FT4", "ACID URIC"]
        )) + ["-- Nhập tên mới --"]

        db_machs = all_setups_for_dropdown["machine"].unique().tolist() if not all_setups_for_dropdown.empty else []
        machine_list = list(dict.fromkeys(db_machs + ["Abbott (Alinity)", "Roche (Cobas)"])) + ["-- Nhập máy khác --"]

        if is_mobile:
            selected_test = st.selectbox("Tên xét nghiệm:", test_list, key="s1_sel_test")
            test_name = st.text_input("Nhập tên XN mới:", "HBA1C").strip().upper() if selected_test == "-- Nhập tên mới --" else selected_test
            selected_machine = st.selectbox("Dòng máy:", machine_list, key="s1_sel_mach")
            machine_name = st.text_input("Nhập tên máy mới:", "Sysmex").strip() if selected_machine == "-- Nhập máy khác --" else selected_machine

            saved_df = load_specific_setup(test_name, machine_name)
            existing_mach_id = str(saved_df["machine_id"].iloc[0]) if not saved_df.empty and "machine_id" in saved_df.columns and pd.notna(saved_df["machine_id"].iloc[0]) and str(saved_df["machine_id"].iloc[0]) != 'nan' else ""
            existing_unit = str(saved_df["unit"].iloc[0]) if not saved_df.empty and "unit" in saved_df.columns and pd.notna(saved_df["unit"].iloc[0]) and str(saved_df["unit"].iloc[0]) != 'nan' else "mmol/L"

            mc1, mc2 = st.columns(2)
            machine_id = mc1.text_input("Mã thiết bị:", value=existing_mach_id).strip()
            unit_name = mc2.text_input("Đơn vị đo:", value=existing_unit)
            global_target_power = st.selectbox(
                "Power tối thiểu:",
                options=[0.0, 0.50, 0.60, 0.70, 0.80, 0.85, 0.90, 0.95],
                format_func=lambda x: "Hiển thị tất cả" if x == 0.0 else f">= {x * 100}%",
                index=0
            )
        else:
            col1, col2, col3, col4, col5 = st.columns([1.5, 1.5, 1.2, 1, 1.5])
            with col1:
                selected_test = st.selectbox("Tên xét nghiệm:", test_list, key="s1_sel_test")
                test_name = st.text_input("Nhập tên XN mới:", "HBA1C").strip().upper() if selected_test == "-- Nhập tên mới --" else selected_test
            with col2:
                selected_machine = st.selectbox("Dòng máy:", machine_list, key="s1_sel_mach")
                machine_name = st.text_input("Nhập tên máy mới:", "Sysmex").strip() if selected_machine == "-- Nhập máy khác --" else selected_machine

            saved_df = load_specific_setup(test_name, machine_name)
            existing_mach_id = str(saved_df["machine_id"].iloc[0]) if not saved_df.empty and "machine_id" in saved_df.columns and pd.notna(saved_df["machine_id"].iloc[0]) and str(saved_df["machine_id"].iloc[0]) != 'nan' else ""
            existing_unit = str(saved_df["unit"].iloc[0]) if not saved_df.empty and "unit" in saved_df.columns and pd.notna(saved_df["unit"].iloc[0]) and str(saved_df["unit"].iloc[0]) != 'nan' else "mmol/L"

            with col3:
                machine_id = st.text_input("Mã thiết bị:", value=existing_mach_id).strip()
            with col4:
                unit_name = st.text_input("Đơn vị đo:", value=existing_unit)
            with col5:
                global_target_power = st.selectbox(
                    "Power tối thiểu:",
                    options=[0.0, 0.50, 0.60, 0.70, 0.80, 0.85, 0.90, 0.95],
                    format_func=lambda x: "Hiển thị tất cả" if x == 0.0 else f">= {x * 100}%",
                    index=0
                )

    if not saved_df.empty:
        st.info("Đã lấy dữ liệu cũ từ Database. Bạn có thể chỉnh sửa và bấm Lưu để cập nhật.", icon=":material/sync:")
        init_input_df = pd.DataFrame({
            "Chọn chạy (Vàng)": saved_df["is_selected"].astype(bool),
            "Target concentration": saved_df["target_conc"].astype(float),
            "TEa%": saved_df["tea_pct"].astype(float),
            "Swrl = CVwrl %": saved_df["swrl_pct"].astype(float),
            "Sr = CVr %": saved_df["sr_pct"].astype(float)
        })
    else:
        init_input_df = DEFAULT_SAMPLES.get((test_name, machine_name), pd.DataFrame([
            {
                "Chọn chạy (Vàng)": True,
                "Target concentration": 6.37,
                "TEa%": 12.9,
                "Swrl = CVwrl %": 0.5,
                "Sr = CVr %": 0.3
            }
        ])).copy()

    st.markdown("### :material/edit_note: Nhập thông số và chọn mức nồng độ")
    edited_input = st.data_editor(
        init_input_df,
        num_rows="dynamic",
        use_container_width=True,
        hide_index=True,
        column_config={
            "Chọn chạy (Vàng)": st.column_config.CheckboxColumn("Chọn", width="small"),
            "Target concentration": st.column_config.NumberColumn("Target", format="%.3f", width="small"),
            "TEa%": st.column_config.NumberColumn("TEa%", format="%.3f", width="small"),
            "Swrl = CVwrl %": st.column_config.NumberColumn("Swrl%", format="%.3f", width="small"),
            "Sr = CVr %": st.column_config.NumberColumn("Sr%", format="%.3f", width="small"),
        },
        key=f"editor_{test_name}_{machine_name}",
    )

    selected_input = edited_input[edited_input["Chọn chạy (Vàng)"] == True]
    num_selected_levels = max(1, min(3, len(selected_input) if len(selected_input) > 0 else 1))

    if not selected_input.empty:
        chosen_final_rows = []
        for idx, row in selected_input.iterrows():
            if pd.isna(row["Target concentration"]) or pd.isna(row["TEa%"]):
                continue
            target_c = float(row["Target concentration"])

            with st.container(border=True):
                if is_mobile:
                    st.markdown(f"#### :material/target: Mức nồng độ: `{target_c:.3f} {unit_name}`")
                    cd_round_mode = st.radio(
                        "Làm tròn CD/Swrl:",
                        options=["down", "up"],
                        format_func=lambda m: "CD/Swrl: Tròn xuống" if m == "down" else "CD/Swrl: Tròn lên",
                        horizontal=True,
                        key=f"cd_round_{test_name}_{machine_name}_{idx}",
                        label_visibility="collapsed",
                    )
                else:
                    lv_h1, lv_h2 = st.columns([2.2, 1.8], vertical_alignment="center")
                    with lv_h1:
                        st.markdown(f"#### :material/target: Mức nồng độ: `{target_c:.3f} {unit_name}`")
                    with lv_h2:
                        cd_round_mode = st.radio(
                            "Làm tròn CD/Swrl:",
                            options=["down", "up"],
                            format_func=lambda m: "CD/Swrl: Tròn xuống" if m == "down" else "CD/Swrl: Tròn lên",
                            horizontal=True,
                            key=f"cd_round_{test_name}_{machine_name}_{idx}",
                            label_visibility="collapsed",
                        )

                candidates = get_candidate_options_for_row(
                    tea_pct=float(row["TEa%"]),
                    swrl_pct=float(row["Swrl = CVwrl %"]),
                    sr_pct=float(row["Sr = CVr %"]),
                    num_levels=num_selected_levels,
                    desired_power=global_target_power,
                    sort_mode="min_n_max_power",
                    cd_round_mode=cd_round_mode,
                )

                if len(candidates) > 1:
                    option_labels = [
                        f"PA {i + 1} (A{num_selected_levels} • tra {c['cd_swrl_tab']}): {c['n_samples']} mẫu | Power={c['power_achieve']:.3f} | K={c['k_factor']} | RL={c['rejection_limit']:.2f}%"
                        if is_mobile else
                        f"Phương án {i + 1} (Tra Bảng A{num_selected_levels}): {c['n_samples']} mẫu | Power = {c['power_achieve']:.3f} | CD/Swrl = {c['cd_swrl']} (tra {c['cd_swrl_tab']}) | Sr/Swrl = {c['sr_swrl']} | K = {c['k_factor']} | RL = {c['rejection_limit']:.2f}%"
                        for i, c in enumerate(candidates)
                    ]
                    selected_label = st.selectbox(
                        "Chọn phương án chốt:",
                        options=option_labels,
                        index=0,
                        key=f"pick_{test_name}_{machine_name}_{idx}_{cd_round_mode}",
                        label_visibility="collapsed"
                    )
                    picked_cand = candidates[option_labels.index(selected_label)]
                else:
                    picked_cand = candidates[0]
                    st.info(
                        f"Tra Bảng A{num_selected_levels} | Cần {picked_cand['n_samples']} mẫu | Power = {picked_cand['power_achieve']:.3f} | CD/Swrl = {picked_cand['cd_swrl']} (tra {picked_cand['cd_swrl_tab']}) | Sr/Swrl = {picked_cand['sr_swrl']} | K = {picked_cand['k_factor']} | RL = {picked_cand['rejection_limit']:.2f}%",
                        icon=":material/lightbulb:"
                    )

                row_to_save = row.copy().to_dict()
                row_to_save.update({
                    "unit": unit_name,
                    "power_achieve": picked_cand["power_achieve"],
                    "cd_swrl": picked_cand["cd_swrl"],
                    "sr_swrl": picked_cand["sr_swrl"],
                    "k_factor": picked_cand["k_factor"],
                    "rejection_limit": picked_cand["rejection_limit"],
                    "n_samples": picked_cand["n_samples"],
                    "Ghi chú": picked_cand.get(
                        "note",
                        f"Đạt chuẩn (Mốc tra bảng: CD/Swrl={picked_cand['cd_swrl_tab']}, Sr/Swrl={picked_cand['sr_swrl']})"
                    )
                })
                chosen_final_rows.append(row_to_save)

        if st.button(":material/save: Lưu cấu hình vào Database", type="primary", use_container_width=True):
            save_test_setup(test_name, machine_name, machine_id, pd.DataFrame(chosen_final_rows))
            queue_popup(
                "Lưu cấu hình thành công!",
                f"Đã lưu thành công thông số Stage 1 và Mã thiết bị cho xét nghiệm <b>{test_name}</b> — Máy: <b>{machine_name}</b>.",
                "success"
            )
            st.rerun()
