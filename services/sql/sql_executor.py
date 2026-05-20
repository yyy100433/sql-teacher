"""SQL 执行引擎 - 执行用户 SQL 并返回结果"""

import sqlite3
import re
from typing import List, Tuple, Optional
from dataclasses import dataclass


def _normalize_sql_syntax(sql: str) -> str:
    """将 SQL 语句转换为 SQLite 兼容语法"""
    result = sql

    # 移除 AUTO_INCREMENT
    result = re.sub(r'\bAUTO_INCREMENT\b', '', result, flags=re.IGNORECASE)

    # 移除 ON DELETE CASCADE/RESTRICT/SET NULL
    result = re.sub(r'\s+ON DELETE (CASCADE|RESTRICT|SET NULL)', '', result, flags=re.IGNORECASE)
    result = re.sub(r'\s+ON UPDATE (CASCADE|RESTRICT|SET NULL)', '', result, flags=re.IGNORECASE)

    # 将 TINYINT 转换为 INTEGER
    result = re.sub(r'\bTINYINT\s*\(\d+\)', 'INTEGER', result, flags=re.IGNORECASE)
    result = re.sub(r'\bTINYINT\b', 'INTEGER', result, flags=re.IGNORECASE)

    # 将 DATETIME DEFAULT CURRENT_TIMESTAMP 转换为 TEXT
    result = re.sub(r'DATETIME\s+DEFAULT\s+CURRENT_TIMESTAMP', 'TEXT', result, flags=re.IGNORECASE)
    result = re.sub(r'\bDATETIME\b', 'TEXT', result, flags=re.IGNORECASE)
    result = re.sub(r'\bDATE\b', 'TEXT', result, flags=re.IGNORECASE)

    # 将 INT PRIMARY KEY 转换为 INTEGER PRIMARY KEY
    result = re.sub(r'\bINT\s+PRIMARY KEY\b', 'INTEGER PRIMARY KEY', result, flags=re.IGNORECASE)

    # 将 VARCHAR 转换为 TEXT
    result = re.sub(r'VARCHAR\s*\(\d+\)', 'TEXT', result, flags=re.IGNORECASE)

    # 将 DECIMAL 转换为 NUMERIC
    result = re.sub(r'DECIMAL\s*\(\d+,\s*\d+\)', 'NUMERIC', result, flags=re.IGNORECASE)

    return result.strip()


@dataclass
class SQLExecutionResult:
    """SQL 执行结果"""
    success: bool
    columns: List[str]  # 列名
    rows: List[Tuple]   # 数据行
    error_message: Optional[str] = None
    row_count: int = 0


class SQLExecutor:
    """SQL 执行引擎"""

    def __init__(self):
        # 保持一个持久连接，避免内存数据库丢失
        self._conn = None
        self._current_schema_name = None
        self._initialize_default_database()

    def _get_connection(self):
        """获取数据库连接"""
        if self._conn is None:
            self._conn = sqlite3.connect(":memory:", check_same_thread=False)
        return self._conn

    def _initialize_default_database(self):
        """初始化默认电商数据库"""
        from services.sql.database_manager import database_manager
        schema = database_manager.get_current_schema()
        if schema:
            self._init_database_with_schema(schema)

    def _init_database_with_schema(self, schema):
        """使用指定的 schema 初始化数据库"""
        conn = self._get_connection()
        cursor = conn.cursor()

        # 清除所有现有表
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = cursor.fetchall()
        for table in tables:
            try:
                cursor.execute(f"DROP TABLE IF EXISTS {table[0]}")
            except:
                pass

        # 执行创建表语句（先转换为 SQLite 兼容语法）
        for create_stmt in schema.create_statements:
            normalized_stmt = _normalize_sql_syntax(create_stmt)
            try:
                cursor.execute(normalized_stmt)
            except sqlite3.Error as e:
                print(f"创建表错误：{e}, SQL: {normalized_stmt}")

        # 执行插入数据语句
        for insert_stmt in schema.insert_statements:
            try:
                cursor.execute(insert_stmt)
            except sqlite3.Error as e:
                print(f"插入数据错误：{e}, SQL: {insert_stmt}")

        conn.commit()
        self._current_schema_name = schema.name

    def switch_database(self, schema_name: str) -> bool:
        """切换到指定的数据库 schema

        Args:
            schema_name: 数据库名称

        Returns:
            bool: 切换是否成功
        """
        from services.sql.database_manager import database_manager
        schema = database_manager.get_schema(schema_name)

        if schema is None:
            return False

        # 重新初始化数据库
        self._conn = None
        self._init_database_with_schema(schema)
        return True

    def get_current_database(self) -> str:
        """获取当前数据库名称"""
        return self._current_schema_name or "未知数据库"

    def execute_sql(self, sql: str) -> SQLExecutionResult:
        """执行 SQL 语句并返回结果

        Args:
            sql: SQL 查询语句

        Returns:
            SQLExecutionResult: 执行结果对象
        """
        try:
            conn = self._get_connection()
            cursor = conn.cursor()

            # 执行查询
            cursor.execute(sql)

            # 获取列名
            columns = [desc[0] for desc in cursor.description] if cursor.description else []

            # 获取结果行
            rows = cursor.fetchall()

            return SQLExecutionResult(
                success=True,
                columns=columns,
                rows=rows,
                row_count=len(rows)
            )

        except sqlite3.Error as e:
            return SQLExecutionResult(
                success=False,
                columns=[],
                rows=[],
                error_message=str(e),
                row_count=0
            )

    def format_result_as_markdown(self, result: SQLExecutionResult) -> str:
        """将执行结果格式化为 Markdown 表格

        Args:
            result: SQL 执行结果

        Returns:
            Markdown 格式的表格字符串
        """
        if not result.success:
            return f"❌ 执行错误：{result.error_message}"

        if not result.columns:
            return "✅ SQL 执行成功，但无结果返回"

        # 构建表格
        md = f"\n📊 查询结果 ({result.row_count} 行)\n\n"

        # 表头
        header = "| " + " | ".join(result.columns) + " |"
        md += header + "\n"

        # 分隔线
        separator = "| " + " | ".join(["---"] * len(result.columns)) + " |"
        md += separator + "\n"

        # 数据行
        for row in result.rows:
            row_str = "| " + " | ".join(str(val) if val is not None else "NULL" for val in row) + " |"
            md += row_str + "\n"

        return md


# 单例实例
sql_executor = SQLExecutor()
