import json
import os
import sqlite3

import pandas as pd
import plotly.express as px
import streamlit as st

from config.metrics import METRIC_META
from ui.sections import render_layer3, render_layer4

st.set_page_config(page_title="指标看板", layout="wide")
st.title("指标看板")
st.caption("来自 SQLite 的时间序列图表与数据表。")

DB_PATH = os.path.join("data", "metrics.db")
LAYER2_CONFIG_PATH = os.path.join("configs", "layer2_risk_distribution.yaml")
DERIVED_METRICS = {
    "CN_YOUTH_UNEMPLOYMENT_GAP": (
        "CN_YOUTH_UNEMPLOYMENT_RATE",
        "CN_UNEMPLOYMENT_RATE",
    )
}
METRIC_LABELS = {
    "CN_DEPENDENCY_RATIO": "抚养比（总抚养人口 / 劳动年龄人口）",
    "CN_WORKING_AGE_POP_1564": "劳动年龄人口（15–64岁）",
    "CN_LABOR_PARTICIPATION": "劳动参与率（15岁及以上）",
    "CN_URBANIZATION_RATE": "城镇化率（城市人口占比）",
    "CN_POPULATION_TOTAL": "总人口",
    "CN_POP_GROWTH_ANNUAL_PCT": "人口增长率（%）",
    "CN_ENERGY_USE_PER_CAP": "人均能源使用量",
    "CN_TERTIARY_ENROLL_GROSS": "高等教育毛入学率",
    "CN_CPI_INFLATION_YOY": "CPI 同比通胀率",
    "YOUTH_UNEMPLOYMENT_PROXY": "青年就业压力（代理指标）",
    "CN_UNEMPLOYMENT_RATE": "失业率",
    "CN_YOUTH_UNEMPLOYMENT_RATE": "青年失业率（15-24岁）",
    "CN_GINI": "基尼系数",
    "CN_POVERTY_215": "贫困发生率（2.15美元/日）",
    "CN_CREDIT_PRIVATE_GDP": "私营部门信贷/GDP",
    "CN_NPL_RATIO": "不良贷款率",
    "CN_GOV_DEBT_GDP": "政府债务/GDP",
    "CN_FISCAL_BALANCE_GDP": "政府现金余额/GDP",
    "CN_YOUTH_UNEMPLOYMENT_GAP": "青年-总体失业率差",
}
SOURCE_LABELS = {
    "worldbank": "世界银行",
    "ilo": "国际劳工组织",
    "unesco": "联合国教科文组织",
    "demo": "示例数据",
    "derived": "衍生计算",
}


def get_metric_label(metric_id: str) -> str:
    if metric_id in METRIC_LABELS:
        return METRIC_LABELS[metric_id]
    layer2_rule = LAYER2_RULES.get(metric_id)
    if layer2_rule and layer2_rule.get("name_cn"):
        return layer2_rule["name_cn"]
    meta = METRIC_META.get(metric_id)
    if meta and meta.get("name_cn"):
        return meta["name_cn"]
    metric_meta = METRIC_INTERPRETATIONS_ZH.get(metric_id)
    if metric_meta and metric_meta.get("title"):
        return metric_meta["title"]
    return metric_id


def compute_recent_slope(series: pd.Series, window: int = 10) -> float:
    clean = series.dropna()
    if clean.empty:
        return 0.0
    window_values = clean.tail(window)
    if len(window_values) < 2:
        return 0.0
    return (window_values.iloc[-1] - window_values.iloc[0]) / (
        len(window_values) - 1
    )


def compute_recent_slope_with_count(
    series: pd.Series, window: int = 10
) -> tuple[float, int]:
    clean = series.dropna()
    if clean.empty:
        return 0.0, 0
    window_values = clean.tail(window)
    if len(window_values) < 2:
        return 0.0, len(window_values)
    slope = (window_values.iloc[-1] - window_values.iloc[0]) / (
        len(window_values) - 1
    )
    return slope, len(window_values)


def build_physical_summary(df: pd.DataFrame) -> str:
    summary_parts = []
    dependency = df[df["metric_id"] == "CN_DEPENDENCY_RATIO"]
    work_age = df[df["metric_id"] == "CN_WORKING_AGE_POP_1564"]
    labor_participation = df[df["metric_id"] == "CN_LABOR_PARTICIPATION"]
    urban = df[df["metric_id"] == "CN_URBANIZATION_RATE"]
    pop_growth = df[df["metric_id"] == "CN_POP_GROWTH_ANNUAL_PCT"]

    dependency_slope = compute_recent_slope(dependency["value"])
    if dependency_slope > 0:
        summary_parts.append("抚养压力上行")
    else:
        summary_parts.append("抚养压力暂未上行")

    work_age_slope = compute_recent_slope(work_age["value"])
    if work_age_slope < 0:
        summary_parts.append("劳动年龄人口趋于收缩")
    else:
        summary_parts.append("劳动年龄人口保持稳定")

    labor_participation_slope = compute_recent_slope(
        labor_participation["value"]
    )
    if labor_participation_slope < 0:
        summary_parts.append("劳动参与率走低，供给弹性下降")

    urban_slope = compute_recent_slope(urban["value"])
    if abs(urban_slope) < 0.5:
        summary_parts.append("城镇化边际放缓")
    else:
        summary_parts.append("城镇化继续推进")

    latest_pop_growth = (
        pop_growth["value"].dropna().iloc[-1]
        if not pop_growth["value"].dropna().empty
        else None
    )
    if latest_pop_growth is None:
        summary_parts.append("人口增长水平待确认")
    elif abs(latest_pop_growth) <= 0.2 or latest_pop_growth < 0:
        summary_parts.append("人口增长接近零轴")
    else:
        summary_parts.append("人口增长仍处正区间")

    pop_growth_values = pop_growth["value"].dropna().tail(10)
    if not pop_growth_values.empty and pop_growth_values.mean() < 0.5:
        summary_parts.append("人口增长动能明显减弱")

    return (
        "结构摘要："
        + "；".join(summary_parts)
        + "。该层为慢变量，仅用于长期约束判断。"
    )
def compute_recent_delta(
    series: pd.Series, window: int = 10
) -> tuple[float, int]:
    clean = series.dropna()
    if clean.empty:
        return 0.0, 0
    window_values = clean.tail(window)
    if len(window_values) < 2:
        return 0.0, len(window_values)
    delta = window_values.iloc[-1] - window_values.iloc[0]
    return float(delta), len(window_values)


def build_risk_summary(
    df: pd.DataFrame, layer2_rules: dict[str, dict]
) -> str:
    summary_parts = []

    youth = df[df["metric_id"] == "CN_YOUTH_UNEMPLOYMENT_RATE"].sort_values(
        "date"
    )
    total = df[df["metric_id"] == "CN_UNEMPLOYMENT_RATE"].sort_values("date")
    youth_delta, youth_count = compute_recent_delta(youth["value"])
    total_delta, total_count = compute_recent_delta(total["value"])
    if youth_count >= 2 and youth_delta > 0:
        summary_parts.append("青年就业吸纳压力上升")
    if total_count >= 2 and total_delta > 0:
        summary_parts.append("总体就业压力上升")
    if not youth.empty and not total.empty:
        youth_latest = youth["value"].dropna().iloc[-1]
        total_latest = total["value"].dropna().iloc[-1]
        if youth_latest - total_latest > 5:
            summary_parts.append("压力在年轻群体更集中")

    credit = df[df["metric_id"] == "CN_CREDIT_PRIVATE_GDP"].sort_values(
        "date"
    )
    npl = df[df["metric_id"] == "CN_NPL_RATIO"].sort_values("date")
    credit_delta, credit_count = compute_recent_delta(credit["value"])
    npl_delta, npl_count = compute_recent_delta(npl["value"])
    if credit_count >= 2 and credit_delta > 0:
        summary_parts.append("信用扩张仍在推进")
    if npl_count >= 2 and npl_delta > 0:
        summary_parts.append("资产质量压力抬升")
    if credit_count >= 2 and npl_count >= 2 and credit_delta > 0 and npl_delta > 0:
        summary_parts.append("信用扩张与风险累积并行")

    debt = df[df["metric_id"] == "CN_GOV_DEBT_GDP"].sort_values("date")
    fiscal = df[df["metric_id"] == "CN_FISCAL_BALANCE_GDP"].sort_values(
        "date"
    )
    debt_delta, debt_count = compute_recent_delta(debt["value"])
    fiscal_delta, fiscal_count = compute_recent_delta(fiscal["value"])
    if debt_count >= 2 and debt_delta > 0:
        summary_parts.append("政府债务负担上行")
    if fiscal_count >= 2 and fiscal_delta < 0:
        summary_parts.append("财政缓冲走弱")

    gini = df[df["metric_id"] == "CN_GINI"].sort_values("date")
    poverty = df[df["metric_id"] == "CN_POVERTY_215"].sort_values("date")
    gini_delta, gini_count = compute_recent_delta(gini["value"])
    poverty_delta, poverty_count = compute_recent_delta(poverty["value"])
    if gini_count >= 2 and gini_delta > 0:
        summary_parts.append("收入分配分化扩大")
    if poverty_count >= 2 and poverty_delta > 0:
        summary_parts.append("底部脆弱性抬升")

    if not summary_parts:
        fallback_metrics = [
            "CN_UNEMPLOYMENT_RATE",
            "CN_YOUTH_UNEMPLOYMENT_RATE",
            "CN_GINI",
            "CN_CREDIT_PRIVATE_GDP",
            "CN_NPL_RATIO",
            "CN_POVERTY_215",
        ]
        for metric_id in fallback_metrics:
            if metric_id in layer2_rules and not df[
                df["metric_id"] == metric_id
            ].empty:
                overview_text = layer2_rules[metric_id].get(
                    "overview_summary"
                )
                if overview_text:
                    summary_parts.append(overview_text)

    if summary_parts:
        return (
            "结构摘要："
            + "，".join(summary_parts)
            + "。本层用于结构性判断，不用于短期预测。"
        )
    return "结构摘要：本层用于结构性判断，不用于短期预测。"


