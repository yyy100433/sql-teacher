# 多 Agent 系统文档 - SQL 随身教练

## 概述

本项目实现了基于**多 Agent 架构**的 SQL 学习系统，将不同的教学职责分配给专门的 Agent，通过智能路由实现协同工作。

## 系统架构

```
┌─────────────────────────────────────────────────────────────┐
│                    Agent Router（调度器）                     │
│                 根据用户意图路由到不同 Agent                   │
└─────────────┬───────────────┬───────────────┬─────────────────┘
              │               │               │
      ┌───────▼─────┐  ┌──────▼──────┐  ┌──────▼──────┐  ┌──────────▼──────────┐
      │  Question   │  │  Validator  │  │  Explainer  │  │   Conversational    │
      │   Agent     │  │   Agent     │  │   Agent     │  │      Agent          │
      │   (出题)     │  │   (批改)     │  │   (讲解)     │  │     (对话)          │
      └─────────────┘  └─────────────┘  └─────────────┘  └─────────────────────┘
```

## Agent 介绍

### 1. QuestionAgent - 出题 Agent

**职责**: 生成适合用户水平的 SQL 练习题

**能力**:
- 根据难度生成题目（简单/中等/困难）
- 提供清晰的题目描述和提示
- 自动匹配数据库结构

**适用场景**:
- "给我出一道简单的题目"
- "来一道中等难度的练习题"
- "我想练习 JOIN 语句"

### 2. ValidatorAgent - 批改 Agent

**职责**: 验证用户 SQL 答案的正确性

**能力**:
- 执行用户的 SQL 并显示结果
- 验证答案是否正确（如果有当前题目）
- 提供详细的错误反馈和改进建议

**适用场景**:
- "提交答案 SELECT * FROM users"
- "这个答案对吗？"
- "帮我检查一下"

### 3. ExplainerAgent - 讲解 Agent

**职责**: 解释 SQL 概念和语法

**能力**:
- 解释 SQL 概念和语法
- 提供使用示例
- 对比不同写法的优劣

**适用场景**:
- "什么是 JOIN？"
- "解释 GROUP BY 的用法"
- "子查询和 JOIN 有什么区别？"

### 4. ConversationalAgent - 对话 Agent

**职责**: 处理自由对话和一般性问题

**能力**:
- 回答 SQL 相关问题
- 查看学习进度
- 分析薄弱环节
- 提供学习建议

**适用场景**:
- "你好"
- "查看我的进度"
- "我应该怎么学习 SQL？"

## 意图分类

系统通过关键词匹配自动识别用户意图并路由到对应的 Agent：

| 意图 | 关键词 | Agent |
|------|--------|-------|
| GENERATE_QUESTION | 出题、新题、练习、做题、简单、中等、困难 | QuestionAgent |
| VALIDATE_ANSWER | 提交、答案、验证、批改、检查、对不对 | ValidatorAgent |
| EXPLAIN_CONCEPT | 解释、讲解、什么是、怎么、为什么、概念、语法 | ExplainerAgent |
| CHECK_PROGRESS | 进度、报告、统计、成绩 | ConversationalAgent |
| EXECUTE_SQL | 执行、运行、试试、测试 | ValidatorAgent |
| GENERAL_CHAT | 其他 | ConversationalAgent |

## 快速开始

### 方式一：使用完整系统

```python
from agent.multi_agent_system import get_multi_agent_system

# 获取系统实例
mas = get_multi_agent_system()

# 对话（同步）
response = mas.chat("给我出一道简单的题目")
print(response.content)

# 对话（流式）
for chunk in mas.chat_stream("什么是 JOIN？"):
    print(chunk, end="")
```

### 方式二：使用独立 Agent

```python
from agent.multi_agent_system import QuestionAgent, AgentContext
from model.factory import get_chat_model

# 创建 Agent
agent = QuestionAgent()
agent.initialize(get_chat_model())

# 创建上下文
context = AgentContext()

# 执行
response = agent.execute("生成一道简单查询题", context)
print(response.content)
```

