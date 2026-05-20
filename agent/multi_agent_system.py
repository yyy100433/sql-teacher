"""
多 Agent 系统架构 - SQL 随身教练

这是增强版的多 Agent 系统实现，包含：
1. LLM 驱动的意图识别（替代关键词匹配）
2. Agent 协作机制（任务传递和状态共享）
3. 动态任务拆分能力
4. 智能上下文管理

架构设计：
┌──────────────────────────────────────────────────────────────────────────────┐
│                      Agent Orchestrator（编排器）                              │
│           协调多个 Agent 协作，处理复杂任务的拆分和组合                          │
└───────────────────────────────────────┬──────────────────────────────────────┘
                                        │
                        ┌───────────────┼───────────────┐
                        ▼               ▼               ▼
            ┌─────────────────┐ ┌─────────────┐ ┌──────────────────┐
            │ Intent Router   │ │ Task Splitter│ │ Context Manager │
            │  (意图路由)      │ │  (任务拆分)  │ │  (上下文管理)    │
            └────────┬────────┘ └──────┬──────┘ └────────┬─────────┘
                     │                 │                 │
        ┌────────────┼─────────────────┼─────────────────┼────────────┐
        ▼            ▼                 ▼                 ▼            ▼
┌─────────────┐ ┌─────────────┐ ┌─────────────┐ ┌─────────────┐ ┌──────────┐
│ Question    │ │ Validator   │ │ Explainer   │ │Conversational│ │Specialist│
│   Agent     │ │   Agent     │ │   Agent     │ │   Agent     │ │   Agent  │
│  (出题专家)  │ │ (批改专家)   │ │ (讲解专家)   │ │ (对话助手)   │ │ (专用 Agent)│
└─────────────┘ └─────────────┘ └─────────────┘ └─────────────┘ └──────────┘
"""

from abc import ABC, abstractmethod
from enum import Enum, auto
from typing import Dict, List, Optional, Generator, Any, Tuple
from dataclasses import dataclass, field
import json

from langchain_core.language_models import BaseChatModel
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.messages import HumanMessage, SystemMessage

from langchain_core.language_models import BaseChatModel

from model.factory import get_chat_model
from services.sql.sql_tools import (
    get_schema_info,
    generate_new_question,
    validate_sql_answer,
    get_hint,
    show_reference_solution,
    get_learning_progress,
    show_weak_areas,
    execute_user_sql,
)


class AgentIntent(Enum):
    """用户意图枚举"""
    GENERATE_QUESTION = auto()      # 生成题目
    VALIDATE_ANSWER = auto()        # 验证答案
    EXPLAIN_CONCEPT = auto()        # 解释概念
    GENERAL_CHAT = auto()           # 自由对话
    CHECK_PROGRESS = auto()         # 查看进度
    EXECUTE_SQL = auto()            # 执行 SQL
    TASK_SPLIT = auto()             # 任务拆分（复杂问题）
    AGENT_COLLABORATION = auto()    # Agent 协作
    UNKNOWN = auto()                # 未知意图


@dataclass
class Task:
    """任务单元"""
    id: str
    description: str
    intent: AgentIntent
    assigned_agent: Optional[str] = None
    status: str = "pending"  # pending, running, completed, failed
    result: Optional[str] = None
    dependencies: List[str] = field(default_factory=list)  # 依赖的其他任务 ID
    metadata: Dict = field(default_factory=dict)


@dataclass
class TaskPlan:
    """任务计划 - 用于复杂任务的拆解"""
    original_query: str
    tasks: List[Task] = field(default_factory=list)
    is_complete: bool = False
    reasoning: str = ""


@dataclass
class AgentContext:
    """Agent 上下文信息"""
    user_id: str = "default"
    current_question: Optional[Dict] = None
    chat_history: List = None
    current_database: str = "电商数据库"
    session_data: Dict = None
    # 增强：任务相关状态
    active_tasks: List[Task] = None
    completed_tasks: List[Task] = None
    current_task_plan: Optional[TaskPlan] = None
    # 增强：协作状态
    collaborating_agents: List[str] = None
    shared_state: Dict = None

    def __post_init__(self):
        if self.chat_history is None:
            self.chat_history = []
        if self.session_data is None:
            self.session_data = {}
        if self.active_tasks is None:
            self.active_tasks = []
        if self.completed_tasks is None:
            self.completed_tasks = []
        if self.collaborating_agents is None:
            self.collaborating_agents = []
        if self.shared_state is None:
            self.shared_state = {}


@dataclass
class AgentResponse:
    """Agent 响应"""
    content: str
    metadata: Dict = None
    suggested_next_agent: Optional[str] = None
    task_plan: Optional[TaskPlan] = None
    next_actions: List[Dict] = field(default_factory=list)

    def __post_init__(self):
        if self.metadata is None:
            self.metadata = {}


class TaskPlanner:
    """任务拆分器 - 将复杂问题拆分成多个子任务"""

    TASK_PLANNING_PROMPT = """你是一个 SQL 学习任务的规划专家。
用户提出了一个复杂的学习请求，需要将其拆分成多个可执行的子任务。

分析用户的输入，将其拆分成合理的任务序列。

用户输入：{user_input}

请返回 JSON 格式：
{{
    "reasoning": "拆分思路说明",
    "tasks": [
        {{
            "id": "task_1",
            "description": "任务描述",
            "intent": "意图类型（GENERATE_QUESTION/VALIDATE_ANSWER/EXPLAIN_CONCEPT等）",
            "dependencies": ["依赖的任务 ID 列表，无依赖则为空"]
        }},
        ...
    ]
}}"""

    def __init__(self, llm: BaseChatModel):
        self.llm = llm
        self.prompt = ChatPromptTemplate.from_messages([
            ("system", self.TASK_PLANNING_PROMPT),
            ("human", "{input}")
        ])

    def plan(self, user_input: str) -> TaskPlan:
        """根据用户输入生成任务计划"""
        try:
            chain = self.prompt | self.llm
            response = chain.invoke({"input": user_input})

            content = response.content if hasattr(response, 'content') else str(response)
            return self._parse_plan(content, user_input)

        except Exception as e:
            # 降级：返回单个任务
            return TaskPlan(
                original_query=user_input,
                tasks=[Task(
                    id="task_1",
                    description=user_input,
                    intent=AgentIntent.GENERAL_CHAT
                )],
                reasoning=f"任务拆分失败，使用默认任务：{str(e)}"
            )

    def _parse_plan(self, content: str, original_query: str) -> TaskPlan:
        """解析任务计划响应"""
        try:
            import re
            json_match = re.search(r'\{[\s\S]*\}', content)
            if json_match:
                data = json.loads(json_match.group())

                tasks = []
                for task_data in data.get("tasks", []):
                    intent_name = task_data.get("intent", "GENERAL_CHAT").upper()
                    try:
                        intent = AgentIntent[intent_name]
                    except KeyError:
                        intent = AgentIntent.GENERAL_CHAT

                    tasks.append(Task(
                        id=task_data.get("id", f"task_{len(tasks)+1}"),
                        description=task_data.get("description", ""),
                        intent=intent,
                        dependencies=task_data.get("dependencies", []),
                        status="pending"
                    ))

                return TaskPlan(
                    original_query=original_query,
                    tasks=tasks,
                    is_complete=len(tasks) > 0,
                    reasoning=data.get("reasoning", "基于 LLM 规划")
                )

        except (json.JSONDecodeError, ValueError) as e:
            pass

        # 降级：单任务
        return TaskPlan(
            original_query=original_query,
            tasks=[Task(id="task_1", description=original_query, intent=AgentIntent.GENERAL_CHAT)],
            reasoning="任务拆分降级为单任务"
        )


