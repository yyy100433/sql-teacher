"""
多 Agent 系统演示脚本
展示如何初始化和使用各个 Agent
"""

import os
import sys

# 设置 UTF-8 编码
if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='ignore')

os.environ["ANONYMIZED_TELEMETRY"] = "False"
os.environ["CHROMA_DISABLE_TELEMETRY"] = "True"

import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from agent.multi_agent_system import (
    MultiAgentSystem,
    AgentRouter,
    AgentContext,
    AgentIntent,
    QuestionAgent,
    ValidatorAgent,
    ExplainerAgent,
    ConversationalAgent,
    get_multi_agent_system,
)


def demo_intent_classification():
    """演示意图分类"""
    print("=" * 60)
    print("演示 1: 意图分类")
    print("=" * 60)

    router = AgentRouter()

    test_inputs = [
        ("给我出一道简单的 SQL 题", AgentIntent.GENERATE_QUESTION),
        ("提交答案 SELECT * FROM users", AgentIntent.VALIDATE_ANSWER),
        ("什么是 JOIN 语句？", AgentIntent.EXPLAIN_CONCEPT),
        ("查看我的学习进度", AgentIntent.CHECK_PROGRESS),
        ("运行这个 SQL", AgentIntent.EXECUTE_SQL),
        ("你好，请问怎么学习 SQL？", AgentIntent.GENERAL_CHAT),
        ("来一道中等难度的题", AgentIntent.GENERATE_QUESTION),
        ("这个答案对吗？", AgentIntent.VALIDATE_ANSWER),
        ("解释一下 GROUP BY", AgentIntent.EXPLAIN_CONCEPT),
    ]

    for user_input, expected in test_inputs:
        intent = router.classify_intent(user_input)
        status = "✓" if intent == expected else "✗"
        print(f"{status} 输入: '{user_input[:30]}...' -> 意图: {intent.name}")

    print()


def demo_individual_agents():
    """演示各个 Agent"""
    print("=" * 60)
    print("演示 2: 独立 Agent 调用")
    print("=" * 60)

    from model.factory import get_chat_model

    llm = get_chat_model()
    context = AgentContext()

    # 测试 QuestionAgent
    print("\n--- QuestionAgent (出题 Agent) ---")
    question_agent = QuestionAgent()
    question_agent.initialize(llm)

    response = question_agent.execute("生成一道简单的查询题", context)
    print(f"Agent: {question_agent.name}")
    print(f"响应: {response.content[:200]}...")
    print()

    # 测试 ExplainerAgent
    print("\n--- ExplainerAgent (讲解 Agent) ---")
    explainer_agent = ExplainerAgent()
    explainer_agent.initialize(llm)

    response = explainer_agent.execute("什么是 SQL 的 JOIN？", context)
    print(f"Agent: {explainer_agent.name}")
    print(f"响应: {response.content[:200]}...")
    print()

    # 测试 ConversationalAgent
    print("\n--- ConversationalAgent (对话 Agent) ---")
    chat_agent = ConversationalAgent()
    chat_agent.initialize(llm)

    response = chat_agent.execute("你好，我想学习 SQL", context)
    print(f"Agent: {chat_agent.name}")
    print(f"响应: {response.content[:200]}...")
    print()


def demo_agent_routing():
    """演示 Agent 路由"""
    print("=" * 60)
    print("演示 3: Agent 路由")
    print("=" * 60)

    from model.factory import get_chat_model

    router = AgentRouter()
    llm = get_chat_model()

    # 注册 Agent
    router.register_agent(AgentIntent.GENERATE_QUESTION, QuestionAgent())
    router.register_agent(AgentIntent.VALIDATE_ANSWER, ValidatorAgent())
    router.register_agent(AgentIntent.EXPLAIN_CONCEPT, ExplainerAgent())
    router.register_agent(AgentIntent.GENERAL_CHAT, ConversationalAgent())

    router.initialize(llm)

    context = AgentContext()

    test_inputs = [
        "给我出一道新题",
        "SELECT * FROM users WHERE age > 18",
        "解释什么是索引",
        "你好",
    ]

    for user_input in test_inputs:
        agent, intent = router.route(user_input, context)
        print(f"输入: '{user_input}'")
        print(f"  -> 意图: {intent.name}")
        print(f"  -> Agent: {agent.name}")
        print()


def demo_full_system():
    """演示完整的多 Agent 系统"""
    print("=" * 60)
    print("演示 4: 完整的多 Agent 系统")
    print("=" * 60)

    mas = get_multi_agent_system()

    print("系统已初始化！")
    print(f"已注册的 Agent:")
    for intent, agent in mas.router.agents.items():
        print(f"  - {intent.name}: {agent.name}")
    print()

    # 模拟对话
    print("\n--- 模拟对话 ---")

    conversations = [
        "你好，我想学习 SQL",
        "给我出一道简单的题目",
        "什么是 WHERE 子句？",
    ]

    for user_input in conversations:
        print(f"\n用户: {user_input}")

        # 路由
        agent, intent = mas.router.route(user_input, mas.context)
        print(f"[系统] 路由到 {agent.name} (意图: {intent.name})")

        # 执行（这里只显示前100字符）
        response = mas.chat(user_input)
        print(f"助手: {response.content[:150]}...")
        print(f"[元数据] {response.metadata}")


def demo_streaming_response():
    """演示流式响应"""
    print("=" * 60)
    print("演示 5: 流式响应")
    print("=" * 60)

    mas = get_multi_agent_system()

    user_input = "给我介绍一下 SQL 的基础知识"
    print(f"\n用户: {user_input}")
    print("助手: ", end="", flush=True)

    for chunk in mas.chat_stream(user_input):
        print(chunk, end="", flush=True)
    print("\n")


def main():
    """主函数"""
    print("\n")
    print("╔" + "=" * 58 + "╗")
    print("║" + " " * 15 + "SQL 随身教练 - 多 Agent 系统演示" + " " * 15 + "║")
    print("╚" + "=" * 58 + "╝")
    print("\n")

    # 运行各个演示
    try:
        demo_intent_classification()
    except Exception as e:
        print(f"意图分类演示出错: {e}")

    try:
        demo_individual_agents()
    except Exception as e:
        print(f"独立 Agent 演示出错: {e}")

    try:
        demo_agent_routing()
    except Exception as e:
        print(f"Agent 路由演示出错: {e}")

    try:
        demo_full_system()
    except Exception as e:
        print(f"完整系统演示出错: {e}")

    try:
        demo_streaming_response()
    except Exception as e:
        print(f"流式响应演示出错: {e}")

    print("\n" + "=" * 60)
    print("演示完成！")
    print("=" * 60)


if __name__ == "__main__":
    main()
