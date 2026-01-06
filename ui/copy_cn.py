COPY_CN = {
    "signal_summary": {
        "title": "信号摘要",
        "inflation_label": "通胀信号",
        "growth_label": "增长信号",
        "consistency_label": "一致性",
        "coverage_label": "数据覆盖",
        "as_of_label": "截至",
        "fallback": "不明",
        "direction": {
            "inflation_up": "抬升",
            "inflation_down": "回落",
            "inflation_flat": "震荡",
            "growth_up": "走强",
            "growth_down": "走弱",
            "growth_flat": "企稳",
        },
        "consistency": {
            "high": "高",
            "mid": "中",
            "low": "低",
            "unknown": "不明",
        },
    },
    "module_card": {
        "headline_template": "{title}：当前信号{signal}（近{window}期{momentum}）",
        "signal_label": {
            "positive": "偏正",
            "negative": "偏负",
            "neutral": "中性",
            "unknown": "不明",
        },
        "momentum_label": {
            "strengthen": "强化",
            "ease": "缓和",
            "flat": "震荡",
            "unknown": "不明",
        },
        "mechanism_title": "机制解释",
        "watch_title": "What to watch",
        "default_mechanism": [
            "关注价格/产出/信用等链条的传导方向与滞后。",
            "趋势性变化比单点波动更能反映阶段信号。",
            "与同层其他指标交叉验证，避免单一指标误读。",
        ],
        "default_watch": [
            "下期数据是否延续当前方向与幅度。",
            "关键指标之间是否出现背离或共振。",
        ],
        "by_module_key": {
            "3A": {
                "mechanism": [
                    "价格信号反映需求与成本端的合力变化。",
                    "PPI 与 CPI 的传导存在时滞与结构差异。",
                    "持续性比单月波动更具解释力。",
                ],
                "watch": [
                    "CPI/PPI 的同步性与斜率变化。",
                    "价格端是否出现由成本向需求的传导。",
                ],
            },
            "3B": {
                "mechanism": [
                    "产出信号集中反映需求侧与供给侧的合力。",
                    "景气变化往往领先就业与收入反馈。",
                    "趋势拐点比绝对水平更具参考意义。",
                ],
                "watch": [
                    "GDP/工业增加值是否同时改善或走弱。",
                    "后续是否出现持续性修复或二次回落。",
                ],
            },
            "3C": {
                "mechanism": [
                    "信用扩张决定金融条件与投资弹性。",
                    "流动性变化对资产与实体存在非线性影响。",
                    "政策传导有滞后，需观察持续性。",
                ],
                "watch": [
                    "信用扩张斜率是否延续或转向。",
                    "金融条件与实体指标是否同步。",
                ],
            },
            "3D": {
                "mechanism": [
                    "外部收支决定外需与汇率压力的方向。",
                    "顺差或逆差变化影响内需补偿空间。",
                    "外部冲击对周期层往往更敏感。",
                ],
                "watch": [
                    "经常账户与进出口占比是否同步变化。",
                    "外需对内部景气的传导是否增强。",
                ],
            },
        },
        "insufficient": {
            "headline": "信息不足/需更多数据确认",
            "mechanism": [
                "当前关键指标覆盖不足，暂无法形成有效结论。",
                "需补齐核心指标后再进行趋势判断。",
                "建议关注同口径或替代指标。",
            ],
            "watch": [
                "等待关键指标补齐或更新。",
                "关注替代指标的方向性提示。",
            ],
        },
    },
    "missing_states": {
        "NA": {
            "label": "NA",
            "summary": "结构性缺失：{reason}",
        },
        "STALE": {
            "label": "Stale",
            "summary": "数据过旧：最后更新 {last_date}",
        },
        "PARTIAL": {
            "label": "Partial",
            "summary": "覆盖不完整：样本期数不足或存在断点",
        },
        "OK": {
            "label": "OK",
            "summary": "数据可用",
        },
    },
    "missing_expander_title": "查看缺失详情",
    "policy_space": {
        "title": "政策空间判断",
        "cards": {
            "fiscal": {
                "title": "财政空间",
                "constraints": [
                    "债务水平与融资能力",
                    "财政收支缺口",
                ],
                "tools": [
                    "财政支出节奏调整",
                    "专项资金与结构性投向",
                ],
                "watch": [
                    "关注债务率与财政余额",
                    "关注政府支出与税收变化",
                ],
            },
            "monetary": {
                "title": "货币空间",
                "constraints": [
                    "真实利率与融资成本",
                    "信用扩张的可持续性",
                ],
                "tools": [
                    "政策利率与准备金调整",
                    "结构性支持工具",
                ],
                "watch": [
                    "关注实际利率与贷款利率",
                    "关注信用与流动性变化",
                ],
            },
            "external": {
                "title": "外部空间",
                "constraints": [
                    "外汇储备与外部流动性",
                    "汇率与外部收支波动",
                ],
                "tools": [
                    "汇率弹性与宏观审慎",
                    "跨境流动性管理",
                ],
                "watch": [
                    "关注外储覆盖与汇率走势",
                    "关注经常账户与贸易条件",
                ],
            },
        },
        "tilt": {
            "expansion": "偏扩张",
            "tight": "偏收缩",
            "watch": "观望",
            "unknown": "不明/需更多数据确认",
        },
    },
    "detail_view": {
        "section_title": "指标解读",
        "definition": "定义",
        "caliber": "口径",
        "meaning": "经济含义",
        "pitfalls": "常见误读",
        "reading_title": "本期读法",
        "reading_latest": "最近值",
        "reading_change": "近3期变化",
        "reading_percentile": "长期分位",
    },
}