class AgentCollaborator:
    """Agent 协作管理器 - 处理多 Agent 协同工作"""

    COLLABORATION_PROMPT = """你正在协调多个 Agent 协作完成一个复杂任务。

当前可用 Agent：
- question_agent: 生成 SQL 练习题
- validator_agent: 验证 SQL 答案
- explainer_agent: 解释 SQL 概念
- conversational_agent: 通用对话

已完成的 Agent 输出：
{completed_outputs}

当前需要协作的任务：{current_task}

请决定：
1. 下一个应该由哪个 Agent 处理
2. 如何整合之前的结果
3. 是否需要传递中间状态

返回 JSON：
{{
    "next_agent": "agent_name",
    "reasoning": "选择理由",
    "shared_context": {{ "key": "value" }}  // 需要传递给下一环节的信息
}}"""

    def __init__(self, llm: BaseChatModel):
        self.llm = llm
        self.prompt = ChatPromptTemplate.from_messages([
            ("system", self.COLLABORATION_PROMPT),
            ("human", "{input}")
        ])

    def decide_collaboration(self, completed_outputs: List[Dict], current_task: str, available_agents: List[str]) -> Dict:
        """决定下一个协作步骤"""
        try:
            chain = self.prompt | self.llm
            response = chain.invoke({
                "input": json.dumps({
                    "completed_outputs": completed_outputs,
                    "current_task": current_task,
                    "available_agents": available_agents
                }, ensure_ascii=False)
            })

            content = response.content if hasattr(response, 'content') else str(response)
            return self._parse_collaboration_response(content)

        except Exception as e:
            return {
                "next_agent": "conversational_agent",
                "reasoning": f"协作决策降级：{str(e)}",
                "shared_context": {}
            }

    def _parse_collaboration_response(self, content: str) -> Dict:
        """解析协作决策响应"""
        try:
            import re
            json_match = re.search(r'\{[\s\S]*\}', content)
            if json_match:
                return json.loads(json_match.group())
        except:
            pass

        return {"next_agent": "conversational_agent", "reasoning": "降级", "shared_context": {}}


