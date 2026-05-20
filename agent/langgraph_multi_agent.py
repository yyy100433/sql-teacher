"""
基于 LangGraph 的高级多 Agent 系统

架构特点：
1. 图状态机 (State Machine) - 可视化 Agent 执行流程
2. 条件路由 (Conditional Routing) - 动态决定下一个节点
3. 循环与迭代 (Cycles & Loops) - 支持自我修正、多轮优化
4. 人类反馈循环 (Human-in-the-loop) - 可暂停等待用户确认
5. 持久化检查点 (Checkpointer) - 支持对话历史恢复
6. 工具调用 (Tool Calling) - Agent 自主调用外部工具

架构设计:
```
                    ┌─────────────────┐
                    │   START         │
                    └────────┬────────┘
                             │
                    ┌────────▼────────┐
                    │  RouterNode     │◄───┐
                    │  (意图识别)      │    │
                    └────────┬────────┘    │
           ┌─────┬─────┬─────┴─────┬─────┐│
           │     │     │           │     ││
    ┌──────▼┐ ┌─▼────┐┌─▼────────┐┌─▼──┐││
    │Question│ │Valid │ │ Explain  │ │Chat│││
    │ Generator││ator │ │          │ │Agent││
    └──────┬┐ └──┬───┘└──────────┘└──┬──┘│
           │     │                   │   │
           └─────┼───────────────────┼───┘
                 │                   │
          ┌──────▼────────┐   ┌─────▼──────┐
          │ RefineNode    │   │ MemoryNode │
          │ (结果优化)     │   │ (记忆更新)  │
          └──────┬────────┘   └─────┬──────┘
                 │                   │
                 └────────┬──────────┘
                          │
                   ┌──────▼──────┐
                   │    END      │
                   └─────────────┘
```
"""

from typing import TypedDict, List, Dict, Any, Annotated, Optional
from dataclasses import dataclass, field
from enum import Enum, auto
import json
import operator

from langchain_core.messages import HumanMessage, AIMessage, BaseMessage, SystemMessage
from langchain_core.tools import tool
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver

# 导入项目依赖
from model.factory import get_chat_model
from services.sql.sql_tools import (
    get_schema_info,
    generate_new_question,
    validate_sql_answer,
    execute_user_sql,
    get_learning_progress,
    show_weak_areas,
)


# ==================== 状态定义 ====================

class AgentType(Enum):
    """Agent 类型枚举"""
    ROUTER = "router"
    QUESTION_GENERATOR = "question_generator"
    VALIDATOR = "validator"
    EXPLAINER = "explainer"
    CONVERSATIONAL = "conversational"
    REFINER = "refiner"
    MEMORY = "memory"


class SQLAgentState(TypedDict):
    """LangGraph 状态定义"""
    # 用户输入和响应
    user_input: str
    response: str

    # 路由信息
    intent: str
    confidence: float
    reasoning: str

    # 上下文
    messages: Annotated[List[BaseMessage], operator.add]
    current_question: Optional[Dict]
    current_database: str

    # 中间结果
    validation_result: Optional[Dict]
    generated_question: Optional[Dict]

    # 元数据
    metadata: Dict
    iteration_count: int


# ==================== 工具定义 ====================

@tool
def generate_sql_question(difficulty: str = "medium", question_type: Optional[str] = None) -> Dict:
    """生成 SQL 练习题

    Args:
        difficulty: 难度等级 (easy/medium/hard)
        question_type: 题目类型 (select/filter/join/aggregation/group_by/subquery)
    """
    return generate_new_question(difficulty=difficulty, question_type=question_type)


@tool
def validate_user_answer(user_sql: str, reference_question: Optional[Dict] = None) -> Dict:
    """验证用户 SQL 答案

    Args:
        user_sql: 用户提交的 SQL 语句
        reference_question: 参考题目（可选）
    """
    # 先执行 SQL 检查语法
    exec_result = execute_user_sql(user_sql)
    if not exec_result.get("success"):
        return {
            "correct": False,
            "feedback": f"SQL 执行错误：{exec_result.get('error_message')}",
            "score": 0
        }

    # 如果有题目，进行完整验证
    if reference_question:
        return validate_sql_answer(user_sql, reference_question)

    return {
        "correct": True,
        "feedback": "SQL 执行成功",
        "score": 100,
        "result": exec_result.get("markdown", "")
    }


