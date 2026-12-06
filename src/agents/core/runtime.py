# src/agents/core/runtime.py
"""Agent 运行时服务装配。"""
from typing import Optional
from config import Config, get_driver
from src.shared.audit_service import write_audit_event
from .approval_expiry_service import ApprovalExpiryService
from .approval_service import ApprovalService
from .audit_integrity_service import AuditIntegrityService
from .artifact_revision_service import ArtifactRevisionService
from .artifact_service import AgentArtifactService
from .audit_adapter import Neo4jAuditWriter
from .context_service import ContextService
from .execution_service import AgentExecutionService
from .intelligence_i1_service import IntelligenceI1Service
from .intelligence_i2_service import IntelligenceI2Service
from .intelligence_i3_service import IntelligenceI3Service
from .intervention_service import AgentInterventionService
from .models import Domain, RiskLevel
from .model_admission_service import ModelAdmissionService
from .model_router_service import ModelRouterService
from .neo4j_command_service import Neo4jAgentCommandService
from .neo4j_repositories import (
    Neo4jAgentApprovalRepository, Neo4jAgentArtifactRepository,
    Neo4jAgentInterventionRepository, Neo4jAgentPlanRepository,
    Neo4jAgentStepRepository, Neo4jAgentTaskRepository,
    Neo4jAgentToolCallRepository, Neo4jContextSnapshotRepository,
)
from .permission_service import PermissionService
from .registry import ToolDefinition, ToolRegistry
from .replan_service import AgentReplanService
from .result_review_service import AgentResultReviewService
from .retry_policy import RetryPolicy
from .scientific_s1_service import ScientificS1Service
from .scientific_s2_service import ScientificS2Service
from .scientific_s3_service import ScientificS3Service
from .scientific_s3_compare_service import ScientificS3CompareService
from .step_retry_service import AgentStepRetryService
from .task_service import AgentTaskService
from .timeline_service import AgentTimelineService
from .relation_change_service import RelationChangeService
from .test_router_service import TestRouterService
from .doc_extract_service import DocExtractService

from src.agents.tools.intelligence_read_tools import (
    PeriodicIntelligenceBriefTool, UnlinkedProgramCheckTool, ConflictAnalysisTool
)
from src.agents.tools.scientific_read_tools import BatchCompletenessTool
from src.agents.tools.scientific_draft_tools import EvidencePackageDraftTool
from src.agents.tools.scientific_compare_tools import BiofilmAssayCompareTool
from src.agents.tools.test_model_tool import EchoTestModelTool
from src.agents.tools.deepseek_summary_tool import DeepSeekSummaryTool
from src.agents.tools.intelligence_draft_tools import (
    DeepSeekIntelBriefTool, DeepSeekI2SummaryTool, DeepSeekI3ConflictTool
)
from src.agents.tools.doc_extract_tools import (
    DocumentSegmentTool,
    EntityExtractTool,
    EventExtractTool,
    EntityMergeTool,
    DocumentAnalyzeTool,
)


def _query_runner(cypher: str, **params):
    database = getattr(Config, "NEO4J_DATABASE", None)
    with get_driver().session(database=database) as session:
        return [dict(record) for record in session.run(cypher, **params)]


def _enabled() -> bool:
    return bool(getattr(Config, "AGENT_VALIDATION_ENABLED", False))


def _schema_version() -> str:
    return str(getattr(Config, "CURRENT_SCHEMA_VERSION", "0.8.0"))


