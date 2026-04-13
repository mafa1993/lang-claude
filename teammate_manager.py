#!/usr/bin/env python3
"""队友管理器模块 - 用于管理自主Agent团队"""

import json
import time
from pathlib import Path
from typing import List, Dict, Any

from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from langchain_core.tools import StructuredTool


class TeammateManager:
    """队友管理器 - 持久化的自主 Agent 团队
    
    管理多个自主运行的队友 Agent，每个队友在独立线程中运行。
    支持队友的启动、状态跟踪、消息传递和自动任务认领。
    """
    
    def __init__(self, bus, task_mgr, team_dir: Path, workdir: Path = None):
        """初始化队友管理器
        
        Args:
            bus: 消息总线实例
            task_mgr: 任务管理器实例
            team_dir (Path): 团队配置目录
            workdir (Path): 工作目录
        """
        if workdir is None:
            from .base_tools import WORKDIR
            workdir = WORKDIR
            
        self.workdir = workdir
        self.bus = bus
        self.task_mgr = task_mgr
        self.team_dir = team_dir
        team_dir.mkdir(exist_ok=True)
        self.config_path = team_dir / "config.json"
        self.config = self._load()
        self.threads = {}

    def _load(self) -> dict:
        """加载团队配置
        
        从配置文件加载团队信息，如果文件不存在则创建默认配置。
        
        Returns:
            dict: 团队配置字典
        """
        if self.config_path.exists():
            return json.loads(self.config_path.read_text())
        return {"team_name": "default", "members": []}

    def _save(self):
        """保存团队配置
        
        将当前团队状态写入配置文件。
        """
        self.config_path.write_text(json.dumps(self.config, indent=2))

    def _find(self, name: str) -> dict:
        """查找队友
        
        在团队成员列表中查找指定名称的队友。
        
        Args:
            name (str): 队友名称
            
        Returns:
            dict: 队友信息字典，如果未找到返回 None
        """
        for m in self.config["members"]:
            if m["name"] == name: return m
        return None

    def spawn(self, name: str, role: str, prompt: str) -> str:
        """启动新队友
        
        创建并启动一个新的自主队友 Agent。
        
        Args:
            name (str): 队友名称
            role (str): 队友角色
            prompt (str): 初始提示词
            
        Returns:
            str: 启动结果信息
        """
        member = self._find(name)
        if member:
            if member["status"] not in ("idle", "shutdown"):
                return f"错误：'{name}' 当前状态为 {member['status']}"
            member["status"] = "working"
            member["role"] = role
        else:
            member = {"name": name, "role": role, "status": "working"}
            self.config["members"].append(member)
        self._save()
        # 在独立线程中启动队友循环
        threading.Thread(target=self._loop, args=(name, role, prompt), daemon=True).start()
        return f"已启动 '{name}' (角色: {role})"

    def _set_status(self, name: str, status: str):
        """设置队友状态
        
        更新队友的状态并保存配置。
        
        Args:
            name (str): 队友名称
            status (str): 新状态
        """
        member = self._find(name)
        if member:
            member["status"] = status
            self._save()

    def _loop(self, name: str, role: str, prompt: str):
        """队友主循环（内部方法）
        
        实现自主队友的核心逻辑，包括工作阶段和空闲阶段。
        
        Args:
            name (str): 队友名称
            role (str): 队友角色
            prompt (str): 初始提示词
        """
        from .base_tools import run_bash, run_read, run_write, run_edit
        from .main import get_llm
        
        team_name = self.config["team_name"]
        # 构建队友专用的系统提示词
        sys_prompt = (f"你是 '{name}'，角色: {role}，团队: {team_name}，位于 {self.workdir}。 "
                      f"完成当前工作后使用 idle。你可以自动认领任务。")
        
        # 创建队友专用的 LLM 实例
        teammate_llm = get_llm()
        
        # 队友可用的工具集
        teammate_tools = [
            StructuredTool.from_function(
                func=lambda cmd: run_bash(cmd, self.workdir),
                name="bash",
                description="运行命令。",
                args_schema=None
            ),
            StructuredTool.from_function(
                func=lambda path, limit=None: run_read(path, limit, self.workdir),
                name="read_file",
                description="读取文件。",
                args_schema=None
            ),
            StructuredTool.from_function(
                func=lambda path, content: run_write(path, content, self.workdir),
                name="write_file",
                description="写入文件。",
                args_schema=None
            ),
            StructuredTool.from_function(
                func=lambda path, old_text, new_text: run_edit(path, old_text, new_text, self.workdir),
                name="edit_file",
                description="编辑文件。",
                args_schema=None
            ),
            StructuredTool.from_function(
                func=lambda to, content: self.bus.send(name, to, content),
                name="send_message",
                description="发送消息。",
                args_schema=None
            ),
            StructuredTool.from_function(
                func=lambda: "进入空闲阶段。",
                name="idle",
                description="表示无更多工作。",
                args_schema=None
            ),
            StructuredTool.from_function(
                func=lambda task_id: self.task_mgr.claim(task_id, name),
                name="claim_task",
                description="按 ID 认领任务。",
                args_schema=None
            ),
        ]
        
        # 绑定工具到 LLM
        teammate_agent = teammate_llm.bind_tools(teammate_tools)
        
        # 初始化消息历史
        messages = [HumanMessage(content=prompt)]
        
        while True:
            # -- 工作阶段：执行任务直到请求空闲或达到轮次限制 --
            for _ in range(50):
                # 检查收件箱中的新消息
                inbox = self.bus.read_inbox(name)
                for msg in inbox:
                    if msg.get("type") == "shutdown_request":
                        self._set_status(name, "shutdown")
                        return
                    messages.append(HumanMessage(content=json.dumps(msg)))
                
                try:
                    response = teammate_agent.invoke(messages)
                except Exception:
                    self._set_status(name, "shutdown")
                    return
                
                messages.append(AIMessage(content=response.content, tool_calls=getattr(response, 'tool_calls', [])))
                
                if not getattr(response, 'tool_calls', []):
                    break
                
                tool_results = []
                idle_requested = False
                for tool_call in getattr(response, 'tool_calls', []):
                    tool_name = tool_call["name"]
                    tool_args = tool_call["args"]
                    
                    if tool_name == "idle":
                        idle_requested = True
                        output = "进入空闲阶段。"
                    elif tool_name == "claim_task":
                        output = self.task_mgr.claim(tool_args["task_id"], name)
                    elif tool_name == "send_message":
                        output = self.bus.send(name, tool_args["to"], tool_args["content"])
                    else:
                        # 分发其他工具调用
                        tool_func = None
                        for tool in teammate_tools:
                            if tool.name == tool_name:
                                tool_func = tool.func
                                break
                        
                        if tool_func:
                            try:
                                output = tool_func(**tool_args)
                            except Exception as e:
                                output = f"错误：{e}"
                        else:
                            output = "未知工具"
                    
                    print(f"  [{name}] {tool_name}: {str(output)[:120]}")
                    tool_results.append(ToolMessage(content=str(output), tool_call_id=tool_call["id"]))
                
                messages.extend(tool_results)
                if idle_requested:
                    break
            
            # -- 空闲阶段：轮询消息和未认领任务 --
            self._set_status(name, "idle")
            resume = False
            for _ in range(60 // max(5, 1)):  # 使用默认值避免依赖全局变量
                time.sleep(5)
                # 检查新消息
                inbox = self.bus.read_inbox(name)
                if inbox:
                    for msg in inbox:
                        if msg.get("type") == "shutdown_request":
                            self._set_status(name, "shutdown")
                            return
                        messages.append(HumanMessage(content=json.dumps(msg)))
                    resume = True
                    break
                
                # 自动认领未阻塞的待办任务
                unclaimed = []
                for f in sorted(self.task_mgr.tasks_dir.glob("task_*.json")):
                    t = json.loads(f.read_text())
                    if t.get("status") == "pending" and not t.get("owner") and not t.get("blockedBy"):
                        unclaimed.append(t)
                if unclaimed:
                    task = unclaimed[0]
                    self.task_mgr.claim(task["id"], name)
                    # 为压缩上下文重新注入身份信息
                    if len(messages) <= 3:
                        messages.insert(0, HumanMessage(content=f"<identity>你是 '{name}'，角色: {role}，团队: {team_name}。</identity>"))
                        messages.insert(1, AIMessage(content=f"我是 {name}。继续工作。"))
                    messages.append(HumanMessage(content=f"<auto-claimed>任务 #{task['id']}: {task['subject']}\n{task.get('description', '')}</auto-claimed>"))
                    messages.append(AIMessage(content=f"已认领任务 #{task['id']}。正在处理。"))
                    resume = True
                    break
            
            if not resume:
                self._set_status(name, "shutdown")
                return
            self._set_status(name, "working")

    def list_all(self) -> str:
        """列出所有队友
        
        Returns:
            str: 格式化的队友列表字符串
        """
        if not self.config["members"]: return "无队友。"
        lines = [f"团队: {self.config['team_name']}"]
        for m in self.config["members"]:
            lines.append(f"  {m['name']} ({m['role']}): {m['status']}")
        return "\n".join(lines)

    def member_names(self) -> list:
        """获取所有队友名称
        
        Returns:
            list: 队友名称列表
        """
        return [m["name"] for m in self.config["members"]]