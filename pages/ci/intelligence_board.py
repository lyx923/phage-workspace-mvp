# pages/ci/intelligence_board.py
import dash
import pandas as pd
import plotly.graph_objects as go
from dash import html, dcc, Input, Output, callback
import dash_bootstrap_components as dbc
from flask import session

from components.kpi_card import kpi_card
from data_access.queries import (
    intelligence_board_kpis,
    list_intelligence_events_for_board,
    list_programs_for_pipeline,
)
from auth import get_user_permissions
from glass_theme import (chart_style, empty_figure, IMPACT_COLORS,
                         INFO, TEXT_MUTED, GLASS_LINE)

dash.register_page(__name__, path="/ci/intelligence-board", name="情报概览")

def _has_perm(perm_key):
    user = session.get("user") or {}
    if not user: return False
    if user.get("role") == "admin": return True
    perms = get_user_permissions(user.get("username", ""))
    return perm_key in perms or "system:admin:all" in perms

# 影响等级配色统一取自 glass_theme.py
STAGES = ["discovery", "preclinical", "phase_1", "phase_2", "phase_3", "commercial"]


def _timeline_fig(events):
    if not events:
        return empty_figure("暂无情报事件 · 录入事件后自动生成时间线", height=280)
    df = pd.DataFrame(events)
    df["event_date"] = pd.to_datetime(df["event_date"], errors="coerce")
    df = df.dropna(subset=["event_date"]).sort_values("event_date")
    df["color"] = df["impact_level"].map(IMPACT_COLORS).fillna(TEXT_MUTED)

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=df["event_date"],
        y=df["org_name"].fillna("未知"),
        mode="markers",
        marker=dict(size=12, color=df["color"],
                    line=dict(width=2, color=GLASS_LINE)),
        text=df["title"],
        hovertemplate="<b>%{text}</b><br>%{x|%Y-%m-%d}<extra></extra>",
    ))
    return chart_style(fig, height=280, x_grid=True, y_grid=False, legend=False)


def _type_bar(events):
    if not events:
        return empty_figure("暂无事件类型分布", height=280)
    df = pd.DataFrame(events)
    cnts = df["event_type"].value_counts().reset_index()
    cnts.columns = ["type", "count"]
    fig = go.Figure(go.Bar(
        x=cnts["count"], y=cnts["type"], orientation="h",
        marker=dict(color=INFO),
    ))
    return chart_style(fig, height=280, x_grid=True, y_grid=False, legend=False)


def _pipeline(programs):
    stage_map = {s: [] for s in STAGES}
    for p in programs:
        s = p.get("stage") or "discovery"
        stage_map.setdefault(s, []).append(p)

    cols = []
    for stage in STAGES:
        items = stage_map.get(stage, [])
        cards = [
            html.Div([
                html.Div(p.get("name") or p["id"],
                         style={"fontSize": "12px", "fontWeight": "600"}),
                html.Div(p.get("org_name") or "—",
                         style={"fontSize": "11px", "color": "var(--c-text-muted)"}),
            ], style={"padding": "6px", "borderBottom": "1px solid var(--c-border)"})
            for p in items[:4]
        ]
        if len(items) > 4:
            cards.append(html.Div(f"+ {len(items)-4} 更多…",
                                   style={"fontSize": "11px",
                                          "color": "var(--c-text-muted)",
                                          "textAlign": "center",
                                          "padding": "4px"}))
        cols.append(dbc.Col(html.Div([
            html.Div(stage.upper(),
                     style={"fontSize": "11px", "fontWeight": "700",
                            "color": "var(--c-text-muted)",
                            "textTransform": "uppercase",
                            "letterSpacing": "0.5px",
                            "paddingBottom": "6px",
                            "borderBottom": "2px solid var(--c-primary)",
                            "marginBottom": "8px"}),
            html.Div(f"{len(items)} 个项目",
                     style={"fontSize": "20px", "fontWeight": "700",
                            "marginBottom": "8px"}),
            html.Div(cards),
        ], style={"background": "var(--c-surface)",
                  "border": "1px solid var(--c-border)",
                  "borderRadius": "10px",
                  "padding": "12px", "minHeight": "160px"}),
            md=2))

    return dbc.Row(cols, className="g-2")


