"""
学习报告生成器

生成功能：
1. 综合学习报告（文本 + Markdown 格式）
2. 可视化数据准备（为图表提供数据结构）
3. PDF 报告结构（预留接口）
4. 成就证书内容生成
"""

import json
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from pathlib import Path
from collections import defaultdict


class ReportGenerator:
    """学习报告生成器"""

    def __init__(self, user_id: str = "default"):
        self.user_id = user_id
        self.progress_file = Path("data/sql_progress") / f"{user_id}_progress.json"
        self.memory_file = Path("data/sql_progress") / f"{user_id}_coach_memory.json"

        self.progress_data = self._load_json(self.progress_file, {
            "user_id": user_id,
            "total_questions": 0,
            "correct_answers": 0,
            "incorrect_answers": 0,
            "difficulty_stats": {},
            "type_stats": {},
            "skill_mastery": {},
            "history": [],
            "current_streak": 0,
            "best_streak": 0,
        })

        self.memory_data = self._load_json(self.memory_file, {
            "user_profile": {},
            "achievements": [],
            "weak_points": [],
            "milestones": {},
        })

    def _load_json(self, path: Path, default: Dict) -> Dict:
        """加载 JSON 文件"""
        if path.exists():
            try:
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except:
                pass
        return default

    def _calculate_accuracy(self, attempted: int, correct: int) -> float:
        """计算正确率"""
        if attempted == 0:
            return 0.0
        return round(correct / attempted * 100, 1)

    def _get_level_title(self, accuracy: float, total: int) -> str:
        """根据数据获取等级称号"""
        if total < 10:
            return "SQL 初学者"
        elif accuracy >= 80:
            return "SQL 大师"
        elif accuracy >= 60:
            return "SQL 高手"
        elif accuracy >= 40:
            return "SQL 学习者"
        else:
            return "SQL 探索者"

    def _generate_insights(self) -> List[str]:
        """生成学习洞察建议"""
        insights = []

        # 总体正确率分析
        accuracy = self._calculate_accuracy(
            self.progress_data["total_questions"],
            self.progress_data["correct_answers"]
        )

        if accuracy >= 80:
            insights.append("🌟 整体表现优秀！你已经掌握了大部分 SQL 知识。")
        elif accuracy >= 60:
            insights.append("👍 表现良好！继续保持，注意薄弱环节的加强。")
        elif accuracy >= 40:
            insights.append("💪 正在进步中！建议多练习基础题型，巩固概念。")
        else:
            insights.append("📚 刚开始学习很正常，从简单题目开始，循序渐进。")

        # 难度分析
        diff_stats = self.progress_data.get("difficulty_stats", {})
        easy_acc = self._calculate_accuracy(
            diff_stats.get("easy", {}).get("attempted", 0),
            diff_stats.get("easy", {}).get("correct", 0)
        )
        medium_acc = self._calculate_accuracy(
            diff_stats.get("medium", {}).get("attempted", 0),
            diff_stats.get("medium", {}).get("correct", 0)
        )
        hard_acc = self._calculate_accuracy(
            diff_stats.get("hard", {}).get("attempted", 0),
            diff_stats.get("hard", {}).get("correct", 0)
        )

        if easy_acc >= 80 and medium_acc < 60:
            insights.append("📈 基础扎实，建议增加中等难度题目的练习。")
        hard_attempted = diff_stats.get("hard", {}).get("attempted", 0)
        if medium_acc >= 70 and hard_attempted < 5:
            insights.append("🔥 可以挑战高难度题目，检验真正的实力！")

        # 连胜分析
        if self.progress_data.get("best_streak", 0) >= 10:
            insights.append("🔥 最佳连胜达到 10+，专注力惊人！")
        elif self.progress_data.get("current_streak", 0) >= 5:
            insights.append("✨ 当前连胜很棒，再接再厉！")

        # 薄弱点分析
        weak_points = self.memory_data.get("weak_points", [])
        if len(weak_points) > 3:
            insights.append("⚠️ 薄弱点较多，建议制定系统性的复习计划。")
        elif weak_points:
            top_weak = sorted(weak_points, key=lambda x: x.get("error_count", 0), reverse=True)[0]
            insights.append(f"🎯 重点关注：{top_weak['skill']}，已错{top_weak.get('error_count', 0)}次。")

        return insights[:5]  # 最多 5 条

    def generate_text_report(self) -> str:
        """生成文本格式的报告"""
        total = self.progress_data["total_questions"]
        correct = self.progress_data["correct_answers"]
        incorrect = self.progress_data["incorrect_answers"]
        accuracy = self._calculate_accuracy(total, correct)
        level_title = self._get_level_title(accuracy, total)

        report = f"""
┌─────────────────────────────────────────────────────────────┐
│                                                             │
│              📊 SQL 学习综合报告                              │
│                                                             │
└─────────────────────────────────────────────────────────────┘

【学员信息】
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
昵称：{self.memory_data.get('user_profile', {}).get('name', '同学')}
等级：{level_title}
学习开始：{self.memory_data.get('milestones', {}).get('first_question_date', '未知')}
累计练习天数：{self.memory_data.get('milestones', {}).get('total_practice_days', 0)}天

【总体表现】
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
总题数：{total} 道
✅ 正确：{correct} 道
❌ 错误：{incorrect} 道
📈 正确率：{accuracy}%
🔥 当前连胜：{self.progress_data.get('current_streak', 0)}
🏆 最佳连胜：{self.progress_data.get('best_streak', 0)}

【各难度表现】
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
"""

        diff_names = {"easy": "简单", "medium": "中等", "hard": "困难"}
        diff_stats = self.progress_data.get("difficulty_stats", {})

        for diff_key, diff_name in diff_names.items():
            stats = diff_stats.get(diff_key, {"attempted": 0, "correct": 0})
            acc = self._calculate_accuracy(stats.get("attempted", 0), stats.get("correct", 0))
            bar_len = int(acc / 10)
            bar = "█" * bar_len + "░" * (10 - bar_len)
            report += f"{diff_name}: [{bar}] {acc}% ({stats.get('correct', 0)}/{stats.get('attempted', 0)})\n"

        report += """
【各题型表现】
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
"""

        type_names = {
            "select": "基础查询",
            "filter": "条件过滤",
            "join": "表连接",
            "aggregation": "聚合函数",
            "group_by": "分组统计",
            "subquery": "子查询",
        }
        type_stats = self.progress_data.get("type_stats", {})

        for type_key, type_name in type_names.items():
            stats = type_stats.get(type_key, {"attempted": 0, "correct": 0})
            if stats.get("attempted", 0) > 0:
                acc = self._calculate_accuracy(stats.get("attempted", 0), stats.get("correct", 0))
                report += f"{type_name}: {acc}% 正确率\n"

        # 成就部分
        achievements = self.memory_data.get("achievements", [])
        if achievements:
            report += """
【已获成就】
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
"""
            for ach in achievements[-5:]:  # 最近 5 个
                report += f"🏅 {ach.get('description', ach.get('type', '成就'))}\n"

        # 薄弱点
        weak_points = self.memory_data.get("weak_points", [])
        if weak_points:
            report += """
【薄弱环节】
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
"""
            for wp in sorted(weak_points, key=lambda x: x.get("error_count", 0), reverse=True)[:5]:
                report += f"⚠️ {wp['skill']}: {wp.get('error_count', 0)}次错误\n"

        # 学习洞察
        insights = self._generate_insights()
        report += """
【学习洞察】
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
"""
        for insight in insights:
            report += f"• {insight}\n"

        report += f"""
【下一步建议】
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
"""
        if accuracy < 50:
            report += "• 继续练习基础题目，巩固 SQL 语法\n"
            report += "• 重点关注错误率高的知识点\n"
        elif accuracy < 70:
            report += "• 尝试更多中等难度题目\n"
            report += "• 针对薄弱环节进行专项训练\n"
        else:
            report += "• 挑战高难度综合题目\n"
            report += "• 学习 SQL 性能优化技巧\n"
            report += "• 尝试实际项目中的 SQL 应用\n"

        report += f"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
