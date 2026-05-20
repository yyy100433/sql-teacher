"""数据库生成器 - 使用 LLM 自动生成数据库 schema"""

import os
import yaml
import re
from typing import Dict, List, Optional
from datetime import datetime
from model.factory import get_chat_model


class DatabaseGenerator:
    """数据库生成器 - 自动生成数据库 schema 文件"""

    def __init__(self):
        self.llm = get_chat_model()

    def generate_database(self, theme: str, description: str = "") -> Dict:
        """基于主题和描述生成数据库 schema

        Args:
            theme: 数据库主题（如：餐厅管理、物流系统、人事管理）
            description: 详细描述（可选）

        Returns:
            包含生成结果的字典
        """
        # 构建提示词
        prompt = self._build_generation_prompt(theme, description)

        try:
            # 调用 LLM 生成数据库结构
            response = self.llm.invoke(prompt)
            content = response.content.strip()

            # 解析生成的内容
            schema_data = self._parse_llm_response(content)

            # 验证和补充 schema，并转换为 SQLite 兼容语法
            schema_data = self._validate_and_complete_schema(schema_data, theme)

            # 生成 YAML 文件
            file_path = self._save_schema_file(schema_data)

            return {
                "success": True,
                "message": f"成功生成数据库 '{schema_data['name']}'",
                "file_path": file_path,
                "schema": schema_data
            }

        except Exception as e:
            return {
                "success": False,
                "message": f"生成数据库失败：{str(e)}",
                "error": str(e)
            }

    def _build_generation_prompt(self, theme: str, description: str) -> str:
        """构建数据库生成的提示词"""
        base_prompt = f"""你是一个专业的数据库设计师。请设计一个完整的 SQL 数据库 schema。

【重要】必须使用 SQLite 数据库语法！不要用 MySQL 语法！

主题：{theme}
"""
        if description:
            base_prompt += f"详细需求：{description}\n"

        base_prompt += """
要求：
1. 设计 3-6 个相互关联的表，每个表要有明确的用途
2. 表名使用英文小写，多个单词用下划线连接
3. 每个表必须有主键（id），SQLite 中只用 PRIMARY KEY，不要用 AUTO_INCREMENT
4. 表之间要有合理的外键关联
5. 每个表设计 5-8 个字段，包含各种类型的数据
6. 字段类型使用：INTEGER, TEXT, REAL, NUMERIC（不要用 TINYINT、DATETIME 等特殊类型）
7. 布尔值用 INTEGER 表示（0/1）
8. 提供每个表的 10-15 条示例数据
9. 生成完整的 CREATE TABLE 和 INSERT 语句

【SQLite 语法规范 - 必须严格遵守】
- 主键：使用"id INTEGER PRIMARY KEY"即可（SQLite 会自动自增）
- 绝对禁止使用：AUTO_INCREMENT、TINYINT(1)、ON DELETE CASCADE、ON DELETE RESTRICT、DEFAULT CURRENT_TIMESTAMP
- 时间戳字段：使用 TEXT 类型存储日期字符串，或 INTEGER 存储时间戳
- 默认值：可以使用 DEFAULT 'value' 设置字符串默认值
- 外键：FOREIGN KEY (column) REFERENCES table(column) 不加级联操作

【正确示例】
- CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT NOT NULL, age INTEGER, email TEXT UNIQUE)
- CREATE TABLE orders (id INTEGER PRIMARY KEY, user_id INTEGER, total_amount NUMERIC, status TEXT DEFAULT 'pending', FOREIGN KEY (user_id) REFERENCES users(id))

【错误示例 - 绝对不要这样写】
- id INT PRIMARY KEY AUTO_INCREMENT  (MySQL 语法)
- is_active TINYINT(1) DEFAULT 1     (MySQL 语法)
- created_at DATETIME DEFAULT CURRENT_TIMESTAMP
- ON DELETE CASCADE / ON DELETE RESTRICT

请严格按照以下 YAML 格式输出（只输出 YAML 内容，不要有其他文字）：

```yaml
name: 中文数据库名称
description: 数据库描述，说明用途和包含的主要表

tables:
  - name: 表名（英文小写）
    description: 表的中文描述
    columns:
      - name: id
        type: INTEGER
        primary_key: true
        description: 主键 ID
      - name: 字段名
        type: TEXT 或 INTEGER 或 REAL 或 NUMERIC
        description: 字段描述
      - name: 字段名
        type: INTEGER
        foreign_key: 外键引用的表和字段（如：customers.id）
        description: 字段描述
    # ... 更多字段

  # ... 更多表

sample_data:
  表名:
    - [值 1, 值 2, 值 3, ...]
    - [值 1, 值 2, 值 3, ...]
  # ... 每个表的数据

create_statements:
  - "CREATE TABLE 表名 (id INTEGER PRIMARY KEY, col1 TEXT NOT NULL, col2 INTEGER, FOREIGN KEY (col3) REFERENCES 表 (id))"
  # ... 每个表的创建语句，注意使用 SQLite 语法

insert_statements:
  - "INSERT INTO 表名 VALUES (...)"
  # ... 每个表的插入语句
```

设计原则：
- 数据要真实、合理、有意义
- 表之间的关系要符合业务逻辑
- 包含丰富的数据类型（字符串、数字、日期、枚举等）
- 示例数据要多样化，覆盖各种情况
- 适合用于 SQL 教学和练习

请生成一个完整、可直接在 SQLite 中使用的数据库 schema。
"""
        return base_prompt

    def _parse_llm_response(self, content: str) -> Dict:
        """解析 LLM 返回的内容"""
        # 提取 YAML 内容
        yaml_match = re.search(r'```yaml\s*(.*?)```', content, re.DOTALL)
        if yaml_match:
            yaml_content = yaml_match.group(1)
        else:
            # 如果没有代码块，尝试直接使用内容
            yaml_content = content

        # 解析 YAML
        schema_data = yaml.safe_load(yaml_content)

        if not isinstance(schema_data, dict):
            raise ValueError("LLM 返回的内容格式不正确")

        return schema_data

    def _normalize_sql_syntax(self, sql: str) -> str:
        """将 SQL 语句转换为 SQLite 兼容语法"""
        result = sql

        # 移除 AUTO_INCREMENT
        result = re.sub(r'\bAUTO_INCREMENT\b', '', result, flags=re.IGNORECASE)

        # 移除 ON DELETE CASCADE/RESTRICT
        result = re.sub(r'\s+ON DELETE (CASCADE|RESTRICT|SET NULL)', '', result, flags=re.IGNORECASE)

        # 将 TINYINT 转换为 INTEGER
        result = re.sub(r'\bTINYINT\s*\(\d+\)', 'INTEGER', result, flags=re.IGNORECASE)
        result = re.sub(r'\bTINYINT\b', 'INTEGER', result, flags=re.IGNORECASE)

        # 将 DATETIME DEFAULT CURRENT_TIMESTAMP 转换为 TEXT
        result = re.sub(r'DATETIME\s+DEFAULT\s+CURRENT_TIMESTAMP', 'TEXT', result, flags=re.IGNORECASE)
        result = re.sub(r'\bDATETIME\b', 'TEXT', result, flags=re.IGNORECASE)

        # 将 INT 转换为 INTEGER
        result = re.sub(r'\bINT\s+PRIMARY KEY\b', 'INTEGER PRIMARY KEY', result, flags=re.IGNORECASE)
        result = re.sub(r'\bINT(?!\S)', 'INTEGER', result, flags=re.IGNORECASE)

        return result

    def _validate_and_complete_schema(self, schema_data: Dict, theme: str) -> Dict:
        """验证和补充 schema 数据"""
        # 确保基本字段存在
        if 'name' not in schema_data:
            schema_data['name'] = f"{theme}数据库"
        if 'description' not in schema_data:
            schema_data['description'] = f"一个{theme}相关的数据库系统"

        # 确保 tables 存在且格式正确
        if 'tables' not in schema_data or not schema_data['tables']:
            raise ValueError("数据库 schema 缺少表定义")

        tables = schema_data['tables']
        if not isinstance(tables, list):
            raise ValueError("tables 必须是列表")

        # 验证每个表
        table_names = set()
        for table in tables:
            if 'name' not in table:
                raise ValueError("表定义缺少 name 字段")
            table_names.add(table['name'])

            if 'description' not in table:
                table['description'] = f"{table['name']}表"

            if 'columns' not in table or not table['columns']:
                raise ValueError(f"表 {table['name']} 缺少字段定义")

            # 验证字段
            has_primary_key = False
            for col in table['columns']:
                if 'name' not in col or 'type' not in col:
                    raise ValueError(f"表 {table['name']} 的字段定义不完整")
                if col.get('primary_key'):
                    has_primary_key = True
                if 'description' not in col:
                    col['description'] = col['name']

            if not has_primary_key:
                # 如果没有主键，将第一个字段设为主键
                table['columns'][0]['primary_key'] = True

        # 确保 sample_data 存在
        if 'sample_data' not in schema_data:
            schema_data['sample_data'] = {}

        # 确保 create_statements 存在，并转换为 SQLite 语法
        if 'create_statements' not in schema_data or not schema_data['create_statements']:
            schema_data['create_statements'] = self._generate_create_statements(tables)
        else:
            # 转换现有的 CREATE 语句为 SQLite 语法
            schema_data['create_statements'] = [
                self._normalize_sql_syntax(stmt) for stmt in schema_data['create_statements']
            ]

        # 确保 insert_statements 存在
        if 'insert_statements' not in schema_data or not schema_data['insert_statements']:
            schema_data['insert_statements'] = self._generate_insert_statements(
                table_names, schema_data.get('sample_data', {})
            )

        return schema_data

    def _generate_create_statements(self, tables: List[Dict]) -> List[str]:
        """生成 CREATE TABLE 语句（SQLite 语法）"""
        statements = []

        for table in tables:
            table_name = table['name']
            columns = table.get('columns', [])

            col_defs = []
            foreign_keys = []

            for col in columns:
                col_name = col['name']
                col_type = col['type']

                # 转换为 SQLite 兼容类型
                col_type = self._normalize_type(col_type)

                col_def = f"{col_name} {col_type}"
                if col.get('primary_key'):
                    col_def += " PRIMARY KEY"

                col_defs.append(col_def)

                if col.get('foreign_key'):
                    # SQLite 外键不加级联操作
                    foreign_keys.append(f"FOREIGN KEY ({col_name}) REFERENCES {col['foreign_key']}")

            # 添加外键约束
            if foreign_keys:
                col_defs.extend(foreign_keys)

            create_stmt = f"CREATE TABLE {table_name} ({', '.join(col_defs)})"
            statements.append(create_stmt)

        return statements

    def _normalize_type(self, col_type: str) -> str:
        """将数据类型转换为 SQLite 兼容类型"""
        col_type_upper = col_type.upper().strip()

        # SQLite 支持的五种存储类
        type_mapping = {
            'INT': 'INTEGER',
            'INTEGER': 'INTEGER',
            'TINYINT': 'INTEGER',
            'SMALLINT': 'INTEGER',
            'MEDIUMINT': 'INTEGER',
            'BIGINT': 'INTEGER',
            'TEXT': 'TEXT',
            'VARCHAR': 'TEXT',
            'CHAR': 'TEXT',
            'CLOB': 'TEXT',
            'REAL': 'REAL',
            'FLOAT': 'REAL',
            'DOUBLE': 'REAL',
            'NUMERIC': 'NUMERIC',
            'DECIMAL': 'NUMERIC',
            'DATE': 'TEXT',
            'DATETIME': 'TEXT',
            'TIME': 'TEXT',
            'TIMESTAMP': 'TEXT',
            'BLOB': 'BLOB',
        }

        return type_mapping.get(col_type_upper, col_type)

    def _generate_insert_statements(self, table_names: set, sample_data: Dict) -> List[str]:
        """生成 INSERT 语句"""
        statements = []

        for table_name, rows in sample_data.items():
            if table_name not in table_names:
                continue

            for row in rows:
                # 处理不同类型的值
                values = []
                for val in row:
                    if val is None:
                        values.append("NULL")
                    elif isinstance(val, str):
                        # 转义单引号
                        escaped = str(val).replace("'", "''")
                        values.append(f"'{escaped}'")
                    else:
                        values.append(str(val))

                insert_stmt = f"INSERT INTO {table_name} VALUES ({', '.join(values)})"
                statements.append(insert_stmt)

        return statements

    def _save_schema_file(self, schema_data: Dict) -> str:
        """保存 schema 到 YAML 文件"""
        from utils.path_tool import get_abs_path

        schemas_dir = get_abs_path("data/sql_schemas")

        # 确保目录存在
        os.makedirs(schemas_dir, exist_ok=True)

        # 生成文件名（使用数据库名称的拼音或英文）
        db_name = schema_data['name']
        # 移除特殊字符，转换为小写
        file_name = re.sub(r'[^\w\s-]', '', db_name).strip().lower()
        file_name = re.sub(r'[-\s]+', '_', file_name)

        # 添加时间戳避免重复
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        file_name = f"{file_name}_{timestamp}.yaml"

        file_path = os.path.join(schemas_dir, file_name)

        # 保存 YAML 文件
        with open(file_path, 'w', encoding='utf-8') as f:
            yaml.dump(schema_data, f, allow_unicode=True, sort_keys=False, default_flow_style=False)

        return file_path

    def get_predefined_themes(self) -> List[Dict]:
        """获取预定义的数据库主题模板"""
        return [
            {
                "name": "餐厅管理系统",
                "description": "包含菜品、订单、员工、库存等表的餐厅管理数据库",
                "tables": ["菜单", "订单", "员工", "库存", "供应商"]
            },
            {
                "name": "物流管理系统",
                "description": "包含运单、车辆、司机、仓库、客户等表的物流管理数据库",
                "tables": ["运单", "车辆", "司机", "仓库", "客户"]
            },
            {
                "name": "人事管理系统",
                "description": "包含员工、部门、薪资、考勤、招聘等表的人事管理数据库",
                "tables": ["员工", "部门", "薪资", "考勤", "职位"]
            },
            {
                "name": "酒店管理系统",
                "description": "包含客房、预订、客户、服务、账单等表的酒店管理数据库",
                "tables": ["客房", "预订", "客户", "服务", "账单"]
            },
            {
                "name": "电商评论系统",
                "description": "包含商品、用户、评论、评分、订单等表的电商评论数据库",
                "tables": ["商品", "用户", "评论", "评分", "订单"]
            },
            {
                "name": "电影票务系统",
                "description": "包含电影、影院、场次、座位、订单等表的电影票务数据库",
                "tables": ["电影", "影院", "场次", "座位", "订单"]
            },
            {
                "name": "健身房管理系统",
                "description": "包含会员、课程、教练、预约、消费等表的健身房管理数据库",
                "tables": ["会员", "课程", "教练", "预约", "消费"]
            },
            {
                "name": "社交媒体系统",
                "description": "包含用户、帖子、评论、点赞、关注等表的社交媒体数据库",
                "tables": ["用户", "帖子", "评论", "点赞", "关注"]
            }
        ]


# 单例实例
database_generator = DatabaseGenerator()


if __name__ == "__main__":
    # 测试
    generator = DatabaseGenerator()
    result = generator.generate_database(
        theme="餐厅管理系统",
        description="一个包含菜品、订单、员工管理的餐厅系统"
    )
    print(result)
