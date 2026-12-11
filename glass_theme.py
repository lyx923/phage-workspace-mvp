"""glass_theme.py — Python 侧样式令牌（与 assets/theme.css 的 :root 一一对应）

用途
----
CSS 只管 HTML 元素。Plotly 图表和 Cytoscape 图谱的颜色/字体写在 JS 配置里，
读不到 CSS 变量，所以把它们的配色和布局函数集中到本文件：

  * 改配色    → assets/theme.css 的 :root（HTML）+ 本文件顶部常量（JS 组件）
  * 改图表外观 → 本文件的 chart_style() / empty_figure()
  * 改图谱外观 → 本文件的 cy_base_styles()
  * 皮肤切换   → theme.css 末尾「皮肤包」；Plotly 的文字与网格由 CSS 变量覆盖，
                 会跟随界面切换，本文件的系列色保持品牌色不变。

新增页面只需 ``from glass_theme import chart_style, empty_figure, NODE_COLORS``，
不要在页面里写死 #hex。空数据一律返回 empty_figure()，避免 Plotly 回落到
默认模板（灰蓝绘图区 + 满屏网格）。
"""

from __future__ import annotations

import plotly.graph_objects as go

# ---------------------------------------------------------------------------
# 配色令牌（同步自 theme.css :root）
# ---------------------------------------------------------------------------
PRIMARY = "#0F8F76"
PRIMARY_DARK = "#0A6B59"
SECONDARY = "#10B981"
INK = "#172B33"
INFO = "#1B6CA8"
WARNING = "#E0A03C"
DANGER = "#D8526B"
SUCCESS = "#10B981"
PURPLE = "#8B5CF6"

TEXT_PRIMARY = "#1B3440"
TEXT_SECONDARY = "#5B7480"
TEXT_MUTED = "#8CA0A9"
TEXT_FAINT = "#9CB0B8"

GRID = "rgba(120, 155, 170, 0.15)"
AXIS = "rgba(120, 155, 170, 0.26)"
EDGE = "rgba(90, 130, 150, 0.55)"
GLASS_LINE = "rgba(255, 255, 255, 0.85)"
SHADOW = "rgba(38, 62, 72, 0.14)"
TRANSPARENT = "rgba(0,0,0,0)"

FONT = "Inter, PingFang SC, -apple-system, 'Segoe UI', sans-serif"
CHART_HEIGHT = 272

SERIES = [PRIMARY, INFO, SECONDARY, WARNING, PURPLE, DANGER]

# 语义状态色（Alert / Badge / 影响等级等）
IMPACT_COLORS = {
    "critical": "#991B1B",
    "high": DANGER,
    "medium": WARNING,
    "low": "#0D9373",
}

# Cytoscape 节点语义色（20 种 Ontology 节点）
NODE_COLORS = {
    "Phage":                    INFO,
    "Pathogen":                 "#DC2626",
    "HostStrain":               "#0D9373",
    "LysisAssay":               PURPLE,
    "ClinicalCase":             "#F59E0B",
    "ScientificEvidencePackage": "#0891B2",
    "KnowledgeReuseEvent":      "#EC4899",
    "IntelligenceEvent":        "#6366F1",
    "IntelligenceProduct":      "#7C3AED",
    "DecisionRecord":           "#D97706",
    "AuditEvent":               "#64748B",
    "Organization":             "#374151",
    "SourceArtifact":           "#94A3B8",
    "OntologyModule":           "#4B5563",
    "Review":                   PURPLE,
    "EngineeringStrategy":      "#059669",
    "EngineeredPhageConstruct": "#0EA5E9",
    "EnzymeGene":               "#7C3AED",
    "BiofilmAssay":             "#DC2626",
    "ExperimentBatch":          "#6B7280",
}


