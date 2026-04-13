#!/usr/bin/env python3
"""Auto Dream模块 - 用于自动记忆整理和知识提炼"""

import json
import time
from pathlib import Path
from typing import List, Dict, Any

from langchain_core.messages import HumanMessage


class AutoDream:
    """Auto Dream - 自动记忆整理和知识提炼系统
    
    实现三道门控策略的记忆整理机制：
    1. 第一道门：基础过滤（移除重复、无关内容）
    2. 第二道门：主题聚类（相似内容分组）
    3. 第三道门：知识提炼（生成高质量摘要）
    
    在空闲时自动运行，提升记忆质量和可用性。
    """
    
    def __init__(self, memory_sys, transcript_dir: Path, logs_dir: Path):
        """初始化 Auto Dream 系统
        
        Args:
            memory_sys: 记忆系统实例
            transcript_dir (Path): 对话记录目录
            logs_dir (Path): 日志目录
        """
        self.memory_sys = memory_sys
        self.transcript_dir = transcript_dir
        self.logs_dir = logs_dir
        self.logs_dir.mkdir(exist_ok=True)
        
    def run_consolidation(self, get_llm_func=None) -> str:
        """执行记忆整理流程
        
        Returns:
            str: 整理结果摘要
        """
        try:
            # 检查是否有足够的对话记录进行整理
            if not self.transcript_dir.exists() or not list(self.transcript_dir.glob("transcript_*.jsonl")):
                return "无对话记录可整理"
            
            # 获取最近的对话记录用于整理
            recent_transcripts = sorted(self.transcript_dir.glob("transcript_*.jsonl"), reverse=True)[:5]
            all_content = []
            
            for transcript in recent_transcripts:
                try:
                    lines = transcript.read_text().splitlines()
                    for line in lines:
                        try:
                            msg = json.loads(line)
                            content = msg.get("content", "")
                            if content and isinstance(content, str) and len(content.strip()) > 20:
                                all_content.append(content.strip())
                        except:
                            continue
                except Exception:
                    continue
            
            if not all_content:
                return "无有效内容可整理"
            
            # 第一道门：基础过滤
            filtered_content = self._gate_one_filter(all_content)
            if not filtered_content:
                return "过滤后无有效内容"
            
            # 第二道门：主题聚类
            clustered_content = self._gate_two_cluster(filtered_content)
            
            # 第三道门：知识提炼
            consolidated_knowledge = self._gate_three_consolidate(clustered_content, get_llm_func)
            
            if consolidated_knowledge:
                # 保存整理后的知识到记忆系统
                timestamp = time.strftime("%Y%m%d_%H%M%S")
                title = f"AutoDream_Consolidation_{timestamp}"
                result = self.memory_sys.save_topic(
                    title=title,
                    content=consolidated_knowledge,
                    memory_type="reference"
                )
                return f"记忆整理完成: {title}"
            else:
                return "知识提炼未产生有效内容"
                
        except Exception as e:
            return f"Auto Dream 执行失败: {str(e)}"
    
    def _gate_one_filter(self, contents: List[str]) -> List[str]:
        """第一道门：基础过滤
        
        移除重复、过短、无意义的内容
        
        Args:
            contents (List[str]): 原始内容列表
            
        Returns:
            List[str]: 过滤后的内容列表
        """
        filtered = []
        seen_hashes = set()
        
        for content in contents:
            # 移除过短内容
            if len(content) < 50:
                continue
                
            # 移除重复内容（使用哈希去重）
            content_hash = hash(content.lower().strip())
            if content_hash in seen_hashes:
                continue
            seen_hashes.add(content_hash)
            
            # 移除明显无意义的内容（如纯错误信息、工具调用结果等）
            if any(indicator in content.lower() for indicator in [
                "error:", "timeout", "unknown tool", "dangerous command",
                "已向", "已启动", "后台任务", "任务#", "已认领"
            ]):
                continue
                
            filtered.append(content)
            
        return filtered[:20]  # 限制数量避免处理过多
    
    def _gate_two_cluster(self, contents: List[str]) -> Dict[str, List[str]]:
        """第二道门：主题聚类
        
        将相似内容按主题分组
        
        Args:
            contents (List[str]): 过滤后的内容列表
            
        Returns:
            Dict[str, List[str]]: 按主题分组的内容字典
        """
        if len(contents) <= 1:
            return {"general": contents}
            
        # 使用简单的关键词聚类（实际应用中可使用更复杂的NLP方法）
        clusters = {}
        
        # 定义一些常见主题关键词
        topic_keywords = {
            "coding": ["code", "function", "class", "def", "import", "module", "api"],
            "debugging": ["error", "bug", "fix", "issue", "problem", "exception"],
            "planning": ["plan", "task", "todo", "step", "process", "workflow"],
            "file_operations": ["file", "read", "write", "edit", "path", "directory"],
            "team_collaboration": ["teammate", "message", "broadcast", "team", "collaborate"]
        }
        
        for content in contents:
            content_lower = content.lower()
            assigned = False
            
            for topic, keywords in topic_keywords.items():
                if any(keyword in content_lower for keyword in keywords):
                    if topic not in clusters:
                        clusters[topic] = []
                    clusters[topic].append(content)
                    assigned = True
                    break
            
            if not assigned:
                if "general" not in clusters:
                    clusters["general"] = []
                clusters["general"].append(content)
                
        return clusters
    
    def _gate_three_consolidate(self, clusters: Dict[str, List[str]], get_llm_func=None) -> str:
        """第三道门：知识提炼
        
        对每个主题组生成高质量摘要
        
        Args:
            clusters (Dict[str, List[str]]): 主题分组的内容字典
            get_llm_func: 获取LLM实例的函数
            
        Returns:
            str: 提炼后的知识摘要
        """
        if not clusters:
            return ""
            
        consolidated_parts = []
        
        if get_llm_func is None:
            from .main import get_llm
            get_llm_func = get_llm
            
        llm = get_llm_func()
        
        for topic, contents in clusters.items():
            if not contents:
                continue
                
            # 合并同一主题的内容
            combined_content = "\n\n".join(contents[-5:])  # 只取最近的5个
            
            # 使用LLM生成摘要
            try:
                prompt = f"请为以下关于'{topic}'主题的内容生成一个简洁、准确的知识摘要。保留关键信息，移除冗余细节：\n\n{combined_content[:8000]}"
                response = llm.invoke([HumanMessage(content=prompt)])
                summary = response.content if hasattr(response, 'content') else str(response)
                
                if summary and len(summary.strip()) > 20:
                    consolidated_parts.append(f"## {topic.title()} 主题\n\n{summary.strip()}")
            except Exception:
                # 如果LLM调用失败，使用简单合并
                simple_summary = f"## {topic.title()} 主题\n\n相关讨论内容：\n" + "\n".join(f"- {c[:100]}..." for c in contents[:3])
                consolidated_parts.append(simple_summary)
        
        if consolidated_parts:
            return "# Auto Dream 记忆整理结果\n\n" + "\n\n".join(consolidated_parts)
        else:
            return ""