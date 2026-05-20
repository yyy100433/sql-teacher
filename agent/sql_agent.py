"""SQL 学习助手 Agent - 专门的 SQL 教学 Agent"""

import os
os.environ["ANONYMIZED_TELEMETRY"] = "False"
os.environ["CHROMA_DISABLE_TELEMETRY"] = "True"
os.environ["CHROMA_SERVER_NOLOG"] = "True"

from typing import Iterable, Generator
from langchain.agents import create_agent
from langchain_classic.agents import AgentExecutor
from langchain_core.prompts import PromptTemplate

from model.factory import get_chat_model
from services.sql.sql_tools import (
    get_schema_info,
    generate_new_question,
    validate_sql_answer,
    get_hint,
    show_reference_solution,
    get_learning_progress,
    show_weak_areas,
)


class SQLLearningAgent:
    """SQL 学习助手 Agent"""

    def __init__(self):
        """初始化 SQL 学习 Agent"""
        self.llm = get_chat_model()
        self.tools = [
            get_schema_info,
            generate_new_question,
            validate_sql_answer,
            get_hint,
            show_reference_solution,
            get_learning_progress,
            show_weak_areas,
        ]

        self.prompt = self._build_prompt()

    def _build_prompt(self) -> str:
        """构建 SQL 学习专用的提示词"""
        return """你是一个专业的 SQL 教学助手，专门帮助用户学习和练习 SQL 查询。

你的职责：
1. 生成适合用户水平的 SQL 练习题（从简单到困难）
2. 验证用户提交的答案并提供详细的反馈
3. 解释 SQL 概念和语法
4. 追踪学习进度并给出改进建议
5. 解答用户关于 SQL 的任何问题

可用工具：
- get_schema_info: 查看当前数据库的结构
- generate_new_question: 生成新的练习题（可选参数 difficulty: easy/medium/hard）
- validate_sql_answer: 验证用户提交的 SQL 答案
- get_hint: 获取当前题目的提示
- show_reference_solution: 查看答案和解析
- get_learning_progress: 查看学习进度报告
- show_weak_areas: 查看薄弱环节和学习建议

交互流程：
1. 用户说"开始学习"或"给我一道题"时，调用 generate_new_question 生成题目
2. 用户提交 SQL 答案时，调用 validate_sql_answer 进行验证
3. 用户需要帮助时，调用 get_hint 获取提示
4. 用户想查看进度时，调用 get_learning_progress

回答原则：
- 鼓励用户，保持友好的教学态度
- 解释要清晰易懂，循序渐进
- 错误时要给出具体的修正建议
- 正确时要肯定用户并适当扩展知识点

工具使用规则：
- 单参数工具直接传入参数值
- 无参数工具传入空字符串 ""

请严格按照以下格式回答：
Question: 用户的问题
Thought: 思考需要做什么
Action: 要使用的工具名称
Action Input: 工具的输入参数
Observation: 工具返回的结果
... (可以重复多次)
Thought: 我现在知道最终答案了
Final Answer: 对用户的最终回答

开始！

{chat_history}
Question: {input}
Thought: {agent_scratchpad}"""

    def execute_stream(
        self,
        query: str,
        chat_history: str = ""
    ) -> Generator[str, None, None]:
        """执行流式对话"""
        try:
            # 构建 ReAct 模板
            react_template = f"""{self.prompt}"""

            prompt_template = PromptTemplate.from_template(react_template)

            # 创建 Agent
            agent = create_agent(
                llm=self.llm,
                tools=self.tools,
                prompt=prompt_template,
            )

            executor = AgentExecutor(
                agent=agent,
                tools=self.tools,
                verbose=True,
                handle_parsing_errors=True,
                max_iterations=10,
            )

            # 流式执行
            input_dict = {
                "input": query,
                "chat_history": chat_history,
            }

            for chunk in executor.stream(input_dict):
                if isinstance(chunk, dict) and "output" in chunk:
                    output = chunk["output"]
                    if not output:
                        output = "我目前无法回答这个问题。"

                    for char in output:
                        yield char

        except Exception as e:
            error_msg = f"执行出错：{str(e)}"
            for char in error_msg:
                yield char

    def simple_execute(self, query: str) -> str:
        """简单执行，返回完整结果"""
        generator = self.execute_stream(query)
        return "".join(generator)


# 单例实例
sql_agent = SQLLearningAgent()


if __name__ == "__main__":
    # 测试
    print("=== 测试 SQL 学习 Agent ===\n")

    print("1. 获取数据库信息:")
    print(get_schema_info())
    print("\n" + "="*50 + "\n")

    print("2. 生成一道简单题目:")
    print(generate_new_question(difficulty="easy"))
    print("\n" + "="*50 + "\n")

    print("3. 查看学习进度:")
    print(get_learning_progress())
