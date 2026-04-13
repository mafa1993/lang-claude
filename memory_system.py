#!/usr/bin/env python3
"""记忆系统模块 - 实现三层记忆架构"""

import json
import re
import time
from pathlib import Path
from typing import List, Dict, Any


class MemorySystem:
    """三层记忆系统 - 实现 Claude Code 的记忆架构
    
    遵循硬性限制和写入纪律：
    - MEMORY.md 入口文件限制为 200 行或 25KB（以先达到者为准）
    - 写入纪律：先写主题文件，再更新索引
    - 验证机制：加载时验证内容完整性
    """
    
    def __init__(self, memory_dir: Path, topics_dir: Path):
        """初始化记忆系统
        
        Args:
            memory_dir (Path): 记忆根目录
            topics_dir (Path): 主题文件目录
        """
        self.memory_dir = memory_dir
        self.topics_dir = topics_dir
        self.entrypoint_path = memory_dir / "MEMORY.md"
        self.memory_dir.mkdir(exist_ok=True)
        self.topics_dir.mkdir(exist_ok=True)
        
        # 硬性限制常量
        self.MAX_ENTRYPOINT_LINES = 200
        self.MAX_ENTRYPOINT_BYTES = 25_000

    def load_entrypoint(self) -> str:
        """加载 MEMORY.md 入口文件
        
        应用双重截断限制（行数和字节数），确保不超过硬性限制。
        
        Returns:
            str: 截断后的入口文件内容，如果文件不存在返回空字符串
        """
        if not self.entrypoint_path.exists():
            return ""
        
        content = self.entrypoint_path.read_text()
        return self._truncate_entrypoint_content(content)

    def _truncate_entrypoint_content(self, content: str) -> str:
        """截断入口文件内容以满足硬性限制
        
        先按行数限制截断
        再按字节数限制截断，确保不超过任一限制。
        
        Args:
            content (str): 原始内容
            
        Returns:
            str: 截断后的内容
        """
        lines = content.splitlines(keepends=True)
        
        # 先按行数限制截断
        if len(lines) > self.MAX_ENTRYPOINT_LINES:
            lines = lines[:self.MAX_ENTRYPOINT_LINES]
            content = "".join(lines)
        
        # 再按字节数限制截断
        if len(content.encode('utf-8')) > self.MAX_ENTRYPOINT_BYTES:
            # 逐步减少直到满足字节限制
            while len(content.encode('utf-8')) > self.MAX_ENTRYPOINT_BYTES and content:
                # 移除最后一行
                lines = lines[:-1]
                content = "".join(lines)
                # 如果只剩一行且仍超限，则截断该行
                if len(lines) == 1 and len(content.encode('utf-8')) > self.MAX_ENTRYPOINT_BYTES:
                    # 按字符逐步截断
                    content_bytes = content.encode('utf-8')
                    truncated_bytes = content_bytes[:self.MAX_ENTRYPOINT_BYTES]
                    content = truncated_bytes.decode('utf-8', errors='ignore')
                    break
        
        return content

    def save_topic(self, title: str, content: str, memory_type: str) -> str:
        """保存记忆主题到持久化存储
        
        遵循写入纪律：先写主题文件，再更新 MEMORY.md 索引。
        支持四种记忆类型：user、feedback、project、reference。
        
        Args:
            title (str): 主题标题
            content (str): 主题内容
            memory_type (str): 记忆类型 (user|feedback|project|reference)
            
        Returns:
            str: 操作结果信息
        """
        valid_types = {"user", "feedback", "project", "reference"}
        if memory_type not in valid_types:
            return f"错误：无效的记忆类型 '{memory_type}'。有效类型: {', '.join(valid_types)}"
        
        # 生成安全的文件名
        safe_title = re.sub(r'[^\w\-_\. ]', '_', title)[:100].strip()
        filename = f"{memory_type}_{safe_title}.md"
        topic_path = self.topics_dir / filename
        
        # 1. 先写入主题文件
        try:
            topic_path.write_text(content)
        except Exception as e:
            return f"错误：无法写入主题文件 - {e}"
        
        # 2. 更新 MEMORY.md 索引（先读取现有内容）
        index_lines = []
        if self.entrypoint_path.exists():
            try:
                index_lines = self.entrypoint_path.read_text().splitlines()
            except Exception:
                pass  # 如果读取失败，从空列表开始
        
        # 添加新的索引条目
        index_entry = f"- [{memory_type.upper()}] {title} -> {filename}"
        index_lines.append(index_entry)
        
        # 应用截断限制并写回
        truncated_index = self._truncate_entrypoint_content("\n".join(index_lines))
        try:
            self.entrypoint_path.write_text(truncated_index)
            return f"已保存记忆主题 '{title}' (类型: {memory_type}) 到 {filename}"
        except Exception as e:
            # 如果索引更新失败，删除刚创建的主题文件
            try:
                topic_path.unlink(missing_ok=True)
            except:
                pass
            return f"错误：无法更新索引 - {e}"

    def load_topic(self, filename: str) -> str:
        """加载指定的记忆主题文件
        
        Args:
            filename (str): 主题文件名
            
        Returns:
            str: 文件内容或错误信息
        """
        # 验证文件名安全性
        if not re.match(r'^[\w\-_\.]+\.md$', filename):
            return "错误：无效的文件名格式"
        
        topic_path = self.topics_dir / filename
        if not topic_path.exists():
            return f"错误：主题文件 '{filename}' 不存在"
        
        try:
            return topic_path.read_text()
        except Exception as e:
            return f"错误：无法读取文件 - {e}"

    def list_topics(self) -> str:
        """列出所有可用的记忆主题
        
        Returns:
            str: 格式化的主题列表
        """
        topics = []
        for f in sorted(self.topics_dir.glob("*.md")):
            topics.append(f.name)
        
        if not topics:
            return "无记忆主题。"
        
        return "\n".join(f"- {t}" for t in topics)

    def search_transcripts(self, query: str, transcript_dir: Path) -> str:
        """搜索历史对话记录
        
        在转录文件中搜索相关内容，只返回摘要而非完整对话。
        
        Args:
            query (str): 搜索关键词
            transcript_dir (Path): 转录目录路径
            
        Returns:
            str: 搜索结果摘要
        """
        if not transcript_dir.exists():
            return "无历史对话记录。"
        
        matches = []
        query_lower = query.lower()
        
        for transcript_file in sorted(transcript_dir.glob("transcript_*.jsonl")):
            try:
                lines = transcript_file.read_text().splitlines()
                for line in lines:
                    if query_lower in line.lower():
                        # 只提取内容部分用于摘要
                        try:
                            msg = json.loads(line)
                            content = msg.get("content", "")
                            if content and len(content) > 50:
                                # 创建简短摘要
                                preview = content[:100] + "..." if len(content) > 100 else content
                                matches.append(f"[{transcript_file.name}] {preview}")
                        except:
                            continue
            except Exception:
                continue
        
        if not matches:
            return f"未在历史对话中找到与 '{query}' 相关的内容。"
        
        # 限制返回结果数量
        result = "\n".join(matches[:5])
        if len(matches) > 5:
            result += f"\n... 还有 {len(matches) - 5} 个匹配项"
        
        return result