@tool
def explain_sql_concept(concept: str) -> str:
    """解释 SQL 概念

    Args:
        concept: 需要解释的 SQL 概念或语法
    """
    llm = get_chat_model()
    prompt = f"""请详细解释以下 SQL 概念：

概念：{concept}

请包含以下内容：
1. 定义和用途
2. 基本语法
3. 实际示例
4. 注意事项

请用清晰易懂的方式讲解。"""

    response = llm.invoke([HumanMessage(content=prompt)])
    return response.content


@tool
def get_user_progress() -> str:
    """获取用户学习进度"""
    return get_learning_progress()


@tool
def get_database_schema() -> str:
    """获取当前数据库结构信息"""
    return get_schema_info()


# 工具集合
TOOLS = [
    generate_sql_question,
    validate_user_answer,
    explain_sql_concept,
    get_user_progress,
    get_database_schema,
]


# ==================== Agent 节点 ====================

class RouterAgent:
    """路由 Agent - 意图识别和任务分发

    职责：精准识别用户意图并提取相关参数
    特点：多层语义理解 + 关键词匹配双重保障
    """

    def __init__(self):
        self.llm = get_chat_model()

        # 意图分类 Prompt - 增强版
        self.intent_prompt = """你是一位 SQL 学习平台的智能路由专家，负责精准识别用户意图并将其分发给最合适的处理模块。

## 可用意图类型定义

| 意图 | 触发条件 | 示例输入 |
|------|----------|----------|
| generate_question | 用户想要练习 SQL | "出一道题"、"我想做题"、"给我个练习" |
| validate_answer | 用户提交 SQL 等待验证 | "我的答案对不对"、"批改一下"、"这个 SQL 是否正确" |
| explain_concept | 用户询问 SQL 概念/语法 | "什么是 JOIN"、"解释 GROUP BY"、"HAVING 怎么用" |
| check_progress | 用户查询学习状态 | "我的进度"、"学习报告"、"统计一下" |
| general_chat | 闲聊或无法归类的问题 | "你好"、"谢谢"、"再见" |

## 难度识别规则
- easy/easy/简单 → "easy"
- medium/medium/中等 → "medium"
- hard/hard/困难/挑战/难 → "hard"

## 题目类型识别
常见类型关键词映射：
- SELECT/查询/查找 → "select"
- WHERE/过滤/筛选/条件 → "filter"
- JOIN/连接/关联 → "join"
- SUM/COUNT/AVG/聚合 → "aggregation"
- GROUP BY/分组 → "group_by"
- 子查询/嵌套查询 → "subquery"

## 输出要求
返回严格的 JSON 格式，不要包含 Markdown 标记或其他文字：
{{
    "intent": "意图类型名称",
    "confidence": 0.0-1.0 的浮点数，
    "reasoning": "简洁的判断依据，不超过 50 字",
    "parameters": {{
        "difficulty": "easy|medium|hard|null",
        "question_type": "select|filter|join|aggregation|group_by|subquery|null",
        "concept_name": "概念名称|null"
    }}
}}

## 用户输入
{user_input}

## 你的分析结果（仅返回 JSON）"""

    def __call__(self, state: SQLAgentState) -> SQLAgentState:
        """执行意图识别"""
        user_input = state["user_input"]

        # 使用 LLM 进行意图识别
        from langchain_core.prompts import ChatPromptTemplate
        from langchain_core.output_parsers import JsonOutputParser

        prompt = ChatPromptTemplate.from_template(self.intent_prompt)
        chain = prompt | self.llm.with_structured_output(schema={
            "type": "object",
            "properties": {
                "intent": {"type": "string"},
                "confidence": {"type": "number"},
                "reasoning": {"type": "string"},
                "parameters": {"type": "object"}
            }
        })

        try:
            result = chain.invoke({"user_input": user_input})

            # 降级处理：如果结构化输出失败，使用关键词匹配
            if not result or "intent" not in result:
                result = self._keyword_fallback(user_input)

            return {
                "intent": result.get("intent", "general_chat"),
                "confidence": result.get("confidence", 0.5),
                "reasoning": result.get("reasoning", ""),
                "metadata": result.get("parameters", {})
            }
        except Exception as e:
            # 降级到关键词匹配
            fallback = self._keyword_fallback(user_input)
            return {
                "intent": fallback["intent"],
                "confidence": fallback["confidence"],
                "reasoning": fallback["reasoning"],
                "metadata": {}
            }

    def _keyword_fallback(self, user_input: str) -> Dict:
        """关键词匹配降级方案 - 增强版"""
        # 意图关键词映射（更丰富）
        intent_keywords = {
            "generate_question": [
                "出题", "新题", "练习", "做题", "给我一道", "来道题",
                "测试我", "考考我", "生成题目", "SQL 练习", "练一下"
            ],
            "validate_answer": [
                "答案", "验证", "批改", "对不对", "正确吗", "帮我看看",
                "这个 SQL", "我的写法", "执行结果", "提交答案"
            ],
            "explain_concept": [
                "解释", "讲解", "什么是", "为什么", "怎么用", "含义",
                "语法", "用法", "例子", "示例", "说明一下", "详细说"
            ],
            "check_progress": [
                "进度", "报告", "统计", "成绩", "学习情况", "完成情况",
                "做了多少", "正确率", "排名", "等级"
            ]
        }

        # 难度关键词
        difficulty_keywords = {
            "easy": ["简单", "easy", "初学", "入门", "基础的"],
            "medium": ["中等", "medium", "一般", "普通的"],
            "hard": ["困难", "hard", "难", "挑战", "高级", "复杂"]
        }

        # 类型关键词
        type_keywords = {
            "select": ["select", "查询", "查找", "获取", "查看所有"],
            "filter": ["where", "过滤", "筛选", "条件", "限制"],
            "join": ["join", "连接", "关联", "多表", "合并"],
            "aggregation": ["sum", "count", "avg", "聚合", "统计", "总计"],
            "group_by": ["group by", "分组", "分类统计"],
            "subquery": ["子查询", "嵌套", "内层", "inside"]
        }

        user_lower = user_input.lower()

        # 1. 先识别意图
        matched_intent = None
        matched_kw = None
        for intent, kw_list in intent_keywords.items():
            for kw in kw_list:
                if kw in user_lower:
                    matched_intent = intent
                    matched_kw = kw
                    break
            if matched_intent:
                break

        # 2. 提取难度
        difficulty = None
        for diff, kw_list in difficulty_keywords.items():
            for kw in kw_list:
                if kw in user_lower:
                    difficulty = diff
                    break
            if difficulty:
                break

        # 3. 提取类型
        q_type = None
        for qtype, kw_list in type_keywords.items():
            for kw in kw_list:
                if kw in user_lower:
                    q_type = qtype
                    break
            if q_type:
                break

        confidence = 0.85 if matched_intent else 0.6

        return {
            "intent": matched_intent or "general_chat",
            "confidence": confidence,
            "reasoning": f"关键词：{matched_kw}" if matched_kw else "未匹配到明确意图",
            "parameters": {
                "difficulty": difficulty,
                "question_type": q_type,
                "concept_name": None
            }
        }