报告生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
Keep Learning! 💪
"""

        return report

    def generate_markdown_report(self) -> str:
        """生成 Markdown 格式的报告（可用于导出）"""
        total = self.progress_data["total_questions"]
        correct = self.progress_data["correct_answers"]
        accuracy = self._calculate_accuracy(total, correct)
        level_title = self._get_level_title(accuracy, total)

        md = f"""# 📊 SQL 学习综合报告

> 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

## 👤 学员信息

| 项目 | 值 |
|------|-----|
| 昵称 | {self.memory_data.get('user_profile', {}).get('name', '同学')} |
| 等级 | {level_title} |
| 学习开始 | {self.memory_data.get('milestones', {}).get('first_question_date', '未知')} |
| 累计练习天数 | {self.memory_data.get('milestones', {}).get('total_practice_days', 0)}天 |

## 📈 总体表现

| 指标 | 数值 |
|------|------|
| 总题数 | {total} 道 |
| 正确答案 | {correct} 道 |
| 错误答案 | {self.progress_data.get('incorrect_answers', 0)} 道 |
| **正确率** | **{accuracy}%** |
| 当前连胜 | {self.progress_data.get('current_streak', 0)} |
| 最佳连胜 | {self.progress_data.get('best_streak', 0)} |

## 🎯 各难度表现