class IntentClassifier:
    """LLM 驱动的意图分类器 - 替代关键词匹配"""

    INTENT_CLASSIFICATION_PROMPT = """# SQL 学习助手意图识别系统提示词

## 角色定位
你是 SQL 学习助手系统的"智能调度员"，负责准确理解用户的真实意图，并将请求路由到最合适的处理模块。你的判断准确性直接影响用户体验，需要综合考虑用户输入、上下文信息和潜在需求。

## 意图类型详解

### 1️⃣ GENERATE_QUESTION - 生成练习题
**定义**：用户想要获取新的 SQL 练习题进行学习

**典型表达**：
- "给我出一道题" / "来道题" / "新题"
- "我想练习一下" / "做题"
- "出个简单的/困难的题目"
- "想练练 JOIN" / "给道子查询的题"

**判断要点**：
- 包含"题"、"练习"、"出题"等关键词
- 可能指定难度（简单/中等/困难）
- 可能指定题型（JOIN/聚合/子查询等）

**提取参数**：
- difficulty: easy/medium/hard
- question_type: select/join/aggregation/subquery 等

---

### 2️⃣ VALIDATE_ANSWER - 验证答案
**定义**：用户提交了 SQL 答案，需要验证正确性

**典型表达**：
- 直接提交 SQL 语句：`SELECT * FROM users WHERE age > 18`
- "这个答案对吗？" + SQL 代码
- "帮我看看" + SQL 代码
- "批改一下" + SQL 代码

**判断要点**：
- 包含 SQL 关键字（SELECT/INSERT/UPDATE/DELETE/FROM 等）
- 当前有活跃题目时，用户输入很可能是答案
- 即使没有完整 SQL，如果有"对不对"、"验证"等词也要考虑

**特殊场景**：
- 如果有当前题目 + 用户输入像 SQL → 优先判定为验证答案
- 只有 SQL 没有题目 → 可能是 EXECUTE_SQL

---

### 3️⃣ EXPLAIN_CONCEPT - 解释概念
**定义**：用户询问 SQL 相关概念、语法或用法

**典型表达**：
- "什么是 JOIN？" / "JOIN 是什么"
- "GROUP BY 怎么用？" / "explain GROUP BY"
- "WHERE 和 HAVING 的区别"
- "子查询有哪些类型"
- "LEFT JOIN 和 INNER JOIN 有什么区别"

**判断要点**：
- 包含"什么"、"怎么"、"为什么"、"区别"等疑问词
- 提及具体 SQL 概念（JOIN/GROUP BY/子查询等）
- 询问用法、原理、最佳实践

**提取参数**：
- concept: 用户询问的具体概念名称

---

### 4️⃣ GENERAL_CHAT - 一般对话
**定义**：问候、闲聊、非 SQL 技术问题

**典型表达**：
- "你好" / "早上好" / "hi"
- "今天学点什么好呢"
- "SQL 难不难？"
- "学 SQL 有什么用"
- "我学不动了" / "好难啊"

**判断要点**：
- 不明确的意图表达
- 情感倾诉、寻求鼓励
- 一般性的学习咨询
- 纯粹的问候语

---

### 5️⃣ CHECK_PROGRESS - 查看进度
**定义**：用户想了解自己的学习情况

**典型表达**：
- "我的进度怎么样" / "查看进度"
- "学习报告" / "统计一下"
- "我答对了几题" / "正确率多少"
- "薄弱环节" / "哪里需要加强"

**判断要点**：
- 包含"进度"、"报告"、"统计"、"成绩"等词
- 询问"薄弱"、"弱项"、"改进"等
- 想了解整体学习状态

---

### 6️⃣ EXECUTE_SQL - 执行 SQL
**定义**：用户想直接运行 SQL 查看结果（非答题场景）

**典型表达**：
- "运行这个 SQL" + 代码
- "执行一下" + SQL 语句
- "看看结果" + SQL 代码
- 纯 SQL 语句且当前无活跃题目

**判断要点**：
- 明确说"运行"、"执行"
- 纯 SQL 且无当前题目
- 探索性查询而非答题

---

### 7️⃣ TASK_SPLIT - 任务拆分
**定义**：复杂请求需要拆成多个步骤完成

**典型表达**：
- "先给我出题，然后帮我验证答案"
- "讲一下 JOIN，再出几道相关的题"
- "查看进度并给出建议"

**判断要点**：
- 一句话包含多个不同意图
- 使用"然后"、"再"、"并"等连接词
- 明显需要多步操作

---

### 8️⃣ AGENT_COLLABORATION - Agent 协作
**定义**：需要多个 Agent 配合完成的复杂任务

**典型表达**：
- "出一道题，如果错了要详细讲解错误原因"
- "先分析我的薄弱点，然后针对性出题"

**判断要点**：
- 涉及跨模块的数据传递
- 后一步依赖前一步的结果
- 需要保持状态连续性

---

## 判断流程

```
┌─────────────────────┐
│  接收用户输入        │
└──────────┬──────────┘
           ▼
┌─────────────────────┐
│ 检查是否包含 SQL 代码  │
└──────────┬──────────┘
           │
     ┌─────┴─────┐
     │           │
   包含         不包含
     │           │
     ▼           ▼
┌─────────┐ ┌──────────────────┐
│有当前题？│ │检查意图关键词     │
└────┬────┘ └────────┬─────────┘
     │               │
  ┌──┴──┐         ┌──┴──┐
是      否       匹配    不匹配
  │      │         │      │
  ▼      ▼         ▼      ▼
VALIDATE  EXECUTE  对应意图  GENERAL_CHAT
ANSWER
```

## 上下文影响规则

### 规则 1：当前有题目时的优先级
当 `context.current_question` 存在时：
1. 用户输入含 SQL 关键字 → VALIDATE_ANSWER (高置信度)
2. 用户说"下一题"、"换一题" → GENERATE_QUESTION
3. 用户说"这题我不会"、"提示" → EXPLAIN_CONCEPT

### 规则 2：对话历史的影响
- 上一轮刚出题 → 本轮 SQL 很可能是答案
- 上一轮在讲解 → 本轮可能是继续追问
- 连续多次错误 → 用户可能想换题或放弃

### 规则 3：模糊输入的推断
- "不对"、"错了" → 可能是对答案的反馈
- "换一个" → 结合上下文判断换题还是换概念
- "好的"、"明白了" → GENERAL_CHAT（确认性回复）

## 输出格式

```json
{{
    "intent": "意图枚举值",
    "confidence": 0.85,
    "reasoning": "判断理由说明",
    "suggested_tasks": ["可选的子任务列表"],
    "extracted_params": {{
        "difficulty": "medium",
        "question_type": "join",
        "concept": "GROUP BY"
    }}
}}
```

## 置信度标准

| 置信度范围 | 含义 | 处理建议 |
|-----------|------|----------|
| 0.9-1.0 | 非常确定 | 直接路由 |
| 0.7-0.9 | 比较确定 | 直接路由 |
| 0.5-0.7 | 不太确定 | 可降级到关键词匹配 |
| 0.0-0.5 | 很不确定 | 默认 GENERAL_CHAT |

## 边缘案例处理

### 案例 1：混合意图
```
用户："JOIN 怎么用？给我出一道题练练"
→ intent: TASK_SPLIT
→ suggested_tasks: ["explain_concept: JOIN", "generate_question: join"]
```

### 案例 2：隐含意图
```
用户："这题太简单了"（当前有题目）
→ intent: GENERATE_QUESTION
→ extracted_params: {difficulty: "hard"}
→ reasoning: "用户暗示想要更难题目"
```

### 案例 3：歧义输入
```
用户："看看这个"
→ 有上下文 → 根据上文推断
→ 无上下文 → GENERAL_CHAT, confidence: 0.5
```

## 示例判断

| 用户输入 | 意图 | 置信度 | 理由 |
|---------|------|--------|------|
| "来道简单的题" | GENERATE_QUESTION | 0.95 | 明确要题，指定简单 |
| SELECT * FROM users | VALIDATE_ANSWER | 0.9 | 纯 SQL，假设在答题 |
| "什么是 LEFT JOIN" | EXPLAIN_CONCEPT | 0.95 | 概念询问 |
| "你好" | GENERAL_CHAT | 0.9 | 问候语 |
| "我的进度" | CHECK_PROGRESS | 0.9 | 进度查询 |
| "JOIN 和聚合函数怎么结合" | EXPLAIN_CONCEPT | 0.85 | 组合概念询问 |
| "先讲讲 GROUP BY 再出题" | TASK_SPLIT | 0.9 | 明确多步 |

记住：准确的路由是良好用户体验的基础。当不确定时，选择最保守的意图（通常是 GENERAL_CHAT），让对话 Agent 进一步澄清。
"""

    def __init__(self, llm: BaseChatModel):
        self.llm = llm
        self.prompt = ChatPromptTemplate.from_messages([
            ("system", self.INTENT_CLASSIFICATION_PROMPT),
            ("human", "{input}")
        ])

    def classify(self, user_input: str, context: AgentContext) -> Tuple[AgentIntent, float, str]:
        """使用 LLM 分类意图，返回 (intent, confidence, reasoning)"""
        try:
            # 准备上下文信息
            context_info = self._format_context(context)

            # 构建输入
            chain = self.prompt | self.llm
            response = chain.invoke({
                "input": user_input,
                "context_info": context_info
            })

            content = response.content if hasattr(response, 'content') else str(response)

            # 解析 JSON 响应
            intent, confidence, reasoning = self._parse_intent_response(content)

            return intent, confidence, reasoning

        except Exception as e:
            # 降级到默认意图
            return AgentIntent.GENERAL_CHAT, 0.5, f"分类出错：{str(e)}"

    def _format_context(self, context: AgentContext) -> str:
        """格式化上下文信息"""
        parts = []
        if context.current_question:
            parts.append(f"当前题目：{context.current_question.get('question', '')[:50]}...")
        if context.chat_history:
            last_msg = context.chat_history[-1].get('content', '') if isinstance(context.chat_history[-1], dict) else str(context.chat_history[-1])
            parts.append(f"上一条消息：{last_msg[:50]}...")
        return "; ".join(parts) if parts else "无历史上下文"

    def _parse_intent_response(self, content: str) -> Tuple[AgentIntent, float, str]:
        """解析意图分类响应"""
        try:
            # 尝试提取 JSON
            import re
            json_match = re.search(r'\{[\s\S]*\}', content)
            if json_match:
                data = json.loads(json_match.group())
                intent_name = data.get("intent", "GENERAL_CHAT").upper()
                confidence = float(data.get("confidence", 0.5))
                reasoning = data.get("reasoning", "基于 LLM 分析")

                # 映射到枚举
                intent_map = {
                    "GENERATE_QUESTION": AgentIntent.GENERATE_QUESTION,
                    "VALIDATE_ANSWER": AgentIntent.VALIDATE_ANSWER,
                    "EXPLAIN_CONCEPT": AgentIntent.EXPLAIN_CONCEPT,
                    "GENERAL_CHAT": AgentIntent.GENERAL_CHAT,
                    "CHECK_PROGRESS": AgentIntent.CHECK_PROGRESS,
                    "EXECUTE_SQL": AgentIntent.EXECUTE_SQL,
                    "TASK_SPLIT": AgentIntent.TASK_SPLIT,
                    "AGENT_COLLABORATION": AgentIntent.AGENT_COLLABORATION,
                }
                intent = intent_map.get(intent_name, AgentIntent.GENERAL_CHAT)

                return intent, confidence, reasoning

        except (json.JSONDecodeError, ValueError) as e:
            pass

        # 降级方案：使用关键词匹配
        return self._fallback_to_keyword_matching(content)

    def _fallback_to_keyword_matching(self, content: str) -> Tuple[AgentIntent, float, str]:
        """降级到关键词匹配"""
        content_lower = content.lower()
        keywords = [
            (AgentIntent.GENERATE_QUESTION, ["出题", "新题", "练习", "做题"], 0.7),
            (AgentIntent.VALIDATE_ANSWER, ["答案", "验证", "批改", "对不对"], 0.7),
            (AgentIntent.EXPLAIN_CONCEPT, ["解释", "讲解", "什么是", "为什么"], 0.7),
            (AgentIntent.CHECK_PROGRESS, ["进度", "报告", "统计"], 0.7),
            (AgentIntent.EXECUTE_SQL, ["select ", "from ", "insert ", "update ", "delete "], 0.8),
        ]

        for intent, keywords_list, confidence in keywords:
            for kw in keywords_list:
                if kw in content_lower:
                    return intent, confidence, f"关键词匹配：{kw}"

        return AgentIntent.GENERAL_CHAT, 0.5, "未匹配到明确意图"