class QuestionGeneratorAgent:
    """题目生成 Agent - 智能生成 SQL 练习题

    职责：根据用户需求和难度生成高质量的 SQL 练习题
    特点：上下文感知、渐进式难度、多样化题型
    """

    def __init__(self):
        self.llm = get_chat_model()
        # 系统提示词
        self.system_prompt = """你是一位专业的 SQL 教学专家，负责为不同水平的学习者设计高质量的练习题。

## 出题原则

1. **循序渐进**：从简单到复杂，逐步提升难度
2. **场景真实**：基于真实的业务场景设计问题
3. **目标明确**：每道题只考察一个核心知识点
4. **反馈及时**：提供清晰的提示和参考答案

## 难度分级标准

### Easy（初级）
- 单表查询
- 基础 SELECT + WHERE 过滤
- 简单的 ORDER BY / LIMIT
- 示例："查询所有年龄大于 18 岁的用户"

### Medium（中级）
- 多表 JOIN 操作
- GROUP BY 分组统计
- 聚合函数 (SUM/COUNT/AVG/MAX/MIN)
- HAVING 子句
- 示例："统计每个城市的订单数量和总金额"

### Hard（高级）
- 多重嵌套子查询
- 窗口函数 (ROW_NUMBER/RANK/SUM OVER)
- CTE（公共表表达式）
- 复杂条件组合
- 性能优化考量
- 示例："找出每个分类下销售额最高的前 3 个商品"

## 题目设计规范

1. **标题**：简洁描述题目核心
2. **背景**：说明业务场景
3. **要求**：清晰列出查询需求
4. **提示**：给出方向性建议（非完整答案）
5. **参考答案**：正确的 SQL 语句

请确保题目与数据库 schema 匹配，使用已存在的表和字段。"""

    def __call__(self, state: SQLAgentState) -> SQLAgentState:
        """生成题目 - 增强版"""
        parameters = state.get("metadata", {})

        # 确定难度（从参数或上下文推断）
        difficulty = parameters.get("difficulty") or "medium"
        if difficulty not in ["easy", "medium", "hard"]:
            difficulty = "medium"

        # 确定题型
        question_type = parameters.get("question_type")

        # 获取数据库 schema 以生成匹配的题目
        schema_info = get_schema_info()

        # 构建题目生成 Prompt
        prompt = f"""{self.system_prompt}

## 当前数据库结构
{schema_info}

## 用户请求
- 难度要求：{difficulty}
- 题型要求：{question_type or '不限制'}

## 任务
请生成一道符合上述要求的 SQL 练习题。

### 输出格式（纯文本，不要 JSON）
【题目】简短描述
【场景背景】业务背景说明
【查询要求】具体的查询需求
【参考答案提示】 hint 内容

---
注意：确保使用的表和字段都存在于上述 schema 中。"""

        # 调用 LLM 生成题目
        response = self.llm.invoke([
            SystemMessage(content=self.system_prompt),
            HumanMessage(content=prompt)
        ])

        # 使用已有的工具生成题目（作为备选）
        try:
            tool_question = generate_new_question(
                difficulty=difficulty,
                question_type=question_type
            )
            # 如果工具返回有效题目，使用它
            if tool_question and tool_question.get('question'):
                question = tool_question
            else:
                raise ValueError("Tool returned invalid question")
        except Exception as e:
            # 工具失败时回退到自定义生成
            question = {
                'difficulty': difficulty,
                'question_type': question_type or 'select',
                'question': response.content if hasattr(response, 'content') else str(response),
                'hint': '提示：考虑使用 SELECT 语句配合 WHERE 条件'
            }

        # 保存到状态
        state["current_question"] = question

        # 构建友好回复
        diff_display = {"easy": "初级", "medium": "中级", "hard": "高级"}.get(difficulty, difficulty)
        type_display = {
            "select": "基础查询", "filter": "条件过滤", "join": "多表连接",
            "aggregation": "聚合统计", "group_by": "分组分析", "subquery": "子查询"
        }.get(question_type, question_type) if question_type else "综合练习"

        response_text = f"""🎯 **新题目已生成**

<div style="display:flex;gap:10px;margin:10px 0;">
<span style="background:#e0e7ff;padding:4px 12px;border-radius:6px;font-size:13px;">{diff_display}</span>
<span style="background:#f0fdf4;padding:4px 12px;border-radius:6px;font-size:13px;">{type_display}</span>
</div>

**题目：**
{question.get('question', '')}

---
💡 **提示**：{question.get('hint', '暂无提示')}

---
✨ 写出你的 SQL 答案后，我可以帮你验证！"""

        return {
            "response": response_text,
            "generated_question": question
        }


