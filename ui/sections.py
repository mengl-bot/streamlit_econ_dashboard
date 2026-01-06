import streamlit as st

from config.metrics import LAYER3_GROUPS, LAYER4_GROUPS, METRIC_META
from services.db import get_available_metrics, load_metric_meta, load_series
from ui.charts import render_line_chart, render_placeholder_card
from ui.components import (
    get_metric_directionality,
    get_series_status,
    render_missing_expander,
    render_module_card,
    render_signal_summary,
)
from ui.copy_cn import COPY_CN


def _filter_by_year(df, start_year: int):
    if df.empty:
        return df
    years = df["date"].astype(str).str.slice(0, 4)
    mask = years.astype(int) >= start_year
    return df.loc[mask].copy()


def _latest_info(df, source_labels: dict[str, str]) -> str:
    if df.empty:
        return "最新：暂无数据"
    latest = df.iloc[-1]
    value = latest["value"]
    date = latest["date"]
    source = source_labels.get(latest["source"], latest["source"])
    return f"最新：{value:.2f}（{date}）｜来源：{source}"


def _title_with_proxy(metric_id: str) -> str:
    meta = METRIC_META.get(metric_id, {})
    title = meta.get("name_cn", metric_id)
    if meta.get("is_proxy"):
        return f"{title}（代理）"
    return title


def _render_muted_note(text: str) -> None:
    st.markdown(
        f"""
        <div style="border:1px solid #ddd; padding:10px; border-radius:6px; background:#f7f7f7; color:#666;">
            {text}
        </div>
        """,
        unsafe_allow_html=True,
    )


def _compute_trend(series, lookback: int):
    clean = series.dropna()
    if len(clean) < 2:
        return 50.0, 0.0, "平稳"
    window = clean.tail(lookback)
    if len(window) < 2:
        return float(clean.rank(pct=True).iloc[-1]) * 100, 0.0, "平稳"
    diffs = window.diff().dropna()
    slope = float(diffs.mean()) if not diffs.empty else 0.0
    if abs(slope) < 1e-6:
        trend = "平稳"
    else:
        trend = "上行" if slope > 0 else "下行"
    pct = float(clean.rank(pct=True).iloc[-1]) * 100
    return pct, slope, trend


def _recent_delta(series, window: int = 3) -> float | None:
    clean = series.dropna().tail(window)
    if len(clean) < 2:
        return None
    return float(clean.iloc[-1] - clean.iloc[0])


def _module_signal_headline(
    title: str,
    metric_ids: list[str],
    db_path: str,
    start_year: int,
    window: int = 3,
) -> str:
    scores = []
    for metric_id in metric_ids:
        df = _filter_by_year(load_series(db_path, metric_id), start_year)
        if df.empty:
            continue
        delta = _recent_delta(df["value"], window=window)
        if delta is None:
            continue
        directionality = get_metric_directionality(metric_id)
        if directionality == "higher_is_worse":
            score = -1 if delta > 0 else 1 if delta < 0 else 0
        elif directionality == "lower_is_worse":
            score = 1 if delta > 0 else -1 if delta < 0 else 0
        else:
            score = 0
        scores.append(score)

    module_copy = COPY_CN["module_card"]
    if not scores:
        return module_copy["insufficient"]["headline"]

    score_sum = sum(scores)
    if score_sum > 0:
        signal = module_copy["signal_label"]["positive"]
        momentum = module_copy["momentum_label"]["ease"]
    elif score_sum < 0:
        signal = module_copy["signal_label"]["negative"]
        momentum = module_copy["momentum_label"]["strengthen"]
    else:
        signal = module_copy["signal_label"]["neutral"]
        momentum = module_copy["momentum_label"]["flat"]

    template = module_copy["headline_template"]
    return template.format(title=title, signal=signal, window=window, momentum=momentum)


