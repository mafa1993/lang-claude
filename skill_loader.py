#!/usr/bin/env python3
"""技能加载器模块 - 用于按需加载领域专业知识"""

import re
from pathlib import Path
from typing import Dict, Any


class SkillLoader:
    """技能加载器 - 按需加载领域专业知识
    
    从 skills 目录中加载预定义的专业知识文件（SKILL.md）。
    支持 YAML frontmatter 元数据和 Markdown 内容格式。
    """
    
    def __init__(self, skills_dir: Path):
        """初始化技能加载器
        
        扫描指定目录下的所有 SKILL.md 文件，解析元数据和内容。
        
        Args:
            skills_dir (Path): 技能文件目录路径
        """
        self.skills = {}
        if skills_dir.exists():
            # 递归查找所有 SKILL.md 文件
            for f in sorted(skills_dir.rglob("SKILL.md")):
                text = f.read_text()
                # 支持 YAML frontmatter 格式：---\nmetadata\n---\ncontent
                match = re.match(r"^---\n(.*?)\n---\n(.*)", text, re.DOTALL)
                meta, body = {}, text
                if match:
                    # 解析元数据
                    for line in match.group(1).strip().splitlines():
                        if ":" in line:
                            k, v = line.split(":", 1)
                            meta[k.strip()] = v.strip()
                    body = match.group(2).strip()
                # 使用文件夹名或元数据中的 name 作为技能名称
                name = meta.get("name", f.parent.name)
                self.skills[name] = {"meta": meta, "body": body}

    def descriptions(self) -> str:
        """获取所有可用技能的描述列表
        
        Returns:
            str: 格式化的技能描述字符串，用于系统提示词
        """
        if not self.skills: return "(无可用技能)"
        return "\n".join(f"  - {n}: {s['meta'].get('description', '-')}" for n, s in self.skills.items())

    def load(self, name: str) -> str:
        """加载指定技能的内容
        
        将技能内容包装在 XML 标签中返回给 Agent。
        
        Args:
            name (str): 要加载的技能名称
            
        Returns:
            str: 包装后的技能内容或错误信息
        """
        s = self.skills.get(name)
        if not s: return f"错误：未知技能 '{name}'。可用技能: {', '.join(self.skills.keys())}"
        return f"<skill name=\"{name}\">\n{s['body']}\n</skill>"