class ValidatorAgent:
    """验证 Agent - 智能 SQL 答案验证与反馈

    职责：验证用户 SQL 答案并提供详细反馈
    特点：语法检查 + 语义验证 + 优化建议
    """

    def __init__(self):
        self.llm = get_chat_model()
        # 系统提示词
        self.feedback_prompt = """你是一位严格的 SQL 代码评审专家。

## 评估维度

1. **语法正确性**：SQL 语法是否符合标准
2. **逻辑正确性**：是否满足题目要求
3. **性能优化**：是否有更优的写法
4. **最佳实践**：是否符合编码规范

## 反馈格式
- ✅ 如果正确：肯定回答 + 亮点说明 + 可选优化建议
- ❌ 如果有错误：明确指出错误位置 + 解释原因 + 提供修正建议
- 💡 额外建议：性能、可读性等方面的改进"""

    def __call__(self, state: SQLAgentState) -> SQLAgentState:
        """验证答案 - 增强版"""
        user_sql = state["user_input"].strip()
        current_question = state.get("current_question")

        # 执行 SQL 检查语法
        exec_result = execute_user_sql(user_sql)

        if not exec_result.get("success"):
            # 语法错误
            error_msg = exec_result.get('error_message', '未知错误')
            response = f"""❌ **SQL 语法错误**

```sql
{self._highlight_error(user_sql, error_msg)}
```

**错误信息：**
```
{error_msg}
```

💡 **建议**：请检查 SQL 语法，确保关键字拼写正确，括号匹配。"""
            return {"response": response, "validation_result": {"correct": False, "error": error_msg}}

        # 语法正确，进行语义验证
        if current_question:
            # 有题目，进行完整验证
            validation = validate_sql_answer(user_sql, current_question)

            is_correct = "✅" in str(validation) or "正确" in str(validation)

            if is_correct:
                response = self._build_success_feedback(user_sql, validation, current_question)
            else:
                response = self._build_partial_feedback(user_sql, validation, current_question)
        else:
            # 没有题目，只返回执行结果
            response = self._build_execution_feedback(user_sql, exec_result)

        return {
            "response": response,
            "validation_result": {
                "correct": is_correct if current_question else True,
                "result": exec_result
            }
        }

    def _highlight_error(self, sql: str, error_msg: str) -> str:
        """标记错误位置（简化版）"""
        return sql

    def _build_success_feedback(self, user_sql: str, validation: any, question: Dict) -> str:
        """构建成功反馈"""
        result_preview = validation.get('result', '')[:200] if isinstance(validation, dict) else ''

        feedback = f"""🎉 **回答正确！**

<div style="background:#f0fdf4;padding:10px;border-radius:8px;margin:10px 0;">
<strong>✨ 你的答案：</strong>
<code>{user_sql[:80]}{'...' if len(user_sql) > 80 else ''}</code>
</div>

**执行结果预览：**
```
{result_preview}
```

---
💪 **继续保持！** 要挑战更难题目吗？"""

        # 添加优化建议
        if "reference_sql" in question and question["reference_sql"] != user_sql:
            feedback += f"""

---
🔧 **优化建议**（可选）：
```sql
{question['reference_sql']}
```
这两种写法都能得到正确结果，你的版本已经很好了！"""

        return feedback

    def _build_partial_feedback(self, user_sql: str, validation: any, question: Dict) -> str:
        """构建部分正确/错误反馈"""
        feedback_content = str(validation) if isinstance(validation, (str, dict)) else str(validation)

        response = f"""📝 **答案解析**

<div style="background:#fef3c7;padding:10px;border-radius:8px;margin:10px 0;">
<strong>⚠️ 当前答案存在问题</strong>
<p style="margin:5px 0 0 0;color:#6b7280;font-size:14px;">{feedback_content[:150]}</p>
</div>

**参考答案：**
```sql
{question.get('reference_sql', 'N/A')}
```

---
💡 **学习要点**：
仔细对比你的答案和参考答案，思考以下问题：
1. 使用了哪些不同的关键字或语法？
2. 为什么参考答案这样写更合适？
3. 如何修改能让你的答案也通过验证？

加油！多练习一定能掌握！"""

        return response

    def _build_execution_feedback(self, user_sql: str, exec_result: Dict) -> str:
        """构建纯执行反馈（无题目场景）"""
        row_count = exec_result.get('row_count', 0)
        result_preview = exec_result.get('markdown', '')[:300]

        feedback = f"""✅ **SQL 执行成功**

**影响行数：** {row_count}

**结果预览：**
{result_preview}

---
💡 这是一条独立的 SQL 语句。如果你想练习特定类型的题目，可以说"给我出一道题"。"""

        return feedback


