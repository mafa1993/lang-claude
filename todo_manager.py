#!/usr/bin/env python3
"""Todo管理器模块 - 用于跟踪Agent的任务进度"""


class TodoManager:
    """Todo 管理器 - 用于跟踪 Agent 的任务进度
    
    实现了结构化的任务跟踪系统，允许 Agent 通过 TodoWrite 工具
    更新任务状态。支持三种状态：pending（待办）、in_progress（进行中）、completed（已完成）。
    """
    
    def __init__(self):
        """初始化空的 todo 列表"""
        self.items = []

    def update(self, items: list) -> str:
        """更新 todo 列表
        
        验证并更新 todo 项目列表，确保数据格式正确和业务规则合规。
        
        Args:
            items (list): 包含 todo 项目的列表，每个项目包含 content、status、activeForm 字段
            
        Returns:
            str: 格式化后的 todo 列表字符串
            
        Raises:
            ValueError: 当输入数据不符合验证规则时抛出异常
        """
        validated, ip = [], 0
        for i, item in enumerate(items):
            # 验证必需字段
            content = str(item.get("content", "")).strip()
            status = str(item.get("status", "pending")).lower()
            af = str(item.get("activeForm", "")).strip()
            if not content: raise ValueError(f"项目 {i}: 必须提供内容")
            if status not in ("pending", "in_progress", "completed"):
                raise ValueError(f"项目 {i}: 状态 '{status}' 无效")
            if not af: raise ValueError(f"项目 {i}: 必须提供 activeForm")
            if status == "in_progress": ip += 1
            validated.append({"content": content, "status": status, "activeForm": af})
        
        # 业务规则验证
        if len(validated) > 20: raise ValueError("最多支持 20 个 todo 项目")
        if ip > 1: raise ValueError("只能有一个进行中的项目")
        self.items = validated
        return self.render()

    def render(self) -> str:
        """渲染 todo 列表为可读格式
        
        将内部数据结构转换为用户友好的文本表示。
        
        Returns:
            str: 格式化的 todo 列表字符串
        """
        if not self.items: return "无待办事项。"
        lines = []
        for item in self.items:
            # 使用不同符号表示不同状态
            m = {"completed": "[x]", "in_progress": "[>]", "pending": "[ ]"}.get(item["status"], "[?]")
            # 为进行中的项目添加活跃表单信息
            suffix = f" <- {item['activeForm']}" if item["status"] == "in_progress" else ""
            lines.append(f"{m} {item['content']}{suffix}")
        done = sum(1 for t in self.items if t["status"] == "completed")
        lines.append(f"\n({done}/{len(self.items)} 已完成)")
        return "\n".join(lines)

    def has_open_items(self) -> bool:
        """检查是否有未完成的项目
        
        Returns:
            bool: 如果存在未完成项目返回 True，否则返回 False
        """
        return any(item.get("status") != "completed" for item in self.items)