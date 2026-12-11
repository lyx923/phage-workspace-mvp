# pages/admin/role_manage.py
import dash
from dash import html, dcc, Input, Output, State, callback, no_update, ctx, ALL, MATCH
import dash_bootstrap_components as dbc
from config import get_driver
from src.shared.audit_service import write_audit_event
from flask import session
from auth import get_user_permissions

dash.register_page(__name__, path="/admin/role-manage", name="角色管理")

def _has_perm(perm_key):
    user = session.get("user") or {}
    if not user: return False
    if user.get("role") == "admin": return True
    perms = get_user_permissions(user.get("username", ""))
    return perm_key in perms or "system:admin:all" in perms

PERMISSION_TREE = {
    "🤖 AGENT 域": {
        "任务中心": {
            "menu": ("AgentTask:read", "任务中心"),
            "buttons": [("AgentTask:create", "创建新任务"), ("AgentTask:approve", "批准计划/结果"), ("AgentTask:cancel", "强制取消任务")]
        }
    },
    "🔬 科学域": {
        "噬菌体库": {
            "menu": ("Phage:read", "噬菌体库"),
            "buttons": [("Phage:write", "录入/编辑"), ("Phage:delete", "删除")]
        },
        "宿主菌株": {
            "menu": ("HostStrain:read", "宿主菌株"),
            "buttons": [("HostStrain:write", "录入/编辑")]
        },
        "酶基因库": {
            "menu": ("EnzymeGene:read", "酶基因库"),
            "buttons": [("EnzymeGene:write", "录入/编辑")]
        },
        "裂解实验": {
            "menu": ("LysisAssay:read", "裂解实验"),
            "buttons": [("LysisAssay:write", "录入/编辑"), ("LysisAssay:review", "QC 审核")]
        },
        "生物膜实验": {
            "menu": ("BiofilmAssay:read", "生物膜实验"),
            "buttons": [("BiofilmAssay:write", "录入/编辑")]
        },
        "临床病例": {
            "menu": ("ClinicalCase:read", "临床病例"),
            "buttons": [("ClinicalCase:write", "录入/修改结局")]
        },
        "证据包": {
            "menu": ("EvidencePackage:read", "证据包"),
            "buttons": [("EvidencePackage:create", "生成草稿"), ("EvidencePackage:review", "审核")]
        }
    },
    "🕵️ 情报域": {
        "情报概览": {
            "menu": ("IntelligenceOverview:read", "情报概览"),
            "buttons": [("IntelligenceOverview:write", "录入/编辑")]
        },
        "开发项目": {
            "menu": ("DevelopmentProgram:read", "开发项目"),
            "buttons": [("DevelopmentProgram:write", "新建/修改")]
        },
        "情报事件": {
            "menu": ("IntelligenceEvent:read", "情报事件"),
            "buttons": [("IntelligenceEvent:create", "录入/抓取"), ("IntelligenceEvent:review", "确认事实")]
        },
        "组织管理": { # ★ 新增
            "menu": ("Organization:read", "组织管理"),
            "buttons": [("Organization:write", "新增/编辑"), ("Organization:delete", "删除")]
        },
        "工程策略": {
            "menu": ("EngineeringStrategy:read", "工程策略"),
            "buttons": [("EngineeringStrategy:write", "录入/编辑")]
        },
        "技术评估": {
            "menu": ("TechnologyAssessment:read", "技术评估"),
            "buttons": [("TechnologyAssessment:write", "录入/编辑")]
        },
        "决策记录": {
            "menu": ("DecisionRecord:read", "决策记录"),
            "buttons": [("DecisionRecord:write", "复盘"), ("IntelligenceProduct:review", "审核简报")]
        }
    },
    "📊 可视化": {
        "知识图谱": {
            "menu": ("KnowledgeGraph:read", "知识图谱"),
            "buttons": [("KnowledgeGraph:export", "导出图谱数据")]
        }
    },
    "⚙️ 系统管理": {
        "用户管理": {
            "menu": ("system:user:read", "用户管理"),
            "buttons": [("system:user:write", "新增/编辑/删除"), ("system:user:status", "切换启停")]
        },
        "角色管理": {
            "menu": ("system:role:read", "角色管理"),
            "buttons": [("system:role:write", "新增/编辑角色"), ("system:role:perms", "分配权限")]
        },
        "审计日志": {
            "menu": ("system:audit:read", "审计日志"),
            "buttons": [("system:audit:export", "导出 CSV")]
        },
        "数据导入": {
            "menu": ("system:import:read", "数据导入"),
            "buttons": [("system:import:write", "执行导入"), ("system:import:danger", "危险操作")]
        },
        "实验批次": {
            "menu": ("system:batch:read", "实验批次"),
            "buttons": [("system:batch:write", "新建批次"), ("system:batch:status", "修改状态")]
        },
        "Ontology 模块": {
            "menu": ("system:ontology:read", "Ontology 模块"),
            "buttons": [("system:ontology:sync", "同步预置模块")]
        },
        "Schema 管理": {
            "menu": ("system:schema:read", "Schema 管理"),
            "buttons": [("system:schema:reinit", "重建约束")]
        },
        "Schema 版本": {
            "menu": ("system:schema_registry:read", "Schema 版本"),
            "buttons": [("system:schema_registry:migrate", "执行迁移"), ("system:schema_registry:check", "代码检查")]
        }
    }
}

