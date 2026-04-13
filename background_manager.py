#!/usr/bin/env python3
"""后台任务管理器模块 - 用于非阻塞的并行执行"""

import subprocess
import threading
import time
import uuid
from pathlib import Path
from queue import Queue
from typing import List, Dict, Any


class BackgroundManager:
    """后台任务管理器 - 非阻塞的并行执行
    
    允许 Agent 启动长时间运行的后台任务，而不会阻塞主循环。
    使用线程和队列实现任务执行和结果通知。
    """
    
    def __init__(self, workdir: Path = None):
        """初始化后台管理器
        
        创建任务字典和通知队列
        """
        if workdir is None:
            from .base_tools import WORKDIR
            workdir = WORKDIR
            
        self.workdir = workdir
        self.tasks = {}
        self.notifications = Queue()

    def run(self, command: str, timeout: int = 120) -> str:
        """启动后台任务
        
        在独立线程中执行命令，并返回任务 ID。
        
        Args:
            command (str): 要执行的命令
            timeout (int): 超时时间（秒）
            
        Returns:
            str: 任务启动信息
        """
        tid = str(uuid.uuid4())[:8]  # 生成短任务 ID
        self.tasks[tid] = {"status": "running", "command": command, "result": None}
        # 在守护线程中执行任务
        threading.Thread(target=self._exec, args=(tid, command, timeout), daemon=True).start()
        return f"后台任务 {tid} 已启动: {command[:80]}"

    def _exec(self, tid: str, command: str, timeout: int):
        """执行后台任务（内部方法）
        
        实际执行命令并将结果存储到任务字典中，
        同时向通知队列发送完成通知。
        
        Args:
            tid (str): 任务 ID
            command (str): 要执行的命令
            timeout (int): 超时时间
        """
        try:
            r = subprocess.run(command, shell=True, cwd=self.workdir,
                               capture_output=True, text=True, timeout=timeout)
            output = (r.stdout + r.stderr).strip()[:50000]
            self.tasks[tid].update({"status": "completed", "result": output or "(无输出)"})
        except Exception as e:
            self.tasks[tid].update({"status": "error", "result": str(e)})
        # 发送完成通知到主循环
        self.notifications.put({"task_id": tid, "status": self.tasks[tid]["status"],
                                "result": self.tasks[tid]["result"][:500]})

    def check(self, tid: str = None) -> str:
        """检查后台任务状态
        
        Args:
            tid (str, optional): 特定任务 ID，如果为 None 则列出所有任务
            
        Returns:
            str: 任务状态信息
        """
        if tid:
            t = self.tasks.get(tid)
            return f"[{t['status']}] {t.get('result') or '(运行中)'}" if t else f"未知任务: {tid}"
        return "\n".join(f"{k}: [{v['status']}] {v['command'][:60]}" for k, v in self.tasks.items()) or "无后台任务。"

    def drain(self) -> list:
        """清空通知队列
        
        获取所有待处理的通知，用于在主循环中注入结果。
        
        Returns:
            list: 通知列表
        """
        notifs = []
        while not self.notifications.empty():
            notifs.append(self.notifications.get_nowait())
        return notifs