"""SQL 答案验证器和解析器"""

import re
from typing import Optional
from model.factory import get_chat_model


class SQLValidator:
    """SQL 答案验证器"""

    def __init__(self):
        self.llm = get_chat_model()

    def validate_answer(
        self,
        user_sql: str,
        reference_sql: str,
        question: str,
        required_skills: list[str]
    ) -> dict:
        """
        验证用户提交的 SQL 答案

        Args:
            user_sql: 用户提交的 SQL
            reference_sql: 参考答案
            question: 题目描述
            required_skills: 所需技能点列表

        Returns:
            验证结果字典
        """
        prompt = f"""你是一个 SQL 教学助手，需要批改学生的 SQL 练习题答案。

题目：{question}

Required skills: {', '.join(required_skills)}

参考答案：
{reference_sql}

学生答案：
{user_sql}

请从以下维度进行评估：
1. 正确性：学生的 SQL 是否能得到正确的结果（逻辑等价即可，不要求完全相同）
2. 技能覆盖：是否使用了题目要求的技能点
3. 代码质量：SQL 是否清晰、规范、易读

请按以下 JSON 格式返回：
{{
    "is_correct": true/false,
    "correctness_score": 0-100 的分数，
    "skills_used": ["实际使用的技能点"],
    "missing_skills": ["未使用的技能点"],
    "issues": ["问题列表，如果没有则为空数组"],
    "suggestions": ["改进建议列表"],
    "explanation": "详细的评分理由和解析"
}}
"""

        response = self.llm.invoke(prompt)
        content = response.content.strip()

        # 尝试解析 JSON
        import json
        try:
            content = content.replace("```json", "").replace("```", "").strip()
            result = json.loads(content)
        except:
            # 兜底分析
            result = self._fallback_analysis(user_sql, reference_sql, question, required_skills)

        return result

    def _fallback_analysis(
        self,
        user_sql: str,
        reference_sql: str,
        question: str,
        required_skills: list[str]
    ) -> dict:
        """基于规则的回退分析"""
        user_sql_upper = user_sql.upper()
        ref_sql_upper = reference_sql.upper()

        # 基本检查
        issues = []
        suggestions = []

        # 检查是否有 SELECT
        if "SELECT" not in user_sql_upper:
            issues.append("缺少 SELECT 关键字")

        # 检查是否有 FROM
        if "FROM" not in user_sql_upper:
            issues.append("缺少 FROM 子句")

        # 检查技能点
        skill_patterns = {
            "JOIN": r"\bJOIN\b",
            "WHERE": r"\bWHERE\b",
            "GROUP BY": r"\bGROUP\s+BY\b",
            "ORDER BY": r"\bORDER\s+BY\b",
            "HAVING": r"\bHAVING\b",
            "子查询": r"\(\s*SELECT",
            "聚合函数": r"\b(COUNT|SUM|AVG|MAX|MIN)\s*\(",
        }

        skills_used = []
        missing_skills = []

        for skill in required_skills:
            matched = False
            for pattern_skill, pattern in skill_patterns.items():
                if skill.lower() in pattern_skill.lower() and re.search(pattern, user_sql_upper):
                    skills_used.append(skill)
                    matched = True
                    break
            if not matched:
                missing_skills.append(skill)

        # 判断是否正确（简单比较关键元素）
        is_correct = len(issues) == 0 and len(missing_skills) <= 1

        return {
            "is_correct": is_correct,
            "correctness_score": 80 if is_correct else 50,
            "skills_used": skills_used,
            "missing_skills": missing_skills,
            "issues": issues,
            "suggestions": suggestions,
            "explanation": f"基于规则的分析结果。{'答案基本正确' if is_correct else '答案存在一些问题，请参考建议修改。'}"
        }

    def explain_error(self, user_sql: str, expected_result: str, actual_error: str) -> str:
        """解释错误原因并提供修正建议"""
        prompt = f"""学生 SQL 出错，请解释错误原因并提供帮助。

学生写的 SQL:
{user_sql}

期望的结果逻辑：{expected_result}

错误信息：{actual_error}

请用友好的语气向学生解释：
1. 错误的原因是什么
2. 如何修正这个错误
3. 相关的知识点讲解
"""

        response = self.llm.invoke(prompt)
        return response.content

    def compare_sql_styles(self, user_sql: str, reference_sql: str) -> dict:
        """比较 SQL 风格和质量"""
        styles = {
            "indentation": "缩进是否规范",
            "aliasing": "是否使用有意义的表别名",
            "naming": "命名是否清晰",
            "efficiency": "写法是否高效",
        }

        analysis = {}

        # 检查缩进
        lines = user_sql.split("\n")
        if len(lines) > 1:
            has_indentation = any(line.startswith("  ") or line.startswith("\t") for line in lines)
            analysis["indentation"] = {"good": has_indentation, "feedback": "多行 SQL 建议使用缩进提高可读性"}

        # 检查别名
        alias_pattern = r"\b(?:AS\s+)?([a-zA-Z_]\w*)\s+(?:ON|WHERE|GROUP|ORDER|HAVING|JOIN)"
        aliases = re.findall(alias_pattern, user_sql, re.IGNORECASE)
        analysis["aliasing"] = {"good": len(aliases) > 0, "feedback": "使用表别名可以让复杂查询更简洁"}

        return analysis


# 单例实例
sql_validator = SQLValidator()