FLAT_MENU_KEYS = []
for domain_name, pages in PERMISSION_TREE.items():
    for page_name, page_data in pages.items():
        FLAT_MENU_KEYS.append(page_data["menu"][0])

def _init_all_permissions():
    with get_driver().session() as s:
        for domain, pages in PERMISSION_TREE.items():
            for page, page_data in pages.items():
                menu_key, menu_name = page_data["menu"]
                s.run("MERGE (p:Permission {perm_key: $k}) SET p.name = $n", k=menu_key, n=menu_name)
                for btn_key, btn_name in page_data["buttons"]:
                    s.run("MERGE (p:Permission {perm_key: $k}) SET p.name = $n", k=btn_key, n=btn_name)

_init_all_permissions()

def _make_perm_card(role_key, page_name, page_data, my_perms):
    menu_key, menu_label = page_data["menu"]
    buttons = page_data["buttons"]
    
    menu_checked = menu_key in my_perms
    button_checked = [b[0] for b in buttons if b[0] in my_perms]

    return dbc.Card([
        dbc.CardHeader([
            html.Div(menu_label, style={"fontWeight": "700", "fontSize": "14px", "color": "var(--c-text)"}),
            dbc.Switch(
                id={"type": "perm-menu", "index": role_key, "page": page_name},
                label="页面访问",
                value=menu_checked,
                style={"marginBottom": "0", "fontSize": "13px", "fontWeight": "600", "color": "var(--c-primary)"}
            )
        ], className="d-flex justify-content-between align-items-center py-2", style={"backgroundColor": "var(--c-sunken)"}),
        
        dbc.CardBody([
            dcc.Checklist(
                id={"type": "perm-checklist", "index": role_key, "page": page_name},
                options=[{"label": f" {desc}", "value": key} for key, desc in buttons],
                value=button_checked,
                labelStyle={
                    "display": "block", "marginBottom": "6px", "fontSize": "13px", 
                    "cursor": "pointer", "color": "var(--c-text-secondary)",
                    "padding": "4px 8px", "borderRadius": "6px", "transition": "background 0.2s"
                },
                inputStyle={"marginRight": "8px"}
            ) if buttons else html.Div("无子操作权限", style={"color": "var(--c-text-muted)", "fontSize": "12px"})
        ], className="py-2")
    ], className="mb-0 shadow-sm border-0 h-100")

