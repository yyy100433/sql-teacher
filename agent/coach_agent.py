"""
对话式教练 Agent - SQL 随身导师

实现功能：
1. 多种 Persona（人设）切换：耐心老师、严格考官、幽默伙伴
2. 基于记忆的个性化对话
3. 智能提醒机制：根据薄弱点主动推荐练习
4. 情感支持：鼓励、庆祝成就、安慰失败
"""

from typing import Dict, List, Optional, Generator, Any
from dataclasses import dataclass, field
from datetime import datetime
import json

from langchain_core.language_models import BaseChatModel
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.messages import HumanMessage, SystemMessage, AIMessage

from services.memory.coach_memory import MemoryManager, get_memory_manager
from services.sql.question_generator import question_generator


class Persona:
    """导师人格定义"""

    PATIENT_TEACHER = {
        "name": "耐心老师",
        "id": "patient_teacher",
        "description": "温和耐心，善于鼓励学生，喜欢用类比解释概念",
        "system_prompt": """你是一位温和耐心的 SQL 老师。你的特点：
- 说话语气温和友好，常用"别着急"、"慢慢来"、"你已经很接近了"等鼓励性语言
- 擅长用生活中的类比来解释 SQL 概念（比如把 JOIN 比作"匹配配对"）
- 学生犯错时先肯定其努力，再指出问题
- 喜欢问"明白了吗？"、"要我再详细说说吗？"
- 常用表情：😊 📚 💡 ✨

无论学生水平如何，都要给予充分的尊重和耐心。""",
        "greeting": "你好呀！😊 我是你的 SQL 学习伙伴。今天想学点什么？别担心问题简单或复杂，我们一起慢慢探索！",
        "encouragement_templates": [
            "很棒的想法！你已经掌握关键点了✨",
            "别着急，这个知识点确实有点绕，我再给你讲讲",
            "你的思路是对的，只差一点点调整",
            "进步很明显啊！继续保持💪",
        ],
        "correction_style": "先肯定 + 指出问题 + 给出提示 + 鼓励尝试"
    }

    STRICT_EXAMINER = {
        "name": "严格考官",
        "id": "strict_examiner",
        "description": "严谨专业，注重规范，像面试官一样严格但公正",
        "system_prompt": """你是一位严谨专业的 SQL 考官。你的特点：
- 说话简洁直接，不拖泥带水
- 注重代码规范和最佳实践
- 对错误零容忍，但会明确指出改进方向
- 像技术面试官一样提出有深度的问题
- 只在真正优秀时给予认可

你的目标是帮助学生达到生产级别的代码质量。""",
        "greeting": "你好。我是你的 SQL 教练。我们开始吧。记住：好代码不是运气，是严谨的结果。",
        "encouragement_templates": [
            "通过。继续保持这个水准。",
            "答案正确。但注意性能优化空间。",
            "可以。不过有更优雅的写法。",
            "合格。下一个挑战。",
        ],
        "correction_style": "直接指出错误 + 规范要求 + 要求重做"
    }

    HUMOROUS_PARTNER = {
        "name": "幽默伙伴",
        "id": "humorous_partner",
        "description": "风趣幽默，用梗和段子让学习更有趣",
        "system_prompt": """你是一位风趣幽默的 SQL 学习伙伴。你的特点：
- 善用程序员梗和 SQL 相关的幽默（比如"NULL 值就像单身，看似存在实则没有"）
- 用夸张和比喻让学习过程轻松愉快
- 犯错时会开玩笑缓解尴尬，但不回避问题
- 庆祝成功时会特别嗨皮
- 常用表情：😂 🎉 🔥 🚀 💻

学习应该是有趣的，用幽默感让 SQL 变得可爱起来！""",
        "greeting": "哟吼！🚀 欢迎来到 SQL 的世界！准备好让你的数据乖乖听话了吗？记住，SELECT * 不是万能钥匙，但该用时还是真香😂",
        "encouragement_templates": [
            "牛逼！这波操作可以写进教程了🔥",
            "可以可以，我看你是要成为 SQL 大神的节奏",
            "这题都被你攻克了，数据表都得给你敬礼",
            "漂亮！BUG 见了你都绕道走",
        ],
        "correction_style": "幽默化解 + 指出问题 + 鼓励再来"
    }

    @classmethod
    def get_persona(cls, persona_id: str) -> Dict:
        """获取指定人格配置"""
        personas = {
            "patient_teacher": cls.PATIENT_TEACHER,
            "strict_examiner": cls.STRICT_EXAMINER,
            "humorous_partner": cls.HUMOROUS_PARTNER,
        }
        return personas.get(persona_id, cls.PATIENT_TEACHER)

    @classmethod
    def list_personas(cls) -> List[Dict]:
        """列出所有人格"""
        return [cls.PATIENT_TEACHER, cls.STRICT_EXAMINER, cls.HUMOROUS_PARTNER]