LAYER_METRICS = {
    "Physical Constraints": [
        "DEPENDENCY_RATIO_PROXY",
        "CN_DEPENDENCY_RATIO",
        "CN_WORKING_AGE_POP_1564",
        "CN_LABOR_PARTICIPATION",
        "CN_URBANIZATION_RATE",
        "CN_POPULATION_TOTAL",
        "CN_POP_GROWTH_ANNUAL_PCT",
        "CN_ENERGY_USE_PER_CAP",
        "CN_TERTIARY_ENROLL_GROSS",
    ],
    "Risk Distribution": [
        "YOUTH_UNEMPLOYMENT_PROXY",
        "CN_UNEMPLOYMENT_RATE",
        "CN_YOUTH_UNEMPLOYMENT_RATE",
        "CN_YOUTH_UNEMPLOYMENT_GAP",
        "CN_GINI",
        "CN_POVERTY_215",
        "CN_CREDIT_PRIVATE_GDP",
        "CN_NPL_RATIO",
        "CN_GOV_DEBT_GDP",
        "CN_FISCAL_BALANCE_GDP",
    ],
    "Cycles & Signals": ["CPI_PROXY", "PPI_PROXY", "CN_CPI_INFLATION_YOY"],
    "Policy & Feedback": [],
}
PHYSICAL_METRICS = [
    "CN_DEPENDENCY_RATIO",
    "CN_WORKING_AGE_POP_1564",
    "CN_LABOR_PARTICIPATION",
    "CN_POP_GROWTH_ANNUAL_PCT",
    "CN_POPULATION_TOTAL",
    "CN_URBANIZATION_RATE",
    "CN_ENERGY_USE_PER_CAP",
]
RISK_OVERVIEW_METRICS = [
    "CN_UNEMPLOYMENT_RATE",
    "CN_YOUTH_UNEMPLOYMENT_RATE",
    "CN_GINI",
    "CN_CREDIT_PRIVATE_GDP",
    "CN_NPL_RATIO",
    "CN_GOV_DEBT_GDP",
    "CN_FISCAL_BALANCE_GDP",
    "CN_POVERTY_215",
]
RISK_SUMMARY_METRICS = RISK_OVERVIEW_METRICS
LAYER_NAME_ZH = {
    "Physical Constraints": "物理约束层",
    "Risk Distribution": "风险分布",
    "风险分布层": "风险分布层",
    "Cycles & Signals": "周期与信号层",
    "Policy & Feedback": "政策与反馈层",
}
LAYER_DESCRIPTIONS_ZH = {
    "Physical Constraints": "长期产能的结构性约束。",
    "Risk Distribution": "影响结果分散度的风险因素。",
    "Cycles & Signals": "周期指标与短期信号。",
    "Policy & Feedback": "政策工具、传导与结果反馈。",
}
METRIC_INTERPRETATIONS = {
    "DEPENDENCY_RATIO_PROXY": {
        "title": "Dependency Ratio Proxy",
        "layer": "Physical Constraints",
        "definition": "Proxy for the share of dependents relative to working-age population.",
        "formula": "Dependents / Working-age population",
        "how_to_read": [
            "Higher values imply greater economic burden on workers.",
            "Slow changes reflect demographic inertia.",
            "Compare across periods for structural shifts.",
        ],
        "common_pitfalls": [
            "Assuming short-term moves imply policy effects.",
            "Comparing across countries without age-structure context.",
        ],
        "update_freq": "Yearly",
        "source_hint": "demo",
        "status_rules": {
            "direction": "higher_is_worse",
            "method": "trend_slope",
            "thresholds": {
                "normal_max_slope": 0.02,
                "elevated_max_slope": 0.06,
            },
            "trend_window": 24,
        },
    },
    "YOUTH_UNEMPLOYMENT_PROXY": {
        "title": "青年就业压力（代理指标）",
        "layer": "风险分布层",
        "definition": "用于刻画青年就业压力与风险分布的代理指标。",
        "formula": "",
        "how_to_read": [
            "上行说明压力更集中在年轻群体。",
            "关注持续性变化而非短期波动。",
            "与总体失业率对照观察分布偏移。",
        ],
        "common_pitfalls": [
            "代理指标不等同于官方失业率。",
            "样本与口径可能随时间变动。",
        ],
        "update_freq": "月度",
        "source_hint": "demo",
        "status_rules": {
            "higher_is_worse": True,
            "high_percentile_threshold": 0.8,
            "elevated_percentile_threshold": 0.6,
            "trend_lookback": 10,
            "trend_threshold": 0.5,
        },
    },
    "CPI_PROXY": {
        "title": "CPI Proxy",
        "layer": "Cycles & Signals",
        "definition": "Proxy for consumer price inflation trends.",
        "formula": "",
        "how_to_read": [
            "Focus on direction and slope for inflation momentum.",
            "Smooths volatile categories in real data.",
            "Compare with PPI for pass-through signals.",
        ],
        "common_pitfalls": [
            "Confusing level with growth rate.",
            "Overreacting to short-term noise.",
        ],
        "update_freq": "Monthly",
        "source_hint": "demo",
        "status_rules": {
            "direction": "neutral",
            "method": "percentile",
            "thresholds": {
                "normal_max_pct": 0.60,
                "elevated_max_pct": 0.85,
            },
            "trend_window": 6,
        },
    },
    "CN_DEPENDENCY_RATIO": {
        "title": "China Dependency Ratio",
        "layer": "Physical Constraints",
        "definition": "World Bank dependency ratio for China.",
        "formula": "",
        "how_to_read": [
            "Higher values imply a heavier demographic burden.",
            "Changes are typically gradual over long horizons.",
            "Use for structural comparisons over time.",
        ],
        "common_pitfalls": [
            "Treating short-term changes as cyclical signals.",
            "Ignoring policy or migration context.",
        ],
        "update_freq": "Yearly",
        "source_hint": "worldbank",
        "status_rules": {
            "direction": "higher_is_worse",
            "method": "trend_slope",
            "thresholds": {
                "normal_max_slope": 0.02,
                "elevated_max_slope": 0.06,
            },
            "trend_window": 10,
        },
    },
    "CN_WORKING_AGE_POP_1564": {
        "title": "China Working-Age Population (15-64)",
        "layer": "Physical Constraints",
        "definition": "Size of the population aged 15-64, capturing long-run labor supply.",
        "formula": "Population ages 15-64 (total)",
        "how_to_read": [
            "Moves slowly with demographic structure.",
            "Persistent declines tighten long-run labor supply.",
            "Use with dependency ratio for structural context.",
        ],
        "common_pitfalls": [
            "Reading short-term shifts as policy outcomes.",
            "Ignoring migration or census revisions.",
        ],
        "update_freq": "Yearly",
        "source_hint": "worldbank",
        "status_rules": {
            "direction": "higher_is_worse",
            "method": "trend_slope",
            "thresholds": {
                "normal_max_slope": 0.02,
                "elevated_max_slope": 0.06,
            },
            "trend_window": 10,
        },
    },
    "CN_LABOR_PARTICIPATION": {
        "title": "China Labor Force Participation",
        "layer": "Physical Constraints",
        "definition": "Share of population 15+ participating in the labor force.",
        "formula": "Labor force / population 15+",
        "how_to_read": [
            "Reflects long-run participation trends rather than cycles.",
            "Sensitive to aging, education duration, and norms.",
            "Use with employment data for context.",
        ],
        "common_pitfalls": [
            "Interpreting modeled series as survey counts.",
            "Treating moves as short-term demand signals.",
        ],
        "update_freq": "Yearly",
        "source_hint": "worldbank",
        "status_rules": {
            "direction": "higher_is_worse",
            "method": "trend_slope",
            "thresholds": {
                "normal_max_slope": 0.02,
                "elevated_max_slope": 0.06,
            },
            "trend_window": 10,
        },
    },
    "CN_UNEMPLOYMENT_RATE": {
        "title": "失业率（总量）",
        "layer": "风险分布层",
        "definition": "劳动力中失业人口占比，反映总体就业压力的分布代理。",
        "formula": "指标口径：世界银行 WDI 定义",
        "how_to_read": [
            "上行意味着就业压力向劳动力端集中。",
            "与青年失业率对比，判断压力分布是否偏向年轻群体。",
            "持续上行比短期波动更能反映结构性压力。",
        ],
        "common_pitfalls": [
            "模型估计口径与调查失业率不完全一致。",
            "年度数据存在滞后与修订。",
        ],
        "update_freq": "年度",
        "source_hint": "worldbank",
        "status_rules": {
            "higher_is_worse": True,
            "high_percentile_threshold": 0.8,
            "elevated_percentile_threshold": 0.6,
            "trend_lookback": 10,
            "trend_threshold": 0.3,
        },
    },
    "CN_YOUTH_UNEMPLOYMENT_RATE": {
        "title": "青年失业率（15-24 岁）",
        "layer": "风险分布层",
        "definition": "15-24 岁劳动力失业占比，反映青年吸纳压力与集中度。",
        "formula": "指标口径：世界银行 WDI 定义",
        "how_to_read": [
            "上行提示青年就业吸纳压力上升。",
            "与总体失业率对比判断分布偏移。",
            "持续上行通常意味着结构性压力积累。",
        ],
        "common_pitfalls": [
            "教育在校率变化会影响可比性。",
            "数据滞后或缺口会影响短期判断。",
        ],
        "update_freq": "年度",
        "source_hint": "worldbank",
        "status_rules": {
            "higher_is_worse": True,
            "high_percentile_threshold": 0.8,
            "elevated_percentile_threshold": 0.6,
            "trend_lookback": 10,
            "trend_threshold": 0.5,
        },
    },
    "CN_GINI": {
        "title": "基尼系数",
        "layer": "风险分布层",
        "definition": "收入分配不平等程度指标，反映分配集中度与分布差异。",
        "formula": "指标口径：世界银行 WDI 定义",
        "how_to_read": [
            "上行意味着分配分化扩大、集中度提高。",
            "与贫困率合看弱势群体压力变化。",
            "持续上行比单年波动更值得警惕。",
        ],
        "common_pitfalls": [
            "不同口径与调查方法影响跨期可比性。",
            "数据缺口可能导致趋势判断偏差。",
        ],
        "update_freq": "年度",
        "source_hint": "worldbank",
        "status_rules": {
            "higher_is_worse": True,
            "high_percentile_threshold": 0.8,
            "elevated_percentile_threshold": 0.6,
            "trend_lookback": 10,
            "trend_threshold": 0.01,
        },
    },
    "CN_POVERTY_215": {
        "title": "贫困发生率（2.15 美元/日）",
        "layer": "风险分布层",
        "definition": "按国际贫困线计算的人口占比，刻画尾部脆弱性。",
        "formula": "指标口径：世界银行 WDI 定义",
        "how_to_read": [
            "上行代表脆弱群体占比增加。",
            "与基尼系数结合判断分布与集中程度。",
            "持续上行说明底部压力可能累积。",
        ],
        "common_pitfalls": [
            "口径与币值基准变化影响比较。",
            "数据缺口与滞后较为常见。",
        ],
        "update_freq": "年度",
        "source_hint": "worldbank",
        "status_rules": {
            "higher_is_worse": True,
            "high_percentile_threshold": 0.8,
            "elevated_percentile_threshold": 0.6,
            "trend_lookback": 10,
            "trend_threshold": 0.3,
        },
    },
    "CN_CREDIT_PRIVATE_GDP": {
        "title": "私营部门信贷/GDP",
        "layer": "风险分布层",
        "definition": "私营部门信贷余额占 GDP 比重，作为信用扩张与杠杆集中代理。",
        "formula": "指标口径：世界银行 WDI 定义",
        "how_to_read": [
            "上行意味着杠杆更多集中于私人部门。",
            "与不良贷款率联动判断信用风险分布。",
            "持续上行提示脆弱性累积。",
        ],
        "common_pitfalls": [
            "余额口径与新增信贷不可混用。",
            "金融结构变化影响可比性。",
        ],
        "update_freq": "年度",
        "source_hint": "worldbank",
        "status_rules": {
            "higher_is_worse": True,
            "high_percentile_threshold": 0.8,
            "elevated_percentile_threshold": 0.6,
            "trend_lookback": 10,
            "trend_threshold": 3.0,
        },
    },
    "CN_NPL_RATIO": {
        "title": "不良贷款率",
        "layer": "风险分布层",
        "definition": "不良贷款占总贷款比例，反映资产质量压力。",
        "formula": "指标口径：世界银行 WDI 定义",
        "how_to_read": [
            "上行说明信用风险暴露加大。",
            "与信贷/GDP联动衡量风险分布。",
            "持续上行意味着压力可能累积。",
        ],
        "common_pitfalls": [
            "监管口径调整会影响可比性。",
            "披露滞后或缺口影响短期判断。",
        ],
        "update_freq": "年度",
        "source_hint": "worldbank",
        "status_rules": {
            "higher_is_worse": True,
            "high_percentile_threshold": 0.8,
            "elevated_percentile_threshold": 0.6,
            "trend_lookback": 10,
            "trend_threshold": 0.2,
        },
    },
    "CN_GOV_DEBT_GDP": {
        "title": "政府债务/GDP",
        "layer": "风险分布层",
        "definition": "政府总债务占 GDP 比重，作为财政空间收缩代理。",
        "formula": "指标口径：世界银行 WDI 定义",
        "how_to_read": [
            "上行代表财政风险集中度上升。",
            "与财政余额配合判断缓冲变化。",
            "持续上行意味着财政约束趋紧。",
        ],
        "common_pitfalls": [
            "口径差异影响跨期比较。",
            "数据更新滞后较常见。",
        ],
        "update_freq": "年度",
        "source_hint": "worldbank",
        "status_rules": {
            "higher_is_worse": True,
            "high_percentile_threshold": 0.8,
            "elevated_percentile_threshold": 0.6,
            "trend_lookback": 10,
            "trend_threshold": 2.0,
        },
    },
    "CN_FISCAL_BALANCE_GDP": {
        "title": "政府现金余额/GDP",
        "layer": "风险分布层",
        "definition": "政府现金余额占 GDP 比重，作为财政缓冲代理。",
        "formula": "指标口径：世界银行 WDI 定义",
        "how_to_read": [
            "下行代表财政缓冲减弱。",
            "与政府债务/GDP结合观察风险分布。",
            "持续恶化说明压力可能累积。",
        ],
        "common_pitfalls": [
            "现金口径与赤字口径不完全一致。",
            "数据缺口或滞后影响判断。",
        ],
        "update_freq": "年度",
        "source_hint": "worldbank",
        "status_rules": {
            "higher_is_worse": False,
            "high_percentile_threshold": 0.8,
            "elevated_percentile_threshold": 0.6,
            "trend_lookback": 10,
            "trend_threshold": 0.5,
        },
    },
    "CN_URBANIZATION_RATE": {
        "title": "China Urbanization Rate",
        "layer": "Physical Constraints",
        "definition": "Urban population share capturing long-run spatial shifts.",
        "formula": "Urban population / total population",
        "how_to_read": [
            "Typically rises over long horizons.",
            "Plateauing suggests slower structural migration.",
            "Use with infrastructure constraints for context.",
        ],
        "common_pitfalls": [
            "Comparing across different urban definitions.",
            "Treating single-year moves as cyclical.",
        ],
        "update_freq": "Yearly",
        "source_hint": "worldbank",
        "status_rules": {
            "direction": "higher_is_worse",
            "method": "trend_slope",
            "thresholds": {
                "normal_max_slope": 0.02,
                "elevated_max_slope": 0.06,
            },
            "trend_window": 10,
        },
    },
    "CN_POPULATION_TOTAL": {
        "title": "China Total Population",
        "layer": "Physical Constraints",
        "definition": "Total population size setting long-run scale.",
        "formula": "Total population",
        "how_to_read": [
            "Changes gradually over long horizons.",
            "Levels shape labor supply and demand base.",
            "Combine with growth rate for structural shifts.",
        ],
        "common_pitfalls": [
            "Overweighting single-year revisions.",
            "Ignoring census adjustments.",
        ],
        "update_freq": "Yearly",
        "source_hint": "worldbank",
        "status_rules": {
            "direction": "higher_is_worse",
            "method": "trend_slope",
            "thresholds": {
                "normal_max_slope": 0.02,
                "elevated_max_slope": 0.06,
            },
            "trend_window": 10,
        },
    },
    "CN_POP_GROWTH_ANNUAL_PCT": {
        "title": "China Population Growth (Annual %)",
        "layer": "Physical Constraints",
        "definition": "Annual population growth rate indicating demographic momentum.",
        "formula": "Annual population growth rate (%)",
        "how_to_read": [
            "Persistent declines signal weaker demographic momentum.",
            "Short-term swings often reflect base effects.",
            "Use with total population for structural interpretation.",
        ],
        "common_pitfalls": [
            "Using as a short-term cycle proxy.",
            "Ignoring migration or data revisions.",
        ],
        "update_freq": "Yearly",
        "source_hint": "worldbank",
        "status_rules": {
            "direction": "higher_is_worse",
            "method": "trend_slope",
            "thresholds": {
                "normal_max_slope": 0.02,
                "elevated_max_slope": 0.06,
            },
            "trend_window": 10,
        },
    },
    "CN_ENERGY_USE_PER_CAP": {
        "title": "China Energy Use Per Capita",
        "layer": "Physical Constraints",
        "definition": "Per-capita energy use reflecting long-run resource intensity.",
        "formula": "Energy use per capita (kg oil equivalent)",
        "how_to_read": [
            "Moves with industrial structure over long horizons.",
            "Rising levels can tighten resource constraints.",
            "Use with efficiency metrics for context.",
        ],
        "common_pitfalls": [
            "Ignoring energy mix changes.",
            "Reading short-term variation as cyclical.",
        ],
        "update_freq": "Yearly",
        "source_hint": "worldbank",
        "status_rules": {
            "direction": "higher_is_worse",
            "method": "trend_slope",
            "thresholds": {
                "normal_max_slope": 0.02,
                "elevated_max_slope": 0.06,
            },
            "trend_window": 10,
        },
    },
    "CN_TERTIARY_ENROLL_GROSS": {
        "title": "China Tertiary Enrollment (Gross)",
        "layer": "Physical Constraints",
        "definition": "Gross tertiary enrollment rate as a human capital proxy.",
        "formula": "Gross tertiary enrollment rate (%)",
        "how_to_read": [
            "Upward trend reflects long-run education expansion.",
            "Shifts are gradual and structural.",
            "Impacts long-run productivity and adaptability.",
        ],
        "common_pitfalls": [
            "Equating enrollment with quality or completion.",
            "Ignoring age-structure effects.",
        ],
        "update_freq": "Yearly",
        "source_hint": "worldbank",
        "status_rules": {
            "direction": "higher_is_worse",
            "method": "trend_slope",
            "thresholds": {
                "normal_max_slope": 0.02,
                "elevated_max_slope": 0.06,
            },
            "trend_window": 10,
        },
    },
    "CN_CPI_INFLATION_YOY": {
        "title": "China CPI Inflation YoY",
        "layer": "Cycles & Signals",
        "definition": "World Bank CPI inflation rate for China.",
        "formula": "",
        "how_to_read": [
            "Rising values indicate higher inflation pressure.",
            "Use with other price signals to confirm trends.",
            "Short-term volatility is common.",
        ],
        "common_pitfalls": [
            "Mixing level and rate interpretations.",
            "Overreacting to one-off shocks.",
        ],
        "update_freq": "Yearly",
        "source_hint": "worldbank",
        "status_rules": {
            "direction": "higher_is_worse",
            "method": "percentile",
            "thresholds": {
                "normal_max_pct": 0.60,
                "elevated_max_pct": 0.85,
            },
            "trend_window": 6,
        },
    },
    "PPI_PROXY": {
        "title": "PPI Proxy",
        "layer": "Cycles & Signals",
        "definition": "Proxy for producer price pressure in the pipeline.",
        "formula": "",
        "how_to_read": [
            "Leading signal for future consumer price moves.",
            "Check divergence with CPI for margin dynamics.",
            "Sustained rises indicate upstream cost pressure.",
        ],
        "common_pitfalls": [
            "Assuming one-to-one pass-through to CPI.",
            "Ignoring energy and commodity base effects.",
        ],
        "update_freq": "Monthly",
        "source_hint": "demo",
        "status_rules": {
            "direction": "neutral",
            "method": "percentile",
            "thresholds": {
                "normal_max_pct": 0.60,
                "elevated_max_pct": 0.85,
            },
            "trend_window": 6,
        },
    },
}
METRIC_INTERPRETATIONS_ZH = {
    "DEPENDENCY_RATIO_PROXY": {
        "title": "抚养比代理",
        "layer": "Physical Constraints",
        "definition": "衡量抚养人口占工作年龄人口比例的代理指标。",
        "formula": "抚养人口 / 工作年龄人口",
        "how_to_read": [
            "数值越高，劳动人口负担越重。",
            "变化缓慢，反映人口结构惯性。",
            "跨期对比用于观察结构性变化。",
        ],
        "common_pitfalls": [
            "将短期变化解读为政策效果。",
            "跨国比较忽略年龄结构差异。",
        ],
        "update_freq": "年度",
        "source_hint": "demo",
    },
    "YOUTH_UNEMPLOYMENT_PROXY": {
        "title": "青年失业代理",
        "layer": "风险分布层",
        "definition": "衡量年轻群体劳动力市场压力与分布的代理指标。",
        "formula": "",
        "how_to_read": [
            "上升可能意味着吸纳就业能力走弱。",
            "关注持续性而非一次性波动。",
            "结合参与率等指标判断。",
        ],
        "common_pitfalls": [
            "将代理值当作官方失业率。",
            "忽略教育或在校因素。",
        ],
        "update_freq": "月度",
        "source_hint": "demo",
    },
    "CN_UNEMPLOYMENT_RATE": {
        "title": "失业率（总量）",
        "layer": "风险分布层",
        "definition": "衡量总体就业压力的分布代理指标。",
        "formula": "指标口径：世界银行 WDI 定义",
        "how_to_read": [
            "持续上行意味着就业压力集中在劳动力端。",
            "与青年失业率对照判断压力分布差异。",
            "关注趋势而非单年扰动。",
        ],
        "common_pitfalls": [
            "口径为模型估计值，与调查口径不同。",
            "年度数据存在滞后与修订。",
        ],
        "update_freq": "年度",
        "source_hint": "worldbank",
    },
    "CN_YOUTH_UNEMPLOYMENT_RATE": {
        "title": "青年失业率（15-24 岁）",
        "layer": "风险分布层",
        "definition": "刻画青年群体就业吸纳压力的分布代理指标。",
        "formula": "指标口径：世界银行 WDI 定义",
        "how_to_read": [
            "上行提示青年就业吸纳压力加大。",
            "通常比总体失业率更敏感。",
            "与总体失业率差值用于判断集中度。",
        ],
        "common_pitfalls": [
            "教育在校率变化影响可比性。",
            "统计口径与覆盖面可能变动。",
        ],
        "update_freq": "年度",
        "source_hint": "worldbank",
    },
    "CN_GINI": {
        "title": "基尼系数",
        "layer": "风险分布层",
        "definition": "衡量收入分配分化程度的结构性指标。",
        "formula": "指标口径：世界银行 WDI 定义",
        "how_to_read": [
            "上行表示分配分化扩大。",
            "变化缓慢，更适合观察长期分布趋势。",
            "与贫困率联读识别底部压力。",
        ],
        "common_pitfalls": [
            "口径差异影响跨期可比性。",
            "数据缺口可能导致趋势误判。",
        ],
        "update_freq": "年度",
        "source_hint": "worldbank",
    },
    "CN_POVERTY_215": {
        "title": "贫困发生率（2.15 美元/日）",
        "layer": "风险分布层",
        "definition": "衡量底部脆弱性与尾部风险的分布指标。",
        "formula": "指标口径：世界银行 WDI 定义",
        "how_to_read": [
            "上行代表脆弱群体占比增加。",
            "对宏观波动存在一定滞后。",
            "与基尼结合判断分配集中度。",
        ],
        "common_pitfalls": [
            "口径与币值基准变化影响比较。",
            "覆盖不足可能造成低估。",
        ],
        "update_freq": "年度",
        "source_hint": "worldbank",
    },
    "CN_CREDIT_PRIVATE_GDP": {
        "title": "私营部门信贷/GDP",
        "layer": "风险分布层",
        "definition": "信用扩张与杠杆集中程度的代理指标。",
        "formula": "指标口径：世界银行 WDI 定义",
        "how_to_read": [
            "上行代表信用扩张仍在推进。",
            "与不良贷款率联读识别风险累积。",
            "持续上行提示脆弱性加深。",
        ],
        "common_pitfalls": [
            "余额口径不等于新增信贷。",
            "金融结构变动影响可比性。",
        ],
        "update_freq": "年度",
        "source_hint": "worldbank",
    },
    "CN_NPL_RATIO": {
        "title": "不良贷款率",
        "layer": "风险分布层",
        "definition": "反映资产质量压力与信用风险暴露的指标。",
        "formula": "指标口径：世界银行 WDI 定义",
        "how_to_read": [
            "上行代表资产质量压力抬升。",
            "与信贷/GDP联读判断风险分布。",
            "持续上行意味着风险累积。",
        ],
        "common_pitfalls": [
            "监管与处置口径变化影响可比性。",
            "披露滞后会弱化短期判断。",
        ],
        "update_freq": "年度",
        "source_hint": "worldbank",
    },
    "CN_GOV_DEBT_GDP": {
        "title": "政府债务/GDP",
        "layer": "风险分布层",
        "definition": "政府债务负担与财政空间收缩的代理指标。",
        "formula": "指标口径：世界银行 WDI 定义",
        "how_to_read": [
            "上行提示财政风险集中度提高。",
            "与财政余额联读观察缓冲变化。",
            "长期上行意味着约束趋紧。",
        ],
        "common_pitfalls": [
            "口径差异影响跨期比较。",
            "数据更新滞后较常见。",
        ],
        "update_freq": "年度",
        "source_hint": "worldbank",
    },
    "CN_FISCAL_BALANCE_GDP": {
        "title": "政府现金余额/GDP",
        "layer": "风险分布层",
        "definition": "财政缓冲与收支平衡状况的代理指标。",
        "formula": "指标口径：世界银行 WDI 定义",
        "how_to_read": [
            "下行代表财政缓冲走弱。",
            "与政府债务/GDP结合判断压力集中度。",
            "持续恶化意味着缓冲下降。",
        ],
        "common_pitfalls": [
            "现金口径与赤字口径不完全一致。",
            "数据缺口或滞后影响判断。",
        ],
        "update_freq": "年度",
        "source_hint": "worldbank",
    },
    "CPI_PROXY": {
        "title": "CPI 代理",
        "layer": "Cycles & Signals",
        "definition": "衡量居民消费价格通胀走势的代理指标。",
        "formula": "",
        "how_to_read": [
            "关注方向与斜率，判断通胀动量。",
            "在真实数据中用于平滑波动分项。",
            "与 PPI 对比观察传导信号。",
        ],
        "common_pitfalls": [
            "混淆价格水平与增速。",
            "对短期噪音反应过度。",
        ],
        "update_freq": "月度",
        "source_hint": "demo",
    },
    "CN_DEPENDENCY_RATIO": {
        "title": "中国抚养比",
        "layer": "Physical Constraints",
        "definition": "世界银行口径的中国抚养比。",
        "formula": "",
        "how_to_read": [
            "数值越高，人口负担越重。",
            "长期变化通常较为缓慢。",
            "用于观察结构性变化。",
        ],
        "common_pitfalls": [
            "把短期变化当作周期信号。",
            "忽略政策或迁移背景。",
        ],
        "update_freq": "年度",
        "source_hint": "worldbank",
    },
    "CN_WORKING_AGE_POP_1564": {
        "title": "劳动年龄人口（15-64岁）",
        "layer": "Physical Constraints",
        "definition": "衡量15-64岁人口规模，用于刻画潜在劳动力供给的结构性约束。",
        "formula": "15-64岁人口总量",
        "how_to_read": [
            "变化缓慢，反映人口结构惯性。",
            "长期下行意味着潜在劳动供给趋紧。",
            "与抚养比结合观察结构拐点。",
        ],
        "common_pitfalls": [
            "将短期变化解读为政策成效。",
            "忽略迁移或普查修订影响。",
        ],
        "update_freq": "年度",
        "source_hint": "worldbank",
    },
    "CN_LABOR_PARTICIPATION": {
        "title": "劳动参与率（15岁及以上）",
        "layer": "Physical Constraints",
        "definition": "衡量人口参与劳动市场的长期水平，反映供给端结构。",
        "formula": "劳动力 / 15岁及以上人口",
        "how_to_read": [
            "受老龄化、教育年限等长期因素影响。",
            "趋势变化缓慢，不宜当作周期信号。",
            "与就业结构指标一起理解供给约束。",
        ],
        "common_pitfalls": [
            "把模型估计值当作调查实测值。",
            "将参与率变化等同于失业变化。",
        ],
        "update_freq": "年度",
        "source_hint": "worldbank",
    },
    "CN_URBANIZATION_RATE": {
        "title": "城镇化率",
        "layer": "Physical Constraints",
        "definition": "城市人口占比，刻画人口空间迁移与产业结构的长期转变。",
        "formula": "城市人口 / 总人口",
        "how_to_read": [
            "长期上行体现结构性迁移。",
            "接近平台期意味着新增空间减弱。",
            "与住房与基础设施约束相关联。",
        ],
        "common_pitfalls": [
            "忽略城市定义口径差异。",
            "将单年变化当作周期波动。",
        ],
        "update_freq": "年度",
        "source_hint": "worldbank",
    },
    "CN_POPULATION_TOTAL": {
        "title": "总人口",
        "layer": "Physical Constraints",
        "definition": "总人口规模决定长期供给与需求的基础盘。",
        "formula": "人口总量",
        "how_to_read": [
            "变化缓慢，体现生育与寿命的长期结果。",
            "规模变化影响劳动力与消费基底。",
            "与增长率结合识别结构拐点。",
        ],
        "common_pitfalls": [
            "过度解读单年修订。",
            "忽略普查或口径调整。",
        ],
        "update_freq": "年度",
        "source_hint": "worldbank",
    },
    "CN_POP_GROWTH_ANNUAL_PCT": {
        "title": "人口增长率（年度%）",
        "layer": "Physical Constraints",
        "definition": "人口年度增速，刻画人口动量变化。",
        "formula": "人口增长率（%）",
        "how_to_read": [
            "长期下行意味着人口扩张动力减弱。",
            "短期波动多由基数或口径造成。",
            "与总人口一起判断结构拐点。",
        ],
        "common_pitfalls": [
            "将增速当作短期景气指标。",
            "忽略迁移与统计修订。",
        ],
        "update_freq": "年度",
        "source_hint": "worldbank",
    },
    "CN_ENERGY_USE_PER_CAP": {
        "title": "人均能源使用",
        "layer": "Physical Constraints",
        "definition": "人均能源使用量反映资源消耗强度与产业结构。",
        "formula": "人均能源使用（kg oil equivalent）",
        "how_to_read": [
            "随工业化阶段缓慢调整。",
            "上行可能意味着资源约束增强。",
            "需与能效指标结合解读。",
        ],
        "common_pitfalls": [
            "忽略能源结构变化。",
            "将短期波动视为周期信号。",
        ],
        "update_freq": "年度",
        "source_hint": "worldbank",
    },
    "CN_TERTIARY_ENROLL_GROSS": {
        "title": "高等教育毛入学率",
        "layer": "Physical Constraints",
        "definition": "高等教育毛入学率是人力资本积累的长期代理。",
        "formula": "高等教育在校生 / 相应年龄人口",
        "how_to_read": [
            "长期上行反映教育扩张与技能积累。",
            "变化节奏较慢，属于结构性变量。",
            "影响长期生产率与适应能力。",
        ],
        "common_pitfalls": [
            "将毛入学率等同于完成率或质量。",
            "忽略人口年龄结构变化。",
        ],
        "update_freq": "年度",
        "source_hint": "worldbank",
    },
    "CN_CPI_INFLATION_YOY": {
        "title": "中国 CPI 同比",
        "layer": "Cycles & Signals",
        "definition": "世界银行口径的中国 CPI 同比通胀率。",
        "formula": "",
        "how_to_read": [
            "上升代表通胀压力加大。",
            "结合其他价格指标确认趋势。",
            "短期波动较为常见。",
        ],
        "common_pitfalls": [
            "混淆价格水平与同比增速。",
            "对一次性冲击反应过度。",
        ],
        "update_freq": "年度",
        "source_hint": "worldbank",
    },
    "PPI_PROXY": {
        "title": "PPI 代理",
        "layer": "Cycles & Signals",
        "definition": "衡量上游生产价格压力的代理指标。",
        "formula": "",
        "how_to_read": [
            "对未来 CPI 具有先行信号。",
            "与 CPI 背离可能反映利润挤压。",
            "持续上涨提示成本压力。",
        ],
        "common_pitfalls": [
            "假设完全传导到 CPI。",
            "忽略能源与大宗基数效应。",
        ],
        "update_freq": "月度",
        "source_hint": "demo",
    },
}
STATUS_ZH = {
    "Normal": "正常",
    "Elevated": "偏高",
    "High": "高压力",
}
TREND_ZH = {
    "Rising": "上行",
    "Falling": "下行",
    "Flat": "平稳",
}