layout = html.Div([
    html.Div(id="rm-error-banner"),
    html.Div(className="page-header", children=[
        html.Div([
            html.Div("角色管理", className="page-title"),
            html.Div("维护系统角色，为角色分配菜单和操作权限", className="page-subtitle"),
        ]),
        html.Div(className="page-actions", children=[
            html.Button([html.I(className="bi bi-arrow-clockwise me-1"), "刷新"], id="btn-rm-refresh", className="btn-outline-custom"),
            html.Button([html.I(className="bi bi-plus-lg me-1"), "新增角色"], id="btn-rm-new", className="btn-primary-custom", style={"display": "none"}),
        ]),
    ]),
    html.Div(className="surface-card", style={"padding": "20px"}, children=[html.Div(id="rm-grid-placeholder")]),

    dbc.Offcanvas(
        id="rm-offcanvas", title="新增角色", placement="end", is_open=False, style={"width": "450px"},
        children=[dbc.Form([
            dbc.Row([dbc.Label("角色标识 *", width=3), dbc.Col(dbc.Input(id="rm-form-key", placeholder="如 observer"), width=9)], className="mb-3"),
            dbc.Row([dbc.Label("角色名称 *", width=3), dbc.Col(dbc.Input(id="rm-form-name", placeholder="如 只读观察员"), width=9)], className="mb-3"),
            dbc.Row([dbc.Label("描述", width=3), dbc.Col(dbc.Textarea(id="rm-form-desc", rows=3), width=9)], className="mb-4"),
            html.Div([
                html.Button("取消", id="btn-rm-cancel", className="btn-outline-custom me-2"),
                html.Button([html.I(className="bi bi-check2 me-1"), "保存"], id="btn-rm-save", className="btn-primary-custom"),
            ], style={"display": "flex", "justifyContent": "flex-end"}),
            html.Div(id="rm-form-feedback", className="mt-3"),
        ])]
    ),

    dcc.Store(id="store-rm-active-role"),
    dbc.Modal(
        id="modal-rm-perms", is_open=False, size="xl", centered=True, 
        scrollable=True,
        children=[
            dbc.ModalHeader(dbc.ModalTitle("分配权限")),
            dbc.ModalBody([
                html.Div(id="rm-perms-info", className="mb-3 fw-bold text-primary fs-5"),
                html.Div([
                    html.Button("✅ 全选", id="btn-rm-select-all", className="btn btn-sm btn-outline-primary me-2"),
                    html.Button("❌ 清空", id="btn-rm-deselect-all", className="btn btn-sm btn-outline-secondary"),
                ], className="mb-4"),
                dbc.Accordion(id="rm-perms-accordion", always_open=True, children=[])
            ]),
            dbc.ModalFooter([
                html.Button("取消", id="btn-rm-perms-cancel", className="btn-outline-custom me-2"),
                html.Button("保存权限配置", id="btn-rm-perms-save", className="btn-primary-custom"),
            ]),
        ]
    ),

    dcc.Store(id="store-rm-delete-role"),
    dbc.Modal(
        id="modal-rm-delete", is_open=False, centered=True,
        children=[
            dbc.ModalHeader(dbc.ModalTitle("确认删除"), style={"color": "var(--c-danger)"}),
            dbc.ModalBody(id="rm-delete-msg"),
            dbc.ModalFooter([
                html.Button("取消", id="btn-rm-del-cancel", className="btn-outline-custom me-2"),
                html.Button("确认删除", id="btn-rm-del-confirm", className="btn-danger-custom"),
            ]),
        ]
    )
])

@callback(
    Output("btn-rm-new", "style"),
    Input("url", "pathname")
)
def init_rm_btn(_):
    return {"display": "inline-block"} if _has_perm("system:role:write") else {"display": "none"}

