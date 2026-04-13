#!/usr/bin/env python3
"""主模块 - 基于 LangChain 和 OpenAI 的完整参考 Agent"""

import json
import os
import time
import threading
import uuid
from pathlib import Path
from typing import List, Dict, Any

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage, SystemMessage
from langchain_core.tools import StructuredTool
from langchain_openai import ChatOpenAI

# 加载环境变量配置
load_dotenv(override=True)

# 基础配置
WORKDIR = Path.cwd()  # 当前工作目录
MODEL = os.environ["MODEL_ID"]  # 使用的模型 ID

# 团队协作相关目录
TEAM_DIR = WORKDIR / ".team"        # 团队配置目录
INBOX_DIR = TEAM_DIR / "inbox"      # 消息收件箱目录
TASKS_DIR = WORKDIR / ".tasks"      # 任务持久化目录
SKILLS_DIR = WORKDIR / "skills"     # 技能库目录
TRANSCRIPT_DIR = WORKDIR / ".transcripts"  # 对话记录目录
MEMORY_DIR = WORKDIR / ".memory"    # 记忆存储目录
TOPICS_DIR = MEMORY_DIR / "topics"  # 记忆主题目录
LOGS_DIR = WORKDIR / "logs"         # 日志目录

# 性能和行为参数
TOKEN_THRESHOLD = 100000    # 触发自动压缩的 token 阈值

# 有效的消息类型集合，用于团队通信
VALID_MSG_TYPES = {"message", "broadcast", "shutdown_request",
                   "shutdown_response", "plan_approval_response"}


def get_llm():
    """获取 LLM 实例"""
    # 支持本地模型，通过 OPENAI_API_BASE 设置本地 API 地址
    openai_api_base = os.getenv("OPENAI_API_BASE", "http://localhost:11434/v1")  # 默认 Ollama 地址
    openai_api_key = os.getenv("OPENAI_API_KEY", "ollama")  # 本地模型通常不需要真实 API key
    
    return ChatOpenAI(
        model=MODEL,
        openai_api_base=openai_api_base,
        openai_api_key=openai_api_key,
        max_tokens=8000,
        temperature=0.0  # 降低温度以获得更稳定的输出
    )


# 导入各个模块
from .base_tools import run_bash, run_read, run_write, run_edit
from .todo_manager import TodoManager
from .subagent import run_subagent
from .skill_loader import SkillLoader
from .compression import estimate_tokens, microcompact, auto_compact
from .task_manager import TaskManager
from .background_manager import BackgroundManager
from .message_bus import MessageBus
from .teammate_manager import TeammateManager
from .memory_system import MemorySystem
from .autodream import AutoDream
from .security_pipeline import SecurityPipeline


# 全局实例化所有核心组件
TODO = TodoManager()
SKILLS = SkillLoader(SKILLS_DIR)
TASK_MGR = TaskManager(TASKS_DIR)
BG = BackgroundManager(WORKDIR)
BUS = MessageBus(INBOX_DIR)
SECURITY_PIPELINE = SecurityPipeline()
MEMORY_SYS = MemorySystem(MEMORY_DIR, TOPICS_DIR)
AUTO_DREAM = AutoDream(MEMORY_SYS, TRANSCRIPT_DIR, LOGS_DIR)
TEAM = TeammateManager(BUS, TASK_MGR, TEAM_DIR, WORKDIR)


# 主 Agent 的系统提示词
SYSTEM_PROMPT = f"""你是一个在 {WORKDIR} 目录下的编码 Agent。使用工具解决任务。
对于多步骤工作，优先使用 task_create/task_update/task_list。对于简短的检查清单，使用 TodoWrite。
使用 task 进行子 Agent 委派。使用 load_skill 加载专业知识。
可用技能: {SKILLS.descriptions()}

【重要】记忆系统使用指南（请主动使用！）：
- MEMORY.md 是你的永久索引，每次会话自动加载（限制200行/25KB）。
- **主动保存**: 遇到重要的项目信息、用户偏好或学到的知识时，立即使用 save_memory 工具将其分类保存。
- **主动搜索**: 当不确定某事或需要回顾历史决策时，使用 search_memory 工具查询相关对话记录。
- **按需加载**: 对于复杂的主题，先用 load_memory 加载详细知识再进行操作。
- **验证记忆**: 记忆是提示不是真理，使用前请通过工具（如 read_file）验证信息是否仍然正确。
- **四种记忆类型**: user（身份上下文）、feedback（行为偏好）、project（项目信息）、reference（资源位置）。
"""


# === 工具函数定义 ===
def todo_write_tool(items: list) -> str:
    """更新任务跟踪列表"""
    return TODO.update(items)