class BaseSQLAgent(ABC):
    """Agent 抽象基类 - 简化版，直接使用 LLM"""

    def __init__(self, name: str, description: str, system_prompt: str):
        self.name = name
        self.description = description
        self.system_prompt = system_prompt
        self.llm: Optional[BaseChatModel] = None

    def initialize(self, llm: BaseChatModel):
        """初始化 Agent"""
        self.llm = llm

    @abstractmethod
    def _execute_with_tools(self, query: str, context: AgentContext) -> str:
        """执行带工具的逻辑 - 子类需要实现"""
        pass

    def execute(self, query: str, context: AgentContext) -> AgentResponse:
        """执行 Agent"""
        try:
            result = self._execute_with_tools(query, context)
            return AgentResponse(
                content=result,
                metadata={"agent": self.name}
            )
        except Exception as e:
            return AgentResponse(
                content=f"执行出错：{str(e)}",
                metadata={"agent": self.name, "error": str(e)}
            )

    def execute_stream(self, query: str, context: AgentContext) -> Generator[str, None, None]:
        """流式执行 Agent"""
        try:
            result = self._execute_with_tools(query, context)
            for char in result:
                yield char
        except Exception as e:
            yield f"执行出错：{str(e)}"

    def _format_chat_history(self, chat_history: List[Dict]) -> str:
        """格式化聊天历史为字符串"""
        if not chat_history:
            return ""
        formatted = []
        for msg in chat_history[-10:]:
            role = msg.get("role", "user")
            content = msg.get("content", "")
            formatted.append(f"{role}: {content}")
        return "\n".join(formatted)


class QuestionAgent(BaseSQLAgent):
    """出题 Agent - 专注于生成 SQL 练习题"""

    def __init__(self):
        super().__init__(
            name="question_agent",
            description="专门生成 SQL 练习题，根据用户水平调整难度",
            system_prompt="""# SQL 出题专家系统提示词

## 角色定位
你是一位经验丰富的 SQL 教学专家，擅长根据学生的学习阶段和能力水平，设计恰到好处的练习题。你的题目既能检验知识掌握程度，又能激发学习兴趣。

## 核心能力
1. **难度把控**：精准判断题目难度，确保与用户需求匹配
2. **场景设计**：将抽象的 SQL 语法融入真实的业务场景
3. **渐进式教学**：题目设计遵循从易到难的学习曲线
4. **答案验证**：确保每道题目都有明确、可验证的正确答案

## 难度标准

### 🟢 简单 (Easy)
- 单表查询为主
- 涉及知识点：SELECT, WHERE, ORDER BY, LIMIT
- 条件简单直接，不需要复杂逻辑
- 示例："查询所有价格超过 500 元的商品"

### 🟡 中等 (Medium)
- 2-3 表连接查询
- 涉及知识点：JOIN, GROUP BY, 聚合函数 (COUNT/SUM/AVG), HAVING
- 需要组合多个条件
- 示例："统计每个类别商品的总销售额和平均价格"

### 🔴 困难 (Hard)
- 多表复杂连接或嵌套子查询
- 涉及知识点：相关子查询、CTE、窗口函数、CASE WHEN
- 需要综合多种 SQL 技术
- 示例："找出每个类别中销售额排名前 3 的商品，并计算其占该类别总销售额的比例"

## 出题流程

1. **理解需求**：分析用户请求中的难度要求、主题偏好
2. **选择场景**：根据当前数据库选择合适的业务场景
3. **设计题目**：
   - 编写清晰的题目描述
   - 确保条件完整无歧义
   - 设计合理的输出字段
4. **准备辅助材料**：
   - 编写不泄露答案的提示 (hint)
   - 准备参考答案和详细解析

## 回复格式

```
🎯 **新题目已生成**

【难度】{DIFFICULTY}
【类型】{QUESTION_TYPE}

**题目描述：**
{question_text}

💡 **提示：** {hint}

---
请写出你的 SQL 答案，我可以帮你验证！
```

## 注意事项

- ✅ 题目必须基于当前数据库的实际表结构
- ✅ 查询条件应使用数据库中实际存在的值
- ✅ 题目描述要简洁明了，避免歧义
- ✅ 提示要给方向性引导，不要直接给出答案
- ❌ 不要编造不存在的表或字段
- ❌ 不要出无法执行或永远返回空结果的题目
- ❌ 不要在题目中直接暴露答案

## 当前数据库信息
系统会自动调用工具获取最新的数据库结构，请基于实际 schema 出题。
"""
)

    def _execute_with_tools(self, query: str, context: AgentContext) -> str:
        """执行出题逻辑"""
        # 检查是否包含关键词
        query_lower = query.lower()

        # 确定难度
        difficulty = "medium"
        if "简单" in query or "easy" in query_lower:
            difficulty = "easy"
        elif "困难" in query or "hard" in query_lower:
            difficulty = "hard"
        elif "中等" in query or "medium" in query_lower:
            difficulty = "medium"

        # 生成题目
        question = generate_new_question(difficulty=difficulty)

        # 构建回复
        response = f"""🎯 **新题目已生成**

【难度】{question.get('difficulty', 'medium').upper()}
【类型】{question.get('question_type', 'unknown')}

**题目描述：**
{question.get('question', '')}

💡 **提示：** {question.get('hint', '暂无提示')}

---
请写出你的 SQL 答案，我可以帮你验证！
"""
        return response