def load_metrics(db_path: str) -> pd.DataFrame:
    if not os.path.exists(db_path):
        raise FileNotFoundError(
            f"未找到数据库 {db_path}，请运行: python scripts/update.py"
        )
    conn = sqlite3.connect(db_path)
    try:
        return pd.read_sql_query(
            "SELECT metric_id, date, value, source FROM metrics", conn
        )
    finally:
        conn.close()


def load_layer2_rules(path: str) -> dict[str, dict]:
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        payload = json.load(f)
    if isinstance(payload, list):
        metrics_list = payload
    else:
        metrics_list = payload.get("metrics", [])
    rules = {}
    for item in metrics_list:
        metric_id = item.get("metric_id")
        if metric_id:
            rules[metric_id] = item
    return rules


LAYER2_RULES = load_layer2_rules(LAYER2_CONFIG_PATH)


def _get_metric_series_raw(
    metrics_df: pd.DataFrame, metric_id: str, start_year: int
) -> pd.DataFrame:
    metric_df = metrics_df[metrics_df["metric_id"] == metric_id].copy()
    if metric_df.empty:
        return metric_df
    metric_df = metric_df.dropna(subset=["value"])
    metric_df = metric_df[
        metric_df["date"].str.slice(0, 4).astype(int) >= start_year
    ]
    return metric_df.sort_values("date")


