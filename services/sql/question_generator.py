"""SQL 题目生成器 - 生成不同类型和难度的 SQL 查询题目"""

import random
from typing import Optional
from model.factory import get_chat_model
from services.sql.sql_executor import sql_executor
from services.sql.database_manager import database_manager


class QuestionGenerator:
    """SQL 题目生成器"""

    def __init__(self):
        self.llm = get_chat_model()
        self.current_schema = None
        self._load_current_schema()

    def _load_current_schema(self):
        """加载当前选中的数据库schema"""
        self.current_schema = database_manager.get_schema_for_llm()

    def switch_schema(self, schema_name: str) -> bool:
        """切换到指定的数据库schema

        Args:
            schema_name: 数据库名称

        Returns:
            bool: 切换是否成功
        """
        if database_manager.switch_schema(schema_name):
            self._load_current_schema()
            # 同时切换SQL执行器的数据库
            sql_executor.switch_database(schema_name)
            return True
        return False

    def get_current_database_name(self) -> str:
        """获取当前数据库名称"""
        return database_manager.current_schema_name

    def generate_question(
        self,
        difficulty: str = "medium",
        question_type: str = None,
        topic: str = None
    ) -> dict:
        """
        生成一道 SQL 练习题

        Args:
            difficulty: 难度级别 (easy/medium/hard)
            question_type: 题目类型 (select/join/aggregation/subquery/group_by/order_by/filter)
            topic: 主题方向 (用户/商品/订单/销售分析)

        Returns:
            包含题目信息的字典
        """
        schema_desc = self._format_schema_description()
        schema_info = self.get_schema_display()

        # 定义不同难度和类型的提示词
        type_guidance = self._get_type_guidance(question_type)
        difficulty_guidance = self._get_difficulty_guidance(difficulty)

        # 获取实际的数据内容，用于生成符合数据的题目
        actual_data_info = self._get_actual_data_info()

        prompt = f"""你是一个 SQL 教学助手。请根据以下数据库结构和实际数据，生成一道 SQL 练习题。

数据库结构：
{schema_desc}

实际数据内容（生成题目时必须基于这些真实数据）：
{actual_data_info}

重要约束：
1. 生成的题目必须能基于上述实际数据得出结果
2. 查询条件（如类别、城市、品牌等）必须使用实际存在的值
3. 数值条件（如价格阈值、数量等）应该合理，能筛选出实际存在的记录

要求：
- 难度：{difficulty_guidance}
- 题目类型：{type_guidance if question_type else "随机选择一种类型"}
- 主题：{topic if topic else "随机选择一个业务场景"}

请按以下 JSON 格式返回（不要有其他多余内容）：
{{
    "question": "题目描述，清晰说明需要查询什么信息",
    "required_skills": ["技能点 1", "技能点 2"],
    "hint": "给学生的提示，不要太直接",
    "reference_sql": "参考答案的 SQL 语句",
    "explanation": "答案的详细解释，说明 SQL 各部分的作用"
}}
"""

        response = self.llm.invoke(prompt)
        content = response.content.strip()

        # 尝试解析 JSON
        import json
        try:
            # 清理可能的 markdown 标记
            content = content.replace("```json", "").replace("```", "").strip()
            result = json.loads(content)
        except:
            # 如果解析失败，使用预定义的题目模板
            result = self._generate_template_question(difficulty, question_type, topic)

        # 验证生成的 SQL 是否能返回数据
        reference_sql = result.get("reference_sql", "")
        if reference_sql:
            exec_result = sql_executor.execute_sql(reference_sql)
            if not exec_result.success or exec_result.row_count == 0:
                # SQL 执行失败或无数据，使用模板题目
                result = self._generate_template_question(difficulty, question_type, topic)
                # 再次验证模板题目的 SQL
                template_sql = result.get("reference_sql", "")
                template_result = sql_executor.execute_sql(template_sql)
                if not template_result.success or template_result.row_count == 0:
                    # 如果模板也不行，使用一个简单且必定有数据的题目
                    result = self._get_fallback_question()

        result["difficulty"] = difficulty
        result["question_type"] = question_type or self._infer_question_type(result.get("reference_sql", ""))
        result["topic"] = topic
        # 添加数据库结构信息到题目中
        result["schema_info"] = schema_info

        return result

    def _get_fallback_question(self) -> dict:
        """获取兜底题目（必定有数据返回）

        根据当前数据库类型返回合适的兜底题目
        """
        schema = self.current_schema
        if not schema:
            return {
                "question": "查询所有用户的用户名和城市。",
                "required_skills": ["SELECT 语句", "字段选择"],
                "hint": "从 users 表中选择 username 和 city 列",
                "reference_sql": "SELECT username, city FROM users;",
                "explanation": "使用 SELECT 语句选择 username 和 city 两个字段，FROM 指定数据来源为 users 表。"
            }

        schema_name = schema.get("name", "")
        tables = list(schema.get("tables", {}).keys())

        # 根据数据库类型选择兜底题目
        if "学校" in schema_name or "students" in tables:
            return {
                "question": "查询所有学生的姓名和专业。",
                "required_skills": ["SELECT 语句", "字段选择"],
                "hint": "从 students 表中选择 student_name 和 major 列",
                "reference_sql": "SELECT student_name, major FROM students;",
                "explanation": "使用 SELECT 语句选择 student_name 和 major 两个字段，FROM 指定数据来源为 students 表。"
            }
        elif "图书馆" in schema_name or "books" in tables:
            return {
                "question": "查询所有图书的书名和作者。",
                "required_skills": ["SELECT 语句", "字段选择"],
                "hint": "从 books 表中选择 book_name 和 author 列",
                "reference_sql": "SELECT book_name, author FROM books;",
                "explanation": "使用 SELECT 语句选择 book_name 和 author 两个字段，FROM 指定数据来源为 books 表。"
            }
        elif "医院" in schema_name or "patients" in tables:
            return {
                "question": "查询所有病人的姓名和血型。",
                "required_skills": ["SELECT 语句", "字段选择"],
                "hint": "从 patients 表中选择 patient_name 和 blood_type 列",
                "reference_sql": "SELECT patient_name, blood_type FROM patients;",
                "explanation": "使用 SELECT 语句选择 patient_name 和 blood_type 两个字段，FROM 指定数据来源为 patients 表。"
            }
        else:
            # 默认电商数据库
            return {
                "question": "查询所有用户的用户名和城市。",
                "required_skills": ["SELECT 语句", "字段选择"],
                "hint": "从 users 表中选择 username 和 city 列",
                "reference_sql": "SELECT username, city FROM users;",
                "explanation": "使用 SELECT 语句选择 username 和 city 两个字段，FROM 指定数据来源为 users 表。"
            }

    def _format_schema_description(self) -> str:
        """格式化数据库模式描述"""
        tables = self.current_schema["tables"]
        desc = []

        for table_name, table_info in tables.items():
            cols = []
            for col in table_info["columns"]:
                col_str = f"{col['name']} ({col['type']})"
                if col.get("primary_key"):
                    col_str += " [主键]"
                if col.get("foreign_key"):
                    col_str += f" [外键->{col['foreign_key']}]"
                cols.append(col_str)

            desc.append(f"表 '{table_name}': {', '.join(cols)}")

        return "\n".join(desc)

    def _get_actual_data_info(self) -> str:
        """获取实际数据的信息摘要，用于生成符合真实数据的题目"""
        from services.sql.database_manager import database_manager

        schema = self.current_schema
        if not schema:
            return "暂无数据信息"

        info = []
        sample_data = database_manager.get_current_schema().sample_data if database_manager.get_current_schema() else {}

        # 根据当前数据库动态生成数据信息
        tables = schema.get("tables", {})

        for table_name, table_info in tables.items():
            info.append(f"\n【{table_name} 表】")

            # 获取该表的列信息
            columns = table_info.get("columns", [])
            table_sample_data = sample_data.get(table_name, [])

            # 根据表名和列名推断数据特征
            if table_name == "users":
                info.append("- 列: user_id, username, email, registration_date, city, membership_level")
                info.append("- 城市: 北京、上海、广州、深圳、杭州等")
                info.append("- 会员等级: VIP、普通、超级VIP")
            elif table_name == "products":
                info.append("- 列: product_id, product_name, category, price, stock_quantity, brand")
                info.append("- 类别: 家用电器、数码电子、服饰鞋包等")
                info.append("- 价格范围: 149-5999元")
            elif table_name == "orders":
                info.append("- 列: order_id, user_id, order_date, total_amount, status")
                info.append("- 状态: 已完成、已发货、待发货")
                info.append("- 订单金额范围: 199-8997元")
            elif table_name == "order_items":
                info.append("- 列: item_id, order_id, product_id, quantity, unit_price")
                info.append("- 购买数量范围: 1-4")
            elif table_name == "students":
                info.append("- 列: student_id, student_name, gender, birth_date, major, enrollment_year, class_id")
                info.append("- 专业: 计算机科学、软件工程、信息安全、人工智能等")
                info.append("- 入学年份: 2020、2021等")
            elif table_name == "teachers":
                info.append("- 列: teacher_id, teacher_name, gender, department, title, hire_date")
                info.append("- 院系: 计算机学院、软件学院、信息安全学院、人工智能学院等")
                info.append("- 职称: 教授、副教授、讲师、助教")
            elif table_name == "courses":
                info.append("- 列: course_id, course_name, credits, course_type, department")
                info.append("- 课程类型: 必修、选修")
                info.append("- 学分范围: 2.0-4.5")
            elif table_name == "enrollments":
                info.append("- 列: enrollment_id, student_id, course_id, teacher_id, semester, score")
                info.append("- 成绩范围: 0-100分")
            elif table_name == "books":
                info.append("- 列: book_id, book_name, author, publisher, publish_year, category, isbn, price, total_quantity, available_quantity")
                info.append("- 类别: 计算机、科幻小说、文学、古典文学等")
                info.append("- 价格范围: 28-139元")
            elif table_name == "readers":
                info.append("- 列: reader_id, reader_name, gender, phone, email, reader_type, register_date, max_books")
                info.append("- 读者类型: 学生、教师、校外人员")
            elif table_name == "borrow_records":
                info.append("- 列: borrow_id, reader_id, book_id, borrow_date, due_date, return_date, status")
                info.append("- 借阅状态: 借阅中、已归还、逾期")
            elif table_name == "patients":
                info.append("- 列: patient_id, patient_name, gender, birth_date, phone, address, blood_type, register_date")
                info.append("- 血型: A、B、AB、O")
            elif table_name == "doctors":
                info.append("- 列: doctor_id, doctor_name, gender, department_id, title, specialty, phone, hire_date")
                info.append("- 职称: 主任医师、副主任医师、主治医师、住院医师")
            elif table_name == "departments":
                info.append("- 列: department_id, department_name, location, phone")
                info.append("- 科室: 内科、外科、儿科、妇产科、骨科、眼科等")
            elif table_name == "appointments":
                info.append("- 列: appointment_id, patient_id, doctor_id, appointment_date, appointment_time, status, symptom")
                info.append("- 预约状态: 已预约、已取消、已完成")
            elif table_name == "medical_records":
                info.append("- 列: record_id, patient_id, doctor_id, visit_date, diagnosis, treatment, prescription, cost")
                info.append("- 费用范围: 150-8500元")
            else:
                # 通用处理：列出所有列名
                col_names = [col.get("name", "") for col in columns]
                info.append(f"- 列: {', '.join(col_names)}")

            # 添加样本数据量信息
            if table_sample_data:
                info.append(f"- 共 {len(table_sample_data)} 条记录")

        info.append("\n【数据关联说明】")
        info.append("- 表之间通过外键关联")
        info.append("- 数据分布均匀，适合各种查询练习")

        return "\n".join(info)

    def get_schema_display(self) -> str:
        """获取格式化显示的数据库结构（Markdown 表格）"""
        return database_manager.get_schema_display()

    def _get_type_guidance(self, question_type: str) -> str:
        """获取题目类型指导"""
        type_map = {
            "select": "基础的 SELECT 查询，单表数据检索",
            "filter": "带 WHERE 条件的过滤查询",
            "join": "多表 JOIN 连接查询",
            "aggregation": "使用聚合函数 (COUNT/SUM/AVG/MAX/MIN) 的查询",
            "group_by": "使用 GROUP BY 分组统计",
            "order_by": "使用 ORDER BY 排序查询结果",
            "subquery": "使用子查询的复杂查询",
            "nested": "多层嵌套的复杂查询",
        }
        return type_map.get(question_type, "随机选择")

    def _get_difficulty_guidance(self, difficulty: str) -> str:
        """获取难度指导"""
        difficulty_map = {
            "easy": "简单 - 单表查询，基础条件过滤，适合初学者",
            "medium": "中等 - 涉及 2-3 表连接，或需要聚合函数和分组",
            "hard": "困难 - 复杂的多表连接、子查询、或需要综合多个知识点",
        }
        return difficulty_map.get(difficulty, "中等难度")

    def _generate_template_question(
        self,
        difficulty: str,
        question_type: str,
        topic: str
    ) -> dict:
        """使用预定义模板生成题目（LLM 失败时的兜底方案）

        根据当前数据库类型返回合适的模板题目
        """
        from services.sql.database_manager import database_manager

        schema = self.current_schema
        if not schema:
            return self._get_fallback_question()

        schema_name = schema.get("name", "")
        tables = list(schema.get("tables", {}).keys())

        # 根据数据库类型选择模板
        if "电商" in schema_name or any(t in tables for t in ["users", "products", "orders"]):
            return self._get_ecommerce_template(difficulty, question_type, topic)
        elif "学校" in schema_name or any(t in tables for t in ["students", "teachers", "courses"]):
            return self._get_school_template(difficulty, question_type, topic)
        elif "图书馆" in schema_name or any(t in tables for t in ["books", "readers", "borrow_records"]):
            return self._get_library_template(difficulty, question_type, topic)
        elif "医院" in schema_name or any(t in tables for t in ["patients", "doctors", "departments"]):
            return self._get_hospital_template(difficulty, question_type, topic)

        # 默认返回电商模板
        return self._get_ecommerce_template(difficulty, question_type, topic)

    def _get_ecommerce_template(self, difficulty: str, question_type: str, topic: str) -> dict:
        """获取电商数据库模板题目"""
        templates = {
            ("easy", "select", "用户"): {
                "question": "查询所有用户的用户 ID、用户名和所在城市。",
                "required_skills": ["SELECT 语句", "字段选择"],
                "hint": "只需要从 users 表中选择指定的列",
                "reference_sql": "SELECT user_id, username, city FROM users;",
                "explanation": "使用 SELECT 语句选择需要的列，FROM 指定数据来源表。"
            },
            ("easy", "filter", "商品"): {
                "question": "查询价格低于 500 元的所有商品名称和价格。",
                "required_skills": ["SELECT 语句", "WHERE 条件过滤"],
                "hint": "使用 WHERE 子句设置价格条件",
                "reference_sql": "SELECT product_name, price FROM products WHERE price < 500;",
                "explanation": "SELECT 选择需要的列，WHERE 过滤出价格小于 500 的记录。"
            },
            ("easy", "filter", "用户"): {
                "question": "查询所有 VIP 会员的用户名和邮箱。",
                "required_skills": ["SELECT 语句", "WHERE 条件过滤"],
                "hint": "使用 WHERE 子句筛选会员等级",
                "reference_sql": "SELECT username, email FROM users WHERE membership_level = 'VIP';",
                "explanation": "SELECT 选择需要的列，WHERE 过滤出会员等级为 VIP 的用户。"
            },
            ("medium", "join", "订单"): {
                "question": "查询每个订单的订单号、下单用户名和订单总金额。",
                "required_skills": ["JOIN 连接", "多表查询"],
                "hint": "需要从 orders 表和 users 表获取数据，通过 user_id 关联",
                "reference_sql": "SELECT o.order_id, u.username, o.total_amount FROM orders o JOIN users u ON o.user_id = u.user_id;",
                "explanation": "使用 INNER JOIN 将 orders 和 users 表通过 user_id 关联，然后选择需要的字段。"
            },
            ("medium", "aggregation", "销售分析"): {
                "question": "统计每个商品分类的总销售额和销售数量。",
                "required_skills": ["聚合函数", "GROUP BY 分组", "多表连接"],
                "hint": "需要先连接 products 和 order_items 表，然后按分类分组统计",
                "reference_sql": "SELECT p.category, SUM(oi.quantity * oi.unit_price) as total_sales, SUM(oi.quantity) as total_quantity FROM products p JOIN order_items oi ON p.product_id = oi.product_id GROUP BY p.category;",
                "explanation": "先通过 JOIN 连接两个表，然后用 GROUP BY 按分类分组，最后用 SUM 聚合函数计算总销售额和总数量。"
            },
            ("medium", "group_by", "用户"): {
                "question": "统计每个城市的用户数量。",
                "required_skills": ["聚合函数", "GROUP BY 分组"],
                "hint": "使用 COUNT 函数统计数量，按城市分组",
                "reference_sql": "SELECT city, COUNT(*) as user_count FROM users GROUP BY city;",
                "explanation": "使用 GROUP BY 按城市分组，COUNT(*) 计算每组的人数。"
            },
            ("medium", "order_by", "商品"): {
                "question": "查询所有商品名称和价格，按价格降序排列。",
                "required_skills": ["ORDER BY 排序", "降序排列"],
                "hint": "使用 ORDER BY 子句排序，DESC 表示降序",
                "reference_sql": "SELECT product_name, price FROM products ORDER BY price DESC;",
                "explanation": "ORDER BY price DESC 按价格从高到低排序输出结果。"
            },
            ("hard", "subquery", "用户"): {
                "question": "查询消费金额超过平均订单金额的用户名和总消费金额。",
                "required_skills": ["子查询", "聚合函数", "多表连接"],
                "hint": "需要计算平均订单金额，然后找出超过该金额的用户",
                "reference_sql": "SELECT u.username, SUM(o.total_amount) as total_spent FROM users u JOIN orders o ON u.user_id = o.user_id GROUP BY u.user_id, u.username HAVING SUM(o.total_amount) > (SELECT AVG(total_amount) FROM orders);",
                "explanation": "外层查询统计每个用户的总消费，内层子查询计算所有订单的平均金额，用 HAVING 进行分组后的条件筛选。"
            },
            ("hard", "nested", "销售分析"): {
                "question": "查询每个商品分类中价格最高的商品名称和价格。",
                "required_skills": ["子查询", "聚合函数", "分组"],
                "hint": "按分类分组找出每个分类的最大价格，然后匹配商品",
                "reference_sql": "SELECT p.product_name, p.category, p.price FROM products p WHERE p.price = (SELECT MAX(price) FROM products p2 WHERE p2.category = p.category);",
                "explanation": "相关子查询找出每个分类中的最高价格，外层查询匹配等于该价格的商品。"
            },
        }

        key = (difficulty, question_type or "select", topic or "用户")
        return templates.get(key, templates[("easy", "select", "用户")])

    def _get_school_template(self, difficulty: str, question_type: str, topic: str) -> dict:
        """获取学校教务数据库模板题目"""
        templates = {
            ("easy", "select", "学生"): {
                "question": "查询所有学生的学号、姓名和专业。",
                "required_skills": ["SELECT 语句", "字段选择"],
                "hint": "从 students 表中选择指定的列",
                "reference_sql": "SELECT student_id, student_name, major FROM students;",
                "explanation": "使用 SELECT 语句选择需要的列，FROM 指定数据来源表。"
            },
            ("easy", "filter", "学生"): {
                "question": "查询计算机科学专业的所有学生姓名和入学年份。",
                "required_skills": ["SELECT 语句", "WHERE 条件过滤"],
                "hint": "使用 WHERE 子句筛选专业",
                "reference_sql": "SELECT student_name, enrollment_year FROM students WHERE major = '计算机科学';",
                "explanation": "SELECT 选择需要的列，WHERE 过滤出专业为计算机科学的学生。"
            },
            ("medium", "join", "选课"): {
                "question": "查询每个学生的姓名、选修的课程名称和成绩。",
                "required_skills": ["多表 JOIN", "条件过滤"],
                "hint": "需要连接 students、enrollments 和 courses 表",
                "reference_sql": "SELECT s.student_name, c.course_name, e.score FROM students s JOIN enrollments e ON s.student_id = e.student_id JOIN courses c ON e.course_id = c.course_id;",
                "explanation": "使用多个 JOIN 连接三个表，获取学生选课和成绩信息。"
            },
            ("medium", "aggregation", "成绩"): {
                "question": "统计每个专业的平均成绩。",
                "required_skills": ["聚合函数", "GROUP BY 分组", "多表连接"],
                "hint": "连接 students 和 enrollments 表，按专业分组计算平均成绩",
                "reference_sql": "SELECT s.major, AVG(e.score) as avg_score FROM students s JOIN enrollments e ON s.student_id = e.student_id GROUP BY s.major;",
                "explanation": "使用 JOIN 连接两个表，GROUP BY 按专业分组，AVG 计算平均值。"
            },
            ("medium", "group_by", "教师"): {
                "question": "统计每个院系的教师数量。",
                "required_skills": ["聚合函数", "GROUP BY 分组"],
                "hint": "使用 COUNT 函数统计数量，按院系分组",
                "reference_sql": "SELECT department, COUNT(*) as teacher_count FROM teachers GROUP BY department;",
                "explanation": "使用 GROUP BY 按院系统计教师人数。"
            },
            ("hard", "subquery", "成绩"): {
                "question": "查询成绩高于该课程平均成绩的学生姓名和课程名称。",
                "required_skills": ["子查询", "多表连接"],
                "hint": "使用子查询计算每门课程的平均成绩",
                "reference_sql": "SELECT s.student_name, c.course_name, e.score FROM students s JOIN enrollments e ON s.student_id = e.student_id JOIN courses c ON e.course_id = c.course_id WHERE e.score > (SELECT AVG(score) FROM enrollments WHERE course_id = e.course_id);",
                "explanation": "子查询计算每门课程的平均成绩，外层查询找出高于平均成绩的学生。"
            },
        }

        key = (difficulty, question_type or "select", topic or "学生")
        return templates.get(key, templates[("easy", "select", "学生")])

    def _get_library_template(self, difficulty: str, question_type: str, topic: str) -> dict:
        """获取图书馆数据库模板题目"""
        templates = {
            ("easy", "select", "图书"): {
                "question": "查询所有图书的书名、作者和价格。",
                "required_skills": ["SELECT 语句", "字段选择"],
                "hint": "从 books 表中选择指定的列",
                "reference_sql": "SELECT book_name, author, price FROM books;",
                "explanation": "使用 SELECT 语句选择需要的列，FROM 指定数据来源表。"
            },
            ("easy", "filter", "图书"): {
                "question": "查询计算机类图书的书名和作者。",
                "required_skills": ["SELECT 语句", "WHERE 条件过滤"],
                "hint": "使用 WHERE 子句筛选类别",
                "reference_sql": "SELECT book_name, author FROM books WHERE category = '计算机';",
                "explanation": "SELECT 选择需要的列，WHERE 过滤出类别为计算机的图书。"
            },
            ("medium", "join", "借阅"): {
                "question": "查询每个借阅记录的读者姓名、书名和借阅状态。",
                "required_skills": ["多表 JOIN"],
                "hint": "需要连接 borrow_records、readers 和 books 表",
                "reference_sql": "SELECT r.reader_name, b.book_name, br.status FROM borrow_records br JOIN readers r ON br.reader_id = r.reader_id JOIN books b ON br.book_id = b.book_id;",
                "explanation": "使用多个 JOIN 连接三个表，获取借阅记录详情。"
            },
            ("medium", "aggregation", "借阅"): {
                "question": "统计每个类别的图书数量和总价格。",
                "required_skills": ["聚合函数", "GROUP BY 分组"],
                "hint": "使用 COUNT 和 SUM 函数，按类别分组",
                "reference_sql": "SELECT category, COUNT(*) as book_count, SUM(price) as total_price FROM books GROUP BY category;",
                "explanation": "使用 GROUP BY 按类别分组，COUNT 统计数量，SUM 计算总价格。"
            },
        }

        key = (difficulty, question_type or "select", topic or "图书")
        return templates.get(key, templates[("easy", "select", "图书")])

    def _get_hospital_template(self, difficulty: str, question_type: str, topic: str) -> dict:
        """获取医院管理数据库模板题目"""
        templates = {
            ("easy", "select", "病人"): {
                "question": "查询所有病人的姓名、性别和血型。",
                "required_skills": ["SELECT 语句", "字段选择"],
                "hint": "从 patients 表中选择指定的列",
                "reference_sql": "SELECT patient_name, gender, blood_type FROM patients;",
                "explanation": "使用 SELECT 语句选择需要的列，FROM 指定数据来源表。"
            },
            ("easy", "filter", "医生"): {
                "question": "查询内科的所有医生姓名和职称。",
                "required_skills": ["SELECT 语句", "WHERE 条件过滤", "多表连接"],
                "hint": "需要连接 doctors 和 departments 表筛选内科",
                "reference_sql": "SELECT d.doctor_name, d.title FROM doctors d JOIN departments dept ON d.department_id = dept.department_id WHERE dept.department_name = '内科';",
                "explanation": "JOIN 连接两个表，WHERE 筛选内科医生。"
            },
            ("medium", "join", "预约"): {
                "question": "查询每个预约的病人姓名、医生姓名和预约时间。",
                "required_skills": ["多表 JOIN"],
                "hint": "需要连接 appointments、patients 和 doctors 表",
                "reference_sql": "SELECT p.patient_name, d.doctor_name, a.appointment_date, a.appointment_time FROM appointments a JOIN patients p ON a.patient_id = p.patient_id JOIN doctors d ON a.doctor_id = d.doctor_id;",
                "explanation": "使用多个 JOIN 连接三个表，获取预约详情。"
            },
            ("medium", "aggregation", "病历"): {
                "question": "统计每个科室的就诊人数和总费用。",
                "required_skills": ["聚合函数", "GROUP BY 分组", "多表连接"],
                "hint": "连接 medical_records、doctors 和 departments 表",
                "reference_sql": "SELECT dept.department_name, COUNT(*) as visit_count, SUM(m.cost) as total_cost FROM medical_records m JOIN doctors d ON m.doctor_id = d.doctor_id JOIN departments dept ON d.department_id = dept.department_id GROUP BY dept.department_name;",
                "explanation": "JOIN 连接三个表，GROUP BY 按科室分组统计。"
            },
        }

        key = (difficulty, question_type or "select", topic or "病人")
        return templates.get(key, templates[("easy", "select", "病人")])

    def _infer_question_type(self, sql: str) -> str:
        """根据 SQL 推断题目类型"""
        sql_upper = sql.upper()

        if "JOIN" in sql_upper and sql_upper.count("FROM") > 1:
            return "nested" if sql_upper.count("SELECT") > 3 else "join"
        if "SUBQUERY" in sql_upper or sql_upper.count("SELECT") > 2:
            return "subquery"
        if "GROUP BY" in sql_upper:
            return "group_by"
        if any(func in sql_upper for func in ["COUNT(", "SUM(", "AVG(", "MAX(", "MIN("]):
            return "aggregation"
        if "ORDER BY" in sql_upper:
            return "order_by"
        if "WHERE" in sql_upper:
            return "filter"
        return "select"

    def generate_batch_questions(
        self,
        count: int = 5,
        difficulty: str = "medium"
    ) -> list[dict]:
        """批量生成题目"""
        questions = []
        types = ["select", "filter", "join", "aggregation", "group_by", "subquery"]
        topics = ["用户", "商品", "订单", "销售分析"]

        for _ in range(count):
            q_type = random.choice(types)
            topic = random.choice(topics)
            question = self.generate_question(difficulty, q_type, topic)
            questions.append(question)

        return questions


# 单例实例
question_generator = QuestionGenerator()