def task_tool(prompt: str, agent_type: str = "Explore") -> str:
    """启动子 Agent 进行隔离的探索或工作"""
    return run_subagent(prompt, agent_type, WORKDIR, get_llm)

def load_skill_tool(name: str) -> str:
    """按名称加载专业知识"""
    return SKILLS.load(name)

def compress_tool() -> str:
    """手动压缩对话上下文"""
    return "正在压缩..."

def background_run_tool(command: str, timeout: int = 120) -> str:
    """在后台线程中运行命令"""
    return BG.run(command, timeout)

def check_background_tool(task_id: str = None) -> str:
    """检查后台任务状态"""
    return BG.check(task_id)

def task_create_tool(subject: str, description: str = "") -> str:
    """创建持久化的文件任务"""
    return TASK_MGR.create(subject, description)

def task_get_tool(task_id: int) -> str:
    """按 ID 获取任务详情"""
    return TASK_MGR.get(task_id)

def task_update_tool(task_id: int, status: str = None,
                    add_blocked_by: list = None, remove_blocked_by: list = None) -> str:
    """更新任务状态或依赖关系"""
    return TASK_MGR.update(task_id, status, add_blocked_by, remove_blocked_by)

def task_list_tool() -> str:
    """列出所有任务"""
    return TASK_MGR.list_all()

def spawn_teammate_tool(name: str, role: str, prompt: str) -> str:
    """启动持久化的自主队友"""
    return TEAM.spawn(name, role, prompt)

def list_teammates_tool() -> str:
    """列出所有队友"""
    return TEAM.list_all()

def send_message_tool(to: str, content: str, msg_type: str = "message") -> str:
    """向队友发送消息"""
    if msg_type not in VALID_MSG_TYPES:
        return f"错误：无效的消息类型 '{msg_type}'。有效类型: {VALID_MSG_TYPES}"
    return BUS.send("lead", to, content, msg_type)

def read_inbox_tool() -> str:
    """读取并清空主 Agent 的收件箱"""
    return json.dumps(BUS.read_inbox("lead"), indent=2)

def broadcast_tool(content: str) -> str:
    """向所有队友发送消息"""
    return BUS.broadcast("lead", content, TEAM.member_names())

def shutdown_request_tool(teammate: str) -> str:
    """请求队友关闭"""
    req_id = str(uuid.uuid4())[:8]
    shutdown_requests[req_id] = {"target": teammate, "status": "pending"}
    BUS.send("lead", teammate, "请关闭。", "shutdown_request", {"request_id": req_id})
    return f"已向 '{teammate}' 发送关闭请求 {req_id}"

def shutdown_response_tool(request_id: str) -> str:
    """查询关闭请求的状态"""
    return json.dumps(shutdown_requests.get(request_id, {"error": "未找到请求"}), ensure_ascii=False)

def plan_approval_response_tool(request_id: str) -> str:
    """查询计划审批的状态"""
    return json.dumps(plan_requests.get(request_id, {"error": "未找到请求"}), ensure_ascii=False)

def plan_approval_tool(request_id: str, approve: bool, feedback: str = "") -> str:
    """批准或拒绝队友的计划"""
    req = plan_requests.get(request_id)
    if not req: return f"错误：未知的计划请求 ID '{request_id}'"
    req["status"] = "approved" if approve else "rejected"
    BUS.send("lead", req["from"], feedback, "plan_approval_response",
             {"request_id": request_id, "approve": approve, "feedback": feedback})
    return f"计划已{req['status']}，针对 '{req['from']}'"

def idle_tool() -> str:
    """进入空闲状态"""
    return "主 Agent 不会进入空闲状态。"

def claim_task_tool(task_id: int) -> str:
    """从任务板认领任务"""
    return TASK_MGR.claim(task_id, "lead")

def save_memory_tool(title: str, content: str, memory_type: str) -> str:
    """保存记忆主题到持久化存储"""
    return MEMORY_SYS.save_topic(title, content, memory_type)

def load_memory_tool(filename: str) -> str:
    """加载指定的记忆主题文件"""
    return MEMORY_SYS.load_topic(filename)

def list_memories_tool() -> str:
    """列出所有可用的记忆主题"""
    return MEMORY_SYS.list_topics()

def search_memory_tool(query: str) -> str:
    """搜索历史对话记录中的相关内容"""
    return MEMORY_SYS.search_transcripts(query, TRANSCRIPT_DIR)


# 全局存储关闭请求和计划审批的状态
shutdown_requests = {}
plan_requests = {}


