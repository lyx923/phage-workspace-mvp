# pages/ci/organization_manage.py
"""组织管理（Org Management）：对图谱中的 Organization 进行增删改查。"""
import uuid
import dash
import dash_ag_grid as dag
import dash_bootstrap_components as dbc
from dash import Input, Output, State, callback, ctx, dcc, html, no_update
from flask import session

from config import get_driver
from auth import get_user_permissions

# ★ 修改这里的路径，使其与菜单一致
dash.register_page(__name__, path="/ci/organizations", name="组织管理")

def _has_perm(perm_key):
    user = session.get("user") or {}
    if not user: return False
    if user.get("role") == "admin": return True
    perms = get_user_permissions(user.get("username", ""))
    return perm_key in perms or "system:admin:all" in perms

ORG_COLUMNS = [
    {"field": "organization_id", "headerName": "组织 ID", "width": 150, "cellStyle": {"fontFamily": "monospace", "fontSize": "12px"}},
    {"field": "canonical_name", "headerName": "规范名称", "flex": 1, "minWidth": 200, "cellStyle": {"fontWeight": "bold"}},
    {"field": "organization_type", "headerName": "类型", "width": 120},
    {"field": "headquarters_country", "headerName": "国家/地区", "width": 120},
    {"field": "aliases_str", "headerName": "别名", "flex": 1, "minWidth": 200},
    {"field": "description", "headerName": "描述", "flex": 2, "minWidth": 300},
    {
        "field": "action", "headerName": "操作", "width": 120,
        "sortable": False, "filter": False,
        "cellStyle": {"color": "var(--c-primary)", "cursor": "pointer", "fontWeight": "bold", "textAlign": "center"}
    },
]

ORG_TYPE_OPTIONS = [
    {"label": "生物技术 (biotech)", "value": "biotech"},
    {"label": "制药企业 (pharma)", "value": "pharma"},
    {"label": "学术机构 (academic)", "value": "academic"},
    {"label": "CRO", "value": "CRO"},
    {"label": "科技公司 (tech)", "value": "tech"},
    {"label": "食品安全 (food_safety)", "value": "food_safety"},
    {"label": "其他 (other)", "value": "other"},
]

layout = html.Div([
    html.Div(className="page-header", children=[
        html.Div([
            html.Div("组织管理", className="page-title"),
            html.Div("管理图谱中的所有机构节点，支持修改、合并与删除", className="page-subtitle"),
        ]),
        html.Div(className="page-actions", children=[
            html.Button("刷新列表", id="btn-org-refresh", className="btn-outline-custom"),
            html.Button("新建组织", id="btn-org-new", className="btn-primary-custom", style={"display": "none"}),
        ]),
    ]),

    html.Div(id="org-feedback", style={"marginBottom": "16px"}),

    dbc.Card(className="mb-3 org-glass-panel org-search-panel", children=[
        dbc.CardBody([
            # ★ 修复：改用 flex 布局，避免按钮被挤压变形
            html.Div(style={"display": "flex", "gap": "12px", "alignItems": "center"}, children=[
                html.Div(style={"flex": "1"}, children=[
                    dbc.InputGroup([
                        dbc.Input(id="org-search-input", placeholder="搜索 ID / 名称 / 别名..."),
                        dbc.Button("搜索", id="btn-org-search", className="btn-primary-custom")
                    ])
                ]),
                html.Button("重置", id="btn-org-reset", className="btn-outline-custom", style={"flexShrink": "0"})
            ])
        ])
    ]),

    html.Div(className="surface-card org-glass-panel org-grid-panel", children=[
        dag.AgGrid(
            id="org-grid", columnDefs=ORG_COLUMNS, rowData=[],
            dashGridOptions={"pagination": True, "paginationPageSize": 20, "domLayout": "autoHeight"},
            style={"height": None, "minHeight": "500px"},
        ),
    ]),

    dbc.Offcanvas(
        id="org-edit-drawer", title="组织信息", placement="end", is_open=False,
        className="org-glass-drawer", style={"width": "450px"},
        children=[
            dcc.Store(id="store-org-edit-id"),
            dbc.Label("规范名称 *", style={"fontWeight": "bold"}),
            dbc.Input(id="org-input-name", placeholder="例如：诺安百汇"),
            
            dbc.Label("机构类型", style={"marginTop": "16px"}),
            dbc.Select(id="org-input-type", options=ORG_TYPE_OPTIONS, value="biotech"),
            
            dbc.Label("总部国家/地区", style={"marginTop": "16px"}),
            dbc.Input(id="org-input-country", placeholder="例如：中国 / USA"),
            
            dbc.Label("别名 (Aliases)", style={"marginTop": "16px"}),
            dbc.Input(id="org-input-aliases", placeholder="多个别名用英文逗号隔开"),
            html.Div("注意：别名用于 Agent 抽取时的自动对齐。", style={"fontSize": "11px", "color": "gray", "marginTop": "4px"}),
            
            dbc.Label("官网 / 描述", style={"marginTop": "16px"}),
            dbc.Textarea(id="org-input-desc", placeholder="简要描述", style={"minHeight": "80px"}),
            
            html.Div([
                html.Button("删除此组织", id="btn-org-del-click", className="btn-danger-custom me-auto", style={"display": "none"}),
                html.Button("取消", id="btn-org-cancel", className="btn-outline-custom me-2"),
                html.Button("保存", id="btn-org-save", className="btn-primary-custom"),
            ], style={"display": "flex", "justifyContent": "flex-end", "marginTop": "24px"}),
        ],
    ),

    dbc.Modal(
        id="org-delete-modal", is_open=False, centered=True, className="org-glass-modal",
        children=[
            dbc.ModalHeader(dbc.ModalTitle("确认删除组织"), style={"color": "var(--c-danger)"}),
            dbc.ModalBody("确定要删除该组织吗？如果该组织已有关联的事件或关系，删除操作将被阻断以防破坏数据完整性。"),
            dbc.ModalFooter([
                html.Button("取消", id="btn-org-del-cancel", className="btn-outline-custom me-2"),
                html.Button("确认删除", id="btn-org-del-confirm", className="btn-danger-custom"),
            ]),
        ]
    ),
    dcc.Store(id="store-org-delete-id"),
], className="org-management-page")