def get_metric_series(
    metrics_df: pd.DataFrame, metric_id: str, start_year: int
) -> pd.DataFrame:
    if metric_id in DERIVED_METRICS:
        left_id, right_id = DERIVED_METRICS[metric_id]
        left_df = _get_metric_series_raw(metrics_df, left_id, start_year)
        right_df = _get_metric_series_raw(metrics_df, right_id, start_year)
        if left_df.empty or right_df.empty:
            return pd.DataFrame(columns=["metric_id", "date", "value", "source"])
        merged = pd.merge(
            left_df[["date", "value"]],
            right_df[["date", "value"]],
            on="date",
            suffixes=("_left", "_right"),
        )
        if merged.empty:
            return pd.DataFrame(columns=["metric_id", "date", "value", "source"])
        merged["value"] = merged["value_left"] - merged["value_right"]
        merged["metric_id"] = metric_id
        merged["source"] = "derived"
        return merged[["metric_id", "date", "value", "source"]].sort_values(
            "date"
        )
    return _get_metric_series_raw(metrics_df, metric_id, start_year)


def render_timeseries(
    metric_df: pd.DataFrame, title: str, container=None
) -> None:
    if metric_df.empty:
        return
    fig = px.line(
        metric_df,
        x="date",
        y="value",
        markers=True,
    )
    fig.update_traces(
        hovertemplate="时间：%{x}<br>数值：%{y:.2f}<extra></extra>"
    )
    fig.update_layout(
        title=title,
        xaxis_title="时间",
        yaxis_title="数值",
        hovermode="x unified",
        margin=dict(l=10, r=10, t=30, b=10),
        height=280,
    )
    if container is None:
        st.plotly_chart(fig, use_container_width=True)
    else:
        with container:
            st.plotly_chart(fig, use_container_width=True)


