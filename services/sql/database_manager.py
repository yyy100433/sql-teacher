"""数据库管理器 - 管理多个数据库schema的加载和切换"""

import os
import yaml
from typing import Dict, List, Optional
from dataclasses import dataclass, field


@dataclass
class DatabaseSchema:
    """数据库schema数据结构"""
    name: str
    description: str
    tables: Dict
    sample_data: Dict
    create_statements: List[str]
    insert_statements: List[str]
    file_path: str


class DatabaseManager:
    """数据库管理器 - 管理多个数据库schema"""

    def __init__(self):
        self.schemas: Dict[str, DatabaseSchema] = {}
        self.current_schema_name: str = "电商数据库"
        self._load_all_schemas()

    def _get_schemas_directory(self) -> str:
        """获取schema文件目录"""
        from utils.path_tool import get_abs_path
        return get_abs_path("data/sql_schemas")

    def _load_all_schemas(self):
        """加载所有schema文件"""
        schemas_dir = self._get_schemas_directory()

        if not os.path.exists(schemas_dir):
            print(f"Schema目录不存在: {schemas_dir}")
            return

        for filename in os.listdir(schemas_dir):
            if filename.endswith('.yaml') or filename.endswith('.yml'):
                file_path = os.path.join(schemas_dir, filename)
                self._load_schema_file(file_path)

    def _load_schema_file(self, file_path: str):
        """加载单个schema文件"""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                data = yaml.safe_load(f)

            schema = DatabaseSchema(
                name=data.get('name', '未命名数据库'),
                description=data.get('description', ''),
                tables=data.get('tables', {}),
                sample_data=data.get('sample_data', {}),
                create_statements=data.get('create_statements', []),
                insert_statements=data.get('insert_statements', []),
                file_path=file_path
            )

            self.schemas[schema.name] = schema
            print(f"加载数据库schema: {schema.name}")

        except Exception as e:
            print(f"加载schema文件失败 {file_path}: {e}")

    def get_schema_names(self) -> List[str]:
        """获取所有数据库名称列表"""
        return list(self.schemas.keys())

    def get_schema_info(self) -> List[Dict]:
        """获取所有数据库的基本信息"""
        return [
            {
                "name": name,
                "description": schema.description
            }
            for name, schema in self.schemas.items()
        ]

    def get_schema(self, name: str) -> Optional[DatabaseSchema]:
        """获取指定名称的schema"""
        return self.schemas.get(name)

    def get_current_schema(self) -> DatabaseSchema:
        """获取当前选中的schema"""
        schema = self.schemas.get(self.current_schema_name)
        if schema is None:
            # 如果没有当前schema，返回第一个
            if self.schemas:
                first_name = list(self.schemas.keys())[0]
                self.current_schema_name = first_name
                return self.schemas[first_name]
        return schema

    def switch_schema(self, name: str) -> bool:
        """切换到指定数据库"""
        if name in self.schemas:
            self.current_schema_name = name
            return True
        return False

    def get_schema_display(self, schema_name: Optional[str] = None) -> str:
        """获取格式化显示的数据库结构（Markdown表格）"""
        schema = self.get_schema(schema_name) if schema_name else self.get_current_schema()

        if not schema:
            return "未找到数据库schema"

        result = f"📚 **{schema.name}**\n\n"
        result += f"{schema.description}\n\n"

        # 为每个表生成示例数据展示
        sample_data = schema.sample_data
        tables = schema.tables

        for table in tables:
            table_name = table.get('name', '')
            columns = table.get('columns', [])
            col_names = [c['name'] for c in columns]

            data = sample_data.get(table_name, [])

            # Markdown表格格式
            result += f"\n**{table_name}** 表\n\n"

            if col_names:
                # 表头
                header = "| " + " | ".join(col_names) + " |"
                result += header + "\n"

                # 分隔线
                separator = "| " + " | ".join(["---"] * len(col_names)) + " |"
                result += separator + "\n"

                # 数据行（最多显示5行）
                for row_data in data[:5]:
                    row = "| " + " | ".join(str(val) if val is not None else "NULL" for val in row_data) + " |"
                    result += row + "\n"

            result += "\n"

        return result

    def get_schema_for_llm(self, schema_name: Optional[str] = None) -> Dict:
        """获取适合LLM使用的schema格式（字典形式）"""
        schema = self.get_schema(schema_name) if schema_name else self.get_current_schema()

        if not schema:
            return {}

        # 转换为question_generator期望的格式
        tables_dict = {}
        for table in schema.tables:
            table_name = table.get('name', '')
            tables_dict[table_name] = {
                'columns': table.get('columns', [])
            }

        return {
            'name': schema.name,
            'description': schema.description,
            'tables': tables_dict
        }


# 单例实例
database_manager = DatabaseManager()


if __name__ == "__main__":
    # 测试
    manager = DatabaseManager()
    print("可用数据库:", manager.get_schema_names())
    print("\n当前数据库:", manager.current_schema_name)
    print("\n数据库结构预览:")
    print(manager.get_schema_display())
