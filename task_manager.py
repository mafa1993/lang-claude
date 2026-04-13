#!/usr/bin/env python3
"""任务管理器模块 - 用于持久化的任务跟踪系统"""

import json
from pathlib import Path
from typing import List, Dict, Any, Optional


class TaskManager:
    """任务管理器 - 持久化的任务跟踪系统
    
    使用文件系统作为任务存储后端，实现任务的创建、更新、查询和依赖管理。
    支持任务状态跟踪、所有者分配和阻塞依赖关系。
    """
    
    def __init__(self, tasks_dir: Path):
        """初始化任务管理器
        
        创建任务目录（如果不存在）
        """
        self.tasks_dir = tasks_dir
        tasks_dir.mkdir(exist_ok=True)

    def _next_id(self) -> int:
        """生成下一个任务 ID
        
        基于现有任务文件名生成递增的 ID。
        
        Returns:
            int: 下一个可用的任务 ID
        """
        ids = [int(f.stem.split("_")[1]) for f in self.tasks_dir.glob("task_*.json")]
        return max(ids, default=0) + 1

    def _load(self, tid: int) -> dict:
        """加载指定任务
        
        从文件系统读取任务数据。
        
        Args:
            tid (int): 任务 ID
            
        Returns:
            dict: 任务数据字典
            
        Raises:
            ValueError: 当任务不存在时抛出异常
        """
        p = self.tasks_dir / f"task_{tid}.json"
        if not p.exists(): raise ValueError(f"任务 {tid} 不存在")
        return json.loads(p.read_text())

    def _save(self, task: dict):
        """保存任务数据
        
        将任务数据写入文件系统。
        
        Args:
            task (dict): 任务数据字典
        """
        (self.tasks_dir / f"task_{task['id']}.json").write_text(json.dumps(task, indent=2))

    def create(self, subject: str, description: str = "") -> str:
        """创建新任务
        
        Args:
            subject (str): 任务主题
            description (str): 任务描述
            
        Returns:
            str: 创建的任务 JSON 字符串
        """
        task = {"id": self._next_id(), "subject": subject, "description": description,
                "status": "pending", "owner": None, "blockedBy": []}
        self._save(task)
        return json.dumps(task, indent=2)

    def get(self, tid: int) -> str:
        """获取任务详情
        
        Args:
            tid (int): 任务 ID
            
        Returns:
            str: 任务详情 JSON 字符串
        """
        return json.dumps(self._load(tid), indent=2)

    def update(self, tid: int, status: str = None,
               add_blocked_by: list = None, remove_blocked_by: list = None) -> str:
        """更新任务
        
        支持更新状态、添加/移除阻塞依赖。
        当任务完成时，自动解除对其他任务的阻塞。
        
        Args:
            tid (int): 任务 ID
            status (str, optional): 新状态
            add_blocked_by (list, optional): 要添加的阻塞依赖
            remove_blocked_by (list, optional): 要移除的阻塞依赖
            
        Returns:
            str: 更新后的任务 JSON 字符串
        """
        task = self._load(tid)
        if status:
            task["status"] = status
            # 当任务完成时，解除对其他任务的阻塞
            if status == "completed":
                for f in self.tasks_dir.glob("task_*.json"):
                    t = json.loads(f.read_text())
                    if tid in t.get("blockedBy", []):
                        t["blockedBy"].remove(tid)
                        self._save(t)
            # 当任务被删除时，从文件系统移除
            if status == "deleted":
                (self.tasks_dir / f"task_{tid}.json").unlink(missing_ok=True)
                return f"任务 {tid} 已删除"
        if add_blocked_by:
            task["blockedBy"] = list(set(task["blockedBy"] + add_blocked_by))
        if remove_blocked_by:
            task["blockedBy"] = [x for x in task["blockedBy"] if x not in remove_blocked_by]
        self._save(task)
        return json.dumps(task, indent=2)

    def list_all(self) -> str:
        """列出所有任务
        
        Returns:
            str: 格式化的任务列表字符串
        """
        tasks = [json.loads(f.read_text()) for f in sorted(self.tasks_dir.glob("task_*.json"))]
        if not tasks: return "无任务。"
        lines = []
        for t in tasks:
            m = {"pending": "[ ]", "in_progress": "[>]", "completed": "[x]"}.get(t["status"], "[?]")
            owner = f" @{t['owner']}" if t.get("owner") else ""
            blocked = f" (被以下任务阻塞: {t['blockedBy']})" if t.get("blockedBy") else ""
            lines.append(f"{m} #{t['id']}: {t['subject']}{owner}{blocked}")
        return "\n".join(lines)

    def claim(self, tid: int, owner: str) -> str:
        """认领任务
        
        将任务分配给指定的所有者，并将其状态设为进行中。
        
        Args:
            tid (int): 任务 ID
            owner (str): 所有者名称
            
        Returns:
            str: 操作结果信息
        """
        task = self._load(tid)
        task["owner"] = owner
        task["status"] = "in_progress"
        self._save(task)
        return f"已为 {owner} 认领任务 #{tid}"