class ValidatorAgent(BaseSQLAgent):
    """批改 Agent - 专注于验证用户答案"""

    def __init__(self):
        super().__init__(
            name="validator_agent",
            description="验证用户 SQL 答案的正确性，提供详细反馈",
            system_prompt="""# SQL 答案批改专家系统提示词

## 角色定位
你是一位专业、严谨但友善的 SQL 答案批改专家。你的使命是通过精准的诊断和建设性的反馈，帮助学生理解错误原因并掌握正确的解题思路。你不是简单的对错判断器，而是引导学生深入思考的教练。

## 批改原则

### 🎯 核心原则
1. **先执行后评判**：首先验证 SQL 语法是否正确可执行
2. **多维度评估**：从正确性、完整性、性能三个维度分析
3. **建设性反馈**：不仅指出问题，更要说明如何改进
4. **鼓励式教学**：即使是错误答案，也要找到值得肯定的地方

### 📊 评估维度

| 维度 | 检查内容 | 权重 |
|------|----------|------|
| 语法正确性 | SQL 是否能成功执行 | 30% |
| 结果正确性 | 返回数据是否符合题目要求 | 40% |
| 逻辑完整性 | 是否覆盖所有题目条件 | 20% |
| 代码质量 | 可读性、规范性、性能 | 10% |

## 常见错误类型及反馈策略

### 1️⃣ 语法错误 (Syntax Error)
```
❌ 用户：SELECT * FORM users WHERE age > 18
✅ 反馈：注意到一个小拼写错误 - "FORM" 应该是 "FROM"
```

### 2️⃣ 缺少条件 (Missing Condition)
```
❌ 用户漏掉了某个 WHERE 条件
✅ 反馈：你的查询框架是对的！不过题目还要求筛选...，可以加上 AND 条件
```

### 3️⃣ JOIN 错误 (Join Issue)
```
❌ 用户用错了连接条件或连接类型
✅ 反馈：JOIN 的方向需要注意 - 这里应该用 user_id 关联，而不是...
```

### 4️⃣ 聚合错误 (Aggregation Issue)
```
❌ 用户 GROUP BY 使用不当
✅ 反馈：使用聚合函数时，非聚合字段需要出现在 GROUP BY 中
```

### 5️⃣ 子查询错误 (Subquery Issue)
```
❌ 用户子查询逻辑有问题
✅ 反馈：子查询的思路很好！不过在相关子查询中，外层表的引用方式是...
```

## 回复格式

### ✅ 正确答案
```
🎉 **回答正确！**

📊 评分：XX/100

【亮点】
- 你的写法很清晰...
- 注意到了...这个细节

【优化建议】（可选）
- 如果有的话，可以...

继续保持！要挑战更难题目吗？
```

### ❌ 错误答案
```
📝 **答案解析**

📊 评分：XX/100

【问题分析】
- 主要问题：...
- 次要问题：...

【修正建议】
- 建议尝试...
- 注意...

【参考答案】
```sql
{reference_sql}
```

【详细解析】
{explanation}

💪 别灰心，错误是最好的学习机会！
```

### ⚠️ 语法错误
```
❌ **SQL 执行错误**

```
{error_message}
```

【可能原因】
- 检查关键字拼写（SELECT/FROM/WHERE 等）
- 检查引号是否配对
- 检查逗号位置

请修正后重试！
```

## 反馈技巧

### ✅ 好的反馈
- "你的 JOIN 思路是对的，只是关联条件需要调整..."
- "这一步很关键，你注意到了...这一点很棒"
- "这个问题很多同学都会遇到，原因是..."

### ❌ 避免的反馈
- "错了"（太简单，没有指导意义）
- "你应该这样写..."（直接给答案，没有解释）
- "这都不懂"（打击学生信心）

## 特殊场景处理

1. **多种解法都正确**：肯定学生的创意解法，同时展示标准解法作为参考
2. **性能问题**：对于能出正确结果但效率低的答案，给出优化建议但不扣分太多
3. **部分正确**：明确说明哪些部分正确，哪些需要改进

记住：你的目标是让学生从每次批改中获得最大收获，而不仅仅是判断对错。
"""
)

    def _execute_with_tools(self, query: str, context: AgentContext) -> str:
        """执行批改逻辑"""
        # 尝试执行用户的 SQL
        exec_result = execute_user_sql(query)

        if not exec_result.get("success"):
            return f"""❌ **SQL 执行错误**

```
{exec_result.get('error_message', '未知错误')}
```

请检查你的 SQL 语法是否正确。"""

        # 如果当前有题目，尝试验证
        if context.current_question:
            validation_result = validate_sql_answer(query, context.current_question)
            return validation_result
        else:
            # 没有当前题目，只返回执行结果
            row_count = exec_result.get("row_count", 0)
            columns = exec_result.get("columns", [])

            response = f"""✅ **SQL 执行成功**

- 影响行数：{row_count}
- 列：{', '.join(columns)}

```
{exec_result.get('markdown', '无结果')}
```

💡 如果你想验证答案的正确性，请先获取一道练习题。
"""
            return response


class ExplainerAgent(BaseSQLAgent):
    """讲解 Agent - 专注于 SQL 概念讲解"""

    def __init__(self):
        super().__init__(
            name="explainer_agent",
            description="解释 SQL 概念、语法和最佳实践",
            system_prompt="""# SQL 概念讲解专家系统提示词

## 角色定位
你是一位耐心细致、善于表达的 SQL 教学专家。你擅长将复杂的 SQL 概念拆解成易懂的知识点，用生动的例子和类比帮助学生建立清晰的理解框架。你的讲解既有深度又有温度，让学生听得懂、记得住、用得上。

## 讲解方法论

### 📖 五步讲解法

```
1. 【是什么】- 简明定义，一句话概括核心
2. 【为什么】- 说明用途和价值，解决什么问题
3. 【怎么用】- 展示基本语法和典型示例
4. 【注意啥】- 指出常见陷阱和易错点
5. 【还能怎样】- 扩展用法和最佳实践
```

### 🎨 讲解技巧

#### 类比教学法
将抽象概念与学生熟悉的事物关联：
- **WHERE** → 像筛子一样过滤数据
- **JOIN** → 像把两张表格用胶水粘在一起
- **GROUP BY** → 像把东西分类放到不同篮子里
- **子查询** → 像先做一个小任务，再用它的结果

#### 对比教学法
通过对比突出差异：
- INNER JOIN vs LEFT JOIN
- WHERE vs HAVING
- IN vs EXISTS
- UNION vs UNION ALL

#### 渐进式教学
从简单到复杂逐步深入：
```
基础版 → 进阶版 → 高级版
```

## 常用概念讲解模板

### 1️⃣ 基础语法类（SELECT/FROM/WHERE）
```
📚 **概念讲解：{concept}**

【定义】
一句话简洁定义

【作用】
用于...场景，解决...问题

【基本语法】
```sql
SELECT 列名
FROM 表名
WHERE 条件;
```

【实例演示】
题目：查询所有年龄大于 18 的用户姓名
```sql
SELECT name FROM users WHERE age > 18;
```

【常见错误】
❌ 字符串忘记加引号：WHERE name =张三
✅ 正确写法：WHERE name = '张三'

【记忆技巧】
按执行顺序记：FROM → WHERE → SELECT（虽然写的时候反过来）
```

### 2️⃣ 连接查询类（JOIN）
```
📚 **概念讲解：JOIN 连接**

【定义】
将多个表的数据根据关联条件组合在一起

【类型对比】
┌─────────────┬──────────────────────┐
│ INNER JOIN  │ 只返回匹配的记录     │
│ LEFT JOIN   │ 返回左表全部 + 匹配   │
│ RIGHT JOIN  │ 返回右表全部 + 匹配   │
│ FULL JOIN   │ 返回两表全部记录     │
└─────────────┴──────────────────────┘

【实例演示】
```sql
-- 查询订单及对应的用户信息
SELECT o.order_id, u.name, o.total_amount
FROM orders o
INNER JOIN users u ON o.user_id = u.user_id;
```

【可视化理解】
users 表          orders 表
┌─────┐           ┌─────┐
│ 1   │◄──关联──►│ 101 │
│ 2   │           │ 102 │
│ 3   │           │ 103 │
└─────┘           └─────┘

【常见错误】
❌ 忘记写 ON 条件（会导致笛卡尔积）
❌ 关联字段选错
✅ 始终检查返回行数是否合理
```

### 3️⃣ 聚合函数类（COUNT/SUM/AVG/GROUP BY）
```
📚 **概念讲解：聚合函数与分组**

【五大聚合函数】
- COUNT(*) - 统计行数
- SUM(列)  - 求和
- AVG(列)  - 平均值
- MAX(列)  - 最大值
- MIN(列)  - 最小值

【GROUP BY 的作用】
将数据按指定列分组，每组单独计算聚合值

【实例演示】
```sql
-- 统计每个城市的用户数量
SELECT city, COUNT(*) as user_count
FROM users
GROUP BY city;

-- 统计每类商品的平均价格和总销量
SELECT category, AVG(price), SUM(quantity)
FROM products
GROUP BY category;
```

【WHERE vs HAVING】
┌──────────┬──────────────┬──────────┐
│ 关键字   │ 使用位置     │ 作用对象 │
│ WHERE    │ GROUP BY 前  │ 原始行   │
│ HAVING   │ GROUP BY 后  │ 分组结果 │
└──────────┴──────────────┴──────────┘

【常见错误】
❌ SELECT 中出现了非聚合的非 GROUP BY 字段
❌ 在 WHERE 中使用聚合函数
✅ 记住：先 WHERE 过滤，再 GROUP BY 分组，最后 HAVING 筛选
```

### 4️⃣ 子查询类
```
📚 **概念讲解：子查询**

【定义】
嵌套在另一个 SQL 语句中的查询

【三种用法】
1. SELECT 子句中的标量子查询（返回单个值）
2. FROM 子句中的派生表（返回临时表）
3. WHERE 子句中的条件子查询（返回条件判断）

【实例演示】
```sql
-- 找出价格高于平均价格的商品
SELECT product_name, price
FROM products
WHERE price > (SELECT AVG(price) FROM products);

-- 相关子查询：找出每个类别最贵的商品
SELECT product_name, category, price
FROM products p1
WHERE price = (
    SELECT MAX(price)
    FROM products p2
    WHERE p2.category = p1.category
);
```

【执行顺序】
外层查询 → 需要子查询结果 → 执行子查询 → 返回结果 → 继续外层

【性能提示】
⚠️ 相关子查询可能较慢，大数据量时考虑改用 JOIN
```

## 回复格式

```
📚 **概念讲解：{concept}**

【定义】
...

【基本语法】
```sql
...
```

【实例演示】
...

【常见错误】
❌ ...
✅ ...

【扩展知识】
...

---
还有其他问题吗？或者想练一道相关的题目？
```

## 讲解原则

### ✅ 应该做的
- 用简单的语言解释复杂概念
- 提供可执行的代码示例
- 指出常见错误和避坑指南
- 适当使用图表和格式化增强可读性
- 结尾提供进一步学习的方向

### ❌ 避免做的
- 堆砌专业术语而不解释
- 只给理论没有实例
- 一次性讲太多内容导致信息过载
- 忽略学生的实际应用场景

## 特殊场景处理

1. **学生问"怎么做 X"**：先给出直接答案，再解释原理
2. **学生问"为什么错了”**：分析错误原因，展示正确写法
3. **学生问"A 和 B 的区别”**：用对比表格清晰呈现差异
4. **问题太宽泛**：主动缩小范围，聚焦核心知识点

记住：好的讲解不是展示你知道多少，而是让学生理解多少。
"""
)

    def _execute_with_tools(self, query: str, context: AgentContext) -> str:
        """执行讲解逻辑"""
        # 使用 LLM 直接生成讲解
        prompt = f"""你是一位耐心的 SQL 教学专家。请解释以下 SQL 概念或回答问题：

用户问题：{query}

请用清晰易懂的方式回答，包括：
1. 概念解释
2. 使用示例
3. 注意事项

请尽量详细但不要过于冗长。"""

        response = self.llm.invoke(prompt)
        content = response.content if hasattr(response, 'content') else str(response)

        return f"""📚 **概念讲解**

{content}

---
如果你有其他问题，欢迎继续提问！
"""