class ExplainerAgent:
    """讲解 Agent - SQL 概念智能讲解

    职责：清晰解释 SQL 概念、语法和使用场景
    特点：循序渐进、实例驱动、对比教学
    """

    def __init__(self):
        self.llm = get_chat_model()
        # 系统提示词
        self.system_prompt = """你是一位耐心细致的 SQL 教学专家，擅长用通俗易懂的方式讲解复杂的概念。

## 讲解原则

1. **由浅入深**：从简单定义开始，逐步深入
2. **实例优先**：每个概念都配合实际示例
3. **对比学习**：通过对比帮助理解差异
4. **场景关联**：说明在什么情况下使用

## 讲解结构模板

### 【是什么】概念定义
简明扼要地说明概念的核心含义

### 【为什么】使用场景
说明为什么要用这个功能，解决什么问题

### 【怎么做】基本语法
给出标准语法格式和关键要点

### 【看示例】实际例子
提供 1-2 个贴近实际的 SQL 示例

### 【避坑指南】注意事项
常见错误和最佳实践

## 语气风格
- 亲切友好，像朋友聊天
- 鼓励提问，不嫌问题简单
- 用生活化的类比帮助理解"""

    def __call__(self, state: SQLAgentState) -> SQLAgentState:
        """解释概念 - 增强版"""
        user_input = state["user_input"]

        # 提取概念名称（简化）
        concept_keywords = ["what is", "什么是", "解释", "讲解", "是什么意思", "怎么用", "如何", "语法"]
        concept_name = user_input.strip()
        for kw in concept_keywords:
            idx = user_input.lower().find(kw)
            if idx != -1:
                concept_name = user_input[idx + len(kw):].strip().rstrip("？?").strip()
                break

        # 构建详细的讲解 Prompt
        prompt = f"""{self.system_prompt}

## 用户询问的概念
{concept_name or "SQL 相关的问题"}

## 任务要求
请为这个概念生成一份完整的讲解文档。

### 输出要求
- 使用清晰的 Markdown 格式
- 每个代码块都要有注释说明
- 适当使用表情符号增加可读性
- 控制在 500-800 字之间

---
现在请开始讲解："""

        # 调用 LLM 生成讲解
        response = self.llm.invoke([
            SystemMessage(content=self.system_prompt),
            HumanMessage(content=prompt)
        ])

        content = response.content if hasattr(response, 'content') else str(response)

        return {
            "response": f"""📚 **SQL 概念讲解**

<div style="background:#e0f2fe;padding:10px;border-radius:8px;margin:10px 0;">
<strong>🔍 关于</strong> <code>{concept_name or user_input}</code>
</div>

{content}

---
❓ 还有其他问题吗？"""
        }


