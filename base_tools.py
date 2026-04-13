#!/usr/bin/env python3
"""基础工具模块 - 包含安全路径处理、命令执行、文件操作等基础功能"""

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Optional

from dotenv import load_dotenv

# 加载环境变量配置
load_dotenv(override=True)

# 调试模式开关 - 可以通过环境变量 DEBUG_MODE=true 来启用
DEBUG_MODE = os.getenv("DEBUG_MODE", "false").lower() == "true"

# 基础配置
WORKDIR = Path.cwd()  # 当前工作目录


def safe_path(p: str) -> Path:
    """安全路径处理函数
    
    确保提供的路径不会超出工作目录范围，防止路径遍历攻击。
    将相对路径转换为绝对路径，并验证其是否在工作目录内。
    
    Args:
        p (str): 输入的路径字符串
        
    Returns:
        Path: 安全的绝对路径对象
        
    Raises:
        ValueError: 当路径超出工作目录范围时抛出异常
    """
    path = (WORKDIR / p).resolve()
    if not path.is_relative_to(WORKDIR):
        raise ValueError(f"路径超出工作区范围: {p}")
    return path


def run_bash(command: str, workdir: Path = None, security_pipeline=None) -> str:
    """执行 bash 命令
    
    在安全的环境中执行 shell 命令，包含四层安全管线检查。
    
    Args:
        command (str): 要执行的 shell 命令
        workdir (Path): 工作目录，默认为当前工作目录
        security_pipeline: 安全管线实例
        
    Returns:
        str: 命令执行结果或错误信息
    """
    if workdir is None:
        workdir = WORKDIR
        
    # 执行四层安全检查（如果提供了安全管线）
    if security_pipeline:
        security_check = security_pipeline.check_command(command)
        if not security_check['allowed']:
            return f"安全拒绝 ({security_check['layer']}层): {security_check['reason']}"
        
        # 重置断路器连续计数
        security_pipeline.reset_circuit_breaker()
    
    # 危险命令黑名单（额外保护层）
    dangerous = ["rm -rf /", "sudo", "shutdown", "reboot", "> /dev/"]
    if any(d in command for d in dangerous):
        return "错误：危险命令已被阻止"
    try:
        # 执行命令，设置 120 秒超时，捕获标准输出和错误输出
        r = subprocess.run(command, shell=True, cwd=workdir,
                           capture_output=True, text=True, timeout=120)
        out = (r.stdout + r.stderr).strip()
        return out[:50000] if out else "(无输出)"
    except subprocess.TimeoutExpired:
        return "错误：超时 (120秒)"


def run_read(path: str, limit: int = None, workdir: Path = None) -> str:
    """读取文件内容
    
    安全地读取文件内容，支持行数限制以避免大文件问题。
    
    Args:
        path (str): 文件路径
        limit (int, optional): 最大读取行数
        workdir (Path): 工作目录，默认为当前工作目录
        
    Returns:
        str: 文件内容或错误信息
    """
    if workdir is None:
        workdir = WORKDIR
        
    try:
        lines = safe_path(path).read_text().splitlines()
        if limit and limit < len(lines):
            lines = lines[:limit] + [f"... (还有 {len(lines) - limit} 行)"]
        return "\n".join(lines)[:50000]
    except Exception as e:
        return f"错误：{e}"


def run_write(path: str, content: str, workdir: Path = None) -> str:
    """写入文件内容
    
    安全地将内容写入文件，自动创建父目录。
    
    Args:
        path (str): 目标文件路径
        content (str): 要写入的内容
        workdir (Path): 工作目录，默认为当前工作目录
        
    Returns:
        str: 操作结果信息
    """
    if workdir is None:
        workdir = WORKDIR
        
    try:
        fp = safe_path(path)
        fp.parent.mkdir(parents=True, exist_ok=True)  # 自动创建父目录
        fp.write_text(content)
        return f"已向 {path} 写入 {len(content)} 字节"
    except Exception as e:
        return f"错误：{e}"


def run_edit(path: str, old_text: str, new_text: str, workdir: Path = None) -> str:
    """编辑文件内容
    
    在文件中精确替换指定文本，用于代码修改等场景。
    
    Args:
        path (str): 文件路径
        old_text (str): 要替换的原文本
        new_text (str): 替换后的新文本
        workdir (Path): 工作目录，默认为当前工作目录
        
    Returns:
        str: 操作结果信息
    """
    if workdir is None:
        workdir = WORKDIR
        
    try:
        fp = safe_path(path)
        c = fp.read_text()
        if old_text not in c:
            return f"错误：在 {path} 中未找到指定文本"
        fp.write_text(c.replace(old_text, new_text, 1))  # 只替换第一个匹配项
        return f"已编辑 {path}"
    except Exception as e:
        return f"错误：{e}"