# === LangChain 工具定义 ===
TOOLS = [
    StructuredTool.from_function(
        func=lambda cmd: run_bash(cmd, WORKDIR, SECURITY_PIPELINE),
        name="bash",
        description="运行 shell 命令。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=lambda path, limit=None: run_read(path, limit, WORKDIR),
        name="read_file",
        description="读取文件内容。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=lambda path, content: run_write(path, content, WORKDIR),
        name="write_file",
        description="将内容写入文件。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=lambda path, old_text, new_text: run_edit(path, old_text, new_text, WORKDIR),
        name="edit_file",
        description="在文件中替换指定文本。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=todo_write_tool,
        name="TodoWrite",
        description="更新任务跟踪列表。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=task_tool,
        name="task",
        description="启动子 Agent 进行隔离的探索或工作。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=load_skill_tool,
        name="load_skill",
        description="按名称加载专业知识。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=compress_tool,
        name="compress",
        description="手动压缩对话上下文。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=background_run_tool,
        name="background_run",
        description="在后台线程中运行命令。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=check_background_tool,
        name="check_background",
        description="检查后台任务状态。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=task_create_tool,
        name="task_create",
        description="创建持久化的文件任务。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=task_get_tool,
        name="task_get",
        description="按 ID 获取任务详情。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=task_update_tool,
        name="task_update",
        description="更新任务状态或依赖关系。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=task_list_tool,
        name="task_list",
        description="列出所有任务。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=spawn_teammate_tool,
        name="spawn_teammate",
        description="启动持久化的自主队友。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=list_teammates_tool,
        name="list_teammates",
        description="列出所有队友。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=send_message_tool,
        name="send_message",
        description="向队友发送消息。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=read_inbox_tool,
        name="read_inbox",
        description="读取并清空主 Agent 的收件箱。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=broadcast_tool,
        name="broadcast",
        description="向所有队友发送消息。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=shutdown_request_tool,
        name="shutdown_request",
        description="请求队友关闭。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=shutdown_response_tool,
        name="shutdown_response",
        description="查询关闭请求的状态。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=plan_approval_tool,
        name="plan_approval",
        description="批准或拒绝队友的计划。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=plan_approval_response_tool,
        name="plan_approval_response",
        description="查询计划审批的状态。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=idle_tool,
        name="idle",
        description="进入空闲状态。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=claim_task_tool,
        name="claim_task",
        description="从任务板认领任务。",
        args_schema=None
    ),
    # 记忆系统工具
    StructuredTool.from_function(
        func=save_memory_tool,
        name="save_memory",
        description="保存记忆主题到持久化存储。参数: title (主题标题), content (主题内容), memory_type (user|feedback|project|reference)。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=load_memory_tool,
        name="load_memory",
        description="加载指定的记忆主题文件。参数: filename (主题文件名)。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=list_memories_tool,
        name="list_memories",
        description="列出所有可用的记忆主题。",
        args_schema=None
    ),
    StructuredTool.from_function(
        func=search_memory_tool,
        name="search_memory",
        description="搜索历史对话记录中的相关内容。参数: query (搜索关键词)。",
        args_schema=None
    ),
]


