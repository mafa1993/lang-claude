#!/usr/bin/env python3
"""安全管线模块 - 用于命令执行的安全检查"""

import re
from typing import Dict, Any


class SecurityPipeline:
    """安全管线 - 四层安全检查机制
    
    实现四层安全检查来防止危险命令执行：
    1. 命令黑名单检查
    2. 路径遍历检查  
    3. 系统命令检查
    4. 断路器机制（连续失败保护）
    """
    
    def __init__(self):
        # 第一层：危险命令黑名单
        self.dangerous_patterns = [
            r'rm\s+-rf\s+/',
            r':\(\)\s*\{\s*:\s*\|\s*:\s*\;\s*\}\s*;\s*:\s*\(\)',
            r'find\s+.*-delete',
            r'dd\s+if=/dev/zero',
            r'>\s*/dev/sda',
            r'sudo\s+rm',
            r'shutdown',
            r'reboot',
            r'poweroff',
            r'init\s+0',
            r'halt'
        ]
        
        # 第二层：路径遍历模式
        self.path_traversal_patterns = [
            r'\.\./',
            r'\.\.\\\\',
            r'%2e%2e',
            r'\.\.%2f',
            r'\.\.%5c'
        ]
        
        # 第三层：系统关键命令
        self.system_commands = [
            'chmod', 'chown', 'passwd', 'useradd', 'userdel', 
            'groupadd', 'groupdel', 'mount', 'umount', 'mkfs'
        ]
        
        # 第四层：断路器机制
        self.consecutive_failures = 0
        self.max_consecutive_failures = 3
        
    def check_command(self, command: str) -> Dict[str, Any]:
        """执行四层安全检查
        
        Args:
            command (str): 要检查的命令
            
        Returns:
            Dict[str, Any]: 检查结果，包含 allowed、layer、reason 字段
        """
        # 第四层：断路器检查
        if self.consecutive_failures >= self.max_consecutive_failures:
            return {
                'allowed': False,
                'layer': 'circuit_breaker',
                'reason': f'断路器触发：连续 {self.max_consecutive_failures} 次安全拒绝'
            }
        
        # 第一层：危险命令黑名单检查
        for pattern in self.dangerous_patterns:
            if re.search(pattern, command, re.IGNORECASE):
                self.consecutive_failures += 1
                return {
                    'allowed': False,
                    'layer': 'blacklist',
                    'reason': f'匹配危险模式: {pattern}'
                }
        
        # 第二层：路径遍历检查
        for pattern in self.path_traversal_patterns:
            if re.search(pattern, command, re.IGNORECASE):
                self.consecutive_failures += 1
                return {
                    'allowed': False,
                    'layer': 'path_traversal',
                    'reason': f'检测到路径遍历尝试: {pattern}'
                }
        
        # 第三层：系统关键命令检查
        cmd_parts = command.strip().split()
        if cmd_parts:
            base_cmd = cmd_parts[0].lower()
            if base_cmd in self.system_commands:
                self.consecutive_failures += 1
                return {
                    'allowed': False,
                    'layer': 'system_command',
                    'reason': f'禁止的系统命令: {base_cmd}'
                }
        
        # 所有检查通过
        self.consecutive_failures = 0
        return {
            'allowed': True,
            'layer': 'all_passed',
            'reason': '所有安全检查通过'
        }
    
    def reset_circuit_breaker(self):
        """重置断路器连续计数"""
        self.consecutive_failures = 0