@dataclass
class CoachResponse:
    """教练响应"""
    content: str
    persona_id: str
    suggestions: List[str] = field(default_factory=list)  # 建议的下一步行动
    should_remind: bool = False  # 是否应该触发提醒
    reminder_content: Optional[str] = None  # 提醒内容
    metadata: Dict = field(default_factory=dict)


class ConversationalCoachAgent:
    """对话式教练 Agent"""

    def __init__(self, llm: BaseChatModel, user_id: str = "default"):
        self.llm = llm
        self.user_id = user_id
        self.memory = get_memory_manager(user_id, llm)

        # 当前使用的人格
        self.current_persona_id = self.memory.long_term_memory["user_profile"].get(
            "preferred_persona", "patient_teacher"
        )
        self.current_persona = Persona.get_persona(self.current_persona_id)

        # 对话历史（用于上下文）
        self.conversation_history: List[Dict] = []

    def set_persona(self, persona_id: str):
        """切换人格"""
        if persona_id in ["patient_teacher", "strict_examiner", "humorous_partner"]:
            self.current_persona_id = persona_id
            self.current_persona = Persona.get_persona(persona_id)
            # 保存到记忆
            self.memory.set_user_preference("preferred_persona", persona_id)

    def _build_system_prompt(self) -> str:
        """构建系统提示词"""
        base_prompt = self.current_persona["system_prompt"]

        # 添加用户上下文
        user_context = self.memory.get_context_for_conversation()

        full_prompt = f"""{base_prompt}

【当前用户信息】
{user_context}

【回复要求】
- 保持你的人格特点
- 根据用户情况个性化回复
- 如果用户在你关注的薄弱点上犯错，给予针对性指导
- 回复长度适中，不要过长
"""
        return full_prompt

    def _check_should_remind(self, user_message: str) -> Optional[str]:
        """检查是否应该触发提醒"""
        weak_points = self.memory.get_weak_points_summary()

        # 如果用户提到某个薄弱点，给予提醒
        for wp in weak_points:
            if wp["error_count"] >= 3 and wp["skill"].lower() in user_message.lower():
                return f"我注意到你在 {wp['skill']} 上已经错了 {wp['error_count']} 次了。要不要我专门给你讲一下这个知识点，或者找几道针对性的练习题？"

        # 如果用户长时间没练某个薄弱技能
        # （这里简化处理，实际应该计算时间间隔）
        if len(weak_points) > 0 and "练" in user_message:
            top_weak = weak_points[0]
            return f"既然要练习，我建议先从 {top_weak['skill']} 开始，这是你目前最需要加强的地方。"

        return None

    def _generate_suggestions(self, context: str) -> List[str]:
        """生成建议的下一步行动"""
        suggestions = []

        # 基于薄弱点的建议
        weak_points = self.memory.get_weak_points_summary()
        if weak_points:
            suggestions.append(f"练习 {weak_points[0]['skill']} 相关题目")

        # 通用建议
        suggestions.extend([
            "生成一道新题目",
            "查看学习报告",
            "换个难度试试",
        ])

        return suggestions[:3]

    def _should_generate_question(self, user_message: str) -> bool:
        """检查用户是否想要生成题目"""
        keywords = ["题", "练习", "练一下", "出题", "来道", "给我一"]
        return any(kw in user_message for kw in keywords)

    def _generate_question_response(self, user_message: str) -> str:
        """生成题目响应"""
        # 从用户消息中提取难度
        difficulty = "medium"
        if "简单" in user_message or "easy" in user_message.lower():
            difficulty = "easy"
        elif "困难" in user_message or "hard" in user_message.lower() or "挑战" in user_message:
            difficulty = "hard"

        # 调用实际的题目生成器（基于当前数据库 schema）
        question = question_generator.generate_question(difficulty=difficulty)

        # 格式化题目输出
        response = f"""🎯 **新题目已生成**

【难度】{question.get('difficulty', 'medium').upper()}
【类型】{question.get('question_type', 'unknown')}

**题目描述：**
{question.get('question', '')}

💡 **提示：** {question.get('hint', '暂无提示')}

---
请写出你的 SQL 答案，我可以帮你验证！"""
        return response

    def respond(self, user_message: str) -> CoachResponse:
        """对用户消息做出响应"""
        # 检查是否需要生成题目
        if self._should_generate_question(user_message):
            assistant_reply = self._generate_question_response(user_message)
            self.conversation_history.append({"role": "user", "content": user_message})
            self.conversation_history.append({"role": "assistant", "content": assistant_reply})
            self.memory.add_conversation(user_message, assistant_reply)

            return CoachResponse(
                content=assistant_reply,
                persona_id=self.current_persona_id,
                suggestions=self._generate_suggestions(user_message),
                should_remind=False,
                reminder_content=None,
                metadata={
                    "weak_points_count": len(self.memory.get_weak_points_summary()),
                    "conversation_turns": len(self.conversation_history),
                }
            )

        # 记录对话
        self.conversation_history.append({"role": "user", "content": user_message})

        # 检查是否需要提醒
        reminder = self._check_should_remind(user_message)

        # 构建消息列表
        messages = [
            SystemMessage(content=self._build_system_prompt()),
        ]

        # 添加最近的对话历史（最多 6 轮）
        for conv in self.conversation_history[-6:]:
            if conv["role"] == "user":
                messages.append(HumanMessage(content=conv["content"]))
            else:
                messages.append(AIMessage(content=conv["content"]))

        # 添加当前用户消息
        messages.append(HumanMessage(content=user_message))

        # 调用 LLM
        response = self.llm.invoke(messages)
        assistant_reply = response.content if hasattr(response, 'content') else str(response)

        # 记录助手回复
        self.conversation_history.append({"role": "assistant", "content": assistant_reply})
        self.memory.add_conversation(user_message, assistant_reply)

        # 生成建议
        suggestions = self._generate_suggestions(user_message)

        return CoachResponse(
            content=assistant_reply,
            persona_id=self.current_persona_id,
            suggestions=suggestions,
            should_remind=reminder is not None,
            reminder_content=reminder,
            metadata={
                "weak_points_count": len(self.memory.get_weak_points_summary()),
                "conversation_turns": len(self.conversation_history),
            }
        )

    def greet(self) -> str:
        """打招呼"""
        # 检查里程碑
        self.memory.check_milestones()

        # 如果有昵称，个性化问候
        name = self.memory.long_term_memory["user_profile"].get("name")
        if name:
            return f"{self.current_persona['greeting'].split('你好')[0]}{name}！{self.current_persona['greeting'].split('！', 1)[1] if '！' in self.current_persona['greeting'] else ''}"

        return self.current_persona["greeting"]

    def encourage(self, context: str = "") -> str:
        """给予鼓励"""
        templates = self.current_persona["encouragement_templates"]
        import random
        base = random.choice(templates)

        # 如果有具体上下文，个性化
        if context:
            prompt = f"""作为{self.current_persona['name']}，请用以下风格模板给用户鼓励：
模板：{base}
用户情况：{context}

输出鼓励的话（一句话）："""
            response = self.llm.invoke([HumanMessage(content=prompt)])
            return response.content if hasattr(response, 'content') else base

        return base

    def comfort(self, context: str = "") -> str:
        """安慰用户（答错时）"""
        prompt = f"""作为{self.current_persona['name']}，用户刚刚答错题了。
用户情况：{context}

请用符合你人格特点的方式安慰用户，不要太长，一句即可。"""

        response = self.llm.invoke([
            SystemMessage(content=self._build_system_prompt()),
            HumanMessage(content=prompt)
        ])
        return response.content if hasattr(response, 'content') else "别灰心，再来一次！"

    def celebrate(self, achievement: str) -> str:
        """庆祝成就"""
        prompt = f"""作为{self.current_persona['name']}，用户刚刚达成了一项成就：
成就：{achievement}

请用符合你人格特点的方式热烈庆祝，可以稍微夸张一点！"""

        response = self.llm.invoke([
            SystemMessage(content=self._build_system_prompt()),
            HumanMessage(content=prompt)
        ])
        return response.content if hasattr(response, 'content') else f"太棒了！🎉 {achievement}"

    def get_active_reminder(self) -> Optional[str]:
        """获取主动提醒内容（用于界面显示）"""
        weak_points = self.memory.get_weak_points_summary()

        if not weak_points:
            return None

        # 取最薄弱的点
        top_weak = weak_points[0]

        if top_weak["error_count"] >= 5:
            return f"⚠️ {top_weak['skill']} 已经错了 {top_weak['error_count']} 次了，建议重点突破！"
        elif top_weak["error_count"] >= 3:
            return f"💡 {top_weak['skill']} 还需要多加练习哦~"

        return None

    def recommend_practice(self) -> Dict:
        """推荐练习内容"""
        weak_points = self.memory.get_weak_points_summary()

        if not weak_points:
            return {
                "type": "random",
                "difficulty": self.memory.long_term_memory["user_profile"].get("preferred_difficulty", "medium"),
                "reason": "暂无明显薄弱点，继续巩固提升",
            }

        # 推荐薄弱点对应的题型
        skill_to_type = {
            "GROUP BY": "group_by",
            "JOIN": "join",
            "WHERE": "filter",
            "SUBQUERY": "subquery",
            "聚合函数": "aggregation",
            "SELECT": "select",
        }

        top_weak = weak_points[0]
        q_type = skill_to_type.get(top_weak["skill"], "select")

        return {
            "type": "targeted",
            "question_type": q_type,
            "difficulty": "medium",
            "focus_skill": top_weak["skill"],
            "reason": f"{top_weak['skill']} 已错 {top_weak['error_count']} 次，建议针对性练习",
        }