def agent_loop(messages: list):
    """主 Agent 循环 - 完整的 Agent 执行引擎（LangChain 版本）"""
    rounds_without_todo = 0
    
    # s01: 加载 MEMORY.md 入口文件（每次会话启动时自动加载）
    memory_content = MEMORY_SYS.load_entrypoint()
    
    # 创建绑定工具的 Agent
    llm = get_llm()
    agent = llm.bind_tools(TOOLS)
    
    round_count = 0
    last_activity_time = time.time()
    while True:
        round_count += 1
        
        # 检查是否应该触发Auto Dream（空闲时）
        current_time = time.time()
        if current_time - last_activity_time > 30:  # 空闲30秒后检查
            # 在后台线程中运行Auto Dream，避免阻塞主循环
            def run_dream():
                result = AUTO_DREAM.run_consolidation(get_llm)
                if "完成" in result:
                    print(f"\n[Auto Dream] {result}")
            
            threading.Thread(target=run_dream, daemon=True).start()
            last_activity_time = current_time  # 重置计时器避免重复触发
        
        # s06: 执行微压缩，清理旧的工具结果
        microcompact(messages)
        # s06: 如果上下文超过阈值，执行自动压缩
        if estimate_tokens(messages) > TOKEN_THRESHOLD:
            print("[自动压缩已触发]")
            messages[:] = auto_compact(messages, TRANSCRIPT_DIR, llm)
        
        # s08: 清空后台任务通知队列，并注入结果到消息历史
        notifs = BG.drain()
        if notifs:
            txt = "\n".join(f"[bg:{n['task_id']}] {n['status']}: {n['result']}" for n in notifs)
            messages.append(HumanMessage(content=f"<background-results>\n{txt}\n</background-results>"))
        
        # s10: 检查主 Agent 的收件箱，并注入新消息
        inbox = BUS.read_inbox("lead")
        if inbox:
            # 自动处理协议消息
            for msg in inbox:
                msg_type = msg.get("type")
                extra = msg.get("extra", {})
                request_id = extra.get("request_id") if isinstance(extra, dict) else None
                
                if msg_type == "shutdown_response" and request_id:
                    # 处理关闭响应：更新 shutdown_requests 状态
                    if request_id in shutdown_requests:
                        status = "approved" if extra.get("approve") else "rejected"
                        shutdown_requests[request_id]["status"] = status
                        if "feedback" in extra:
                            shutdown_requests[request_id]["feedback"] = extra["feedback"]
                
                elif msg_type == "plan_approval_response" and request_id:
                    # 处理计划审批响应：更新 plan_requests 状态  
                    if request_id in plan_requests:
                        status = "approved" if extra.get("approve") else "rejected"
                        plan_requests[request_id]["status"] = status
                        if "feedback" in extra:
                            plan_requests[request_id]["feedback"] = extra["feedback"]
            
            messages.append(HumanMessage(content=f"<inbox>{json.dumps(inbox, indent=2)}</inbox>"))
        
        # === 修复: 将 memory_content 注入系统提示词 ===
        current_system_prompt = SYSTEM_PROMPT
        if memory_content:
            current_system_prompt += f"\n\n<current_memory_index>\n{memory_content}\n</current_memory_index>"
        full_messages = [SystemMessage(content=current_system_prompt)] + messages
        # === 修复结束 ===
        
        # LLM 调用：使用当前消息历史和系统提示词调用模型
        response = agent.invoke(full_messages)
        messages.append(AIMessage(content=response.content, tool_calls=getattr(response, 'tool_calls', [])))
        
        # 如果模型没有调用工具，说明任务已完成
        if not getattr(response, 'tool_calls', []):
            return
        
        # 工具执行阶段：处理所有工具调用
        tool_results = []
        used_todo = False
        manual_compress = False
        
        for tool_call in getattr(response, 'tool_calls', []):
            tool_name = tool_call["name"]
            tool_args = tool_call["args"]
            
            if tool_name == "compress":
                manual_compress = True
            
            # 查找对应的工具函数
            tool_func = None
            for tool in TOOLS:
                if tool.name == tool_name:
                    tool_func = tool.func
                    break
            
            try:
                if tool_func:
                    output = tool_func(**tool_args)
                else:
                    output = f"未知工具: {tool_name}"
            except Exception as e:
                output = f"错误: {e}"
            
            print(f"> {tool_name}:")
            print(str(output)[:200])
            tool_results.append(ToolMessage(content=str(output), tool_call_id=tool_call["id"]))
            
            if tool_name == "TodoWrite":
                used_todo = True
        
        # s03: Todo 提醒机制 - 如果有未完成的 todo 且连续 3 轮未更新，则注入提醒
        rounds_without_todo = 0 if used_todo else rounds_without_todo + 1
        if TODO.has_open_items() and rounds_without_todo >= 3:
            tool_results.append(HumanMessage(content="<reminder>请更新你的待办事项。</reminder>"))
        
        messages.extend(tool_results)
        
        # s06: 如果用户请求了手动压缩，则立即执行
        if manual_compress:
            print("[手动压缩]")
            messages[:] = auto_compact(messages, TRANSCRIPT_DIR, llm)
            return


# === REPL 入口点 ===
def main():
    """主程序入口 - 交互式 REPL 环境"""
    history = []
    while True:
        try:
            query = input("\033[36mharness >> \033[0m")
        except (EOFError, KeyboardInterrupt):
            break
        if query.strip().lower() in ("q", "exit", ""):
            break
        
        # 处理特殊 REPL 命令
        if query.strip() == "/compact":
            if history:
                print("[通过 /compact 进行手动压缩]")
                llm = get_llm()
                history[:] = auto_compact(history, TRANSCRIPT_DIR, llm)
            continue
        if query.strip() == "/tasks":
            print(TASK_MGR.list_all())
            continue
        if query.strip() == "/team":
            print(TEAM.list_all())
            continue
        if query.strip() == "/inbox":
            print(json.dumps(BUS.read_inbox("lead"), indent=2))
            continue
        
        # 将用户输入添加到消息历史并执行 Agent 循环
        history.append(HumanMessage(content=query))
        agent_loop(history)
        
        # 输出最终结果
        if history and hasattr(history[-1], 'content'):
            response_content = history[-1].content
            if isinstance(response_content, str):
                print(response_content)
            elif isinstance(response_content, list):
                for block in response_content:
                    if hasattr(block, "text"):
                        print(block.text)
        print()


if __name__ == "__main__":
    main()