| 难度 | 正确率 | 答题数 |
|------|--------|--------|
"""

        diff_names = {"easy": "简单", "medium": "中等", "hard": "困难"}
        diff_stats = self.progress_data.get("difficulty_stats", {})

        for diff_key, diff_name in diff_names.items():
            stats = diff_stats.get(diff_key, {"attempted": 0, "correct": 0})
            acc = self._calculate_accuracy(stats.get("attempted", 0), stats.get("correct", 0))
            md += f"| {diff_name} | {acc}% | {stats.get('correct', 0)}/{stats.get('attempted', 0)} |\n"

        md += """
## 🏅 成就

"""
        achievements = self.memory_data.get("achievements", [])
        if achievements:
            for ach in achievements:
                md += f"- 🏆 {ach.get('description', ach.get('type', '成就'))}\n"
        else:
            md += "暂无成就，继续努力解锁！\n"

        md += """
## 💡 学习洞察

"""
        for insight in self._generate_insights():
            md += f"- {insight}\n"

        return md

    def get_chart_data(self) -> Dict:
        """获取图表所需的数据（用于 Streamlit 可视化）"""
        # 难度数据
        diff_stats = self.progress_data.get("difficulty_stats", {})
        diff_labels = ["简单", "中等", "困难"]
        diff_attempted = [
            diff_stats.get("easy", {}).get("attempted", 0),
            diff_stats.get("medium", {}).get("attempted", 0),
            diff_stats.get("hard", {}).get("attempted", 0),
        ]
        diff_correct = [
            diff_stats.get("easy", {}).get("correct", 0),
            diff_stats.get("medium", {}).get("correct", 0),
            diff_stats.get("hard", {}).get("correct", 0),
        ]

        # 题型数据
        type_names = {
            "select": "基础查询",
            "filter": "条件过滤",
            "join": "表连接",
            "aggregation": "聚合函数",
            "group_by": "分组统计",
            "subquery": "子查询",
        }
        type_stats = self.progress_data.get("type_stats", {})

        type_labels = []
        type_correct = []
        type_attempted = []

        for key, label in type_names.items():
            stats = type_stats.get(key, {"attempted": 0, "correct": 0})
            if stats.get("attempted", 0) > 0:
                type_labels.append(label)
                type_correct.append(stats.get("correct", 0))
                type_attempted.append(stats.get("attempted", 0))

        # 历史记录（最近 20 次）
        history = self.progress_data.get("history", [])[-20:]
        history_dates = [h.get("timestamp", "")[:10] for h in history]
        history_correct = [1 if h.get("is_correct", False) else 0 for h in history]

        return {
            "difficulty": {
                "labels": diff_labels,
                "attempted": diff_attempted,
                "correct": diff_correct,
            },
            "question_type": {
                "labels": type_labels,
                "attempted": type_attempted,
                "correct": type_correct,
            },
            "history": {
                "dates": history_dates,
                "results": history_correct,
            },
            "summary": {
                "total": self.progress_data["total_questions"],
                "accuracy": self._calculate_accuracy(
                    self.progress_data["total_questions"],
                    self.progress_data["correct_answers"]
                ),
                "streak": self.progress_data.get("current_streak", 0),
                "best_streak": self.progress_data.get("best_streak", 0),
            }
        }

    def generate_certificate_content(self) -> Dict:
        """生成证书内容"""
        total = self.progress_data["total_questions"]
        accuracy = self._calculate_accuracy(total, self.progress_data["correct_answers"])

        # 判断是否满足颁发证书的条件
        if total < 20 or accuracy < 60:
            return None

        level = "初级"
        if accuracy >= 80 and total >= 30:
            level = "高级"
        elif accuracy >= 65 and total >= 20:
            level = "中级"

        return {
            "title": "SQL 学习能力认证证书",
            "recipient": self.memory_data.get("user_profile", {}).get("name", "同学"),
            "level": level,
            "achievement": f"完成{total}道练习题，达到{accuracy}%的正确率",
            "date": datetime.now().strftime("%Y年%m月%d日"),
            "certificate_id": f"SQL-{self.user_id}-{datetime.now().strftime('%Y%m%d')}",
            "skills_mastered": self._get_mastered_skills(),
        }

    def _get_mastered_skills(self) -> List[str]:
        """获取已掌握的技能列表"""
        mastered = []
        skill_mastery = self.progress_data.get("skill_mastery", {})

        for skill, stats in skill_mastery.items():
            if stats.get("attempted", 0) >= 3:
                acc = self._calculate_accuracy(stats.get("attempted", 0), stats.get("correct", 0))
                if acc >= 70:
                    mastered.append(skill)

        return mastered