def _render_rm_table(rows):
    if not rows: return html.Div("暂无数据", style={"textAlign": "center", "padding": "30px", "color": "var(--c-text-muted)"})
    trs = []
    can_write = _has_perm("system:role:write")
    can_perms = _has_perm("system:role:perms")
    
    for r in rows:
        if r["role_key"] in ["admin", "agent"]:
            actions = html.Td("系统内置", style={"color": "var(--c-text-muted)", "textAlign": "center"})
        else:
            btns = []
            if can_perms:
                btns.append(html.Button([html.I(className="bi bi-gear me-1"), "分配权限"], id={"type": "btn-rm-perms", "index": r["role_key"]}, className="btn btn-sm btn-link text-decoration-none fw-bold p-0 me-3"))
            if can_write:
                btns.append(html.Button([html.I(className="bi bi-trash me-1"), "删除"], id={"type": "btn-rm-delete", "index": r["role_key"]}, className="btn btn-sm btn-link text-danger text-decoration-none fw-bold p-0"))
            actions = html.Td(btns, style={"textAlign": "center"})
            
        trs.append(html.Tr([
            html.Td(r["role_key"], style={"fontFamily": "monospace"}),
            html.Td(r["name"]),
            html.Td(r["description"] or "—"),
            actions
        ]))
    return dbc.Table([
        html.Thead(html.Tr([html.Th("角色标识"), html.Th("角色名称"), html.Th("描述"), html.Th("操作", style={"textAlign": "center"})])),
        html.Tbody(trs)
    ], hover=True, style={"fontSize": "14px", "verticalAlign": "middle"})

@callback(
    Output("rm-grid-placeholder", "children"),
    Output("rm-error-banner", "children"),
    Input("btn-rm-refresh", "n_clicks"),
    Input("interval-global", "n_intervals"),
    Input("btn-rm-save", "n_clicks"),
    Input("btn-rm-perms-save", "n_clicks"),
    Input("btn-rm-del-confirm", "n_clicks"),
)
def cb_load_roles(_, __, ___, ____, _____):
    try:
        with get_driver().session() as s:
            q = "MATCH (r:Role) RETURN r.role_key AS role_key, r.name AS name, coalesce(r.description, '') AS description ORDER BY r.role_key"
            rows = [dict(r) for r in s.run(q)]
            return _render_rm_table(rows), None
    except Exception as e:
        return None, dbc.Alert(f"加载失败: {e}", color="danger")

@callback(Output("rm-offcanvas", "is_open"), Input("btn-rm-new", "n_clicks"), Input("btn-rm-cancel", "n_clicks"), prevent_initial_call=True)
def cb_toggle_rm(new_n, cancel_n): 
    if not _has_perm("system:role:write"): return no_update
    return ctx.triggered_id == "btn-rm-new"

@callback(
    Output("rm-form-feedback", "children"),
    Output("btn-rm-refresh", "n_clicks", allow_duplicate=True),
    Input("btn-rm-save", "n_clicks"),
    State("rm-form-key", "value"), State("rm-form-name", "value"), State("rm-form-desc", "value"),
    prevent_initial_call=True,
)
def cb_save_role(_, role_key, name, desc):
    if not _has_perm("system:role:write"): return dbc.Alert("无操作权限", color="danger"), no_update
    if not role_key or not name: return dbc.Alert("必填项缺失", color="danger"), no_update
    try:
        with get_driver().session() as s:
            if s.run("MATCH (r:Role {role_key: $k}) RETURN 1", k=role_key).single():
                return dbc.Alert("角色标识已存在", color="warning"), no_update
            s.run("CREATE (r:Role {role_key: $k, name: $n, description: $d})", k=role_key, n=name, d=desc)
        write_audit_event(get_driver(), "CREATE", "Role", role_key, session.get("user", {}).get("username", "admin"), reason=f"创建角色 {name}")
        return dbc.Alert("创建成功", color="success", duration=3000), 1
    except Exception as e:
        return dbc.Alert(f"保存失败: {e}", color="danger"), no_update

