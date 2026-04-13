#!/usr/bin/env python3
"""子Agent模块 - 用于运行具有独立上下文的子Agent"""

import json
from pathlib import Path
from typing import Any, List

from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from langchain_core.tools import StructuredTool

from .base_tools import run_bash, run_read, run_write, run_edit


def run_subagent(prompt: str, agent_type: str = "Explore", workdir: Path = None, get_llm_func=None) -> str:
    """运行子 Agent
    
    创建一个具有独立上下文的子 Agent 来执行特定任务。
    子 Agent 拥有自己独立的消息历史，完成后只返回摘要给父 Agent。
    
    这实现了上下文隔离：父 Agent 的上下文保持干净，
    子 Agent 的上下文在任务完成后被丢弃。
    
    Args:
        prompt (str): 传递给子 Agent 的初始提示词
        agent_type (str): 子 Agent 类型，默认为 "Explore"（只读），其他类型支持写操作
        workdir (Path): 工作目录
        get_llm_func: 获取LLM实例的函数
        
    Returns:
        str: 子 Agent 执行结果的摘要
    """
    if workdir is None:
        from .base_tools import WORKDIR
        workdir = WORKDIR
        
    if get_llm_func is None:
        from .main import get_llm
        get_llm_func = get_llm
    
    # 构建子 Agent 的工具列表
    sub_tools = []
    
    # 基础工具（所有子 Agent 都有）
    sub_tools.extend([
        StructuredTool.from_function(
            func=lambda cmd: run_bash(cmd, workdir),
            name="bash",
            description="运行命令。",
            args_schema=None
        ),
        StructuredTool.from_function(
            func=lambda path, limit=None: run_read(path, limit, workdir),
            name="read_file",
            description="读取文件。",
            args_schema=None
        )
    ])
    
    # 非 Explore 类型的子 Agent 可以进行写操作
    if agent_type != "Explore":
        sub_tools.extend([
            StructuredTool.from_function(
                func=lambda path, content: run_write(path, content, workdir),
                name="write_file",
                description="写入文件。",
                args_schema=None
            ),
            StructuredTool.from_function(
                func=lambda path, old_text, new_text: run_edit(path, old_text, new_text, workdir),
                name="edit_file",
                description="编辑文件。",
                args_schema=None
            )
        ])
    
    # 创建子 Agent 的 LLM 实例
    sub_llm = get_llm_func()
    sub_agent = sub_llm.bind_tools(sub_tools)
    
    # 初始化子 Agent 的消息历史
    sub_messages = [HumanMessage(content=prompt)]
    resp = None
    
    # 执行子 Agent 循环，最多 30 轮
    for round_num in range(30):
        response = sub_agent.invoke(sub_messages)
        sub_messages.append(AIMessage(content=response.content, tool_calls=getattr(response, 'tool_calls', [])))
        
        if not getattr(response, 'tool_calls', []):
            break
            
        tool_results = []
        for tool_call in getattr(response, 'tool_calls', []):
            tool_name = tool_call["name"]
            tool_args = tool_call["args"]
            
            # 查找对应的工具函数
            tool_func = None
            for tool in sub_tools:
                if tool.name == tool_name:
                    tool_func = tool.func
                    break
            
            if tool_func:
                try:
                    result = tool_func(**tool_args)
                    tool_results.append(ToolMessage(content=str(result)[:50000], tool_call_id=tool_call["id"]))
                except Exception as e:
                    error_msg = f"错误：{e}"
                    tool_results.append(ToolMessage(content=error_msg, tool_call_id=tool_call["id"]))
            else:
                unknown_msg = "未知工具"
                tool_results.append(ToolMessage(content=unknown_msg, tool_call_id=tool_call["id"]))
        
        sub_messages.extend(tool_results)
    
    # 提取并返回最终摘要
    if response and hasattr(response, 'content'):
        if isinstance(response.content, str):
            return response.content or "(无摘要)"
        elif isinstance(response.content, list):
            text_parts = [part for part in response.content if hasattr(part, 'text')]
            return "".join(part.text for part in text_parts) or "(无摘要)"
    return "(子 Agent 执行失败)"