import os
import sqlite3

import pandas as pd
import plotly.express as px
import streamlit as st


st.set_page_config(page_title="指标看板", layout="wide")
st.title("指标看板")
st.caption("来自 SQLite 的时间序列图表与数据表。")

DB_PATH = os.path.join("data", "metrics.db")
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
}
SOURCE_LABELS = {
    "worldbank": "世界银行",
    "ilo": "国际劳工组织",
    "unesco": "联合国教科文组织",
    "demo": "示例数据",
}


def get_metric_label(metric_id: str) -> str:
    if metric_id in METRIC_LABELS:
        return METRIC_LABELS[metric_id]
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
    "Risk Distribution": ["YOUTH_UNEMPLOYMENT_PROXY"],
    "Cycles & Signals": ["CPI_PROXY", "PPI_PROXY", "CN_CPI_INFLATION_YOY"],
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
LAYER_NAME_ZH = {
    "Physical Constraints": "物理约束层",
    "Risk Distribution": "风险分布",
    "Cycles & Signals": "周期与信号",
}
LAYER_DESCRIPTIONS_ZH = {
    "Physical Constraints": "长期产能的结构性约束。",
    "Risk Distribution": "影响结果分散度的风险因素。",
    "Cycles & Signals": "周期指标与短期信号。",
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
        "title": "Youth Unemployment Proxy",
        "layer": "Risk Distribution",
        "definition": "Proxy for labor market stress among younger cohorts.",
        "formula": "",
        "how_to_read": [
            "Rising values may signal weaker labor absorption.",
            "Look for persistence rather than one-off spikes.",
            "Use alongside participation indicators for context.",
        ],
        "common_pitfalls": [
            "Treating proxy values as official rates.",
            "Ignoring education or enrollment effects.",
        ],
        "update_freq": "Monthly",
        "source_hint": "demo",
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
        "layer": "Risk Distribution",
        "definition": "衡量年轻群体劳动力市场压力的代理指标。",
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

available_metrics = set(metrics["metric_id"].unique())
layer_metric_ids = [
    metric_id
    for metric_id in LAYER_METRICS[selected_layer]
    if metric_id in available_metrics
]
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

if mode == "结构总览（同屏）":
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
else:
    selected_metric = st.selectbox(
        "选择指标",
        layer_metric_ids,
        format_func=get_metric_label,
    )

filtered = metrics[metrics["metric_id"] == selected_metric].copy()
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
if interpretation and interpretation_zh:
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

status_rules = (
    interpretation.get("status_rules") if interpretation else None
)
if filtered.empty:
    st.info("暂无状态数据。")
elif not status_rules:
    st.info("该指标未定义状态规则。")
else:
    series = filtered["value"].astype(float)
    current_value = series.iloc[-1]
    if pd.isna(current_value):
        st.info("暂无状态数据。")
    else:
        direction = status_rules["direction"]
        method = status_rules.get("method", "percentile")
        thresholds = status_rules["thresholds"]

        clean_series = series.dropna()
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