def _render_metric_brief(meta: dict) -> None:
    if not meta:
        _render_muted_note("缺失原因：未配置元数据。影响：无法生成解释与预警。建议：补齐指标元数据。")
        return

    detail_copy = COPY_CN["detail_view"]
    definition = meta.get("definition_cn") or "以数据源为准。"
    caliber = meta.get("caliber_cn") or "以数据源为准。"
    meaning = _format_meta_value(meta.get("how_to_read_cn", "")) or "以数据源为准。"
    pitfalls = _format_meta_value(meta.get("pitfalls_cn", "")) or "暂无明显误读提示。"

    st.markdown(f"**{detail_copy['section_title']}**")
    st.markdown(
        "\n".join(
            [
                f"- {detail_copy['definition']}：{definition}",
                f"- {detail_copy['caliber']}：{caliber}",
                f"- {detail_copy['meaning']}：{meaning}",
                f"- {detail_copy['pitfalls']}：{pitfalls}",
            ]
        )
    )


def _render_reading_summary(df, window: int = 3) -> None:
    detail_copy = COPY_CN["detail_view"]
    series = df["value"].dropna()
    if series.empty:
        return
    latest = float(series.iloc[-1])
    delta = _recent_delta(series, window=window)
    percentile = None
    if len(series) >= 8:
        percentile = float(series.rank(pct=True).iloc[-1]) * 100

    lines = [f"- {detail_copy['reading_latest']}：{latest:.2f}"]
    if delta is not None:
        lines.append(f"- {detail_copy['reading_change']}：{delta:+.2f}")
    if percentile is not None:
        lines.append(f"- {detail_copy['reading_percentile']}：{percentile:.1f}%")

    st.markdown(f"**{detail_copy['reading_title']}**")
    st.markdown("\n".join(lines))

def _format_meta_value(value):
    if isinstance(value, (list, tuple)):
        return "；".join([str(item) for item in value if str(item).strip()])
    return value


def _availability_label(code: str | None) -> str:
    mapping = {
        "ok": "可用",
        "proxy": "代理数据",
        "empty_series": "无可用序列",
        "external_unavailable": "外部数据不可用",
        "provider_error": "数据提供方异常",
        "demo": "演示数据",
    }
    if not code:
        return "无数据"
    return mapping.get(code, code)


def _sanitize_reason(text: str | None) -> str:
    if not text:
        return "无数据"
    lowered = str(text).lower()
    if "not found" in lowered or "indicator" in lowered:
        return "指标不可用"
    if "provider" in lowered or "error" in lowered:
        return "数据提供方异常"
    if "missing inputs" in lowered:
        return "输入序列缺失"
    if "empty" in lowered:
        return "无可用序列"
    return str(text)


def _missing_reason(metric_id: str, meta_map: dict[str, dict]) -> str:
    meta = METRIC_META.get(metric_id, {})
    availability = meta.get("availability_cn")
    if availability and availability != "ok":
        return _availability_label(availability)
    reason = meta_map.get(metric_id, {}).get("missing_reason")
    return _sanitize_reason(reason)


def _status_label(pct: float, directionality: str) -> str:
    if directionality == "higher_is_worse":
        if pct >= 85:
            return "高压力"
        if pct >= 60:
            return "偏高"
        if pct >= 20:
            return "正常"
        return "低"
    if directionality == "lower_is_worse":
        if pct <= 15:
            return "高压力"
        if pct <= 40:
            return "偏高"
        if pct <= 80:
            return "正常"
        return "低"
    if directionality == "two_sided":
        distance = abs(pct - 50)
        if distance >= 35:
            return "高压力"
        if distance >= 20:
            return "偏高"
        if distance >= 10:
            return "正常"
        return "低"
    return "正常"


def _status_reason(directionality: str, pct: float, trend: str) -> str:
    if directionality == "higher_is_worse":
        if pct >= 85 and trend == "上行":
            return "处于历史高分位且继续上行，压力增加"
        if pct >= 85:
            return "处于历史高分位，压力偏高"
        if pct >= 60:
            return "处于偏高区间，需要关注"
        if pct <= 20:
            return "处于低位，压力较小"
        return "处于中性区间"
    if directionality == "lower_is_worse":
        if pct <= 15 and trend == "下行":
            return "处于历史低分位且继续走弱，压力增加"
        if pct <= 15:
            return "处于历史低分位，压力偏高"
        if pct <= 40:
            return "处于偏弱区间，需要关注"
        if pct >= 80:
            return "处于高位，压力较小"
        return "处于中性区间"
    if directionality == "two_sided":
        distance = abs(pct - 50)
        if distance >= 35:
            return "偏离中位数较大，压力偏高"
        if distance >= 20:
            return "偏离中位数，需关注"
        return "接近中位数，较为稳定"
    return "处于中性区间"