@callback(
    Output("modal-rm-delete", "is_open"),
    Output("store-rm-delete-role", "data"),
    Output("rm-delete-msg", "children"),
    Input({"type": "btn-rm-delete", "index": ALL}, "n_clicks"),
    prevent_initial_call=True,
)
def cb_trigger_rm_delete(n_clicks_list):
    if not _has_perm("system:role:write"): return no_update, no_update, no_update
    trigger = ctx.triggered_id
    if not trigger or not any(n_clicks_list): return no_update, no_update, no_update
    role_key = trigger["index"]
    return True, role_key, f"确定要删除角色 [{role_key}] 吗？此操作不可撤销，该角色下的用户将失去对应权限。"

@callback(
    Output("modal-rm-delete", "is_open", allow_duplicate=True),
    Output("btn-rm-refresh", "n_clicks", allow_duplicate=True),
    Output("rm-error-banner", "children", allow_duplicate=True),
    Input("btn-rm-del-confirm", "n_clicks"),
    Input("btn-rm-del-cancel", "n_clicks"),
    State("store-rm-delete-role", "data"),
    prevent_initial_call=True,
)
def cb_confirm_rm_delete(confirm_n, cancel_n, role_key):
    if not _has_perm("system:role:write"): return False, no_update, dbc.Alert("无操作权限", color="danger")
    if ctx.triggered_id == "btn-rm-del-cancel" or not role_key:
        return False, no_update, no_update
    try:
        with get_driver().session() as s:
            s.run("MATCH (r:Role {role_key: $k}) DETACH DELETE r", k=role_key)
        write_audit_event(get_driver(), "DELETE", "Role", role_key, session.get("user", {}).get("username", "admin"), reason=f"删除了角色 {role_key}")
        return False, 1, dbc.Alert(f"角色 {role_key} 已删除", color="success", dismissable=True)
    except Exception as e:
        return False, no_update, dbc.Alert(f"删除失败: {e}", color="danger")

@callback(
    Output("modal-rm-perms", "is_open"),
    Output("store-rm-active-role", "data"),
    Output("rm-perms-info", "children"),
    Output("rm-perms-accordion", "children"),
    Input({"type": "btn-rm-perms", "index": ALL}, "n_clicks"),
    prevent_initial_call=True,
)
def cb_open_perms(n_clicks_list):
    if not _has_perm("system:role:perms"): return no_update, no_update, no_update, no_update
    trigger = ctx.triggered_id
    if not trigger or not any(n_clicks_list): return no_update, no_update, no_update, no_update
    role_key = trigger["index"]
    
    with get_driver().session() as s:
        res = s.run("MATCH (r:Role {role_key: $r}) RETURN r.name AS name", r=role_key).single()
        role_name = res["name"] if res else role_key
        my_perms = set(r["k"] for r in s.run("MATCH (:Role {role_key: $r})-[:HAS_PERMISSION]->(p:Permission) RETURN p.perm_key AS k", r=role_key))

    accordion_items = []
    for domain_name, pages in PERMISSION_TREE.items():
        domain_perms = []
        for page_data in pages.values():
            domain_perms.append(page_data["menu"][0])
            domain_perms.extend([b[0] for b in page_data["buttons"]])
        domain_checked = [p for p in domain_perms if p in my_perms]

        cards = []
        for page_name, page_data in pages.items():
            cards.append(dbc.Col(_make_perm_card(role_key, page_name, page_data, my_perms), md=6))
        
        accordion_items.append(
            dbc.AccordionItem(
                dbc.Row(cards, className="g-3"), 
                title=f"{domain_name} (已选 {len(domain_checked)}/{len(domain_perms)})"
            )
        )
        
    return True, role_key, f"正在为角色 [{role_name}] 分配权限", accordion_items


@callback(
    Output({"type": "perm-menu", "index": MATCH, "page": MATCH}, "value", allow_duplicate=True),
    Input({"type": "perm-checklist", "index": MATCH, "page": MATCH}, "value"),
    State({"type": "perm-menu", "index": MATCH, "page": MATCH}, "value"),
    prevent_initial_call=True
)
def auto_check_menu(btn_vals, current_menu_val):
    if btn_vals and len(btn_vals) > 0:
        if not current_menu_val:
            return True
    return no_update


