#!/usr/bin/env python3
"""上下文压缩模块 - 用于管理对话历史的压缩"""

import json
import time
from pathlib import Path
from typing import List, Any

from langchain_core.messages import HumanMessage, ToolMessage


def estimate_tokens(messages: list) -> int:
    """估算消息列表的 token 数量
    
    使用简单的字符计数方法估算 token 数量（每 4 个字符约等于 1 个 token）。
    这是一个快速估算，用于决定是否需要进行上下文压缩。
    
    Args:
        messages (list): 消息列表
        
    Returns:
        int: 估算的 token 数量
    """
    return len(json.dumps(messages, default=str)) // 4


def microcompact(messages: list):
    """微压缩 - 清理旧的工具结果
    
    在每次 LLM 调用前执行的轻量级压缩。
    保留最近的 3 个工具结果，清理更早的结果以节省上下文空间。
    
    Args:
        messages (list): 消息列表（就地修改）
    """
    tool_result_indices = []
    for i, msg in enumerate(messages):
        if isinstance(msg, ToolMessage):
            tool_result_indices.append(i)
        elif hasattr(msg, 'content') and isinstance(msg.content, list):
            # 处理包含多个部分的消息
            for j, part in enumerate(msg.content):
                if isinstance(part, dict) and part.get("type") == "tool_result":
                    tool_result_indices.append((i, j))
    
    if len(tool_result_indices) <= 3:
        return
    
    # 只保留最近的 3 个工具结果，清理更早的结果
    for idx in tool_result_indices[:-3]:
        if isinstance(idx, tuple):
            msg_idx, part_idx = idx
            if isinstance(messages[msg_idx].content[part_idx].get("content"), str) and len(messages[msg_idx].content[part_idx]["content"]) > 100:
                messages[msg_idx].content[part_idx]["content"] = "[已清理]"
        else:
            if isinstance(messages[idx].content, str) and len(messages[idx].content) > 100:
                messages[idx].content = "[已清理]"


def auto_compact(messages: list, transcript_dir: Path, llm_func) -> list:
    """自动压缩 - 完整的上下文压缩
    
    当上下文超过阈值时执行的完整压缩。
    将完整对话保存到文件，并使用 LLM 生成连续性摘要。
    
    Args:
        messages (list): 原始消息列表
        transcript_dir (Path): 转录目录路径
        llm_func: LLM调用函数
        
    Returns:
        list: 压缩后的消息列表，包含摘要和文件引用
    """
    # 创建转录目录并保存完整对话
    transcript_dir.mkdir(exist_ok=True)
    path = transcript_dir / f"transcript_{int(time.time())}.jsonl"
    with open(path, "w") as f:
        for msg in messages:
            if hasattr(msg, 'content'):
                f.write(json.dumps({"role": getattr(msg, 'role', 'user'), "content": msg.content}, default=str) + "\n")
            else:
                f.write(json.dumps(msg, default=str) + "\n")
    
    # 提取最近的对话内容用于摘要生成
    conv_text = json.dumps([msg.content if hasattr(msg, 'content') else str(msg) for msg in messages], default=str)[-80000:]
    
    # 使用 LLM 生成摘要
    summary_resp = llm_func([HumanMessage(content=f"为保持连续性进行摘要:\n{conv_text}")])
    summary = summary_resp.content if hasattr(summary_resp, 'content') else str(summary_resp)
    
    return [HumanMessage(content=f"[已压缩。转录文件: {path}]\n{summary}")]