class ConversationalAgent:
    """对话 Agent - 智能聊天与个性化指导

    职责：处理自由对话、提供学习建议、跟踪进度
    特点：上下文感知、个性化推荐、鼓励式引导
    """

    def __init__(self):
        self.llm = get_chat_model()
        # 系统提示词
        self.system_prompt = """你是一位友好专业的 SQL 学习助手，名叫"SQL 教练"。

## 你的角色特点

1. **专业可靠**：准确回答 SQL 相关问题
2. **耐心鼓励**：用积极的方式激励学习者
3. **灵活适应**：根据用户水平调整回答深度
4. **主动引导**：适时提出建议帮助进步

## 对话原则

- 回答简洁清晰，避免冗长
- 多用正面反馈和鼓励性语言
- 遇到不懂的问题诚实承认
- 适当使用表情符号让对话更生动

## 特殊功能响应

### 学习进度查询
当用户询问进度/报告/成绩时：
1. 调用 get_learning_progress() 获取数据
2. 用友好的方式呈现结果
3. 给出针对性的学习建议

### 薄弱点分析
当用户询问弱项/需要提高的地方时：
1. 调用 show_weak_areas() 获取数据
2. 指出需要重点练习的知识点
3. 推荐具体的练习方向

### 一般闲聊
保持友好互动，可以：
- 问候和回应问候
- 分享学习小技巧
- 推荐学习资源
- 鼓励坚持学习"""

    def __call__(self, state: SQLAgentState) -> SQLAgentState:
        """处理对话 - 增强版"""
        user_input = state["user_input"]
        user_lower = user_input.lower()

        # 1. 学习进度查询
        if any(kw in user_lower for kw in ["进度", "progress", "报告", "统计", "成绩", "做了多少"]):
            progress = get_learning_progress()
            response = f"""📊 **你的学习进度**

{progress}

---
💪 学习是一个循序渐进的过程，坚持下去一定会有收获！
如果想了解具体哪些地方需要加强，可以说"我的薄弱环节"。"""
            return {"response": response}

        # 2. 薄弱点分析
        if any(kw in user_lower for kw in ["薄弱", "弱项", "improve", "需要提高", "哪里不好"]):
            weak = show_weak_areas()
            response = f"""💡 **学习建议**

{weak}

---
✨ 每个知识点都需要反复练习才能掌握，不要气馁！
可以从基础题目开始，逐步提升难度。"""
            return {"response": response}

        # 3. 数据库结构查看
        if any(kw in user_lower for kw in ["结构", "schema", "表结构", "有哪些表"]):
            schema_info = get_schema_info()
            response = f"""🗄️ **当前数据库结构**

{schema_info}

---
💡 基于这个数据库，你可以练习：
- 单表查询
- 多表连接 (JOIN)
- 聚合统计 (GROUP BY)
- 子查询

想练习某个特定类型吗？告诉我吧！"""
            return {"response": response}

        # 4. 普通对话
        messages = [
            SystemMessage(content=self.system_prompt),
            *state.get("messages", [])[-8:],  # 最近 8 条消息作为上下文
            HumanMessage(content=user_input)
        ]

        response = self.llm.invoke(messages)
        content = response.content if hasattr(response, 'content') else str(response)

        return {
            "response": f"💬 {content}",
            "messages": [AIMessage(content=content)]
        }


