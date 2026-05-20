"""
对话式教练记忆管理系统

实现功能：
1. 短期记忆：维护最近的对话历史
2. 长期记忆：用户偏好、薄弱点、成就的持久化存储
3. 记忆摘要：使用 LLM 压缩长对话为简洁摘要
4. 记忆检索：基于上下文的相关记忆召回
"""

import json
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from pathlib import Path
from langchain_core.messages import HumanMessage, AIMessage, BaseMessage
from langchain_core.language_models import BaseChatModel
from langchain_core.prompts import ChatPromptTemplate


class MemoryManager:
    """对话记忆管理器 - 管理短期和长期记忆"""

    def __init__(self, user_id: str = "default", llm: Optional[BaseChatModel] = None):
        self.user_id = user_id
        self.llm = llm

        # 文件路径
        self.memory_file = Path("data/sql_progress") / f"{user_id}_coach_memory.json"
        self.conversation_file = Path("data/sql_progress") / f"{user_id}_conversations.json"

        # 短期记忆：最近 N 轮对话
        self.short_term_memory: List[Dict] = []
        self.max_short_term = 20

        # 长期记忆：持久化的用户画像
        self.long_term_memory: Dict = self._load_long_term_memory()

        # 对话历史（用于摘要）
        self.raw_conversations: List[Dict] = self._load_conversations()

    def _load_long_term_memory(self) -> Dict:
        """加载长期记忆"""
        default_memory = {
            "user_profile": {
                "name": None,  # 用户昵称
                "learning_goal": None,  # 学习目标
                "preferred_difficulty": "medium",  # 偏好难度
                "preferred_persona": "patient_teacher",  # 偏好的导师性格
            },
            "weak_points": [],  # 薄弱知识点 [{"skill": "GROUP BY", "error_count": 5, "last_error": "..."}]
            "achievements": [],  # 成就列表
            "preferences": {
                "likes_challenges": False,  # 是否喜欢挑战
                "needs_encouragement": True,  # 是否需要鼓励
                "learning_style": "practice_first",  # learning_style: practice_first / theory_first
            },
            "milestones": {
                "first_question_date": None,
                "total_practice_days": 0,
                "last_active_date": None,
            },
            "summary": "",  # LLM 生成的用户学习摘要
            "updated_at": None,
        }

        if self.memory_file.exists():
            try:
                with open(self.memory_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    # 合并确保新字段存在
                    for key in default_memory:
                        if key not in data:
                            data[key] = default_memory[key]
                        elif isinstance(default_memory[key], dict):
                            for sub_key in default_memory[key]:
                                if sub_key not in data[key]:
                                    data[key][sub_key] = default_memory[key][sub_key]
                    return data
            except Exception as e:
                print(f"加载记忆失败：{e}")

        return default_memory

    def _load_conversations(self) -> List[Dict]:
        """加载原始对话历史"""
        if self.conversation_file.exists():
            try:
                with open(self.conversation_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except:
                pass
        return []

    def save_long_term_memory(self):
        """保存长期记忆"""
        self.long_term_memory["updated_at"] = datetime.now().isoformat()
        self.memory_file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.memory_file, "w", encoding="utf-8") as f:
            json.dump(self.long_term_memory, f, ensure_ascii=False, indent=2)

    def save_conversations(self):
        """保存对话历史"""
        self.conversation_file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.conversation_file, "w", encoding="utf-8") as f:
            json.dump(self.raw_conversations, f, ensure_ascii=False, indent=2)

    def add_conversation(self, user_message: str, assistant_message: str):
        """添加一轮对话"""
        timestamp = datetime.now().isoformat()

        # 添加到原始历史
        conversation_entry = {
            "timestamp": timestamp,
            "user": user_message,
            "assistant": assistant_message,
        }
        self.raw_conversations.append(conversation_entry)

        # 添加到短期记忆
        self.short_term_memory.append({
            "timestamp": timestamp,
            "type": "conversation",
            "user_message": user_message[:200],  # 只存前 200 字符
            "assistant_message": assistant_message[:200],
        })

        # 限制短期记忆大小
        if len(self.short_term_memory) > self.max_short_term:
            self.short_term_memory = self.short_term_memory[-self.max_short_term:]

        self.save_conversations()

    def update_weak_point(self, skill: str, is_error: bool = True):
        """更新薄弱点记录"""
        timestamp = datetime.now().isoformat()

        # 查找已存在的技能记录
        existing = None
        for wp in self.long_term_memory["weak_points"]:
            if wp["skill"] == skill:
                existing = wp
                break

        if is_error:
            if existing:
                existing["error_count"] += 1
                existing["last_error"] = timestamp
            else:
                self.long_term_memory["weak_points"].append({
                    "skill": skill,
                    "error_count": 1,
                    "last_error": timestamp,
                })
        else:
            # 答对了，减少错误计数
            if existing:
                existing["error_count"] = max(0, existing.get("error_count", 1) - 1)
                # 如果错误计数归零，移除该薄弱点
                if existing["error_count"] == 0:
                    self.long_term_memory["weak_points"].remove(existing)

        self.save_long_term_memory()

    def get_weak_points_summary(self) -> List[Dict]:
        """获取薄弱点摘要（按错误数排序）"""
        weak_points = sorted(
            self.long_term_memory["weak_points"],
            key=lambda x: x.get("error_count", 0),
            reverse=True
        )
        return weak_points[:5]  # 返回前 5 个最薄弱的

    def record_achievement(self, achievement_type: str, description: str, metadata: Dict = None):
        """记录成就"""
        achievement = {
            "type": achievement_type,
            "description": description,
            "metadata": metadata or {},
            "unlocked_at": datetime.now().isoformat(),
        }

        # 避免重复成就
        for a in self.long_term_memory["achievements"]:
            if a["type"] == achievement_type and a.get("id") == achievement.get("id"):
                return  # 已存在，不重复记录

        self.long_term_memory["achievements"].append(achievement)
        self.save_long_term_memory()

    def check_milestones(self):
        """检查并更新里程碑"""
        today = datetime.now().date().isoformat()

        # 更新最后活跃日期
        if self.long_term_memory["milestones"]["last_active_date"] != today:
            self.long_term_memory["milestones"]["last_active_date"] = today
            # 计算练习天数（简化版，实际应该用集合统计）
            self.long_term_memory["milestones"]["total_practice_days"] += 1

        # 检查首次答题
        if not self.long_term_memory["milestones"]["first_question_date"]:
            self.long_term_memory["milestones"]["first_question_date"] = today
            self.record_achievement(
                "first_step",
                "踏上 SQL 学习之旅！",
                {"day": 1}
            )

        self.save_long_term_memory()

    def set_user_preference(self, key: str, value: any):
        """设置用户偏好"""
        parts = key.split(".", 1)
        if len(parts) == 2 and parts[0] in self.long_term_memory:
            self.long_term_memory[parts[0]][parts[1]] = value
            self.save_long_term_memory()
        elif key in self.long_term_memory["user_profile"]:
            self.long_term_memory["user_profile"][key] = value
            self.save_long_term_memory()

    def generate_summary(self) -> str:
        """使用 LLM 生成用户学习摘要"""
        if not self.llm:
            return self.long_term_memory.get("summary", "")

        weak_points = self.get_weak_points_summary()
        achievements = self.long_term_memory["achievements"][-5:]  # 最近 5 个成就

        # 准备上下文
        context = {
            "profile": self.long_term_memory["user_profile"],
            "weak_points": weak_points,
            "recent_achievements": achievements,
            "milestones": self.long_term_memory["milestones"],
        }

        prompt = ChatPromptTemplate.from_template("""
你是一位 SQL 学习教练。请根据以下信息，用温暖鼓励的语气写一段简短的学习摘要（150 字以内）。

用户信息：
- 昵称：{name}
- 学习目标：{goal}
- 偏好难度：{difficulty}

薄弱环节（如有）：
{weak_points}

最近成就：
{achievements}

学习历程：
- 开始日期：{first_day}
- 累计练习天数：{days}

请用第二人称（"你"）来写，既要指出需要改进的地方，也要给予鼓励和肯定。
""")

        messages = [
            ("context", json.dumps(context, ensure_ascii=False)),
            ("name", context["profile"].get("name") or "同学"),
            ("goal", context["profile"].get("learning_goal") or "掌握 SQL"),
            ("difficulty", context["profile"].get("preferred_difficulty", "medium")),
            ("weak_points", "\n".join([f"- {wp['skill']}: {wp['error_count']}次错误" for wp in weak_points]) or "暂无明显薄弱点"),
            ("achievements", "\n".join([a['description'] for a in achievements]) or "还在积累中"),
            ("first_day", context["milestones"].get("first_question_date") or "最近"),
            ("days", context["milestones"].get("total_practice_days", 0)),
        ]

        try:
            response = self.llm.invoke(prompt.format_messages(**{
                "name": context["profile"].get("name") or "同学",
                "goal": context["profile"].get("learning_goal") or "掌握 SQL",
                "difficulty": context["profile"].get("preferred_difficulty", "medium"),
                "weak_points": "\n".join([f"- {wp['skill']}: {wp['error_count']}次错误" for wp in weak_points]) or "暂无明显薄弱点",
                "achievements": "\n".join([a['description'] for a in achievements]) or "还在积累中",
                "first_day": context["milestones"].get("first_question_date") or "最近",
                "days": context["milestones"].get("total_practice_days", 0),
            }))

            summary = response.content if hasattr(response, 'content') else str(response)
            self.long_term_memory["summary"] = summary
            self.save_long_term_memory()
            return summary
        except Exception as e:
            print(f"生成摘要失败：{e}")
            return self.long_term_memory.get("summary", "")

    def get_context_for_conversation(self) -> str:
        """获取对话上下文（供 Agent 使用）"""
        context_parts = []

        # 用户画像
        profile = self.long_term_memory["user_profile"]
        if profile.get("name"):
            context_parts.append(f"用户昵称是：{profile['name']}")
        if profile.get("learning_goal"):
            context_parts.append(f"学习目标：{profile['learning_goal']}")

        # 薄弱点提醒
        weak_points = self.get_weak_points_summary()
        if weak_points:
            weak_str = ", ".join([f"{wp['skill']}({wp['error_count']}次错)" for wp in weak_points[:3]])
            context_parts.append(f"需要注意的薄弱点：{weak_str}")

        # 偏好
        prefs = self.long_term_memory["preferences"]
        if prefs.get("needs_encouragement"):
            context_parts.append("用户需要多鼓励")
        if prefs.get("likes_challenges"):
            context_parts.append("用户喜欢有挑战性的内容")

        # 近期对话摘要（如果有）
        if self.short_term_memory:
            recent = self.short_term_memory[-3:]  # 最近 3 轮
            context_parts.append("最近的对话主题可能与上述内容相关")

        return "\n".join(context_parts) if context_parts else "新用户，友好引导即可"

    def compress_conversation_history(self, conversations: List[Dict]) -> str:
        """将长对话历史压缩为摘要（节省 token）"""
        if not self.llm or len(conversations) == 0:
            return ""

        if len(conversations) <= 6:  # 少于 3 轮对话，不需要压缩
            return ""

        # 格式化对话
        dialog_text = "\n".join([
            f"用户：{c.get('user', '')}\n助手：{c.get('assistant', '')}"
            for c in conversations[:-6]  # 保留最近 3 轮原文，压缩前面的
        ])

        prompt = ChatPromptTemplate.from_template("""
请将以下对话历史压缩成 2-3 句话的摘要，保留关键信息和结论。

对话历史：
{dialog}

摘要：
""")

        try:
            response = self.llm.invoke(prompt.format_messages(dialog=dialog_text))
            return response.content if hasattr(response, 'content') else str(response)
        except:
            return ""


# 全局单例
_memory_instances: Dict[str, MemoryManager] = {}

def get_memory_manager(user_id: str = "default", llm: Optional[BaseChatModel] = None) -> MemoryManager:
    """获取记忆管理器实例"""
    key = user_id
    if key not in _memory_instances:
        _memory_instances[key] = MemoryManager(user_id=user_id, llm=llm)
    return _memory_instances[key]