def _missing_text(meta: dict, reason_text: str | None = None) -> str:
    availability = meta.get("availability_cn")
    if availability and availability != "ok":
        reason_label = _availability_label(availability)
    else:
        reason_label = _sanitize_reason(reason_text)
    fallback = meta.get("fallback_note_cn") or "缺失会削弱该模块判断。"
    suggest = meta.get("suggest_cn") or "建议：关注替代指标或等待数据更新。"
    return f"缺失原因：{reason_label}。影响：{fallback}。建议：{suggest}"


def _missing_summary_text(status: dict) -> str:
    state = status.get("state", "NA")
    reason = status.get("reason") or "-"
    last_date = status.get("last_date") or "-"
    state_copy = COPY_CN["missing_states"].get(state, COPY_CN["missing_states"]["NA"])
    return state_copy["summary"].format(reason=reason, last_date=last_date)


def _render_status(series, meta: dict) -> None:
    availability = meta.get("availability_cn")
    if availability not in ("ok", "proxy"):
        _render_muted_note(_missing_text(meta))
        return
    rules = meta.get("status_rules") or {}
    lookback = int(rules.get("trend_lookback", 8))
    directionality = meta.get("directionality") or meta.get("direction") or "neutral"
    pct, _, trend = _compute_trend(series, lookback)
    clean = series.dropna()
    current_value = float(clean.iloc[-1]) if not clean.empty else 0.0
    status = _status_label(pct, directionality)
    reason = _status_reason(directionality, pct, trend)
    _render_muted_note(
        "当前状态：{status} 当前值：{val:.2f} 分位数：{pct}% 趋势：{trend} 解释：{reason}".format(
            status=status,
            val=current_value,
            pct=f"{pct:.1f}",
            trend=trend,
            reason=reason,
        )
    )


def _render_module(
    module: dict,
    db_path: str,
    start_year: int,
    source_labels: dict[str, str],
    show_status: bool,
    meta_map: dict[str, dict],
) -> None:
    st.markdown(f"### {module['title_cn']}")
    st.caption(module["description_cn"])

    metric_ids = module["metric_ids"]
    available = []
    for metric_id in metric_ids:
        df = _filter_by_year(load_series(db_path, metric_id), start_year)
        status = get_series_status(
            df, METRIC_META.get(metric_id, {}), _missing_reason(metric_id, meta_map)
        )
        if status["state"] == "OK":
            available.append(metric_id)
    if not available:
        st.warning("该子模块暂缺可用数据，仅保留结构占位。")

    if show_status:
        if available:
            st.success("有数据可绘图")
        else:
            st.warning("暂无可用数据")

    cols = st.columns(2)
    col_idx = 0
    for metric_id in metric_ids:
        df = _filter_by_year(load_series(db_path, metric_id), start_year)
        title = _title_with_proxy(metric_id)
        meta = METRIC_META.get(metric_id, {})
        status = get_series_status(
            df, meta, _missing_reason(metric_id, meta_map)
        )
        with cols[col_idx]:
            if status["state"] != "OK":
                reason_text = _missing_reason(metric_id, meta_map)
                summary = _missing_summary_text(status)
                render_placeholder_card(
                    f"{title}（{metric_id}）", summary
                )
                render_missing_expander(
                    status,
                    detail_lines=[_missing_text(meta, reason_text)],
                    show_summary=False,
                )
            else:
                st.caption(_latest_info(df, source_labels))
                render_line_chart(df, title, source_labels)
        col_idx = 1 - col_idx


def _render_unclassified(db_path: str) -> None:
    available = get_available_metrics(db_path)
    unclassified = sorted(
        metric_id for metric_id in available if metric_id not in METRIC_META
    )
    if not unclassified:
        return
    st.markdown("### 未分类指标")
    st.info("以下指标存在数据但缺少元数据配置，请补充：")
    st.write("，".join(unclassified))