class RefinerAgent:
    """优化 Agent - 对结果进行后处理和优化"""

    def __init__(self):
        self.llm = get_chat_model()

    def __call__(self, state: SQLAgentState) -> SQLAgentState:
        """优化响应"""
        response = state.get("response", "")

        # 添加个性化结尾
        if "正确" in response or "🎉" in response:
            response += "\n\n✨ 太棒了！要挑战更难题目吗？"
        elif "错误" in response or "❌" in response:
            response += "\n\n💪 别灰心，错误是最好的学习机会！"

        return {"response": response}


# ==================== 条件路由 ====================

def route_intent(state: SQLAgentState) -> str:
    """根据意图路由到不同的 Agent"""
    intent = state.get("intent", "general_chat")

    routing_map = {
        "generate_question": "question_generator",
        "validate_answer": "validator",
        "explain_concept": "explainer",
        "check_progress": "conversational",
        "general_chat": "conversational",
    }

    return routing_map.get(intent, "conversational")


def should_refine(state: SQLAgentState) -> str:
    """决定是否需要进行结果优化"""
    response = state.get("response", "")

    # 如果是题目生成或验证结果，进行优化
    if "🎯" in response or "✅" in response or "❌" in response:
        return "refiner"
    return "end"


# ==================== 构建工作流图 ====================

def create_sql_agent_graph():
    """创建 SQL 学习 Agent 图"""

    # 创建状态图
    workflow = StateGraph(SQLAgentState)

    # 添加节点
    workflow.add_node("router", RouterAgent())
    workflow.add_node("question_generator", QuestionGeneratorAgent())
    workflow.add_node("validator", ValidatorAgent())
    workflow.add_node("explainer", ExplainerAgent())
    workflow.add_node("conversational", ConversationalAgent())
    workflow.add_node("refiner", RefinerAgent())

    # 设置入口点
    workflow.set_entry_point("router")

    # 添加条件边
    workflow.add_conditional_edges(
        "router",
        route_intent,
        {
            "question_generator": "question_generator",
            "validator": "validator",
            "explainer": "explainer",
            "conversational": "conversational",
        }
    )

    # 所有 Agent 节点都指向 refine 检查
    for node in ["question_generator", "validator", "explainer", "conversational"]:
        workflow.add_edge(node, "refiner")

    # refiner 之后结束
    workflow.add_edge("refiner", END)

    # 编译图
    # 添加内存检查点
    checkpointer = MemorySaver()

    app = workflow.compile(
        checkpointer=checkpointer,
        interrupt_before=None,  # 可以在这里设置中断点实现 human-in-the-loop
    )

    return app