class AgentRuntime:
    def __init__(self) -> None:
        if not _enabled():
            raise RuntimeError("Agent 验证功能未启用：请设置 AGENT_VALIDATION_ENABLED=true")
        driver = get_driver()
        self.driver = driver
        database = getattr(Config, "NEO4J_DATABASE", None)
        self.audit_writer = Neo4jAuditWriter(driver=driver, write_function=write_audit_event)
        self.command_service = Neo4jAgentCommandService(driver, database=database)

        self.task_repository = Neo4jAgentTaskRepository(driver)
        self.plan_repository = Neo4jAgentPlanRepository(driver)
        self.step_repository = Neo4jAgentStepRepository(driver)
        self.artifact_repository = Neo4jAgentArtifactRepository(driver)
        self.approval_repository = Neo4jAgentApprovalRepository(driver)
        self.intervention_repository = Neo4jAgentInterventionRepository(driver)
        self.context_repository = Neo4jContextSnapshotRepository(driver)
        self.tool_call_repository = Neo4jAgentToolCallRepository(driver)

        self.permission_service = PermissionService()
        self.admission_service = ModelAdmissionService()
        self.router_service = ModelRouterService()
        self.context_service = ContextService()
        self.approval_service = ApprovalService(self.approval_repository, audit_writer=self.audit_writer)
        self.approval_expiry_service = ApprovalExpiryService(repository=self.approval_repository, audit_writer=self.audit_writer)
        self.task_service = AgentTaskService(
            task_repository=self.task_repository,
            plan_repository=self.plan_repository,
            audit_writer=self.audit_writer,
            command_service=self.command_service,
        )
        self.artifact_service = AgentArtifactService(repository=self.artifact_repository, audit_writer=self.audit_writer)

        # ── 工具实例化 ─────────────────────────────────────
        self.batch_tool = BatchCompletenessTool(query_runner=_query_runner)
        self.i1_brief_tool = PeriodicIntelligenceBriefTool(query_runner=_query_runner)
        self.i2_check_tool = UnlinkedProgramCheckTool(query_runner=_query_runner)
        self.i3_conflict_tool = ConflictAnalysisTool(query_runner=_query_runner)
        self.s2_draft_tool = EvidencePackageDraftTool(query_runner=_query_runner)
        self.echo_tool = EchoTestModelTool(query_runner=_query_runner)
        self.deepseek_summary_tool = DeepSeekSummaryTool(query_runner=_query_runner)
        self.intel_brief_tool = DeepSeekIntelBriefTool(query_runner=_query_runner)
        self.biofilm_compare_tool = BiofilmAssayCompareTool(query_runner=_query_runner)
        self.i2_summary_tool = DeepSeekI2SummaryTool(query_runner=_query_runner)
        self.i3_ai_tool = DeepSeekI3ConflictTool(query_runner=_query_runner)

        # ★ v0.8.5：DOC-EXTRACT 全量抽取 5 个工具
        self.doc_segment_tool = DocumentSegmentTool(query_runner=_query_runner)
        self.doc_entity_tool = EntityExtractTool(query_runner=_query_runner)
        self.doc_event_tool = EventExtractTool(query_runner=_query_runner)
        self.doc_merge_tool = EntityMergeTool(query_runner=_query_runner)
        self.doc_analyze_tool = DocumentAnalyzeTool(query_runner=_query_runner)

        # ── 工具实现字典 ───────────────────────────────────
        self.tools = {
            self.batch_tool.tool_id: self.batch_tool,
            self.i1_brief_tool.tool_id: self.i1_brief_tool,
            self.i2_check_tool.tool_id: self.i2_check_tool,
            self.i3_conflict_tool.tool_id: self.i3_conflict_tool,
            self.s2_draft_tool.tool_id: self.s2_draft_tool,
            self.echo_tool.tool_id: self.echo_tool,
            self.deepseek_summary_tool.tool_id: self.deepseek_summary_tool,
            self.intel_brief_tool.tool_id: self.intel_brief_tool,
            self.biofilm_compare_tool.tool_id: self.biofilm_compare_tool,
            self.i2_summary_tool.tool_id: self.i2_summary_tool,
            self.i3_ai_tool.tool_id: self.i3_ai_tool,
            # ★ v0.8.5：DOC-EXTRACT
            self.doc_segment_tool.tool_id: self.doc_segment_tool,
            self.doc_entity_tool.tool_id: self.doc_entity_tool,
            self.doc_event_tool.tool_id: self.doc_event_tool,
            self.doc_merge_tool.tool_id: self.doc_merge_tool,
            self.doc_analyze_tool.tool_id: self.doc_analyze_tool,
        }

        # ── Tool 定义 ──────────────────────────────────────
        scientific_definition = ToolDefinition(
            tool_id=self.batch_tool.tool_id, name="实验批次完整性检查",
            domain=Domain.SCIENTIFIC, version=self.batch_tool.version,
            description="只读完整性检查", access_mode="read",
            allowed_object_types=frozenset({"ExperimentBatch"}),
            allowed_roles=frozenset({"researcher", "data_manager", "admin"}),
            risk_level=RiskLevel.R0, approval_required=False,
            max_results=500, timeout_seconds=30, audit_required=True, enabled=True,
            implementation_ref="src.agents.tools.scientific_read_tools:BatchCompletenessTool",
            permission_resource="ExperimentBatch", permission_action="read",
        )
        intelligence_definition = ToolDefinition(
            tool_id=self.i1_brief_tool.tool_id, name="周期情报简报草稿",
            domain=Domain.INTELLIGENCE, version=self.i1_brief_tool.version,
            description="受控简报草稿", access_mode="read",
            allowed_object_types=frozenset({"Pathogen"}),
            allowed_roles=frozenset({"analyst", "data_manager", "admin"}),
            risk_level=RiskLevel.R1, approval_required=False,
            max_results=500, timeout_seconds=30, audit_required=True, enabled=True,
            implementation_ref="src.agents.tools.intelligence_read_tools:PeriodicIntelligenceBriefTool",
            permission_resource="IntelligenceBriefDraft", permission_action="create",
        )
        i2_definition = ToolDefinition(
            tool_id=self.i2_check_tool.tool_id, name="I2 未关联项目检查",
            domain=Domain.INTELLIGENCE, version=self.i2_check_tool.version,
            description="扫描未关联病原体的研发项目", access_mode="read",
            allowed_object_types=frozenset({"DevelopmentProgram"}),
            allowed_roles=frozenset({"analyst", "data_manager", "admin"}),
            risk_level=RiskLevel.R1, approval_required=False,
            max_results=500, timeout_seconds=30, audit_required=True, enabled=True,
            implementation_ref="src.agents.tools.intelligence_read_tools:UnlinkedProgramCheckTool",
            permission_resource="IntelligenceBriefDraft", permission_action="create",
        )
        i3_definition = ToolDefinition(
            tool_id=self.i3_conflict_tool.tool_id, name="I3 冲突分析",
            domain=Domain.INTELLIGENCE, version=self.i3_conflict_tool.version,
            description="多来源冲突比对", access_mode="read",
            allowed_object_types=frozenset({"Pathogen"}),
            allowed_roles=frozenset({"analyst", "data_manager", "admin"}),
            risk_level=RiskLevel.R1, approval_required=False,
            max_results=500, timeout_seconds=30, audit_required=True, enabled=True,
            implementation_ref="src.agents.tools.intelligence_read_tools:ConflictAnalysisTool",
            permission_resource="IntelligenceBriefDraft", permission_action="create",
        )
        s2_definition = ToolDefinition(
            tool_id=self.s2_draft_tool.tool_id, name="生成证据包草稿",
            domain=Domain.SCIENTIFIC, version=self.s2_draft_tool.version,
            description="组装证据包草稿", access_mode="candidate_write",
            allowed_object_types=frozenset({"Phage"}),
            allowed_roles=frozenset({"researcher", "data_manager", "admin"}),
            risk_level=RiskLevel.R1, approval_required=False,
            max_results=500, timeout_seconds=30, audit_required=True, enabled=True,
            implementation_ref="src.agents.tools.scientific_draft_tools:EvidencePackageDraftTool",
            permission_resource="EvidencePackage", permission_action="create",
        )
        echo_definition = ToolDefinition(
            tool_id=self.echo_tool.tool_id, name="测试路由模型",
            domain=Domain.INTELLIGENCE, version=self.echo_tool.version,
            description="测试模型", access_mode="read",
            allowed_object_types=frozenset({"*"}),
            allowed_roles=frozenset({"analyst", "data_manager", "admin"}),
            risk_level=RiskLevel.R1, approval_required=False,
            max_results=500, timeout_seconds=30, audit_required=True, enabled=True,
            implementation_ref="src.agents.tools.test_model_tool:EchoTestModelTool",
            permission_resource="IntelligenceBriefDraft", permission_action="create",
        )
        summary_definition = ToolDefinition(
            tool_id=self.deepseek_summary_tool.tool_id, name="DeepSeek 总结工具",
            domain=Domain.SCIENTIFIC, version=self.deepseek_summary_tool.version,
            description="大模型总结", access_mode="candidate_write",
            allowed_object_types=frozenset({"*"}),
            allowed_roles=frozenset({"researcher", "data_manager", "admin"}),
            risk_level=RiskLevel.R1, approval_required=False,
            max_results=500, timeout_seconds=60, audit_required=True, enabled=True,
            implementation_ref="src.agents.tools.deepseek_summary_tool:DeepSeekSummaryTool",
            permission_resource="EvidencePackage", permission_action="create",
        )
        intel_brief_definition = ToolDefinition(
            tool_id=self.intel_brief_tool.tool_id, name="DeepSeek 情报简报总结",
            domain=Domain.INTELLIGENCE, version=self.intel_brief_tool.version,
            description="大模型写简报", access_mode="read",
            allowed_object_types=frozenset({"*"}),
            allowed_roles=frozenset({"analyst", "data_manager", "admin"}),
            risk_level=RiskLevel.R1, approval_required=False,
            max_results=500, timeout_seconds=60, audit_required=True, enabled=True,
            implementation_ref="src.agents.tools.intelligence_draft_tools:DeepSeekIntelBriefTool",
            permission_resource="IntelligenceBriefDraft", permission_action="create",
        )
        compare_definition = ToolDefinition(
            tool_id=self.biofilm_compare_tool.tool_id, name="生物膜对比工具",
            domain=Domain.SCIENTIFIC, version=self.biofilm_compare_tool.version,
            description="比对生物膜数据", access_mode="read",
            allowed_object_types=frozenset({"BiofilmAssay"}),
            allowed_roles=frozenset({"researcher", "data_manager", "admin"}),
            risk_level=RiskLevel.R1, approval_required=False,
            max_results=500, timeout_seconds=30, audit_required=True, enabled=True,
            implementation_ref="src.agents.tools.scientific_compare_tools:BiofilmAssayCompareTool",
            permission_resource="ExperimentBatch", permission_action="read",
        )
        i2_summary_def = ToolDefinition(
            tool_id=self.i2_summary_tool.tool_id, name="DeepSeek I2 总结",
            domain=Domain.INTELLIGENCE, version=self.i2_summary_tool.version,
            description="I2 大模型总结", access_mode="read",
            allowed_object_types=frozenset({"*"}),
            allowed_roles=frozenset({"analyst", "data_manager", "admin"}),
            risk_level=RiskLevel.R1, approval_required=False,
            max_results=500, timeout_seconds=60, audit_required=True, enabled=True,
            implementation_ref="src.agents.tools.intelligence_draft_tools:DeepSeekI2SummaryTool",
            permission_resource="IntelligenceBriefDraft", permission_action="create",
        )
        i3_ai_def = ToolDefinition(
            tool_id=self.i3_ai_tool.tool_id, name="DeepSeek I3 冲突分析",
            domain=Domain.INTELLIGENCE, version=self.i3_ai_tool.version,
            description="I3 大模型总结", access_mode="read",
            allowed_object_types=frozenset({"*"}),
            allowed_roles=frozenset({"analyst", "data_manager", "admin"}),
            risk_level=RiskLevel.R1, approval_required=False,
            max_results=500, timeout_seconds=60, audit_required=True, enabled=True,
            implementation_ref="src.agents.tools.intelligence_draft_tools:DeepSeekI3ConflictTool",
            permission_resource="IntelligenceBriefDraft", permission_action="create",
        )

        # ★ v0.8.5：DOC-EXTRACT 工具定义（5 个）
        doc_segment_def = ToolDefinition(
            tool_id=self.doc_segment_tool.tool_id, name="文档分段",
            domain=Domain.INTELLIGENCE, version=self.doc_segment_tool.version,
            description="抓取 HTML 并按标题锚点分段", access_mode="read",
            allowed_object_types=frozenset({"*"}),
            allowed_roles=frozenset({"analyst", "data_manager", "admin"}),
            risk_level=RiskLevel.R1, approval_required=False,
            max_results=200, timeout_seconds=30, audit_required=True, enabled=True,
            implementation_ref="src.agents.tools.doc_extract_tools:DocumentSegmentTool",
            permission_resource="IntelligenceBriefDraft", permission_action="create",
        )
        doc_entity_def = ToolDefinition(
            tool_id=self.doc_entity_tool.tool_id, name="实体抽取",
            domain=Domain.INTELLIGENCE, version=self.doc_entity_tool.version,
            description="LLM 抽实体（多组织/多人/多产品/多病原体/多项目）", access_mode="read",
            allowed_object_types=frozenset({"*"}),
            allowed_roles=frozenset({"analyst", "data_manager", "admin"}),
            risk_level=RiskLevel.R1, approval_required=False,
            max_results=500, timeout_seconds=120, audit_required=True, enabled=True,
            implementation_ref="src.agents.tools.doc_extract_tools:EntityExtractTool",
            permission_resource="IntelligenceBriefDraft", permission_action="create",
        )
        doc_event_def = ToolDefinition(
            tool_id=self.doc_event_tool.tool_id, name="事件抽取",
            domain=Domain.INTELLIGENCE, version=self.doc_event_tool.version,
            description="LLM 抽事件（带 evidence_span 溯源）", access_mode="read",
            allowed_object_types=frozenset({"*"}),
            allowed_roles=frozenset({"analyst", "data_manager", "admin"}),
            risk_level=RiskLevel.R1, approval_required=False,
            max_results=500, timeout_seconds=120, audit_required=True, enabled=True,
            implementation_ref="src.agents.tools.doc_extract_tools:EventExtractTool",
            permission_resource="IntelligenceBriefDraft", permission_action="create",
        )
        doc_merge_def = ToolDefinition(
            tool_id=self.doc_merge_tool.tool_id, name="合并与对齐",
            domain=Domain.INTELLIGENCE, version=self.doc_merge_tool.version,
            description="代码级实体合并 + 图谱名称对齐", access_mode="read",
            allowed_object_types=frozenset({"*"}),
            allowed_roles=frozenset({"analyst", "data_manager", "admin"}),
            risk_level=RiskLevel.R1, approval_required=False,
            max_results=500, timeout_seconds=30, audit_required=True, enabled=True,
            implementation_ref="src.agents.tools.doc_extract_tools:EntityMergeTool",
            permission_resource="IntelligenceBriefDraft", permission_action="create",
        )
        doc_analyze_def = ToolDefinition(
            tool_id=self.doc_analyze_tool.tool_id, name="深度分析",
            domain=Domain.INTELLIGENCE, version=self.doc_analyze_tool.version,
            description="LLM 基于合并结果做风险/决策建议", access_mode="read",
            allowed_object_types=frozenset({"*"}),
            allowed_roles=frozenset({"analyst", "data_manager", "admin"}),
            risk_level=RiskLevel.R1, approval_required=False,
            max_results=500, timeout_seconds=120, audit_required=True, enabled=True,
            implementation_ref="src.agents.tools.doc_extract_tools:DocumentAnalyzeTool",
            permission_resource="IntelligenceBriefDraft", permission_action="create",
        )

        self.tool_registry = ToolRegistry(version="0.3", tools=[
            scientific_definition, intelligence_definition, i2_definition, i3_definition,
            s2_definition, echo_definition, summary_definition, intel_brief_definition, compare_definition,
            i2_summary_def, i3_ai_def,
            # ★ v0.8.5
            doc_segment_def, doc_entity_def, doc_event_def, doc_merge_def, doc_analyze_def,
        ])

        self.timeline_service = AgentTimelineService(driver, database=database)
        self.audit_integrity_service = AuditIntegrityService(
            timeline_service=self.timeline_service,
            tool_call_repository=self.tool_call_repository,
            context_repository=self.context_repository,
        )

        self.execution_service = AgentExecutionService(
            task_repository=self.task_repository, plan_repository=self.plan_repository,
            step_repository=self.step_repository,
            context_repository=self.context_repository, artifact_repository=self.artifact_repository,
            artifact_service=self.artifact_service,
            permission_service=self.permission_service, context_service=self.context_service,
            tool_registry=self.tool_registry,
            tools=self.tools, admission_service=self.admission_service, audit_writer=self.audit_writer,
            tool_call_repository=self.tool_call_repository, task_service=self.task_service,
        )

        self.result_review_service = AgentResultReviewService(
            task_repository=self.task_repository, plan_repository=self.plan_repository,
            artifact_repository=self.artifact_repository,
            approval_service=self.approval_service, task_service=self.task_service,
            audit_writer=self.audit_writer,
            audit_integrity_service=self.audit_integrity_service,
        )
        self.replan_service = AgentReplanService(
            task_repository=self.task_repository, plan_repository=self.plan_repository,
            task_service=self.task_service, audit_writer=self.audit_writer,
        )
        self.intervention_service = AgentInterventionService(
            task_repository=self.task_repository,
            intervention_repository=self.intervention_repository,
            task_service=self.task_service, audit_writer=self.audit_writer,
        )
        self.retry_policy = RetryPolicy(max_retries=int(getattr(Config, "AGENT_MAX_RETRIES", 1)))
        self.step_retry_service = AgentStepRetryService(
            task_repository=self.task_repository, step_repository=self.step_repository,
            task_service=self.task_service, retry_policy=self.retry_policy,
            audit_writer=self.audit_writer,
        )
        self.artifact_revision_service = ArtifactRevisionService(
            task_repository=self.task_repository, step_repository=self.step_repository,
            artifact_repository=self.artifact_repository, artifact_service=self.artifact_service,
            task_service=self.task_service, execution_service=self.execution_service,
            audit_writer=self.audit_writer,
        )

        self.s1_service = ScientificS1Service(self)
        self.s2_service = ScientificS2Service(self)
        self.s3_service = ScientificS3Service(self)
        self.s3_compare_service = ScientificS3CompareService(self)
        self.i1_service = IntelligenceI1Service(self)
        self.i2_service = IntelligenceI2Service(self)
        self.i3_service = IntelligenceI3Service(self)
        self.relation_service = RelationChangeService(driver=driver, audit_writer=self.audit_writer)
        self.test_router_service = TestRouterService(self)
        self.schema_version = _schema_version()

        # ★ v0.8.5：DOC-EXTRACT 全量抽取模板（直接装配）
        self.doc_extract_service = DocExtractService(self)


_runtime: Optional[AgentRuntime] = None


def get_agent_runtime() -> AgentRuntime:
    global _runtime
    if _runtime is None:
        _runtime = AgentRuntime()
    return _runtime