def _render_layer_summary(
    modules: list[dict],
    db_path: str,
    start_year: int,
) -> None:
    summary_lines = []
    for module in modules:
        metric_ids = module["metric_ids"]
        available_metrics = []
        for metric_id in metric_ids:
            df = _filter_by_year(load_series(db_path, metric_id), start_year)
            meta = METRIC_META.get(metric_id, {})
            if not df.empty and meta.get("availability_cn") in ("ok", "proxy"):
                pct, _, trend = _compute_trend(df["value"], 8)
                status = _status_label(
                    pct,
                    meta.get("directionality") or meta.get("direction") or "neutral",
                )
                available_metrics.append((status, trend))
        if not available_metrics:
            summary_lines.append(
                f"{module['title_cn']}：该子模块暂缺可用数据，仅保留结构占位。"
            )
            continue
        high = sum(1 for status, _ in available_metrics if status == "高压力")
        elevated = sum(1 for status, _ in available_metrics if status == "偏高")
        rising = sum(1 for _, trend in available_metrics if trend == "上行")
        line = f"{module['title_cn']}："
        if high:
            line += f"高压力{high}项"
        elif elevated:
            line += f"偏高{elevated}项"
        else:
            line += "整体平稳"
        if rising:
            line += f"，上行{rising}项"
        summary_lines.append(line)
    if summary_lines:
        st.info(" ".join(summary_lines))


def _module_bullets(module_key: str) -> tuple[list[str], list[str]]:
    module_copy = COPY_CN["module_card"]
    module_specific = module_copy["by_module_key"].get(module_key, {})
    mechanism = module_specific.get("mechanism") or module_copy["default_mechanism"]
    watch = module_specific.get("watch") or module_copy["default_watch"]
    return mechanism, watch


def _render_layer3_module_card(
    module: dict,
    db_path: str,
    start_year: int,
    source_labels: dict[str, str],
    meta_map: dict[str, dict],
) -> None:
    metric_ids = module["metric_ids"]
    available = []
    for metric_id in metric_ids:
        df = _filter_by_year(load_series(db_path, metric_id), start_year)
        status = get_series_status(
            df, METRIC_META.get(metric_id, {}), _missing_reason(metric_id, meta_map)
        )
        if status["state"] == "OK":
            available.append(metric_id)

    is_insufficient = len(available) < len(metric_ids)
    if is_insufficient:
        headline = COPY_CN["module_card"]["insufficient"]["headline"]
        mechanism = COPY_CN["module_card"]["insufficient"]["mechanism"]
        watch = COPY_CN["module_card"]["insufficient"]["watch"]
    else:
        headline = _module_signal_headline(
            module["title_cn"], metric_ids, db_path, start_year
        )
        mechanism, watch = _module_bullets(module["key"])

    def _render_charts():
        st.caption(module["description_cn"])
        cols = st.columns(2)
        col_idx = 0
        for metric_id in metric_ids:
            df = _filter_by_year(load_series(db_path, metric_id), start_year)
            title = _title_with_proxy(metric_id)
            meta = METRIC_META.get(metric_id, {})
            status = get_series_status(
                df, meta, _missing_reason(metric_id, meta_map)
            )
            with cols[col_idx]:
                if status["state"] != "OK":
                    summary = _missing_summary_text(status)
                    render_placeholder_card(f"{title}（{metric_id}）", summary)
                    render_missing_expander(
                        status,
                        detail_lines=[
                            _missing_text(meta, _missing_reason(metric_id, meta_map))
                        ],
                        show_summary=False,
                    )
                else:
                    st.caption(_latest_info(df, source_labels))
                    render_line_chart(df, title, source_labels)
            col_idx = 1 - col_idx

    render_module_card(module["title_cn"], headline, _render_charts, mechanism, watch)


def _policy_tilt_from_metrics(
    metric_ids: list[str],
    db_path: str,
    start_year: int,
    score_map: dict[str, int],
) -> str:
    scores = []
    for metric_id in metric_ids:
        df = _filter_by_year(load_series(db_path, metric_id), start_year)
        status = get_series_status(
            df, METRIC_META.get(metric_id, {}), None
        )
        if status["state"] != "OK":
            continue
        delta = _recent_delta(df["value"], window=3)
        if delta is None:
            continue
        direction_score = score_map.get(metric_id)
        if direction_score is None:
            continue
        if delta > 0:
            scores.append(direction_score)
        elif delta < 0:
            scores.append(-direction_score)
        else:
            scores.append(0)

    tilt_copy = COPY_CN["policy_space"]["tilt"]
    if not scores:
        return tilt_copy["unknown"]
    total = sum(scores)
    if total >= 1:
        return tilt_copy["expansion"]
    if total <= -1:
        return tilt_copy["tight"]
    return tilt_copy["watch"]