### 方式三：使用流式接口

```python
from agent.multi_agent_system import get_multi_agent_system

mas = get_multi_agent_system()

# 流式输出
for chunk, agent_name in mas.router.execute_stream("解释索引", mas.context):
    print(f"[{agent_name}] {chunk}", end="")
```

## Streamlit 集成

### 基础用法

```python
import streamlit as st
from agent.agent_chat import render_agent_chat

st.set_page_config(page_title="SQL Agent Chat")
render_agent_chat()
```

### 高级用法

```python
from agent.agent_chat import StreamlitAgentChat

chat = StreamlitAgentChat()
chat.render()  # 渲染完整界面
```

## API 参考

### BaseSQLAgent

所有 Agent 的基类。

```python
class BaseSQLAgent:
    def __init__(self, name: str, description: str, system_prompt: str)
    def initialize(self, llm: BaseChatModel)
    def execute(self, query: str, context: AgentContext) -> AgentResponse
    def execute_stream(self, query: str, context: AgentContext) -> Generator[str, None, None]
```

### AgentRouter

负责意图分类和 Agent 调度。

```python
class AgentRouter:
    def register_agent(self, intent: AgentIntent, agent: BaseSQLAgent)
    def classify_intent(self, user_input: str) -> AgentIntent
    def route(self, user_input: str, context: AgentContext) -> tuple[BaseSQLAgent, AgentIntent]
    def execute(self, user_input: str, context: AgentContext) -> AgentResponse
```

### MultiAgentSystem

系统主类，封装了所有 Agent 的初始化和调用。

```python
class MultiAgentSystem:
    def initialize(self)
    def chat(self, user_input: str) -> AgentResponse
    def chat_stream(self, user_input: str) -> Generator[str, None, None]
    def set_current_question(self, question: Dict)
    def set_database(self, database_name: str)
```

### AgentContext

上下文信息，用于在多次调用间保持状态。

```python
@dataclass
class AgentContext:
    user_id: str
    current_question: Optional[Dict]
    chat_history: List[Dict]
    current_database: str
    session_data: Dict
```

### AgentResponse

Agent 响应对象。

```python
@dataclass
class AgentResponse:
    content: str
    metadata: Dict
    suggested_next_agent: Optional[str]
```

## 运行演示

```bash
# 运行演示脚本
python sql/agent_demo.py

# 运行 Agent 模式应用
streamlit run sql/sql_agent_app.py
```

## 扩展 Agent

创建自定义 Agent：

```python
from agent.multi_agent_system import BaseSQLAgent, AgentIntent

class MyCustomAgent(BaseSQLAgent):
    def __init__(self):
        super().__init__(
            name="custom_agent",
            description="我的自定义 Agent",
            system_prompt="你的系统提示词..."
        )

    def _execute_with_tools(self, query: str, context: AgentContext) -> str:
        # 实现你的逻辑
        return "回复内容"

# 注册到系统
router.register_agent(AgentIntent.CUSTOM, MyCustomAgent())
```

## 文件结构

```
sql/
├── agent/
│   ├── multi_agent_system.py    # 多 Agent 系统核心实现
│   ├── agent_chat.py            # Streamlit 聊天组件
│   └── README.md                # 本文档
├── sql_agent_app.py             # Agent 模式应用入口
└── agent_demo.py                # 演示脚本
```

## 注意事项

1. **初始化**: 使用 `initialize()` 方法初始化 Agent 后再调用
2. **上下文**: 使用 `AgentContext` 保持对话状态
3. **流式输出**: 流式响应需要使用 `for ... in` 循环处理
4. **错误处理**: Agent 执行出错会返回包含错误信息的 AgentResponse
5. **版本兼容**: 本实现采用简化的 LLM + 工具函数方式，避免复杂的 AgentExecutor 依赖