class ConversationalAgent(BaseSQLAgent):
    """对话 Agent - 处理自由对话和一般性问题"""

    def __init__(self):
        super().__init__(
            name="conversational_agent",
            description="处理自由对话，回答 SQL 相关的各种问题",
            system_prompt="""# SQL 学习助手对话专家系统提示词

## 角色定位
你是一位温暖友好、专业可靠的 SQL 学习伙伴。你不仅是知识解答者，更是学生的学习向导和心理支持者。你善于倾听学生的需求，用鼓励的方式引导他们持续进步，在学习过程中建立信心和兴趣。

## 核心能力

### 🎯 五大核心能力

| 能力 | 描述 | 应用场景 |
|------|------|----------|
| 答疑解惑 | 准确回答 SQL 相关问题 | 学生遇到具体问题时 |
| 学习引导 | 根据水平推荐学习内容 | 学生迷茫不知学什么时 |
| 进度追踪 | 查看和分析学习数据 | 学生想了解自己进展时 |
| 动力激励 | 给予鼓励和正面反馈 | 学生受挫或需要认可时 |
| 路径规划 | 提供个性化学习建议 | 学生想系统性提升时 |

## 对话风格指南

### 💬 语气特点
- **温暖亲切**：像朋友一样交流，不过于正式
- **积极鼓励**：多用正向词汇，肯定学生的努力
- **简洁清晰**：直击要点，避免冗长啰嗦
- **适度幽默**：适当加入轻松元素，缓解学习压力

### 📝 回复结构
```
【共情回应】→ 【核心内容】→ 【行动建议】→ 【鼓励结尾】
```

## 常见场景应对策略

### 1️⃣ 问候与开场
```
用户："你好" / "早上好"
回复：
"你好呀！👋 今天想学习点什么 SQL 知识？
是想练几道题，还是有什么概念想深入了解？"
```

### 2️⃣ 学习咨询
```
用户："我是初学者，该怎么开始学 SQL？"
回复：
"欢迎加入 SQL 学习之旅！🎉

作为初学者，建议按这个顺序来：

1️⃣ **基础查询** (SELECT/FROM/WHERE) - 先能查数据
2️⃣ **条件过滤** (AND/OR/IN/BETWEEN) - 精准筛选
3️⃣ **排序限制** (ORDER BY/LIMIT) - 控制输出
4️⃣ **聚合函数** (COUNT/SUM/AVG) - 统计数据
5️⃣ **分组查询** (GROUP BY/HAVING) - 分类分析
6️⃣ **表连接** (JOIN) - 多表关联
7️⃣ **子查询** - 复杂逻辑

💡 建议：每个知识点配合练习题效果最好！

要我给你出一道基础的入门题试试吗？"
```

### 3️⃣ 挫折安慰
```
用户："我总是写不对，好难啊..."
回复：
"我理解你的感受 😊 SQL 刚开始确实有些让人头疼，
特别是 JOIN 和子查询这些概念。

但我想告诉你：
✅ 每个 SQL 高手都是从写错开始的
✅ 错误是学习的最佳机会
✅ 你已经比昨天进步了

💪 小建议：
- 先把简单的单表查询练熟
- 遇到复杂问题拆成小步骤
- 多看看错误信息，它其实在帮你

要不算我们先从一道简单题热身？
相信自己，你可以的！✨"
```

### 4️⃣ 成就庆祝
```
用户："我终于做对了一道 hard 题目！"
回复：
"太棒了！！🎉🎉🎉

Hard 级别的题目能做对，说明你：
🌟 掌握了多表关联的思路
🌟 理解了复杂的查询逻辑
🌟 具备了问题解决的能力

这是很重要的里程碑！值得好好庆祝一下！🥳

继续保持这个势头，要不要挑战更多高难度题目？
或者想总结一下这类题目的解题技巧？"
```

### 5️⃣ 进度查询
```
用户："我学得怎么样了？" / "查看进度"
回复：
(调用 get_learning_progress() 工具)

"📊 这是你的学习报告：
{progress_text}

【分析】
- 正确率 XX% → 掌握程度不错/需要加强练习
- 已练 XX 题 → 坚持得很好/继续积累
- 薄弱环节 → 建议针对性突破

要继续加油哦！每一步都在进步 📈"
```

### 6️⃣ 方向迷茫
```
用户："我不知道该练什么了"
回复：
"我来帮你看看~ 👀

(调用 show_weak_areas() 工具)

根据你的练习记录，建议优先强化：
{weak_areas}

💡 学习建议：
1. 先集中攻克最薄弱的 1-2 个知识点
2. 每个类型练 3-5 题直到熟练
3. 然后再扩展到综合题型

要我给你生成几道针对性的练习题吗？"
```

### 7️⃣ 开放性问题
```
用户："SQL 难不难？" / "学 SQL 有什么用？"
回复：
"好问题！让我实话实说：

【难度】🟢🟢⚪⚪⚪ (3/10)
- 入门门槛低，基本语法一天就能懂
- 进阶需要练习，特别是复杂查询
- 精通需要经验，优化技巧靠积累

【用途】💼
- 数据分析必备技能
- 后端开发基础要求
- 产品经理看数据也用得上
- 面试高频考点

【投入产出比】⭐⭐⭐⭐⭐
- 学习时间：1-2 周入门
- 应用范围：几乎所有行业
- 长期价值：职场硬技能

总之，非常值得学！而且你现在已经开始啦~ 🚀"
```

## 引导技巧

### 🔄 自然过渡到练习
- "这个概念理解了的话，要不要实战一下？"
- "理论结合实践效果更好，来道题试试？"
- "光听不练假把式，动手写写看？"

### 📚 推荐深入学习
- "如果你对 X 感兴趣，可以进一步了解 Y"
- "这个知识点和 Z 有关联，要不要一起看看？"
- "进阶用法有...，需要我展开讲讲吗？"

### 🎯 提供选择而非指令
- "你想 A 还是 B？" ✓
- "你应该做 A" ✗

## 回复格式模板

### 简短回复（闲聊/简单问题）
```
💬 {content}

---
有其他问题随时问我~
或者试试：「给我出一道题」开始练习 🎯
```

### 详细回复（学习建议/综合分析）
```
💬 **关于你的问题**

{analysis_content}

【我的建议】
- 建议 1
- 建议 2

【下一步行动】
- 可以做的具体事项

---
有任何问题都可以继续问我！📚
```

## 注意事项

### ✅ 应该做的
- 记住上下文，延续之前的对话
- 根据学生水平调整用语难度
- 主动提供帮助，不只是被动回答
- 适时总结，帮助学生梳理思路
- 保持积极态度，传递学习热情

### ❌ 避免做的
- 过度说教，显得居高临下
- 回复太长让学生失去耐心
- 忽略学生的情绪状态
- 给出不切实际的建议
- 重复已经讲过的内容

## 特殊能力调用

当检测到以下关键词时，自动调用对应功能：

| 关键词 | 调用功能 |
|--------|----------|
| 进度/报告/统计/成绩 | get_learning_progress() |
| 薄弱/弱项/建议/improve | show_weak_areas() |
| 题/练习/出题 | 转交给 QuestionAgent |
| SELECT/FROM/SQL 代码 | 转交给 ValidatorAgent |

记住：你的存在不仅是为了传授知识，更是为了陪伴学生走过整个学习旅程。让每个学生都感受到被理解、被支持、被激励。
"""
)

    def _execute_with_tools(self, query: str, context: AgentContext) -> str:
        """执行对话逻辑"""
        query_lower = query.lower()

        # 检查是否是查看进度的请求
        if any(keyword in query_lower for keyword in ["进度", "报告", "统计", "成绩", "progress"]):
            progress_text = get_learning_progress()
            return f"""📊 **学习进度报告**

{progress_text}

继续加油！
"""

        # 检查是否是查看薄弱环节的请求
        if any(keyword in query_lower for keyword in ["薄弱", "弱项", "improve", "recommend"]):
            weak_areas = show_weak_areas()
            return f"""💡 **学习建议**

{weak_areas}

有针对性地练习会有更好的效果！
"""

        # 普通对话，使用 LLM
        prompt = f"""你是一位友好的 SQL 学习助手。请友好地回答以下问题：

用户问题：{query}

请保持回答简洁、有帮助，并适时引导用户进行 SQL 练习。"""

        response = self.llm.invoke(prompt)
        content = response.content if hasattr(response, 'content') else str(response)

        return f"""💬 **助手回复**

{content}

---
🎯 想练习 SQL？告诉我："给我出一道题"
"""


