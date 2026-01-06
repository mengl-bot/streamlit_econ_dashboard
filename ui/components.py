from __future__ import annotations

from typing import Iterable

import pandas as pd
import streamlit as st

from config.metrics import METRIC_META
from services.db import load_series
from ui.copy_cn import COPY_CN


def _infer_frequency_days(meta: dict) -> int | None:
    freq = (
        meta.get("update_freq_cn")
        or meta.get("update_frequency_cn")
        or meta.get("update_freq")
        or meta.get("update_frequency")
    )
    if not freq:
        return None
    freq_str = str(freq).lower()
    if "月" in freq_str or "month" in freq_str:
        return 30
    if "季" in freq_str or "quarter" in freq_str:
        return 90
    if "年" in freq_str or "year" in freq_str:
        return 365
    if "周" in freq_str or "week" in freq_str:
        return 7
    return None


def _safe_last_date(df: pd.DataFrame) -> pd.Timestamp | None:
    if df.empty or "date" not in df.columns:
        return None
    parsed = pd.to_datetime(df["date"], errors="coerce")
    if not parsed.notna().any():
        return None
    return parsed.max()


def get_series_status(
    df: pd.DataFrame,
    meta: dict | None = None,
    reason_hint: str | None = None,
    now: pd.Timestamp | None = None,
) -> dict:
    meta = meta or {}
    availability = meta.get("availability_cn")
    if availability and availability not in ("ok", "proxy"):
        reason = reason_hint or availability
        return {"state": "NA", "reason": reason, "last_date": None}
    if df.empty:
        reason = reason_hint or "无可用序列"
        return {"state": "NA", "reason": reason, "last_date": None}

    last_dt = _safe_last_date(df)
    if last_dt is None:
        return {"state": "NA", "reason": reason_hint or "日期缺失", "last_date": None}

    now = now or pd.Timestamp.today()
    freq_days = _infer_frequency_days(meta)
    stale_threshold = max(180, (freq_days or 90) * 2)
    if (now - last_dt).days > stale_threshold:
        return {
            "state": "STALE",
            "reason": reason_hint or "更新滞后",
            "last_date": last_dt.strftime("%Y-%m"),
        }

    clean = df["value"].dropna()
    if len(clean) < 4:
        return {
            "state": "PARTIAL",
            "reason": reason_hint or "样本期数不足",
            "last_date": last_dt.strftime("%Y-%m"),
        }

    if freq_days:
        parsed = pd.to_datetime(df["date"], errors="coerce").dropna()
        if len(parsed) >= 2:
            gaps = parsed.sort_values().diff().dt.days.dropna()
            if not gaps.empty and (gaps > freq_days * 2).any():
                return {
                    "state": "PARTIAL",
                    "reason": reason_hint or "存在断点",
                    "last_date": last_dt.strftime("%Y-%m"),
                }

    return {"state": "OK", "reason": "", "last_date": last_dt.strftime("%Y-%m")}


def render_missing_expander(
    status: dict,
    detail_lines: Iterable[str] | None = None,
    show_summary: bool = True,
) -> None:
    state = status.get("state", "NA")
    reason = status.get("reason") or "-"
    last_date = status.get("last_date") or "-"
    state_copy = COPY_CN["missing_states"].get(state, COPY_CN["missing_states"]["NA"])
    summary = state_copy["summary"].format(reason=reason, last_date=last_date)

    if show_summary:
        if state == "OK":
            st.success(summary)
            return
        if state == "STALE":
            st.warning(summary)
        elif state == "PARTIAL":
            st.info(summary)
        else:
            st.info(summary)
    elif state == "OK":
        return

    with st.expander(COPY_CN["missing_expander_title"]):
        lines = [f"状态：{state_copy['label']}", f"原因：{reason}"]
        if last_date and last_date != "-":
            lines.append(f"最后日期：{last_date}")
        if detail_lines:
            lines.extend([line for line in detail_lines if line])
        st.write("\n".join(lines))


def _recent_delta(series: pd.Series, window: int = 3) -> float | None:
    clean = series.dropna().tail(window)
    if len(clean) < 2:
        return None
    return float(clean.iloc[-1] - clean.iloc[0])


def _signal_from_delta(delta: float | None, up: str, down: str, flat: str) -> str:
    if delta is None:
        return COPY_CN["signal_summary"]["fallback"]
    if abs(delta) < 1e-6:
        return flat
    return up if delta > 0 else down