def compute_series_stats(
    series: pd.Series, lookback: int = 10
) -> tuple[float | None, float | None, str | None]:
    clean_series = series.dropna()
    pct = None
    if len(clean_series) >= 2:
        pct = float(clean_series.rank(pct=True).iloc[-1])
    window = clean_series.tail(lookback)
    if len(window) < 2:
        return pct, None, None
    delta = float(window.iloc[-1] - window.iloc[0])
    if abs(delta) < 1e-6:
        trend = "Flat"
    else:
        trend = "Rising" if delta > 0 else "Falling"
    return pct, delta, trend


def render_status_with_optional_rule(
    series: pd.Series, status_rule: dict | None
) -> None:
    pct, delta, trend = compute_series_stats(series)
    pct_display = f"{pct * 100:.1f}%" if pct is not None else "N/A（样本不足）"
    trend_display = (
        TREND_ZH.get(trend, trend) if trend is not None else "N/A（样本不足）"
    )
    if not status_rule:
        st.info(
            "\n".join(
                [
                    "该指标暂未定义预警规则。",
                    f"当前值：{series.dropna().iloc[-1]:.2f}"
                    if not series.dropna().empty
                    else "当前值：N/A",
                    f"分位数：{pct_display}",
                    f"趋势：{trend_display}",
                ]
            )
        )
        return

    higher_is_worse = status_rule.get("higher_is_worse", True)
    high_pct = status_rule.get("high_percentile_threshold", 0.8)
    elevated_pct = status_rule.get("elevated_percentile_threshold", 0.6)
    trend_threshold = float(status_rule.get("trend_threshold", 0.0))
    status = "Normal"
    if pct is not None:
        adjusted_pct = pct if higher_is_worse else 1 - pct
        if adjusted_pct >= high_pct:
            status = "High"
        elif adjusted_pct >= elevated_pct:
            status = "Elevated"
    bad_trend = (
        (trend == "Rising" and higher_is_worse)
        or (trend == "Falling" and not higher_is_worse)
    )
    if delta is not None and abs(delta) >= trend_threshold and bad_trend:
        if status == "Normal":
            status = "Elevated"
        elif status == "Elevated":
            status = "High"
    status_display = (
        st.success
        if status == "Normal"
        else st.warning
        if status == "Elevated"
        else st.error
    )
    status_zh = {
        "Normal": "正常",
        "Elevated": "高风险",
        "High": "结构性恶化",
    }.get(status, status)
    direction_note = "（数值越高越差）" if higher_is_worse else "（数值越高越好）"
    reason_parts = []
    if pct is None:
        reason_parts.append("分位数样本不足")
    else:
        reason_parts.append(f"分位数为 {pct * 100:.1f}%")
    if trend is None:
        reason_parts.append("趋势样本不足")
    else:
        reason_parts.append(f"趋势为{trend_display}{direction_note}")
    status_display(
        "\n".join(
            [
                f"当前状态：{status_zh}",
                f"当前值：{series.dropna().iloc[-1]:.2f}"
                if not series.dropna().empty
                else "当前值：N/A",
                f"分位数：{pct_display}",
                f"趋势：{trend_display}",
                f"原因：{'，'.join(reason_parts)}。",
            ]
        )
    )