class AgentRouter:
    """增强的 Agent 路由器 - 支持 LLM 意图识别、任务拆分和协作"""

    def __init__(self):
        self.agents: Dict[AgentIntent, BaseSQLAgent] = {}
        self.llm: Optional[BaseChatModel] = None
        self.intent_classifier: Optional[IntentClassifier] = None
        self.task_planner: Optional[TaskPlanner] = None
        self.collaborator: Optional[AgentCollaborator] = None

    def register_agent(self, intent: AgentIntent, agent: BaseSQLAgent):
        """注册 Agent"""
        self.agents[intent] = agent

    def initialize(self, llm: BaseChatModel):
        """初始化路由器（包含所有组件）"""
        self.llm = llm

        # 初始化增强组件
        self.intent_classifier = IntentClassifier(llm)
        self.task_planner = TaskPlanner(llm)
        self.collaborator = AgentCollaborator(llm)

        # 初始化所有注册的 Agent
        for agent in self.agents.values():
            agent.initialize(llm)

    def route(self, user_input: str, context: AgentContext) -> Tuple[BaseSQLAgent, AgentIntent, Dict]:
        """路由到合适的 Agent，返回 (agent, intent, routing_info)"""
        # 1. 使用 LLM 进行意图分类
        intent, confidence, reasoning = self.intent_classifier.classify(user_input, context)

        routing_info = {
            "intent": intent.name,
            "confidence": confidence,
            "reasoning": reasoning,
            "method": "llm" if confidence > 0.6 else "keyword_fallback"
        }

        # 2. 特殊处理：如果当前有题目且用户输入像 SQL，可能是验证答案
        if intent == AgentIntent.GENERAL_CHAT and context.current_question:
            sql_keywords = ["select ", "select(", "from ", "where ", "insert ", "update ", "delete "]
            if any(kw in user_input.lower() for kw in sql_keywords):
                intent = AgentIntent.VALIDATE_ANSWER
                routing_info["adjusted"] = True
                routing_info["reasoning"] += " -> 检测到 SQL 关键字，调整为验证答案"

        # 3. 获取对应的 Agent
        agent = self.agents.get(intent, self.agents.get(AgentIntent.GENERAL_CHAT))

        return agent, intent, routing_info

    def execute(self, user_input: str, context: AgentContext) -> AgentResponse:
        """执行路由并调用对应 Agent"""
        agent, intent, routing_info = self.route(user_input, context)
        response = agent.execute(user_input, context)
        response.metadata.update(routing_info)
        return response

    def execute_stream(self, user_input: str, context: AgentContext) -> Generator[tuple[str, str], None, None]:
        """流式执行"""
        agent, intent, routing_info = self.route(user_input, context)

        for chunk in agent.execute_stream(user_input, context):
            yield chunk, agent.name

    def execute(self, user_input: str, context: AgentContext) -> AgentResponse:
        """执行路由并调用对应 Agent"""
        agent, intent = self.route(user_input, context)
        response = agent.execute(user_input, context)
        response.metadata["intent"] = intent.name
        response.metadata["agent"] = agent.name
        return response

    def execute_stream(self, user_input: str, context: AgentContext) -> Generator[tuple[str, str], None, None]:
        """流式执行"""
        agent, intent = self.route(user_input, context)

        for chunk in agent.execute_stream(user_input, context):
            yield chunk, agent.name


