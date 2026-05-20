"""学习进度追踪和评分系统"""

import json
from datetime import datetime
from typing import Optional
from pathlib import Path


class LearningProgress:
    """学习进度追踪器"""

    def __init__(self, user_id: str = "default"):
        self.user_id = user_id
        self.progress_file = Path("data/sql_progress") / f"{user_id}_progress.json"
        self.progress_data = self._load_progress()

    def _load_progress(self) -> dict:
        """加载学习进度"""
        default_data = {
            "user_id": self.user_id,
            "started_at": datetime.now().isoformat(),
            "total_questions": 0,
            "correct_answers": 0,
            "incorrect_answers": 0,
            "current_streak": 0,
            "best_streak": 0,
            "difficulty_stats": {
                "easy": {"attempted": 0, "correct": 0},
                "medium": {"attempted": 0, "correct": 0},
                "hard": {"attempted": 0, "correct": 0},
            },
            "type_stats": {
                "select": {"attempted": 0, "correct": 0},
                "filter": {"attempted": 0, "correct": 0},
                "join": {"attempted": 0, "correct": 0},
                "aggregation": {"attempted": 0, "correct": 0},
                "group_by": {"attempted": 0, "correct": 0},
                "subquery": {"attempted": 0, "correct": 0},
            },
            "skill_mastery": {},
            "history": [],
            "last_practice": None,
        }

        if self.progress_file.exists():
            try:
                with open(self.progress_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    # 合并默认数据和保存的数据
                    for key in default_data:
                        if key not in data:
                            data[key] = default_data[key]
                    return data
            except:
                return default_data

        return default_data

    def save_progress(self):
        """保存学习进度"""
        self.progress_file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.progress_file, "w", encoding="utf-8") as f:
            json.dump(self.progress_data, f, ensure_ascii=False, indent=2)

    def record_answer(
        self,
        question: dict,
        user_sql: str,
        is_correct: bool,
        score: int,
        validation_result: dict
    ):
        """记录一次答题"""
        difficulty = question.get("difficulty", "medium")
        q_type = question.get("question_type", "select")

        # 更新总数
        self.progress_data["total_questions"] += 1
        if is_correct:
            self.progress_data["correct_answers"] += 1
            self.progress_data["current_streak"] += 1
            self.progress_data["best_streak"] = max(
                self.progress_data["best_streak"],
                self.progress_data["current_streak"]
            )
        else:
            self.progress_data["incorrect_answers"] += 1
            self.progress_data["current_streak"] = 0

        # 更新难度统计
        if difficulty in self.progress_data["difficulty_stats"]:
            self.progress_data["difficulty_stats"][difficulty]["attempted"] += 1
            if is_correct:
                self.progress_data["difficulty_stats"][difficulty]["correct"] += 1

        # 更新类型统计
        if q_type in self.progress_data["type_stats"]:
            self.progress_data["type_stats"][q_type]["attempted"] += 1
            if is_correct:
                self.progress_data["type_stats"][q_type]["correct"] += 1

        # 更新技能掌握情况
        for skill in question.get("required_skills", []):
            if skill not in self.progress_data["skill_mastery"]:
                self.progress_data["skill_mastery"][skill] = {"attempted": 0, "correct": 0}
            self.progress_data["skill_mastery"][skill]["attempted"] += 1
            if is_correct:
                self.progress_data["skill_mastery"][skill]["correct"] += 1

        # 记录历史
        history_entry = {
            "timestamp": datetime.now().isoformat(),
            "question": question.get("question", "")[:100],
            "difficulty": difficulty,
            "type": q_type,
            "user_sql": user_sql,
            "is_correct": is_correct,
            "score": score,
        }
        self.progress_data["history"].append(history_entry)

        # 更新最后练习时间
        self.progress_data["last_practice"] = datetime.now().isoformat()

        self.save_progress()

    def get_accuracy(self) -> float:
        """获取正确率"""
        total = self.progress_data["total_questions"]
        if total == 0:
            return 0.0
        return round(self.progress_data["correct_answers"] / total * 100, 1)

    def get_difficulty_accuracy(self, difficulty: str) -> float:
        """获取特定难度的正确率"""
        stats = self.progress_data["difficulty_stats"].get(difficulty, {})
        attempted = stats.get("attempted", 0)
        if attempted == 0:
            return 0.0
        return round(stats.get("correct", 0) / attempted * 100, 1)

    def get_weak_areas(self) -> list[str]:
        """识别薄弱环节"""
        weak_areas = []

        # 检查难度弱点
        for difficulty, stats in self.progress_data["difficulty_stats"].items():
            if stats["attempted"] >= 3:
                accuracy = stats["correct"] / stats["attempted"]
                if accuracy < 0.5:
                    weak_areas.append(f"{difficulty}难度题目")

        # 检查类型弱点
        for q_type, stats in self.progress_data["type_stats"].items():
            if stats["attempted"] >= 3:
                accuracy = stats["correct"] / stats["attempted"]
                if accuracy < 0.5:
                    type_names = {
                        "select": "基础查询",
                        "filter": "条件过滤",
                        "join": "表连接",
                        "aggregation": "聚合函数",
                        "group_by": "分组统计",
                        "subquery": "子查询",
                    }
                    weak_areas.append(type_names.get(q_type, q_type))

        return weak_areas

    def get_recommendations(self) -> list[str]:
        """获取学习建议"""
        recommendations = []
        accuracy = self.get_accuracy()

        if self.progress_data["total_questions"] < 5:
            recommendations.append("开始阶段，建议从简单题目入手，熟悉基本语法")
        elif accuracy < 60:
            recommendations.append("正确率较低，建议复习 SQL 基础知识")
            recommendations.append("多练习基础 SELECT 和 WHERE 语句")

        weak_areas = self.get_weak_areas()
        if weak_areas:
            recommendations.append(f"薄弱环节：{', '.join(weak_areas)}，建议针对性练习")

        # 根据进度推荐难度升级
        easy_stats = self.progress_data["difficulty_stats"]["easy"]
        if easy_stats["attempted"] >= 5 and easy_stats["correct"] / easy_stats["attempted"] >= 0.8:
            recommendations.append("基础扎实，可以尝试中等难度题目")

        medium_stats = self.progress_data["difficulty_stats"]["medium"]
        if medium_stats["attempted"] >= 5 and medium_stats["correct"] / medium_stats["attempted"] >= 0.7:
            recommendations.append("中级水平已掌握，挑战高难度题目吧！")

        return recommendations

    def get_summary(self) -> dict:
        """获取学习总结"""
        return {
            "total_questions": self.progress_data["total_questions"],
            "correct_answers": self.progress_data["correct_answers"],
            "incorrect_answers": self.progress_data["incorrect_answers"],
            "accuracy": self.get_accuracy(),
            "current_streak": self.progress_data["current_streak"],
            "best_streak": self.progress_data["best_streak"],
            "difficulty_stats": self.progress_data["difficulty_stats"],
            "weak_areas": self.get_weak_areas(),
            "recommendations": self.get_recommendations(),
        }

    def generate_report(self) -> str:
        """生成学习报告"""
        summary = self.get_summary()

        report = f"""
===== SQL 学习报告 =====

📊 总体情况
- 总题数：{summary['total_questions']}
- 正确答案：{summary['correct_answers']}
- 错误答案：{summary['incorrect_answers']}
- 正确率：{summary['accuracy']}%

🔥 连胜记录
- 当前连胜：{summary['current_streak']}
- 最佳连胜：{summary['best_streak']}

📈 各难度正确率
"""

        for difficulty in ["easy", "medium", "hard"]:
            acc = self.get_difficulty_accuracy(difficulty)
            diff_names = {"easy": "简单", "medium": "中等", "hard": "困难"}
            report += f"- {diff_names[difficulty]}: {acc}%\n"

        if summary["weak_areas"]:
            report += f"\n⚠️ 薄弱环节：{', '.join(summary['weak_areas'])}\n"

        if summary["recommendations"]:
            report += "\n💡 学习建议:\n"
            for rec in summary["recommendations"]:
                report += f"- {rec}\n"

        return report


# 单例实例（默认）
learning_progress = LearningProgress()