def _render_policy_space_cards(db_path: str, start_year: int) -> None:
    policy_copy = COPY_CN["policy_space"]
    card_copy = policy_copy["cards"]

    fiscal_tilt = _policy_tilt_from_metrics(
        [
            "CN_GOV_DEBT_PCT_GDP",
            "CN_FISCAL_BALANCE_PCT_GDP",
            "CN_GOV_FINAL_CONSUMPTION_PCT_GDP",
        ],
        db_path,
        start_year,
        {
            "CN_GOV_DEBT_PCT_GDP": -1,
            "CN_FISCAL_BALANCE_PCT_GDP": 1,
            "CN_GOV_FINAL_CONSUMPTION_PCT_GDP": 1,
        },
    )
    monetary_tilt = _policy_tilt_from_metrics(
        ["CN_REAL_INTEREST_RATE", "CN_LENDING_INTEREST_RATE"],
        db_path,
        start_year,
        {
            "CN_REAL_INTEREST_RATE": -1,
            "CN_LENDING_INTEREST_RATE": -1,
        },
    )
    external_tilt = _policy_tilt_from_metrics(
        [
            "CN_OFFICIAL_EXCHANGE_RATE_LCU_PER_USD",
            "CN_FX_RESERVES_MONTHS_IMPORTS",
        ],
        db_path,
        start_year,
        {
            "CN_OFFICIAL_EXCHANGE_RATE_LCU_PER_USD": -1,
            "CN_FX_RESERVES_MONTHS_IMPORTS": 1,
        },
    )

    st.markdown(f"### {policy_copy['title']}")
    cols = st.columns(3)
    for col, key, tilt in zip(
        cols,
        ["fiscal", "monetary", "external"],
        [fiscal_tilt, monetary_tilt, external_tilt],
    ):
        card = card_copy[key]
        with col:
            st.markdown(
                f"""
                <div style="border:1px solid #2b2f36; padding:12px 14px; border-radius:10px; background:#15181d;">
                    <div style="font-weight:600; color:#e6edf3; margin-bottom:6px;">{card['title']}</div>
                    <div style="color:#9fb0c2; margin-bottom:6px;">当前倾向：{tilt}</div>
                    <div style="color:#c7d2df; font-weight:600; margin-bottom:4px;">约束来源</div>
                    <div style="color:#c7d2df;">- {card['constraints'][0]}<br/>- {card['constraints'][1]}</div>
                    <div style="color:#c7d2df; font-weight:600; margin:8px 0 4px;">可行工具</div>
                    <div style="color:#c7d2df;">- {card['tools'][0]}<br/>- {card['tools'][1]}</div>
                    <div style="color:#9fb0c2; margin-top:8px;">建议关注：{card['watch'][0]}；{card['watch'][1]}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def render_layer3(db_path: str) -> None:
    st.subheader("周期与信号层")
    mode = st.radio(
        "视图模式",
        ["结构总览（同屏）", "单指标详情"],
        horizontal=True,
        key="layer3_mode",
    )
    start_year = st.slider(
        "起始年份",
        1960,
        2025,
        1990,
        step=5,
        key="layer3_start_year",
    )
    source_labels = {
        "worldbank": "世界银行",
        "demo": "示例数据",
        "derived": "衍生计算",
    }

    meta_map = load_metric_meta(db_path)
    if mode == "结构总览（同屏）":
        render_signal_summary(
            db_path,
            start_year,
            inflation_metrics=["CN_CPI_INFLATION_YOY", "CN_PPI_INFLATION_YOY"],
            growth_metrics=[
                "CN_GDP_GROWTH_ANNUAL_PCT",
                "CN_INDUSTRIAL_VALUE_ADDED_GROWTH",
            ],
            coverage_metrics=[
                metric_id
                for module in LAYER3_GROUPS
                for metric_id in module["metric_ids"]
            ],
        )
        _render_layer_summary(LAYER3_GROUPS, db_path, start_year)
        for module in LAYER3_GROUPS:
            _render_layer3_module_card(
                module,
                db_path,
                start_year,
                source_labels,
                meta_map=meta_map,
            )
        _render_unclassified(db_path)
        return

    metrics = [
        metric_id
        for module in LAYER3_GROUPS
        for metric_id in module["metric_ids"]
    ]
    labels = [_title_with_proxy(metric_id) for metric_id in metrics]
    selected_label = st.selectbox(
        "选择指标", labels, key="layer3_metric"
    )
    selected_metric = metrics[labels.index(selected_label)]
    meta = METRIC_META.get(selected_metric, {})
    _render_metric_brief(meta)
    if meta.get("is_proxy"):
        st.warning("该指标为代理指标，仅用于辅助观察。")
    df = _filter_by_year(load_series(db_path, selected_metric), start_year)
    if df.empty:
        render_placeholder_card(
            f"{_title_with_proxy(selected_metric)}（{selected_metric}）",
            _missing_text(meta, _missing_reason(selected_metric, meta_map)),
        )
        return
    st.caption(_latest_info(df, source_labels))
    _render_status(df["value"], meta)
    render_line_chart(df, _title_with_proxy(selected_metric), source_labels)
    _render_reading_summary(df)
    st.subheader("数据表")
    table_df = df.copy()
    table_df = table_df.rename(
        columns={
            "metric_id": "指标ID",
            "date": "日期",
            "value": "数值",
            "source": "来源",
        }
    )
    if "来源" in table_df.columns:
        table_df["来源"] = table_df["来源"].map(
            lambda value: source_labels.get(value, value)
        )
    st.dataframe(table_df, use_container_width=True)


def render_layer4(db_path: str) -> None:
    st.subheader("政策与反馈层")
    mode = st.radio(
        "视图模式",
        ["结构总览（同屏）", "单指标详情"],
        horizontal=True,
        key="layer4_mode",
    )
    start_year = st.slider(
        "起始年份",
        1960,
        2025,
        1990,
        step=5,
        key="layer4_start_year",
    )
    source_labels = {
        "worldbank": "世界银行",
        "demo": "示例数据",
        "derived": "衍生计算",
    }

    meta_map = load_metric_meta(db_path)
    if mode == "结构总览（同屏）":
        _render_policy_space_cards(db_path, start_year)
        _render_layer_summary(LAYER4_GROUPS, db_path, start_year)
        for module in LAYER4_GROUPS:
            _render_module(
                module,
                db_path,
                start_year,
                source_labels,
                show_status=True,
                meta_map=meta_map,
            )
        _render_unclassified(db_path)
        return

    metrics = [
        metric_id
        for module in LAYER4_GROUPS
        for metric_id in module["metric_ids"]
    ]
    labels = [_title_with_proxy(metric_id) for metric_id in metrics]
    selected_label = st.selectbox(
        "选择指标", labels, key="layer4_metric"
    )
    selected_metric = metrics[labels.index(selected_label)]
    meta = METRIC_META.get(selected_metric, {})
    _render_metric_brief(meta)
    if meta.get("is_proxy"):
        st.warning("该指标为代理指标，仅用于辅助观察。")
    df = _filter_by_year(load_series(db_path, selected_metric), start_year)
    status = get_series_status(
        df, meta, _missing_reason(selected_metric, meta_map)
    )
    if status["state"] != "OK":
        summary = _missing_summary_text(status)
        render_placeholder_card(
            f"{_title_with_proxy(selected_metric)}（{selected_metric}）",
            summary,
        )
        render_missing_expander(
            status,
            detail_lines=[_missing_text(meta, _missing_reason(selected_metric, meta_map))],
            show_summary=False,
        )
        return
    st.caption(_latest_info(df, source_labels))
    _render_status(df["value"], meta)
    render_line_chart(df, _title_with_proxy(selected_metric), source_labels)
    _render_reading_summary(df)
    st.subheader("数据表")
    table_df = df.copy()
    table_df = table_df.rename(
        columns={
            "metric_id": "指标ID",
            "date": "日期",
            "value": "数值",
            "source": "来源",
        }
    )
    if "来源" in table_df.columns:
        table_df["来源"] = table_df["来源"].map(
            lambda value: source_labels.get(value, value)
        )
    st.dataframe(table_df, use_container_width=True)