layout = html.Div([
    html.Div(className="page-header", children=[
        html.Div([
            html.Div("情报概览", className="page-title"),
            html.Div("竞争情报全景 · 事件时间线 · 开发管线",
                     className="page-subtitle"),
        ]),
        html.Div(className="page-actions", children=[
            html.Button([html.I(className="bi bi-arrow-clockwise me-1"), "刷新"],
                        id="btn-ib-refresh", className="btn-outline-custom"),
            # 默认隐藏
            html.A([html.I(className="bi bi-plus-lg me-1"), "添加情报事件"],
                   href="/ci/events", className="btn-primary-custom", id="btn-ib-add-event", style={"display": "none"}),
        ]),
    ]),

    dbc.Row(id="ib-kpi-row", className="g-3 mb-4"),

    dbc.Row(className="g-3 mb-4", children=[
        dbc.Col(md=8, children=[
            html.Div(className="surface-card", children=[
                html.Div([html.I(className="bi bi-clock-history me-2"),
                          "情报事件时间线（近 90 天）"],
                         className="surface-card-header"),
                html.Div(dcc.Graph(id="ib-timeline",
                                    config={"displayModeBar": False}),
                         className="surface-card-body",
                         style={"padding": "12px"}),
            ]),
        ]),
        dbc.Col(md=4, children=[
            html.Div(className="surface-card", children=[
                html.Div([html.I(className="bi bi-bar-chart me-2"),
                          "事件类型分布"],
                         className="surface-card-header"),
                html.Div(dcc.Graph(id="ib-type-bar",
                                    config={"displayModeBar": False}),
                         className="surface-card-body",
                         style={"padding": "12px"}),
            ]),
        ]),
    ]),

    html.Div(className="surface-card mb-4", children=[
        html.Div([html.I(className="bi bi-diagram-2 me-2"), "竞争开发管线"],
                 className="surface-card-header"),
        html.Div(id="ib-pipeline", className="surface-card-body"),
    ]),
])

# ★ 新增回调：动态显示按钮
@callback(
    Output("btn-ib-add-event", "style"),
    Input("url", "pathname")
)
def init_ib_btn(_):
    return {"display": "inline-block"} if _has_perm("IntelligenceEvent:create") else {"display": "none"}

@callback(
    Output("ib-kpi-row", "children"),
    Output("ib-timeline", "figure"),
    Output("ib-type-bar", "figure"),
    Output("ib-pipeline", "children"),
    Input("btn-ib-refresh", "n_clicks"),
    Input("interval-global", "n_intervals"),
)
def cb_load(_, __):
    try:
        k = intelligence_board_kpis()
        events = list_intelligence_events_for_board(limit=200)
        programs = list_programs_for_pipeline(limit=100)
    except Exception as e:
        return (dbc.Alert(f"加载失败：{e}", color="danger"),
                empty_figure("数据加载失败 · 请检查图数据库连接"),
                empty_figure("数据加载失败 · 请检查图数据库连接"), "")

    kpis = dbc.Row(className="g-3", children=[
        dbc.Col(kpi_card("情报事件总数", k["total_events"], "bi bi-broadcast",
                         theme="blue"), md=3),
        dbc.Col(kpi_card("高影响事件", k["high_impact"], "bi bi-exclamation-triangle",
                         theme="red"), md=3),
        dbc.Col(kpi_card("活跃项目", k["active_programs"], "bi bi-building",
                         theme="green"), md=3),
        dbc.Col(kpi_card("涉及组织", k["orgs_involved"], "bi bi-people",
                         theme="amber"), md=3),
    ])

    return kpis, _timeline_fig(events), _type_bar(events), _pipeline(programs)