# src/agents/tools/scientific_compare_tools.py
from typing import Callable, List
from src.agents.core.errors import AgentError, AgentErrorCode
from src.agents.tools.base import AgentTool, ToolExecutionContext, ToolResult

class BiofilmAssayCompareTool(AgentTool):
    tool_id = "scientific.biofilm_compare"
    version = "1.0.0"
    domain = "scientific"
    risk_level = "R1"
    access_mode = "read"

    def __init__(self, *, query_runner: Callable[..., List[dict]]) -> None:
        self.query_runner = query_runner

    def validate_input(self, payload: dict) -> None:
        target_id = payload.get("phage_id") or payload.get("experiment_batch_id")
        if not target_id:
            raise AgentError(AgentErrorCode.TOOL_INPUT_INVALID, "必须提供噬菌体 ID 或批次 ID 作为对比基准")

    def execute(self, payload: dict, context: ToolExecutionContext) -> ToolResult:
        phage_id = payload.get("phage_id")
        batch_id = payload.get("experiment_batch_id")
        
        # 1. 查库
        if phage_id:
            rows = self.query_runner("""
                MATCH (p:Phage {phage_id: $pid})-[:USED_IN]->(a:BiofilmAssay)
                OPTIONAL MATCH (a)-[:TESTED_AGAINST]->(h:HostStrain)
                OPTIONAL MATCH (a)-[:DERIVED_FROM]->(s:SourceArtifact)
                RETURN a.assay_id AS id, a.control_type AS control_type, 
                       a.biofilm_formation_od AS od_formation, a.biofilm_residual_od AS od_residual,
                       a.unit AS unit, a.status AS status,
                       h.host_strain_id AS host_id, s.source_id AS source_id
                LIMIT 10
            """, pid=phage_id)
        else:
            rows = self.query_runner("""
                MATCH (a:BiofilmAssay)-[:BELONGS_TO_BATCH]->(b:ExperimentBatch {id: $bid})
                OPTIONAL MATCH (p:Phage)-[:USED_IN]->(a)
                OPTIONAL MATCH (a)-[:TESTED_AGAINST]->(h:HostStrain)
                OPTIONAL MATCH (a)-[:DERIVED_FROM]->(s:SourceArtifact)
                RETURN a.assay_id AS id, a.control_type AS control_type, 
                       a.biofilm_formation_od AS od_formation, a.biofilm_residual_od AS od_residual,
                       a.unit AS unit, a.status AS status,
                       p.phage_id AS phage_id, h.host_strain_id AS host_id, s.source_id AS source_id
                LIMIT 10
            """, bid=batch_id)

        if not rows:
            raise AgentError(AgentErrorCode.TOOL_INPUT_INVALID, "未找到相关的生物膜实验记录，无法对比")
        if len(rows) < 2:
            return ToolResult(
                status="completed_with_warnings",
                data={"message": "记录数量不足 2 条，无法进行交叉对比。", "data": rows},
                artifact_type="comparison_table",
                warnings=["样本量不足"]
            )

        # 2. 可比性判断逻辑
        units = {r.get("unit") for r in rows if r.get("unit")}
        sources = {r.get("source_id") for r in rows if r.get("source_id")}
        hosts = {r.get("host_id") for r in rows if r.get("host_id")}
        
        errors = []
        warnings = []
        
        if len(units) > 1:
            errors.append(f"单位不一致：存在 {units}")
        if len(hosts) > 1 and not batch_id:
            warnings.append(f"宿主菌株不一致：存在 {hosts}")
        if len(sources) <= 1:
            warnings.append("来源独立性不足：所有数据均依赖单一来源")

        comparability_status = "COMPARABLE" if not errors else "NOT_COMPARABLE"
        
        # 3. 构建对比表格
        comparison_table = []
        for r in rows:
            comparison_table.append({
                "assay_id": r.get("id"),
                "control_type": r.get("control_type"),
                "od_formation": r.get("od_formation"),
                "od_residual": r.get("od_residual"),
                "unit": r.get("unit"),
                "status": r.get("status")
            })

        report = {
            "scenario_id": "SCI-S3-EXPERIMENT-COMPARISON",
            "comparability_status": comparability_status,
            "blocking_errors": errors,
            "warnings": warnings,
            "comparison_table": comparison_table,
            "limitations": [
                "系统仅根据单位、条件、对象和来源进行结构化对比。",
                "不可比（NOT_COMPARABLE）时不得强行输出优劣结论。"
            ]
        }

        return ToolResult(
            status="completed_with_warnings" if (warnings or errors) else "completed",
            data=report,
            artifact_type="comparison_table",
            warnings=warnings + errors
        )