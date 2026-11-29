# src/agents/tools/test_model_tool.py
"""测试模型工具，用于验证模型路由和准入链路。"""
from typing import Callable, List
from src.agents.core.errors import AgentError, AgentErrorCode
from src.agents.core.models import SourceReference
from src.agents.tools.base import AgentTool, ToolExecutionContext, ToolResult

class EchoTestModelTool(AgentTool):
    tool_id = "test.echo_model"
    version = "1.0.0"
    domain = "intelligence" # 暂定归为情报，跨域用
    risk_level = "R1"
    access_mode = "read"

    def __init__(self, *, query_runner: Callable[..., List[dict]]) -> None:
        self.query_runner = query_runner

    def validate_input(self, payload: dict) -> None:
        # 接受任意输入
        pass

    def execute(self, payload: dict, context: ToolExecutionContext) -> ToolResult:
        # 模拟路由决策
        router_decision = payload.get("_router_decision", {})
        
        report = {
            "scenario_id": "TEST-MODEL-ECHO",
            "message": "这是一个由受控路由链路调用的测试模型输出。",
            "received_input": payload,
            "router_metadata": router_decision,
            "limitations": ["这是测试模型，不产生任何科学结论。"]
        }

        return ToolResult(
            status="completed",
            data=report,
            artifact_type="query_result", # 随便用一个已有的类型
            warnings=["测试模型已激活"],
        )