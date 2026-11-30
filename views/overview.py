import pandas as pd
import streamlit as st

from ui_helpers import clean_lot_str, format_status_badge_html, render_html


def render_overview_workspace(hist_df_master: pd.DataFrame, is_mobile: bool = False):
    df_hist_dash = hist_df_master.copy()
    if df_hist_dash.empty:
        st.info("Chưa có dữ liệu đánh giá.", icon=":material/info:")
        return

    global_overview_search = st.text_input(
        "Tìm kiếm tổng quan LOT:",
        placeholder="🔍 Tra cứu nhanh LOT đang dùng (Tên XN, hóa chất, máy, LOT)..." if is_mobile else "🔍 Tra cứu nhanh LOT đang dùng: Nhập tên xét nghiệm, hóa chất, dòng máy hoặc số LOT (VD: ALT Cobas, MAU Alinity, WBC Ruby)...",
        key="search_overview_global_top",
        label_visibility="collapsed"
    ).strip().lower()

    df_hist_dash['reagent_name'] = df_hist_dash['reagent_name'].fillna('').astype(str).str.strip()
    df_hist_dash.loc[df_hist_dash['reagent_name'].str.lower() == 'nan', 'reagent_name'] = ''
    df_hist_dash['eval_date_obj'] = pd.to_datetime(df_hist_dash['eval_date'], errors='coerce')
    df_hist_dash = df_hist_dash.dropna(subset=['eval_date_obj'])
    df_hist_dash['date_str'] = df_hist_dash['eval_date_obj'].dt.strftime('%d/%m/%Y')

    df_unique_evals = df_hist_dash.drop_duplicates(subset=['created_at']).copy()
    df_unique_evals = df_unique_evals.sort_values(by=['eval_date_obj', 'created_at'], ascending=[False, False])

    df_sh = df_unique_evals[df_unique_evals['reagent_name'] == '']
    df_hh = df_unique_evals[df_unique_evals['reagent_name'] != '']

    def filter_overview_df(df_in: pd.DataFrame, group_by_col: str, query_str: str) -> pd.DataFrame:
        if not query_str or df_in.empty:
            return df_in
        tokens = query_str.split()
        combined_series = (
            df_in[group_by_col].astype(str) + " " +
            df_in['test_name'].astype(str) + " " +
            df_in['machine'].astype(str) + " " +
            df_in['lot_old'].astype(str) + " " +
            df_in['lot_new'].astype(str) + " " +
            df_in['date_str'].astype(str)
        ).str.lower()
        mask = pd.Series(True, index=df_in.index)
        for tok in tokens:
            mask = mask & combined_series.str.contains(tok, regex=False, na=False)
        return df_in[mask]

    def render_collapsible_overview_section(df_section, section_title, section_icon, group_by_col, search_key, placeholder_text):
        df_after_global = filter_overview_df(df_section, group_by_col, global_overview_search)
        total_items = df_after_global[group_by_col].nunique() if not df_after_global.empty else 0
        total_evals = len(df_after_global)

        auto_expand_section = bool(global_overview_search) and (total_evals > 0)

        with st.expander(f"{section_icon} {section_title}  —  {total_items} danh mục ({total_evals} đợt)", expanded=auto_expand_section):
            if df_section.empty:
                st.info("Chưa có dữ liệu trong phân hệ này.", icon=":material/info:")
                return

            local_search_query = st.text_input(
                "Tìm kiếm trong phân hệ:",
                placeholder=placeholder_text,
                key=search_key,
                label_visibility="collapsed"
            ).strip().lower()

            filtered_df = filter_overview_df(df_after_global, group_by_col, local_search_query)
            active_search = bool(global_overview_search or local_search_query)

            if filtered_df.empty:
                kw_display = global_overview_search or local_search_query
                st.warning(f"Không tìm thấy đợt Lot-to-Lot nào trong phân hệ **{section_title}** khớp với từ khóa **'{kw_display}'**.", icon=":material/search_off:")
                return

            for mach in sorted(filtered_df['machine'].unique()):
                mach_df = filtered_df[filtered_df['machine'] == mach]

                if is_mobile:
                    render_html(f'<div class="month-header-banner">🖨️ Máy: {mach}</div>')
                    cards_html = []
                    for item_name, group in mach_df.groupby(group_by_col, sort=False):
                        latest_eval = group.iloc[0]
                        first_char = str(item_name).strip()[0].upper() if str(item_name).strip() else "T"
                        latest_badge = format_status_badge_html(latest_eval['status'])
                        latest_date = latest_eval['date_str']
                        latest_lot = clean_lot_str(latest_eval['lot_new'])
                        eval_count = len(group)
                        open_attr = "open" if active_search else ""

                        hist_rows_m = []
                        for _, r in group.iterrows():
                            b_html = format_status_badge_html(r['status'])
                            r_lot_old = clean_lot_str(r['lot_old'])
                            r_lot_new = clean_lot_str(r['lot_new'])
                            hist_rows_m.append(f"""
                            <div class="m-sample-row">
                                <span><b>{r['date_str']}</b> • {r['test_name']}</span>
                                <span><code>{r_lot_old} ➔ {r_lot_new}</code></span>
                                <span>{b_html}</span>
                            </div>
                            """)

                        cards_html.append(f"""
                        <details class="m-lot-card" {open_attr}>
                            <summary class="m-lot-summary">
                                <div class="m-card-head">
                                    <div class="m-card-title">
                                        <span class="item-avatar">{first_char}</span>
                                        <span>{item_name}</span>
                                    </div>
                                    {latest_badge}
                                </div>
                                <div class="m-card-meta" style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px;">
                                    <span>LOT dùng: <span class="lot-pill">{latest_lot}</span></span>
                                    <span style="color:#64748B;">📅 {latest_date} • <b>{eval_count} đợt ▾</b></span>
                                </div>
                            </summary>
                            <div class="m-lot-details">
                                {"".join(hist_rows_m)}
                            </div>
                        </details>
                        """)
                    render_html("".join(cards_html))
                else:
                    items_html = []
                    for item_name, group in mach_df.groupby(group_by_col, sort=False):
                        latest_eval = group.iloc[0]
                        first_char = str(item_name).strip()[0].upper() if str(item_name).strip() else "T"
                        latest_badge = format_status_badge_html(latest_eval['status'])
                        latest_date = latest_eval['date_str']
                        latest_lot = clean_lot_str(latest_eval['lot_new'])
                        eval_count = len(group)
                        open_attr = "open" if active_search else ""

                        sub_rows = []
                        for _, r in group.iterrows():
                            b_html = format_status_badge_html(r['status'])
                            r_lot_old = clean_lot_str(r['lot_old'])
                            r_lot_new = clean_lot_str(r['lot_new'])
                            sub_rows.append(f"""
                            <tr>
                                <td class="text-left">{r['date_str']}</td>
                                <td class="text-left">{r['test_name']}</td>
                                <td class="text-right">{r_lot_old}</td>
                                <td class="text-right">{r_lot_new}</td>
                                <td class="text-center">{b_html}</td>
                            </tr>
                            """)

                        items_html.append(f"""
                        <details class="overview-item" {open_attr}>
                            <summary class="overview-row">
                                <div class="item-name-cell">
                                    <span class="item-avatar">{first_char}</span>
                                    <span>{item_name}</span>
                                </div>
                                <div class="item-lot-cell">{latest_lot}</div>
                                <div class="item-date-cell">{latest_date}</div>
                                <div>{latest_badge}</div>
                                <div class="item-action-cell">{eval_count} đợt ▾</div>
                            </summary>
                            <div class="overview-subbox">
                                <div class="lab-table-wrapper">
                                    <table class="lab-table">
                                        <thead>
                                            <tr>
                                                <th class="text-left">Ngày thay LOT</th>
                                                <th class="text-left">Xét nghiệm</th>
                                                <th class="text-right">LOT cũ</th>
                                                <th class="text-right">LOT mới</th>
                                                <th class="text-center">Kết quả</th>
                                            </tr>
                                        </thead>
                                        <tbody>
                                            {"".join(sub_rows)}
                                        </tbody>
                                    </table>
                                </div>
                            </div>
                        </details>
                        """)

                    render_html(f"""
                    <div class="overview-list-card">
                        <div class="overview-group-header">
                            <div class="overview-mach-title">🖨️ Máy: {mach}</div>
                            <div>LOT đang dùng</div>
                            <div>Cập nhật</div>
                            <div>Trạng thái</div>
                            <div class="text-right">Lịch sử</div>
                        </div>
                        {"".join(items_html)}
                    </div>
                    """)

    render_collapsible_overview_section(
        df_section=df_sh,
        section_title="Sinh hóa - Miễn dịch",
        section_icon=":material/water_drop:",
        group_by_col="test_name",
        search_key="search_overview_sh",
        placeholder_text="🔍 Lọc riêng Sinh hóa - Miễn dịch (VD: GLUCOSE, Alinity, 70058...)"
    )

    render_collapsible_overview_section(
        df_section=df_hh,
        section_title="Huyết học - HbA1c",
        section_icon=":material/bloodtype:",
        group_by_col="reagent_name",
        search_key="search_overview_hh",
        placeholder_text="🔍 Lọc riêng Huyết học - HbA1c (VD: Eluent, HA 8190V, 6G3101...)"
    )