def render_layer_page(
    layer_key: str, layer_title: str, layer_subtitle: str, config_path: str
) -> None:
    layer_rules = load_layer2_rules(config_path)
    metric_items = list(layer_rules.values())
    if not metric_items:
        st.info("该层配置未加载，暂无法展示。")
        return

    mode = st.radio(
        "视图模式",
        ["结构总览（同屏）", "结构拆解（子视角）", "单指标详情"],
        horizontal=True,
        key=f"{layer_key}_mode",
    )

    categories = []
    for item in metric_items:
        category = item.get("category", "default")
        if category not in categories:
            categories.append(category)

    if mode == "结构总览（同屏）":
        start_year = st.slider(
            "起始年份",
            1960,
            2025,
            1990,
            step=5,
            key=f"{layer_key}_overview_year",
        )
        if layer_key == "L3":
            st.write(
                "结构摘要：本层用于周期定位与信号观察，不用于短期预测。"
            )
        else:
            st.write(
                "结构摘要：政策变量→传导→结果变量框架，用于结构性判断，不作结论性预测。"
            )

        missing_metrics = []
        for item in metric_items:
            metric_id = item["metric_id"]
            metric_df = get_metric_series(metrics, metric_id, start_year)
            if metric_df.empty:
                missing_metrics.append(
                    f"{item.get('name_cn', metric_id)} ({metric_id})"
                )
        if missing_metrics:
            st.info("缺数据指标：" + "，".join(missing_metrics))

        for category in categories:
            st.markdown(f"### {category}")
            category_items = [
                item for item in metric_items if item.get("category") == category
            ]
            shown = 0
            cols = st.columns(2)
            col_idx = 0
            for item in category_items:
                if shown >= 2:
                    break
                metric_id = item["metric_id"]
                metric_df = get_metric_series(metrics, metric_id, start_year)
                if metric_df.empty:
                    continue
                render_timeseries(
                    metric_df, item.get("name_cn", metric_id), cols[col_idx]
                )
                shown += 1
                col_idx = 1 - col_idx
            if shown == 0:
                st.caption("该子视角暂无可展示指标。")
        return

    if mode == "结构拆解（子视角）":
        start_year = st.slider(
            "起始年份",
            1960,
            2025,
            1990,
            step=5,
            key=f"{layer_key}_decompose_year",
        )
        tabs = st.tabs(categories)
        for tab, category in zip(tabs, categories, strict=False):
            with tab:
                st.markdown("结构性摘要：本视角用于结构性观察，不用于预测。")
                category_items = [
                    item for item in metric_items if item.get("category") == category
                ]
                missing_metrics = []
                for item in category_items:
                    metric_id = item["metric_id"]
                    metric_df = get_metric_series(metrics, metric_id, start_year)
                    if metric_df.empty:
                        missing_metrics.append(
                            f"{item.get('name_cn', metric_id)} ({metric_id})"
                        )
                if missing_metrics:
                    st.info("缺数据指标：" + "，".join(missing_metrics))

                available_items = [
                    item
                    for item in category_items
                    if not get_metric_series(
                        metrics, item["metric_id"], start_year
                    ).empty
                ]
                if not available_items:
                    st.caption("该子视角暂无可展示指标。")
                    continue
                cols = st.columns(2)
                for idx, item in enumerate(available_items):
                    metric_df = get_metric_series(
                        metrics, item["metric_id"], start_year
                    )
                    render_timeseries(
                        metric_df,
                        item.get("name_cn", item["metric_id"]),
                        cols[idx % 2],
                    )
        return

    metric_options = [
        (item.get("name_cn", item["metric_id"]), item["metric_id"])
        for item in metric_items
    ]
    selected_label = st.selectbox(
        "选择指标",
        [label for label, _ in metric_options],
        key=f"{layer_key}_metric",
    )
    selected_metric = next(
        metric_id for label, metric_id in metric_options if label == selected_label
    )
    item = layer_rules.get(selected_metric, {})
    metric_df = get_metric_series(metrics, selected_metric, 0)
    if not metric_df.empty and "source" in metric_df.columns:
        latest_source = metric_df["source"].dropna()
        if not latest_source.empty:
            source_display = SOURCE_LABELS.get(
                latest_source.iloc[-1], latest_source.iloc[-1]
            )
        else:
            source_display = item.get("source_cn", "暂无")
    else:
        source_display = item.get("source_cn", "暂无")
    if not item.get("definition_cn") and not item.get("how_to_read_cn"):
        st.info("该指标暂未补充解读。")
    else:
        st.info(
            "\n".join(
                [
                    f"**{item.get('name_cn', selected_metric)}**",
                    f"层级：{item.get('layer', layer_title)}",
                    f"定义：{item.get('definition_cn', '暂无')}",
                    f"如何解读：{item.get('how_to_read_cn', '暂无')}",
                    f"常见误区：{item.get('pitfalls_cn', '暂无')}",
                    f"更新频率：{item.get('update_frequency_cn', '暂无')}",
                    f"来源：{source_display}",
                ]
            )
        )

    if metric_df.empty:
        st.info("暂无数据。")
        return

    render_status_with_optional_rule(
        metric_df["value"].astype(float), item.get("status_rule")
    )
    st.subheader("时间序列")
    render_timeseries(metric_df, item.get("name_cn", selected_metric))
    st.subheader("数据表")
    table_df_display = metric_df.copy()
    table_df_display = table_df_display.rename(
        columns={
            "metric_id": "指标ID",
            "date": "日期",
            "value": "数值",
            "source": "来源",
        }
    )
    if "来源" in table_df_display.columns:
        table_df_display["来源"] = table_df_display["来源"].map(
            lambda value: SOURCE_LABELS.get(value, value)
        )
    st.dataframe(table_df_display, use_container_width=True)


try:
    metrics = load_metrics(DB_PATH)
except Exception as exc:
    st.error(f"指标加载失败：{exc}")
    st.stop()

if metrics.empty:
    st.error("指标表中暂无数据。")
    st.stop()

selected_layer = st.sidebar.radio(
    "导航",
    list(LAYER_METRICS.keys()),
    index=0,
    format_func=lambda layer: LAYER_NAME_ZH.get(layer, layer),
)
st.subheader(LAYER_DESCRIPTIONS_ZH.get(selected_layer, ""))
if selected_layer == "Cycles & Signals":
    render_layer3(DB_PATH)
    st.stop()
if selected_layer == "Policy & Feedback":
    render_layer4(DB_PATH)
    st.stop()
if selected_layer == "Risk Distribution":
    audit_missing = []
    for metric_id in LAYER_METRICS.get("Risk Distribution", []):
        layer2_rule = LAYER2_RULES.get(metric_id)
        if layer2_rule:
            interpretation_missing = not layer2_rule.get("name_cn")
            status_missing = not layer2_rule.get("warning_rules")
        else:
            interpretation_missing = metric_id not in METRIC_INTERPRETATIONS_ZH
            status_missing = not METRIC_INTERPRETATIONS.get(
                metric_id, {}
            ).get("status_rules")
        if interpretation_missing or status_missing:
            audit_missing.append(
                f"{get_metric_label(metric_id)} ({metric_id})"
            )
    if audit_missing:
        st.warning(
            "风险分布层缺口审计：缺少解释或状态规则的指标："
            + "，".join(audit_missing)
        )

available_metrics = set(metrics["metric_id"].unique())
layer_metric_ids = []
for metric_id in LAYER_METRICS[selected_layer]:
    if metric_id in available_metrics:
        layer_metric_ids.append(metric_id)
        continue
    if metric_id in DERIVED_METRICS:
        left_id, right_id = DERIVED_METRICS[metric_id]
        if left_id in available_metrics and right_id in available_metrics:
            layer_metric_ids.append(metric_id)
if not layer_metric_ids:
    st.error(
        f"未找到 {LAYER_NAME_ZH.get(selected_layer, selected_layer)} 的指标，"
        "请运行: python scripts/update.py"
    )
    st.stop()

mode = None
if selected_layer == "Physical Constraints":
    mode = st.radio(
        "视图模式",
        ["结构总览（同屏）", "单指标详情"],
        horizontal=True,
    )
elif selected_layer == "Risk Distribution":
    mode = st.radio(
        "视图模式",
        ["结构总览（同屏）", "结构拆解（子视角）", "单指标详情"],
        horizontal=True,
    )