# ---------------------------------------------------------------------------
# Plotly 图表：统一样式 + 空态
# ---------------------------------------------------------------------------
def chart_style(fig, *, height: int = CHART_HEIGHT,
                x_grid: bool = False, y_grid: bool = True,
                x_title: str | None = None, y_title: str | None = None,
                legend: bool = True, x_extra: dict | None = None,
                y_extra: dict | None = None):
    """给任意 Plotly figure 套上玻璃态底板（透明纸面/绘图区、细网格、统一字体）。"""
    fig.update_layout(
        height=height,
        margin=dict(l=0, r=8, t=28 if legend else 12, b=0),
        paper_bgcolor=TRANSPARENT,
        plot_bgcolor=TRANSPARENT,
        font=dict(family=FONT, size=11, color=TEXT_SECONDARY),
        colorway=SERIES,
        hoverlabel=dict(bgcolor="rgba(255,255,255,0.97)",
                        bordercolor="rgba(120,155,170,0.30)",
                        font=dict(family=FONT, size=11, color=TEXT_PRIMARY)),
        showlegend=legend,
        xaxis=dict(title=x_title, showgrid=x_grid, gridcolor=GRID, gridwidth=1,
                   zeroline=False, linecolor=AXIS, ticks="outside", ticklen=3,
                   tickcolor=TRANSPARENT,
                   tickfont=dict(size=10, color=TEXT_MUTED)),
        yaxis=dict(title=y_title, showgrid=y_grid, gridcolor=GRID, gridwidth=1,
                   zeroline=False, linecolor=TRANSPARENT, ticks="",
                   tickfont=dict(size=10, color=TEXT_MUTED)),
    )
    if legend:
        fig.update_layout(legend=dict(orientation="h", yanchor="bottom", y=1.02,
                                      xanchor="right", x=1,
                                      font=dict(size=10, color=TEXT_SECONDARY),
                                      bgcolor=TRANSPARENT))
    if x_extra:
        fig.update_xaxes(**x_extra)
    if y_extra:
        fig.update_yaxes(**y_extra)
    return fig


def empty_figure(message: str, height: int = CHART_HEIGHT):
    """无数据时的空态：坐标轴全隐藏 + 居中提示，绝不露出 Plotly 默认模板。"""
    fig = go.Figure()
    fig.update_layout(
        height=height,
        margin=dict(l=0, r=0, t=8, b=0),
        paper_bgcolor=TRANSPARENT,
        plot_bgcolor=TRANSPARENT,
        showlegend=False,
        xaxis=dict(visible=False, showgrid=False),
        yaxis=dict(visible=False, showgrid=False),
        annotations=[dict(text=message, showarrow=False, x=0.5, y=0.5,
                          xref="paper", yref="paper", align="center",
                          font=dict(family=FONT, size=13, color="#4F6B77"))],
    )
    return fig


# ---------------------------------------------------------------------------
# Cytoscape 图谱：基础样式
# ---------------------------------------------------------------------------
def cy_base_styles() -> list[dict]:
    """返回与玻璃态一致的节点/边基础样式；调用方再追加 NODE_COLORS 分色规则。"""
    return [
        {
            "selector": "node",
            "style": {
                "label": "data(label)",
                "font-size": "10px",
                "font-family": FONT,
                "font-weight": "600",
                "color": TEXT_PRIMARY,
                "text-valign": "center",
                "text-halign": "center",
                "text-wrap": "wrap",
                "text-max-width": "70px",
                "width": "54px",
                "height": "54px",
                "border-width": "2px",
                "border-color": GLASS_LINE,
                "background-color": TEXT_MUTED,
                "background-opacity": 0.92,
                "text-background-color": "rgba(255,255,255,0.55)",
                "text-background-opacity": 0.7,
                "text-background-shape": "roundrectangle",
                "text-background-padding": "3px",
                "shadow-blur": 12,
                "shadow-color": SHADOW,
                "shadow-opacity": 1,
            },
        },
        {
            "selector": "node:selected",
            "style": {
                "border-width": "3px",
                "border-color": PRIMARY,
                "box-shadow": "0 0 0 5px rgba(16,185,129,0.22)",
            },
        },
        {
            "selector": "edge",
            "style": {
                "width": 1.6,
                "line-color": EDGE,
                "target-arrow-color": EDGE,
                "target-arrow-shape": "triangle",
                "curve-style": "bezier",
                "label": "data(label)",
                "font-size": "8px",
                "color": "#6E8792",
                "text-rotation": "autorotate",
                "text-background-color": "rgba(255,255,255,0.72)",
                "text-background-opacity": 0.85,
                "text-background-padding": "2px",
            },
        },
        {
            "selector": "edge:selected",
            "style": {"line-color": PRIMARY,
                      "target-arrow-color": PRIMARY,
                      "width": 2.5},
        },
    ]


def cy_node_color_rules(colors: dict | None = None) -> list[dict]:
    """按节点类型生成分色规则，配合 cy_base_styles() 使用。"""
    colors = colors or NODE_COLORS
    return [{
        "selector": f'node[id="{ntype}"]',
        "style": {"background-color": color, "color": "#FFFFFF",
                  "border-color": GLASS_LINE,
                  "text-background-opacity": 0},
    } for ntype, color in colors.items()]