def _query_orgs(keyword=None):
    driver = get_driver()
    with driver.session() as s:
        if keyword:
            kw = f"%{keyword.strip().lower()}%"
            q = """
                MATCH (o:Organization)
                WHERE toLower(o.organization_id) CONTAINS $kw
                   OR toLower(o.canonical_name) CONTAINS $kw
                   OR ANY(alias IN o.aliases WHERE toLower(alias) CONTAINS $kw)
                RETURN o
                ORDER BY o.canonical_name LIMIT 500
            """
            records = s.run(q, kw=kw)
        else:
            q = """
                MATCH (o:Organization)
                RETURN o
                ORDER BY o.created_at DESC, o.canonical_name LIMIT 500
            """
            records = s.run(q)

        results = []
        for r in records:
            o = r["o"]
            d = dict(o)
            d["organization_id"] = d.get("organization_id", "")
            d["canonical_name"] = d.get("canonical_name", "未命名")
            d["organization_type"] = d.get("organization_type", "other")
            d["headquarters_country"] = d.get("headquarters_country", "")
            d["description"] = d.get("description", "")
            
            aliases = d.get("aliases") or []
            d["aliases_str"] = "、".join(aliases)
            
            d["action"] = "编辑 / 删除"
            results.append(d)
        return results

@callback(
    Output("btn-org-new", "style"),
    Input("url", "pathname")
)
def init_org_page(_):
    can_create = _has_perm("Organization:write")
    return {"display": "inline-block"} if can_create else {"display": "none"}

@callback(
    Output("org-grid", "rowData"),
    Input("org-grid", "id"),
    Input("btn-org-refresh", "n_clicks"),
    Input("btn-org-search", "n_clicks"),
    Input("btn-org-reset", "n_clicks"),
    State("org-search-input", "value"),
    prevent_initial_call=False
)
def load_org_data(_, refresh_n, search_n, reset_n, keyword):
    trigger = ctx.triggered_id
    if trigger == "btn-org-search":
        return _query_orgs(keyword)
    if trigger == "btn-org-reset":
        return _query_orgs()
    return _query_orgs()

@callback(
    Output("org-edit-drawer", "is_open"),
    Output("store-org-edit-id", "data"),
    Output("org-input-name", "value"),
    Output("org-input-type", "value"),
    Output("org-input-country", "value"),
    Output("org-input-aliases", "value"),
    Output("org-input-desc", "value"),
    Output("btn-org-del-click", "style"),
    Input("btn-org-new", "n_clicks"),
    Input("btn-org-cancel", "n_clicks"),
    Input("org-grid", "cellClicked"),
    State("org-grid", "rowData"),
    prevent_initial_call=True
)
def toggle_edit_drawer(new_n, cancel_n, cell, row_data):
    trigger = ctx.triggered_id
    hidden = {"display": "none"}
    shown = {"display": "block"}
    
    if trigger in ["btn-org-cancel"]:
        return False, "", "", "biotech", "", "", "", hidden
    if trigger == "btn-org-new":
        if not _has_perm("Organization:write"): return no_update, no_update, no_update, no_update, no_update, no_update, no_update, no_update
        return True, "", "", "biotech", "", "", "", hidden
    if trigger == "org-grid":
        if not cell or cell.get("colId") != "action":
            return no_update, no_update, no_update, no_update, no_update, no_update, no_update, no_update
        
        row = cell.get("data") or (row_data[cell.get("rowIndex")] if cell.get("rowIndex") is not None else None)
        if not row: return no_update, no_update, no_update, no_update, no_update, no_update, no_update, no_update
        
        oid = row.get("organization_id")
        can_del = shown if _has_perm("Organization:delete") else hidden
        
        return (
            True,
            oid,
            row.get("canonical_name", ""),
            row.get("organization_type", "biotech"),
            row.get("headquarters_country", ""),
            row.get("aliases_str", ""),
            row.get("description", ""),
            can_del
        )
    return no_update, no_update, no_update, no_update, no_update, no_update, no_update, no_update


