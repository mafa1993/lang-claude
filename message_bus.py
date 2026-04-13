#!/usr/bin/env python3
"""消息总线模块 - 用于Agent团队通信基础设施"""

import json
import time
from pathlib import Path
from typing import List, Dict, Any


class MessageBus:
    """消息总线 - Agent 团队通信基础设施
    
    实现基于文件系统的异步消息传递系统。
    每个 Agent 有一个独立的收件箱文件（JSONL 格式），
    支持点对点消息和广播消息。
    """
    
    def __init__(self, inbox_dir: Path):
        """初始化消息总线
        
        创建收件箱目录
        """
        self.inbox_dir = inbox_dir
        inbox_dir.mkdir(parents=True, exist_ok=True)

    def send(self, sender: str, to: str, content: str,
             msg_type: str = "message", extra: dict = None) -> str:
        """发送消息
        
        将消息追加到接收者的收件箱文件中。
        
        Args:
            sender (str): 发送者名称
            to (str): 接收者名称
            content (str): 消息内容
            msg_type (str): 消息类型
            extra (dict, optional): 额外的元数据
            
        Returns:
            str: 发送结果信息
        """
        msg = {"type": msg_type, "from": sender, "content": content,
               "timestamp": time.time()}
        if extra: msg.update(extra)
        with open(self.inbox_dir / f"{to}.jsonl", "a") as f:
            f.write(json.dumps(msg) + "\n")
        return f"已向 {to} 发送 {msg_type} 消息"

    def read_inbox(self, name: str) -> list:
        """读取并清空收件箱
        
        读取指定 Agent 的所有未读消息，并清空收件箱。
        
        Args:
            name (str): Agent 名称
            
        Returns:
            list: 消息列表
        """
        path = self.inbox_dir / f"{name}.jsonl"
        if not path.exists(): return []
        msgs = [json.loads(l) for l in path.read_text().strip().splitlines() if l]
        path.write_text("")  # 清空收件箱
        return msgs

    def broadcast(self, sender: str, content: str, names: list) -> str:
        """广播消息
        
        向团队中的所有其他成员发送消息。
        
        Args:
            sender (str): 发送者名称
            content (str): 消息内容
            names (list): 团队成员名称列表
            
        Returns:
            str: 广播结果信息
        """
        count = 0
        for n in names:
            if n != sender:
                self.send(sender, n, content, "broadcast")
                count += 1
        return f"已向 {count} 个队友广播消息"