import streamlit as st

from config.metrics import LAYER3_GROUPS, LAYER4_GROUPS, METRIC_META
from services.db import get_available_metrics, load_metric_meta, load_series
from ui.charts import render_line_chart, render_placeholder_card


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
    missing = []
    available = []
    for metric_id in metric_ids:
        df = _filter_by_year(load_series(db_path, metric_id), start_year)
        if df.empty:
            missing.append(metric_id)
        else:
            available.append(metric_id)

    if missing:
        missing_labels = []
        for metric_id in missing:
            reason_text = _missing_reason(metric_id, meta_map)
            missing_labels.append(
                f"{_title_with_proxy(metric_id)} ({metric_id})：{_missing_text(METRIC_META.get(metric_id, {}), reason_text)}"
            )
        st.info("缺数据指标：" + "，".join(missing_labels))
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
        with cols[col_idx]:
            if df.empty:
                reason_text = _missing_reason(metric_id, meta_map)
                render_placeholder_card(
                    f"{title}（{metric_id}）",
                    _missing_text(METRIC_META.get(metric_id, {}), reason_text)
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
        _render_layer_summary(LAYER3_GROUPS, db_path, start_year)
        for module in LAYER3_GROUPS:
            _render_module(
                module,
                db_path,
                start_year,
                source_labels,
                show_status=False,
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
    if meta:
        definition = meta.get("definition_cn", "")
        caliber = meta.get("caliber_cn", "")
        how_to_read = _format_meta_value(meta.get("how_to_read_cn", "")) or "以数据源为准。"
        pitfalls = _format_meta_value(meta.get("pitfalls_cn", "")) or "暂无明显误区提示。"
        update_freq = meta.get("update_freq_cn") or meta.get("update_frequency_cn") or "以数据源为准"
        source_cn = meta.get("source_cn") or "以数据源为准"
        st.info(
            "\n".join(
                [
                    f"定义：{definition or '以数据源为准。'}",
                    f"口径：{caliber or '以数据源为准。'}",
                    f"如何解读：{how_to_read}",
                    f"常见误区：{pitfalls}",
                    f"更新频率：{update_freq}｜来源：{source_cn}",
                ]
            )
        )
    else:
        _render_muted_note("缺失原因：未配置元数据。影响：无法生成解释与预警。建议：补齐指标元数据。")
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
    if meta:
        definition = meta.get("definition_cn", "")
        caliber = meta.get("caliber_cn", "")
        how_to_read = _format_meta_value(meta.get("how_to_read_cn", "")) or "以数据源为准。"
        pitfalls = _format_meta_value(meta.get("pitfalls_cn", "")) or "暂无明显误区提示。"
        update_freq = meta.get("update_freq_cn") or meta.get("update_frequency_cn") or "以数据源为准"
        source_cn = meta.get("source_cn") or "以数据源为准"
        st.info(
            "\n".join(
                [
                    f"定义：{definition or '以数据源为准。'}",
                    f"口径：{caliber or '以数据源为准。'}",
                    f"如何解读：{how_to_read}",
                    f"常见误区：{pitfalls}",
                    f"更新频率：{update_freq}｜来源：{source_cn}",
                ]
            )
        )
    else:
        _render_muted_note("缺失原因：未配置元数据。影响：无法生成解释与预警。建议：补齐指标元数据。")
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
