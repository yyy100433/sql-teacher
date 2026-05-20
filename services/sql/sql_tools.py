"""SQL 学习工具 - 供 Agent 调用的功能接口"""

from functools import wraps
from services.sql.question_generator import question_generator
from services.sql.answer_validator import sql_validator
from services.sql.progress_tracker import learning_progress
from services.sql.sql_executor import sql_executor
from services.sql.database_manager import database_manager


def _format_question(question: dict) -> str:
    """格式化题目输出"""
    return f"""
【SQL 练习题】
难度：{question.get('difficulty', 'medium').upper()}
类型：{question.get('question_type', 'unknown')}

题目描述：
{question.get('question', '')}

💡 提示：{question.get('hint', '')}

提交你的 SQL 答案，我会帮你验证！
"""


def get_schema_info(schema_name: str = None) -> str:
    """获取数据库模式信息"""
    return database_manager.get_schema_display(schema_name)


def get_available_databases() -> list:
    """获取可用的数据库列表"""
    return database_manager.get_schema_info()


def switch_database(schema_name: str) -> bool:
    """切换到指定的数据库

    Args:
        schema_name: 数据库名称

    Returns:
        bool: 切换是否成功
    """
    return question_generator.switch_schema(schema_name)


def generate_new_question(difficulty: str = "medium", question_type: str = None) -> dict:
    """生成新的 SQL 练习题，返回题目字典"""
    question = question_generator.generate_question(difficulty, question_type)
    return question


def validate_sql_answer(user_sql: str, current_question: dict = None) -> str:
    """验证用户提交的 SQL 答案

    Args:
        user_sql: 用户提交的 SQL 语句
        current_question: 当前题目（可选，如果不提供则使用全局存储的题目）
    """
    # 使用传入的题目，或者尝试从全局获取
    question = current_question or _current_question

    if not question:
        return "⚠️ 请先获取一道练习题，再提交答案！"

    validation_result = sql_validator.validate_answer(
        user_sql=user_sql,
        reference_sql=question["reference_sql"],
        question=question["question"],
        required_skills=question["required_skills"]
    )

    # 记录进度
    is_correct = validation_result["is_correct"]
    score = validation_result["correctness_score"]

    learning_progress.record_answer(
        question=question,
        user_sql=user_sql,
        is_correct=is_correct,
        score=score,
        validation_result=validation_result
    )

    # 格式化结果
    result = f"""
{'✅ 回答正确！' if is_correct else '❌ 回答有误'}

📊 评分：{score}/100

"""

    if validation_result.get("issues"):
        result += "⚠️ 问题:\n"
        for issue in validation_result["issues"]:
            result += f"  - {issue}\n"
        result += "\n"

    if validation_result.get("suggestions"):
        result += "💡 改进建议:\n"
        for suggestion in validation_result["suggestions"]:
            result += f"  - {suggestion}\n"
        result += "\n"

    result += f"""
📝 参考答案:
```sql
{question['reference_sql']}
```

📖 解析:
{question['explanation']}
"""

    return result


def get_hint(current_question: dict = None) -> str:
    """获取当前题目的提示

    Args:
        current_question: 当前题目（可选）
    """
    question = current_question or _current_question

    if not question:
        return "⚠️ 请先获取一道练习题！"

    return f"💡 提示：{question.get('hint', '暂无提示')}"


def show_reference_solution(current_question: dict = None) -> str:
    """查看答案和解析

    Args:
        current_question: 当前题目（可选）
    """
    question = current_question or _current_question

    if not question:
        return "⚠️ 目前没有活跃的题目！"

    return f"""
📝 参考答案:
```sql
{question['reference_sql']}
```

📖 详细解析:
{question['explanation']}
"""


def get_learning_progress() -> str:
    """获取学习进度"""
    return learning_progress.generate_report()


def show_weak_areas() -> str:
    """显示薄弱环节"""
    weak_areas = learning_progress.get_weak_areas()
    recommendations = learning_progress.get_recommendations()

    if not weak_areas:
        return "🎉 暂时没有发现明显薄弱环节，继续加油！"

    result = "⚠️ 你的薄弱环节:\n"
    for area in weak_areas:
        result += f"  - {area}\n"

    if recommendations:
        result += "\n💡 建议:\n"
        for rec in recommendations:
            result += f"  - {rec}\n"

    return result


def reset_progress() -> str:
    """重置学习进度"""
    global learning_progress
    learning_progress = LearningProgress(learning_progress.user_id)
    return "🔄 学习进度已重置"


def execute_user_sql(user_sql: str) -> dict:
    """执行用户提交的 SQL 并返回结果

    Args:
        user_sql: 用户提交的 SQL 语句

    Returns:
        包含执行结果的字典
    """
    result = sql_executor.execute_sql(user_sql)
    markdown_result = sql_executor.format_result_as_markdown(result)

    return {
        "success": result.success,
        "columns": result.columns,
        "rows": result.rows,
        "row_count": result.row_count,
        "error_message": result.error_message,
        "markdown": markdown_result
    }


# 当前题目（临时存储，实际应存入 session 或数据库）
_current_question = None