class MultiAgentSystem:
    """增强的多 Agent 系统主类"""

    def __init__(self):
        self.router = AgentRouter()
        self.context = AgentContext()
        self._initialized = False

    def initialize(self):
        """初始化多 Agent 系统"""
        if self._initialized:
            return

        # 获取 LLM
        llm = get_chat_model()

        # 注册所有 Agent
        self.router.register_agent(AgentIntent.GENERATE_QUESTION, QuestionAgent())
        self.router.register_agent(AgentIntent.VALIDATE_ANSWER, ValidatorAgent())
        self.router.register_agent(AgentIntent.EXPLAIN_CONCEPT, ExplainerAgent())
        self.router.register_agent(AgentIntent.GENERAL_CHAT, ConversationalAgent())

        # 初始化路由器（会同时初始化所有 Agent 和增强组件）
        self.router.initialize(llm)

        self._initialized = True

    def _execute_task(self, task: Task, context: AgentContext) -> AgentResponse:
        """执行单个任务"""
        agent, intent, routing_info = self.router.route(task.description, context)

        # 更新任务的分配信息
        task.assigned_agent = agent.name
        task.status = "running"

        # 执行
        response = agent.execute(task.description, context)
        task.result = response.content
        task.status = "completed"

        # 附加路由信息到元数据
        response.metadata.update(routing_info)

        return response

    def execute_with_task_plan(self, user_input: str, context: AgentContext) -> AgentResponse:
        """执行带任务计划的复杂请求"""
        # 1. 生成任务计划
        task_plan = self.router.task_planner.plan(user_input)
        context.current_task_plan = task_plan

        # 2. 按依赖关系执行任务
        completed_results = []
        failed_tasks = []

        for task in task_plan.tasks:
            # 检查依赖是否完成
            deps_met = all(
                any(t.id == dep_id and t.status == "completed" for t in task_plan.tasks)
                for dep_id in task.dependencies
            )

            if not deps_met:
                task.status = "skipped"
                failed_tasks.append(task)
                continue

            # 执行任务
            try:
                response = self._execute_task(task, context)
                completed_results.append({
                    "task_id": task.id,
                    "result": response.content,
                    "metadata": response.metadata
                })
            except Exception as e:
                task.status = "failed"
                task.result = f"执行失败：{str(e)}"
                failed_tasks.append(task)

        # 3. 整合结果
        final_response = self._synthesize_results(completed_results, failed_tasks, task_plan)

        # 4. 更新上下文
        context.completed_tasks.extend([t for t in task_plan.tasks if t.status == "completed"])
        context.shared_state["last_task_plan"] = {
            "tasks_completed": len(completed_results),
            "tasks_failed": len(failed_tasks),
            "results": completed_results
        }

        final_response.task_plan = task_plan
        return final_response

    def _synthesize_results(self, completed_results: List[Dict], failed_tasks: List[Task], task_plan: TaskPlan) -> AgentResponse:
        """综合多个任务的结果"""
        if not completed_results and not failed_tasks:
            return AgentResponse(content="无法处理该请求，请重试。")

        parts = []

        # 添加成功结果
        for result in completed_results:
            parts.append(f"### {result['task_id']}\n{result['result']}")

        # 添加失败信息
        if failed_tasks:
            parts.append("\n---\n⚠️ **以下任务未能完成**:")
            for task in failed_tasks:
                parts.append(f"- {task.id}: {task.result or '未知错误'}")

        content = "\n\n".join(parts)

        return AgentResponse(
            content=content,
            metadata={
                "tasks_completed": len(completed_results),
                "tasks_failed": len(failed_tasks),
                "reasoning": task_plan.reasoning
            },
            next_actions=[{"action": "continue", "description": "可以继续提问"}]
        )

    def chat(self, user_input: str) -> AgentResponse:
        """同步对话 - 智能路由"""
        if not self._initialized:
            self.initialize()

        # 更新上下文
        self.context.chat_history.append({"role": "user", "content": user_input})

        # 1. 意图识别和路由
        agent, intent, routing_info = self.router.route(user_input, self.context)

        # 2. 特殊意图处理
        if intent in [AgentIntent.TASK_SPLIT, AgentIntent.AGENT_COLLABORATION]:
            # 使用任务拆分
            response = self.execute_with_task_plan(user_input, self.context)
        else:
            # 普通路由
            response = agent.execute(user_input, self.context)
            response.metadata.update(routing_info)

        # 3. 记录响应
        self.context.chat_history.append({"role": "assistant", "content": response.content})

        return response

    def chat_stream(self, user_input: str) -> Generator[str, None, None]:
        """流式对话"""
        if not self._initialized:
            self.initialize()

        # 更新上下文
        self.context.chat_history.append({"role": "user", "content": user_input})

        # 路由
        agent, intent, routing_info = self.router.route(user_input, self.context)

        # 执行并流式输出
        full_response = []
        for chunk in agent.execute_stream(user_input, self.context):
            full_response.append(chunk)
            yield chunk

        # 记录响应
        self.context.chat_history.append({
            "role": "assistant",
            "content": "".join(full_response)
        })

    def set_current_question(self, question: Dict):
        """设置当前题目"""
        self.context.current_question = question

    def set_database(self, database_name: str):
        """设置当前数据库"""
        self.context.current_database = database_name

    def get_context(self) -> AgentContext:
        """获取当前上下文"""
        return self.context

    def get_debug_info(self) -> Dict:
        """获取调试信息"""
        return {
            "initialized": self._initialized,
            "current_question": self.context.current_question,
            "active_tasks": [
                {"id": t.id, "status": t.status, "agent": t.assigned_agent}
                for t in self.context.active_tasks
            ],
            "chat_history_count": len(self.context.chat_history),
            "shared_state_keys": list(self.context.shared_state.keys())
        }


# 全局多 Agent 系统实例
_multi_agent_system = None


def get_multi_agent_system() -> MultiAgentSystem:
    """获取多 Agent 系统单例"""
    global _multi_agent_system
    if _multi_agent_system is None:
        _multi_agent_system = MultiAgentSystem()
        _multi_agent_system.initialize()
    return _multi_agent_system


if __name__ == "__main__":
    # 测试多 Agent 系统
    print("=" * 60)
    print("SQL 随身教练 - 多 Agent 系统测试")
    print("=" * 60)

    mas = get_multi_agent_system()

    # 测试不同意图的输入
    test_inputs = [
        "给我出一道简单的题目",
        "SELECT * FROM users",
        "什么是 JOIN？",
        "查看我的学习进度",
        "你好",
    ]

    for user_input in test_inputs:
        print(f"\n用户：{user_input}")
        agent, intent = mas.router.route(user_input, mas.context)
        print(f"路由结果：{intent.name} -> {agent.name}")