def render_signal_summary(
    db_path: str,
    start_year: int,
    inflation_metrics: list[str],
    growth_metrics: list[str],
    coverage_metrics: list[str],
) -> None:
    def _filter_by_year(df: pd.DataFrame) -> pd.DataFrame:
        if df.empty:
            return df
        years = df["date"].astype(str).str.slice(0, 4)
        mask = years.astype(int) >= start_year
        return df.loc[mask].copy()

    inflation_deltas = []
    for metric_id in inflation_metrics:
        df = _filter_by_year(load_series(db_path, metric_id))
        delta = _recent_delta(df["value"]) if not df.empty else None
        if delta is not None:
            inflation_deltas.append(delta)
    inflation_delta = sum(inflation_deltas) / len(inflation_deltas) if inflation_deltas else None

    growth_deltas = []
    for metric_id in growth_metrics:
        df = _filter_by_year(load_series(db_path, metric_id))
        delta = _recent_delta(df["value"]) if not df.empty else None
        if delta is not None:
            growth_deltas.append(delta)
    growth_delta = sum(growth_deltas) / len(growth_deltas) if growth_deltas else None

    direction = COPY_CN["signal_summary"]["direction"]
    inflation_signal = _signal_from_delta(
        inflation_delta,
        direction["inflation_up"],
        direction["inflation_down"],
        direction["inflation_flat"],
    )
    growth_signal = _signal_from_delta(
        growth_delta,
        direction["growth_up"],
        direction["growth_down"],
        direction["growth_flat"],
    )

    def _dir_to_sign(signal: str) -> int | None:
        if signal in (direction["inflation_up"], direction["growth_up"]):
            return 1
        if signal in (direction["inflation_down"], direction["growth_down"]):
            return -1
        if signal in (direction["inflation_flat"], direction["growth_flat"]):
            return 0
        return None

    infl_sign = _dir_to_sign(inflation_signal)
    growth_sign = _dir_to_sign(growth_signal)
    if infl_sign is None or growth_sign is None:
        consistency = COPY_CN["signal_summary"]["consistency"]["unknown"]
    elif infl_sign == 0 or growth_sign == 0:
        consistency = COPY_CN["signal_summary"]["consistency"]["mid"]
    elif infl_sign == growth_sign:
        consistency = COPY_CN["signal_summary"]["consistency"]["high"]
    else:
        consistency = COPY_CN["signal_summary"]["consistency"]["low"]

    last_dates = []
    available = 0
    for metric_id in coverage_metrics:
        df = _filter_by_year(load_series(db_path, metric_id))
        if df.empty:
            continue
        available += 1
        last_dt = _safe_last_date(df)
        if last_dt is not None:
            last_dates.append(last_dt)
    as_of = max(last_dates).strftime("%Y-%m") if last_dates else COPY_CN["signal_summary"]["fallback"]
    coverage_text = f"{available}/{len(coverage_metrics)}"

    st.markdown(
        f"""
        <div style="border:1px solid #2b2f36; padding:12px 14px; border-radius:10px; background:#15181d;">
            <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:12px;">
                <div style="flex:1;">
                    <div style="font-weight:600; color:#e6edf3; margin-bottom:6px;">{COPY_CN['signal_summary']['title']}</div>
                    <div style="color:#c7d2df; line-height:1.6;">
                        {COPY_CN['signal_summary']['inflation_label']}：{inflation_signal}<br/>
                        {COPY_CN['signal_summary']['growth_label']}：{growth_signal}<br/>
                        {COPY_CN['signal_summary']['consistency_label']}：{consistency}
                    </div>
                </div>
                <div style="min-width:180px; color:#9fb0c2; text-align:right;">
                    <div>{COPY_CN['signal_summary']['as_of_label']}：{as_of}</div>
                    <div>{COPY_CN['signal_summary']['coverage_label']}：{coverage_text}</div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_module_card(
    title: str,
    headline: str,
    chart_renderer,
    mechanism_bullets: list[str],
    watch_bullets: list[str],
) -> None:
    st.markdown(
        f"""
        <div style="border:1px solid #2b2f36; padding:12px 14px; border-radius:10px 10px 0 0; background:#15181d;">
            <div style="font-size:16px; font-weight:600; color:#e6edf3;">{title}</div>
            <div style="color:#9fb0c2; margin-top:4px;">{headline}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.container():
        chart_renderer()

    mechanism_lines = "\n".join([f"- {item}" for item in mechanism_bullets])
    watch_lines = "\n".join([f"- {item}" for item in watch_bullets])
    st.markdown(
        f"""
        <div style="border:1px solid #2b2f36; border-top:0; padding:12px 14px; border-radius:0 0 10px 10px; background:#15181d; margin-bottom:14px;">
            <div style="color:#c7d2df; font-weight:600; margin-bottom:6px;">{COPY_CN['module_card']['mechanism_title']}</div>
            <div style="color:#c7d2df; margin-bottom:8px;">{mechanism_lines}</div>
            <div style="color:#c7d2df; font-weight:600; margin-bottom:6px;">{COPY_CN['module_card']['watch_title']}</div>
            <div style="color:#c7d2df;">{watch_lines}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def get_metric_directionality(metric_id: str) -> str:
    meta = METRIC_META.get(metric_id, {})
    return meta.get("directionality") or meta.get("direction") or "neutral"
