"""将 python_a2a 的 HTTP 工具及其参数定义一起交给 LangChain。"""

import json
import re
from functools import partial

import requests
from langchain_core.tools import StructuredTool, ToolException


def _call_tool(url: str, **params) -> str:
    response = requests.post(url, json=params, timeout=60)
    response.raise_for_status()
    result = response.json()
    text = "\n".join(part["text"] for part in result.get("content", []) if "text" in part)
    if result.get("isError") or result.get("error"):
        raise ToolException(str(result.get("error") or text or "MCP 工具调用失败"))
    if not text:
        raise ToolException("MCP 工具未返回文本结果")
    # 查询服务将业务错误放在 JSON 文本里，预订工具则直接返回中文文本。
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return text
    if isinstance(payload, dict) and payload.get("status") == "error":
        raise ToolException(payload.get("message") or "MCP 查询失败")
    return text


def load_mcp_tools(mcp_url: str, conversation: str = "") -> list[StructuredTool]:
    """保留服务端的 JSON Schema，避免多参数工具被包装为单个字符串输入。"""
    url = f"{mcp_url.rstrip('/')}/tools"
    response = requests.get(url, timeout=5)
    response.raise_for_status()
    # 主助手拆分后的查询只可访问本步骤的工具，避免历史中的订票请求触发下单。
    # 独立 A2A 调用可继续使用纯文本。
    try:
        request = json.loads(conversation)
    except json.JSONDecodeError:
        request = None
    intent = request.get("intent") if isinstance(request, dict) else None
    definitions = response.json()
    if intent == "order":
        # 以用户本轮原话为准，避免规划器把预算改写为已选定某个票档。
        latest = request.get("history", "").rsplit("User: ", 1)[-1]
        if re.search(r"(票档|演唱会|演出票)[^，。；\n]{0,20}(预算|左右|上下|大约|约\s*\d|以内|不超过)", latest):
            definitions = [tool for tool in definitions if tool["name"] != "order_concert"]
    if intent and intent not in ("order", "trip_order"):
        definitions = [tool for tool in definitions if tool["name"] == f"query_{intent}"]
        if not definitions:
            raise ToolException(f"MCP 服务未提供 query_{intent} 工具")
    return [
        StructuredTool(
            name=tool["name"],
            description=tool["description"],
            args_schema=tool["parameters"],
            func=partial(_call_tool, f"{url}/{tool['name']}"),
        )
        for tool in definitions
    ]