@callback(
    Output("org-edit-drawer", "is_open", allow_duplicate=True),
    Output("org-feedback", "children"),
    Output("btn-org-refresh", "n_clicks"),
    Input("btn-org-save", "n_clicks"),
    State("store-org-edit-id", "data"),
    State("org-input-name", "value"),
    State("org-input-type", "value"),
    State("org-input-country", "value"),
    State("org-input-aliases", "value"),
    State("org-input-desc", "value"),
    prevent_initial_call=True
)
def save_org(_, edit_id, name, otype, country, aliases_str, desc):
    if not _has_perm("Organization:write"):
        return no_update, dbc.Alert("无编辑权限", color="danger"), no_update
    if not name or not name.strip():
        return no_update, dbc.Alert("规范名称不能为空", color="danger"), no_update

    aliases = [a.strip() for a in (aliases_str or "").split(",") if a.strip()]
    driver = get_driver()

    try:
        with driver.session() as s:
            if edit_id:
                s.run("""
                    MATCH (o:Organization {organization_id: $oid})
                    SET o.canonical_name = $name,
                        o.organization_type = $otype,
                        o.headquarters_country = $country,
                        o.aliases = $aliases,
                        o.description = $desc,
                        o.updated_at = datetime()
                """, oid=edit_id, name=name.strip(), otype=otype,
                     country=country.strip(), aliases=aliases, desc=desc.strip())
                msg = f"组织 [{name}] 更新成功"
            else:
                new_id = f"ORG-{uuid.uuid4().hex[:8].upper()}"
                s.run("""
                    CREATE (o:Organization {
                        organization_id: $oid,
                        canonical_name: $name,
                        organization_type: $otype,
                        headquarters_country: $country,
                        aliases: $aliases,
                        description: $desc,
                        created_at: datetime()
                    })
                """, oid=new_id, name=name.strip(), otype=otype,
                     country=country.strip(), aliases=aliases, desc=desc.strip())
                msg = f"组织 [{name}] 创建成功，ID: {new_id}"
        return False, dbc.Alert(msg, color="success", duration=4000), 1
    except Exception as e:
        return no_update, dbc.Alert(f"保存失败：{e}", color="danger"), no_update


@callback(
    Output("org-delete-modal", "is_open", allow_duplicate=True),
    Output("store-org-delete-id", "data", allow_duplicate=True),
    Input("btn-org-del-click", "n_clicks"),
    State("store-org-edit-id", "data"),
    prevent_initial_call=True
)
def open_delete_modal(_, edit_id):
    if not _has_perm("Organization:delete"): return False, ""
    if not edit_id: return False, ""
    return True, edit_id

@callback(
    Output("org-delete-modal", "is_open", allow_duplicate=True),
    Output("org-feedback", "children", allow_duplicate=True),
    Output("btn-org-refresh", "n_clicks", allow_duplicate=True),
    Output("org-edit-drawer", "is_open", allow_duplicate=True),
    Input("btn-org-del-confirm", "n_clicks"),
    Input("btn-org-del-cancel", "n_clicks"),
    State("store-org-delete-id", "data"),
    prevent_initial_call=True
)
def confirm_delete(confirm_n, cancel_n, del_id):
    if not _has_perm("Organization:delete"):
        return False, dbc.Alert("无删除权限", color="danger"), no_update, no_update
    if ctx.triggered_id == "btn-org-del-cancel" or not del_id:
        return False, no_update, no_update, no_update

    driver = get_driver()
    try:
        with driver.session() as s:
            rel_count = s.run("""
                MATCH (o:Organization {organization_id: $oid})-[r]-()
                RETURN count(r) AS c
            """, oid=del_id).single()["c"]
            
            if rel_count > 0:
                return False, dbc.Alert(f"删除失败：该组织还关联了 {rel_count} 条关系（如事件、项目）。请先清理关系。", color="danger"), no_update, no_update
            
            s.run("MATCH (o:Organization {organization_id: $oid}) DELETE o", oid=del_id)
            
        return False, dbc.Alert("组织已删除", color="success", duration=3000), 1, False
    except Exception as e:
        return False, dbc.Alert(f"删除失败：{e}", color="danger"), no_update, no_update