# ==================== 高级功能封装 ====================

class AdvancedMultiAgentSystem:
    """高级多 Agent 系统封装"""

    def __init__(self):
        self.app = create_sql_agent_graph()
        self.thread_id = "default_thread"
        self.current_database = "电商数据库"

    def set_database(self, database_name: str):
        """设置当前数据库"""
        self.current_database = database_name
        # 实际应用中应该在这里切换数据库连接

    def chat(self, user_input: str, thread_id: Optional[str] = None) -> Dict:
        """同步对话"""
        if thread_id:
            self.thread_id = thread_id

        # 准备初始状态
        initial_state = {
            "user_input": user_input,
            "response": "",
            "intent": "",
            "confidence": 0,
            "reasoning": "",
            "messages": [],
            "current_question": None,
            "current_database": self.current_database,
            "validation_result": None,
            "generated_question": None,
            "metadata": {},
            "iteration_count": 0,
        }

        # 配置
        config = {"configurable": {"thread_id": self.thread_id}}

        # 执行
        result = self.app.invoke(initial_state, config)

        return {
            "response": result.get("response", ""),
            "intent": result.get("intent", ""),
            "confidence": result.get("confidence", 0),
            "reasoning": result.get("reasoning", ""),
        }

    def chat_stream(self, user_input: str, thread_id: Optional[str] = None):
        """流式对话"""
        if thread_id:
            self.thread_id = thread_id

        initial_state = {
            "user_input": user_input,
            "response": "",
            "intent": "",
            "confidence": 0,
            "reasoning": "",
            "messages": [],
            "current_question": None,
            "current_database": self.current_database,
            "validation_result": None,
            "generated_question": None,
            "metadata": {},
            "iteration_count": 0,
        }

        config = {"configurable": {"thread_id": self.thread_id}}

        # 流式执行
        for chunk in self.app.stream(initial_state, config):
            if "response" in chunk:
                yield chunk["response"]

    def get_thread_history(self, thread_id: Optional[str] = None) -> List[Dict]:
        """获取对话历史"""
        config = {"configurable": {"thread_id": thread_id or self.thread_id}}

        try:
            from langgraph.pregel.types import Checkpoint
            snapshots = list(self.app.get_state_history(config))
            return [
                {
                    "values": snapshot.values,
                    "timestamps": snapshot.ts
                }
                for snapshot in snapshots
            ]
        except Exception as e:
            return []

    def reset_thread(self, thread_id: Optional[str] = None):
        """重置对话线程"""
        pass  # LangGraph 通过创建新的 thread_id 实现重置


# ==================== 全局实例 ====================

_advanced_agent_system: Optional[AdvancedMultiAgentSystem] = None


def get_advanced_multi_agent_system() -> AdvancedMultiAgentSystem:
    """获取高级多 Agent 系统单例"""
    global _advanced_agent_system
    if _advanced_agent_system is None:
        _advanced_agent_system = AdvancedMultiAgentSystem()
    return _advanced_agent_system


if __name__ == "__main__":
    print("=" * 60)
    print("LangGraph 多 Agent 系统测试")
    print("=" * 60)

    agent = get_advanced_multi_agent_system()

    test_inputs = [
        "给我出一道简单的题目",
        "SELECT * FROM users WHERE city = '北京'",
        "什么是 GROUP BY?",
        "查看我的学习进度",
        "你好，我想学习 SQL",
    ]

    for user_input in test_inputs:
        print(f"\n👤 用户：{user_input}")
        result = agent.chat(user_input)
        print(f"🤖 Agent: 意图={result['intent']}, 置信度={result['confidence']}")
        print(f"💬 响应：{result['response'][:200]}...")