if mode == "结构总览（同屏）":
    if selected_layer == "Physical Constraints":
        min_year = st.slider("起始年份", 1960, 2025, 1980, step=5)
        overview_df = metrics[metrics["metric_id"].isin(PHYSICAL_METRICS)].copy()
        overview_df = overview_df.dropna(subset=["value"])
        overview_df = overview_df[
            overview_df["date"].str.slice(0, 4).astype(int) >= min_year
        ]
        st.write(build_physical_summary(overview_df))

        def render_overview_chart(metric_id: str, container):
            metric_df = overview_df[overview_df["metric_id"] == metric_id].copy()
            metric_df = metric_df.sort_values("date")
            if metric_df.empty:
                latest_line = "最新：暂无数据"
            else:
                latest_row = metric_df.iloc[-1]
                latest_value = latest_row["value"]
                latest_date = latest_row["date"]
                latest_source = SOURCE_LABELS.get(
                    latest_row["source"], latest_row["source"]
                )
                latest_line = (
                    f"最新：{latest_value:.2f}（{latest_date}）｜来源：{latest_source}"
                )

            fig = px.line(
                metric_df,
                x="date",
                y="value",
                markers=True,
            )
            fig.update_traces(
                hovertemplate="时间：%{x}<br>数值：%{y}<extra></extra>"
            )
            fig.update_layout(
                xaxis_title="时间",
                yaxis_title="数值",
                hovermode="x unified",
                margin=dict(l=10, r=10, t=10, b=10),
            )
            with container:
                st.markdown(f"**{get_metric_label(metric_id)}**")
                st.caption(latest_line)
                st.plotly_chart(fig, use_container_width=True)

        overview_rows = [
            ("CN_DEPENDENCY_RATIO", "CN_WORKING_AGE_POP_1564"),
            ("CN_LABOR_PARTICIPATION", "CN_POP_GROWTH_ANNUAL_PCT"),
            ("CN_POPULATION_TOTAL", "CN_URBANIZATION_RATE"),
            ("CN_ENERGY_USE_PER_CAP", None),
        ]
        for left_metric, right_metric in overview_rows:
            col_left, col_right = st.columns(2)
            render_overview_chart(left_metric, col_left)
            if right_metric:
                render_overview_chart(right_metric, col_right)
        st.stop()

    if selected_layer == "Risk Distribution":
        risk_years = metrics[
            metrics["metric_id"].isin(RISK_OVERVIEW_METRICS)
        ]["date"]
        if not risk_years.empty:
            min_year_data = int(risk_years.str.slice(0, 4).min())
        else:
            min_year_data = 1990
        default_year = max(1990, min_year_data)
        step = 5
        base_year = 1960
        offset = (default_year - base_year) % step
        if offset != 0:
            default_year = default_year + (step - offset)
        start_year = st.slider(
            "起始年份",
            base_year,
            2025,
            default_year,
            step=step,
            key="risk_start_year",
        )

        missing_metrics = []
        present_metrics = []
        for metric_id in RISK_OVERVIEW_METRICS:
            metric_df = get_metric_series(metrics, metric_id, start_year)
            if metric_df.empty:
                missing_metrics.append(metric_id)
            else:
                present_metrics.append(metric_id)

        if missing_metrics:
            missing_labels = [
                get_metric_label(metric_id) for metric_id in missing_metrics
            ]
            st.info(f"以下指标缺少数据已跳过：{', '.join(missing_labels)}")

        summary_df = metrics[
            metrics["metric_id"].isin(RISK_SUMMARY_METRICS)
        ].copy()
        summary_df = summary_df.dropna(subset=["value"])
        summary_df = summary_df[
            summary_df["date"].str.slice(0, 4).astype(int) >= start_year
        ]
        st.write(build_risk_summary(summary_df, LAYER2_RULES))

        def render_risk_chart(metric_id: str, container):
            metric_df = get_metric_series(metrics, metric_id, start_year)
            if metric_df.empty:
                return
            latest_row = metric_df.iloc[-1]
            latest_value = latest_row["value"]
            latest_date = latest_row["date"]
            latest_source = SOURCE_LABELS.get(
                latest_row["source"], latest_row["source"]
            )
            latest_line = (
                f"最新：{latest_value:.2f}（{latest_date}）｜来源：{latest_source}"
            )

            fig = px.line(
                metric_df,
                x="date",
                y="value",
                markers=True,
            )
            fig.update_traces(
                hovertemplate="时间：%{x}<br>数值：%{y:.2f}<extra></extra>"
            )
            fig.update_layout(
                xaxis_title="时间",
                yaxis_title="数值",
                hovermode="x unified",
                margin=dict(l=10, r=10, t=10, b=10),
                height=280,
            )
            with container:
                st.markdown(f"**{get_metric_label(metric_id)}**")
                st.caption(latest_line)
                st.plotly_chart(fig, use_container_width=True)

        if not present_metrics:
            st.info("暂无可展示指标")
        for idx in range(0, len(present_metrics), 2):
            col_left, col_right = st.columns(2)
            render_risk_chart(present_metrics[idx], col_left)
            if idx + 1 < len(present_metrics):
                render_risk_chart(present_metrics[idx + 1], col_right)
        st.stop()
elif mode == "结构拆解（子视角）":
    if selected_layer != "Risk Distribution":
        st.info("当前层不支持结构拆解视图。")
        st.stop()

    risk_years = metrics[metrics["metric_id"].isin(RISK_OVERVIEW_METRICS)][
        "date"
    ]
    if not risk_years.empty:
        min_year_data = int(risk_years.str.slice(0, 4).min())
    else:
        min_year_data = 1990
    default_year = max(1990, min_year_data)
    step = 5
    base_year = 1960
    offset = (default_year - base_year) % step
    if offset != 0:
        default_year = default_year + (step - offset)
    start_year = st.slider(
        "起始年份",
        base_year,
        2025,
        default_year,
        step=step,
        key="risk_decompose_start_year",
    )

    st.markdown("### 年轻人风险")
    youth_df = get_metric_series(
        metrics, "CN_YOUTH_UNEMPLOYMENT_RATE", start_year
    )
    total_df = get_metric_series(metrics, "CN_UNEMPLOYMENT_RATE", start_year)
    diff_df = pd.DataFrame(columns=["date", "value"])
    if not youth_df.empty and not total_df.empty:
        merged = pd.merge(
            youth_df[["date", "value"]],
            total_df[["date", "value"]],
            on="date",
            suffixes=("_youth", "_total"),
        )
        if not merged.empty:
            merged["value"] = merged["value_youth"] - merged["value_total"]
            diff_df = merged[["date", "value"]]

    summary_parts = []
    youth_delta, youth_count = compute_recent_delta(youth_df["value"])
    total_delta, total_count = compute_recent_delta(total_df["value"])
    diff_delta, diff_count = compute_recent_delta(diff_df["value"])
    diff_latest = (
        diff_df["value"].dropna().iloc[-1] if not diff_df.empty else None
    )
    if diff_latest is not None and diff_latest > 5:
        summary_parts.append("青年失业率显著高于总体")
    if diff_count >= 2 and diff_delta > 0:
        summary_parts.append("差值扩大")
    if diff_latest is not None and diff_latest > 5 and diff_count >= 2 and diff_delta > 0:
        summary_parts.append("就业压力显著向年轻群体集中，存在代际吸纳断层风险。")
    elif not summary_parts:
        summary_parts.append("就业压力分布未出现明显向青年集中。")
    summary_parts.append("本视角用于结构性判断，不用于预测。")
    st.markdown("结构性摘要：" + "；".join(summary_parts))

    cols = st.columns(2)
    render_timeseries(
        youth_df, get_metric_label("CN_YOUTH_UNEMPLOYMENT_RATE"), cols[0]
    )
    render_timeseries(
        total_df, get_metric_label("CN_UNEMPLOYMENT_RATE"), cols[1]
    )
    if not diff_df.empty:
        render_timeseries(diff_df, "青年-总体失业率差", None)

    st.markdown("### 居民 / 分配风险")
    gini_df = get_metric_series(metrics, "CN_GINI", start_year)
    poverty_df = get_metric_series(metrics, "CN_POVERTY_215", start_year)
    gini_delta, gini_count = compute_recent_delta(gini_df["value"])
    poverty_delta, poverty_count = compute_recent_delta(poverty_df["value"])
    summary_parts = []
    if gini_count >= 2 and gini_delta > 0:
        summary_parts.append("分配分化持续恶化")
    if poverty_count >= 2 and poverty_delta > 0:
        summary_parts.append("底部风险抬头")
    if not summary_parts:
        summary_parts.append("分配与脆弱性暂无持续恶化信号")
    summary_parts.append("该视角为慢变量，不用于短期预测。")
    st.markdown("结构性摘要：" + "；".join(summary_parts))
    cols = st.columns(2)
    render_timeseries(gini_df, get_metric_label("CN_GINI"), cols[0])
    render_timeseries(poverty_df, get_metric_label("CN_POVERTY_215"), cols[1])

    st.markdown("### 金融体系风险")
    credit_df = get_metric_series(metrics, "CN_CREDIT_PRIVATE_GDP", start_year)
    npl_df = get_metric_series(metrics, "CN_NPL_RATIO", start_year)
    credit_delta, credit_count = compute_recent_delta(credit_df["value"])
    npl_delta, npl_count = compute_recent_delta(npl_df["value"])
    summary_parts = []
    if credit_count >= 2 and credit_delta > 0:
        summary_parts.append("信用扩张仍在推进")
    if npl_count >= 2 and npl_delta > 0:
        summary_parts.append("不良率同步上行")
    if credit_count >= 2 and npl_count >= 2 and credit_delta > 0 and npl_delta > 0:
        summary_parts.append("风险积累中")
    if not summary_parts:
        summary_parts.append("金融体系风险未见同步抬升")
    summary_parts.append("本视角用于结构性判断，不用于预测。")
    st.markdown("结构性摘要：" + "；".join(summary_parts))
    cols = st.columns(2)
    render_timeseries(
        credit_df, get_metric_label("CN_CREDIT_PRIVATE_GDP"), cols[0]
    )
    render_timeseries(npl_df, get_metric_label("CN_NPL_RATIO"), cols[1])

    st.markdown("### 政府与缓冲")
    debt_df = get_metric_series(metrics, "CN_GOV_DEBT_GDP", start_year)
    fiscal_df = get_metric_series(metrics, "CN_FISCAL_BALANCE_GDP", start_year)
    if debt_df.empty and fiscal_df.empty:
        st.info("政府与缓冲指标缺少数据，暂无法判断。")
        summary_parts = ["本视角用于结构性判断，不用于预测。"]
    else:
        debt_delta, debt_count = compute_recent_delta(debt_df["value"])
        fiscal_delta, fiscal_count = compute_recent_delta(fiscal_df["value"])
        summary_parts = []
        if debt_count >= 2 and debt_delta > 0:
            summary_parts.append("政府债务负担上升")
        if not fiscal_df.empty:
            fiscal_latest = fiscal_df["value"].dropna().iloc[-1]
            if fiscal_latest < 0:
                summary_parts.append("财政持续赤字")
            if fiscal_count >= 2 and fiscal_delta < 0:
                summary_parts.append("财政缓冲走弱")
        if not summary_parts:
            summary_parts.append("财政压力未见同步恶化")
        summary_parts.append("本视角用于结构性判断，不用于预测。")
    st.markdown("结构性摘要：" + "；".join(summary_parts))
    cols = st.columns(2)
    render_timeseries(debt_df, get_metric_label("CN_GOV_DEBT_GDP"), cols[0])
    render_timeseries(
        fiscal_df, get_metric_label("CN_FISCAL_BALANCE_GDP"), cols[1]
    )
    st.stop()
