import plotly.express as px
import streamlit as st


def render_placeholder_card(title: str, reason: str) -> None:
    st.markdown(
        f"""
        <div style="border:1px dashed #3a3f46; padding:12px; border-radius:8px; background:#15181d;">
            <div style="font-weight:600; color:#e6edf3;">{title}</div>
            <div style="color:#9fb0c2; margin-top:4px;">{reason}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_line_chart(metric_df, title: str, source_labels: dict[str, str]) -> None:
    df = metric_df.copy()
    df["year"] = df["date"].astype(str).str.slice(0, 4)
    source_series = df["source"].fillna("未知")
    df["source_label"] = source_series.map(
        lambda value: source_labels.get(value, value)
    )
    fig = px.line(
        df,
        x="year",
        y="value",
        markers=True,
    )
    fig.update_traces(
        customdata=df["source_label"],
        hovertemplate=(
            "日期：%{x}<br>数值：%{y:.2f}<br>来源：%{customdata}"
            "<extra></extra>"
        ),
    )
    fig.update_layout(
        title=title,
        xaxis_title="年份",
        yaxis_title="数值",
        hovermode="x unified",
        margin=dict(l=10, r=10, t=30, b=10),
        height=280,
    )
    st.plotly_chart(fig, use_container_width=True)
