# src/agents/tools/deepseek_summary_tool.py
import os
import json
from typing import Callable, List
from src.agents.core.errors import AgentError, AgentErrorCode
from src.agents.tools.base import AgentTool, ToolExecutionContext, ToolResult
from config import Config  # 🌟 改为直接引用你的 Config 类

class DeepSeekSummaryTool(AgentTool):
    tool_id = "scientific.deepseek_summary"
    version = "1.0.0"
    domain = "scientific"
    risk_level = "R1"
    access_mode = "read"

    def __init__(self, *, query_runner: Callable[..., List[dict]]) -> None:
        self.query_runner = query_runner

    def validate_input(self, payload: dict) -> None:
        if not payload.get("_prev_artifacts"):
            raise AgentError(AgentErrorCode.TOOL_INPUT_INVALID, "缺少前置步骤的产物数据")

    def execute(self, payload: dict, context: ToolExecutionContext) -> ToolResult:
        prev_data = payload.get("_prev_artifacts", [])
        api_key = Config.DS_API_KEY
        
        # 如果没有真实 API Key，走模拟逻辑
        if not api_key:
            summary_text = "【模拟分析】（未配置 DS_API_KEY）\n根据前置步骤提供的裂解实验数据，该噬菌体组合展现出一定的裂解活性。建议进一步验证其在实际体内的效果。"
        else:
            # 真实调用 DeepSeek
            try:
                from openai import OpenAI
                client = OpenAI(api_key=api_key, base_url=Config.DS_BASE_URL)
                
                # 将前置数据转为字符串，控制长度，避免超出 token 限制
                data_str = json.dumps(prev_data, ensure_ascii=False)
                if len(data_str) > 8000:
                    data_str = data_str[:8000] + "...(数据截断)"
                    
                prompt = (
                    "你是一个严谨的医学科学助手。请基于以下实验数据，生成一段不超过 200 字的客观总结。"
                    "要求：1. 不能捏造数据；2. 指出数据中存在的缺失项（如果有）；3. 语气客观中性。\n\n"
                    f"实验数据：\n{data_str}"
                )
                
                response = client.chat.completions.create(
                    model=Config.DS_MODEL,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=Config.DS_TEMPERATURE,
                    max_tokens=Config.DS_MAX_TOKENS
                )
                summary_text = response.choices[0].message.content
            except Exception as e:
                summary_text = f"【调用失败】大模型接口异常：{str(e)}"

        report = {
            "scenario_id": "SCI-S3-EVIDENCE-SUMMARY",
            "summary_text": summary_text,
            "source_data_count": len(prev_data),
            "limitations": ["此总结由大模型生成，未经人工审核前不得作为科学结论。"]
        }

        return ToolResult(
            status="completed",
            data=report,
            artifact_type="final_report",
            warnings=[]
        )