else:
    selected_metric = st.selectbox(
        "选择指标",
        layer_metric_ids,
        format_func=get_metric_label,
    )

    filtered = get_metric_series(metrics, selected_metric, 0)
    date_parsed = pd.to_datetime(filtered["date"], format="%Y-%m", errors="coerce")
    if date_parsed.notna().any():
        filtered["date_parsed"] = date_parsed
        filtered = filtered.sort_values("date_parsed")
        last_dt = filtered["date_parsed"].max()
        last_update = last_dt.strftime("%Y-%m") if pd.notna(last_dt) else "暂无"
    else:
        filtered = filtered.sort_values("date")
        last_update = filtered["date"].max() if not filtered.empty else "暂无"
    st.write(f"最新更新：{last_update}")

    interpretation = METRIC_INTERPRETATIONS.get(selected_metric)
    interpretation_zh = METRIC_INTERPRETATIONS_ZH.get(selected_metric)
    layer2_rule = LAYER2_RULES.get(selected_metric)
    if layer2_rule:
        source_hint_display = SOURCE_LABELS.get(
            layer2_rule["data_source"], layer2_rule["data_source"]
        )
        with st.container():
            st.info(
                "\n".join(
                    [
                        f"**{layer2_rule['name_cn']}**",
                        f"层级：{layer2_rule['layer']}",
                        f"定义：{layer2_rule['definition']}",
                        f"归类原因：{layer2_rule['why_in_this_layer']}",
                        f"结构联动：{layer2_rule['structural_linkage']}",
                        f"同层总览提示：{layer2_rule['overview_summary']}",
                        "如何解读：",
                        "\n".join(
                            [f"- {item}" for item in layer2_rule["how_to_read"]]
                        ),
                        "常见误区：",
                        "\n".join(
                            [
                                f"- {item}"
                                for item in layer2_rule[
                                    "common_misinterpretations"
                                ]
                            ]
                        ),
                        f"更新频率：{layer2_rule['update_frequency']}",
                        f"来源：{source_hint_display}",
                    ]
                )
            )
    elif interpretation_zh:
        source_hint_display = SOURCE_LABELS.get(
            interpretation_zh["source_hint"], interpretation_zh["source_hint"]
        )
        with st.container():
            st.info(
                "\n".join(
                    [
                        f"**{interpretation_zh['title']}**",
                        f"层级：{LAYER_NAME_ZH.get(interpretation_zh['layer'], '')}",
                        f"定义：{interpretation_zh['definition']}",
                        (
                            f"公式：{interpretation_zh['formula']}"
                            if interpretation_zh["formula"]
                            else "公式：暂无"
                        ),
                        "如何解读：",
                        "\n".join(
                            [f"- {item}" for item in interpretation_zh["how_to_read"]]
                        ),
                        "常见误区：",
                        "\n".join(
                            [
                                f"- {item}"
                                for item in interpretation_zh["common_pitfalls"]
                            ]
                        ),
                        f"更新频率：{interpretation_zh['update_freq']}",
                        f"来源：{source_hint_display}",
                    ]
                )
            )
    else:
        st.info("该指标暂无解读。")

    status_rules = None
    if layer2_rule and layer2_rule.get("warning_rules"):
        status_rules = layer2_rule["warning_rules"]
    elif interpretation:
        status_rules = interpretation.get("status_rules")
    if filtered.empty:
        st.info("暂无状态数据。")
    elif not status_rules:
        st.info("该指标暂未定义结构性规则。")
    else:
        series = filtered["value"].astype(float)
        current_value = series.iloc[-1]
        if pd.isna(current_value):
            st.info("暂无状态数据。")
        else:
            clean_series = series.dropna()
            if "higher_is_worse" in status_rules:
                higher_is_worse = status_rules["higher_is_worse"]
                high_pct = status_rules.get("high_percentile_threshold", 0.8)
                elevated_pct = status_rules.get(
                    "elevated_percentile_threshold", 0.6
                )
                trend_lookback = int(status_rules.get("trend_lookback", 10))
                trend_threshold = float(status_rules.get("trend_threshold", 0.0))

                pct = None
                if len(clean_series) >= 2:
                    pct = clean_series.rank(pct=True).iloc[-1]

                window = clean_series.tail(trend_lookback)
                if len(window) < 2:
                    trend = None
                    slope = None
                else:
                    delta = window.iloc[-1] - window.iloc[0]
                    slope = float(delta)
                    if abs(delta) < 1e-6:
                        trend = "Flat"
                    else:
                        trend = "Rising" if delta > 0 else "Falling"

                if pct is None:
                    status = "Normal"
                else:
                    adjusted_pct = pct if higher_is_worse else 1 - pct
                    if adjusted_pct >= high_pct:
                        status = "High"
                    elif adjusted_pct >= elevated_pct:
                        status = "Elevated"
                    else:
                        status = "Normal"

                bad_trend = (
                    (trend == "Rising" and higher_is_worse)
                    or (trend == "Falling" and not higher_is_worse)
                )
                if slope is not None and abs(slope) >= trend_threshold and bad_trend:
                    if status == "Normal":
                        status = "Elevated"
                    elif status == "Elevated":
                        status = "High"

                status_display = (
                    st.success
                    if status == "Normal"
                    else st.warning
                    if status == "Elevated"
                    else st.error
                )
                if layer2_rule:
                    status_zh = {
                        "Normal": "正常",
                        "Elevated": "高风险",
                        "High": "结构性恶化",
                    }.get(status, status)
                else:
                    status_zh = STATUS_ZH.get(status, status)
                direction_note = "（数值越高越差）" if higher_is_worse else "（数值越高越好）"
                pct_display = (
                    f"{pct * 100:.1f}%" if pct is not None else "N/A（样本不足）"
                )
                trend_zh = (
                    TREND_ZH.get(trend, trend)
                    if trend is not None
                    else "N/A（样本不足）"
                )
                reason_parts = []
                if pct is None:
                    reason_parts.append("分位数样本不足")
                else:
                    reason_parts.append(f"分位数为 {pct * 100:.1f}%")
                if trend is None:
                    reason_parts.append("趋势样本不足")
                else:
                    reason_parts.append(f"趋势为{trend_zh}{direction_note}")
                reason = "，".join(reason_parts) + "。"
                status_display(
                    "\n".join(
                        [
                            f"当前状态：{status_zh}",
                            f"当前值：{current_value:.2f}",
                            f"分位数：{pct_display}",
                            f"趋势：{trend_zh}",
                            f"原因：{reason}",
                        ]
                    )
                )
            else:
                direction = status_rules["direction"]
                method = status_rules.get("method", "percentile")
                thresholds = status_rules["thresholds"]

                window_size = int(status_rules.get("trend_window", 10))
                window = clean_series.tail(window_size)
                if len(window) < 2:
                    trend = "Flat"
                    slope = 0.0
                else:
                    delta = window.iloc[-1] - window.iloc[0]
                    slope = delta / (len(window) - 1)
                    if abs(delta) < 1e-6:
                        trend = "Flat"
                    else:
                        trend = "Rising" if delta > 0 else "Falling"

                direction_note = ""
                if direction == "higher_is_worse":
                    direction_note = "（数值越高越差）"
                elif direction == "higher_is_better":
                    direction_note = "（数值越高越好）"

                if method == "trend_slope":
                    abs_slope = abs(slope)
                    normal_max = thresholds["normal_max_slope"]
                    elevated_max = thresholds["elevated_max_slope"]
                    bad_trend = (
                        (trend == "Rising" and direction == "higher_is_worse")
                        or (trend == "Falling" and direction == "higher_is_better")
                    )

                    if bad_trend:
                        if abs_slope <= normal_max:
                            status = "Normal"
                            status_display = st.success
                        elif abs_slope <= elevated_max:
                            status = "Elevated"
                            status_display = st.warning
                        else:
                            status = "High"
                            status_display = st.error
                    else:
                        if abs_slope <= normal_max:
                            status = "Normal"
                            status_display = st.success
                        else:
                            status = "Elevated"
                            status_display = st.warning

                    status_zh = STATUS_ZH.get(status, status)
                    trend_zh = TREND_ZH.get(trend, trend)
                    slope_text = f"{slope:.3f}/期"
                    reason = (
                        f"近{len(window)}期斜率为 {slope_text}，"
                        f"趋势为{trend_zh}{direction_note}。"
                    )
                    status_display(
                        "\n".join(
                            [
                                f"当前状态：{status_zh}",
                                f"当前值：{current_value:.2f}",
                                "分位数：NA",
                                f"斜率：{slope_text}",
                                f"趋势：{trend_zh}",
                                f"原因：{reason}",
                            ]
                        )
                    )
                else:
                    pct = series.rank(pct=True).iloc[-1]
                    adjusted_pct = (
                        1 - pct if direction == "higher_is_better" else pct
                    )

                    if adjusted_pct <= thresholds["normal_max_pct"]:
                        status = "Normal"
                        status_display = st.success
                    elif adjusted_pct <= thresholds["elevated_max_pct"]:
                        status = "Elevated"
                        status_display = st.warning
                    else:
                        status = "High"
                        status_display = st.error

                    pct_display = pct * 100
                    status_zh = STATUS_ZH.get(status, status)
                    trend_zh = TREND_ZH.get(trend, trend)
                    reason = (
                        f"当前值处于 {pct_display:.1f} 分位，"
                        f"趋势为{trend_zh}{direction_note}。"
                    )
                    status_display(
                        "\n".join(
                            [
                                f"当前状态：{status_zh}",
                                f"当前值：{current_value:.2f}",
                                f"分位数：{pct_display:.1f}%",
                                f"趋势：{trend_zh}",
                                f"原因：{reason}",
                            ]
                        )
                    )

    st.subheader("时间序列")
    chart_df = filtered.copy()
    if "date_parsed" in chart_df.columns:
        x_col = "date_parsed"
    else:
        x_col = "date"
    fig = px.line(
        chart_df,
        x=x_col,
        y="value",
        title=get_metric_label(selected_metric),
        markers=True,
    )
    fig.update_traces(
        hovertemplate="时间：%{x}<br>数值：%{y}<extra></extra>"
    )
    fig.update_layout(
        xaxis_title="时间",
        yaxis_title="数值",
        hovermode="x unified",
    )
    st.plotly_chart(fig, use_container_width=True)

    st.subheader("数据表")
    table_df = (
        filtered.drop(columns=["date_parsed"])
        if "date_parsed" in filtered.columns
        else filtered
    )
    table_df_display = table_df.copy()
    table_df_display = table_df_display.rename(
        columns={
            "metric_id": "指标ID",
            "date": "日期",
            "value": "数值",
            "source": "来源",
        }
    )
    if "来源" in table_df_display.columns:
        table_df_display["来源"] = table_df_display["来源"].map(
            lambda value: SOURCE_LABELS.get(value, value)
        )
    st.dataframe(table_df_display, use_container_width=True)