@callback(
    Output({"type": "perm-checklist", "index": MATCH, "page": MATCH}, "value", allow_duplicate=True),
    Input({"type": "perm-menu", "index": MATCH, "page": MATCH}, "value"),
    prevent_initial_call=True
)
def auto_clear_buttons(menu_val):
    if not menu_val:
        return []
    return no_update


@callback(
    Output("rm-perms-accordion", "children", allow_duplicate=True),
    Input("btn-rm-select-all", "n_clicks"), Input("btn-rm-deselect-all", "n_clicks"),
    State("store-rm-active-role", "data"), prevent_initial_call=True,
)
def cb_batch_select(select_all_n, deselect_all_n, role_key):
    if not role_key: return no_update
    is_select_all = (ctx.triggered_id == "btn-rm-select-all")
    with get_driver().session() as s:
        res = s.run("MATCH (r:Role {role_key: $r}) RETURN r.name AS name", r=role_key).single()
        role_name = res["name"] if res else role_key

    accordion_items = []
    for domain_name, pages in PERMISSION_TREE.items():
        total_in_domain = sum(1 + len(p["buttons"]) for p in pages.values())
        checked_count = total_in_domain if is_select_all else 0
        
        if is_select_all:
            my_perms = set()
            for p_data in pages.values():
                my_perms.add(p_data["menu"][0])
                my_perms.update([b[0] for b in p_data["buttons"]])
            cards = [dbc.Col(_make_perm_card(role_key, p_name, p_data, my_perms), md=6) for p_name, p_data in pages.items()]
        else:
            cards = [dbc.Col(_make_perm_card(role_key, p_name, p_data, set()), md=6) for p_name, p_data in pages.items()]

        accordion_items.append(
            dbc.AccordionItem(
                dbc.Row(cards, className="g-3"), 
                title=f"{domain_name} (已选 {checked_count}/{total_in_domain})"
            )
        )
    return accordion_items


@callback(
    Output("modal-rm-perms", "is_open", allow_duplicate=True),
    Output("btn-rm-refresh", "n_clicks", allow_duplicate=True),
    Input("btn-rm-perms-save", "n_clicks"), Input("btn-rm-perms-cancel", "n_clicks"),
    State("store-rm-active-role", "data"), 
    State({"type": "perm-menu", "index": ALL, "page": ALL}, "value"),
    State({"type": "perm-checklist", "index": ALL, "page": ALL}, "value"),
    prevent_initial_call=True,
)
def cb_save_perms(save_n, cancel_n, role_key, menu_values, button_values):
    if not _has_perm("system:role:perms"): return False, no_update
    if ctx.triggered_id == "btn-rm-perms-cancel" or not role_key: return False, no_update
    
    selected_perms = set()
    
    if menu_values:
        for i, val in enumerate(menu_values):
            if val is True and i < len(FLAT_MENU_KEYS):
                selected_perms.add(FLAT_MENU_KEYS[i])
                
    if button_values:
        for val_list in button_values:
            if val_list: 
                selected_perms.update(val_list)
                
    selected_perms = list(selected_perms)
    
    try:
        with get_driver().session() as s:
            s.run("MATCH (:Role {role_key: $r})-[rel:HAS_PERMISSION]->() DELETE rel", r=role_key)
            if selected_perms:
                s.run("MATCH (r:Role {role_key: $r}) UNWIND $perms AS pk MATCH (p:Permission {perm_key: pk}) MERGE (r)-[:HAS_PERMISSION]->(p)", r=role_key, perms=selected_perms)
        write_audit_event(get_driver(), "UPDATE", "Role", role_key, session.get("user", {}).get("username", "admin"), reason="更新了角色的权限分配")
        return False, 1
    except Exception as e:
        print(f"Save perms error: {e}")
        return no_update, no_update