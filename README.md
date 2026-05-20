# SQL 随身教练 📚

基于大模型 Agent 的 SQL 智能学习系统，提供从出题、答题、验收到进度追踪的完整学习闭环。

## 🌟 核心功能

### 四大应用模式

| 应用 | 描述 | 启动命令 |
|------|------|----------|
| **基础学习模式** | 智能出题 + 自动批改 + 错题解析 | `streamlit run sql_app.py` |
| **对话式教练** | 多人格导师 + 记忆系统 + 成就证书 | `streamlit run sql_coach_app.py` |
| **AI 私教模式** | 个性化推荐 + 薄弱点分析 + 学习报告 | `streamlit run sql_tutor_app.py` |
| **LangGraph 多 Agent** | 图状态机架构 + 工具调用 + 流式响应 | `streamlit run langgraph_agent_app.py` |

### 功能特性

- ✅ **智能出题** - 根据难度和类型动态生成 SQL 练习题
- ✅ **自动批改** - LLM 智能验证答案正确性
- ✅ **错题解析** - 提供详细的错误分析和改进建议
- ✅ **进度追踪** - 记录学习历史，分析薄弱环节
- ✅ **多种人格** - 耐心老师/严格考官/幽默伙伴可切换
- ✅ **可视化报告** - Markdown 格式报告 + 数据图表
- ✅ **成就系统** - 达到标准可生成学习认证证书
- ✅ **多数据库支持** - 电商/医院/学校/酒店/健身房等场景

---

## 🏗️ 项目结构

```
sql/
├── agent/                        # Agent 核心模块
│   ├── sql_agent.py             # SQL 学习专用 Agent
│   ├── react_agent.py           # 通用 ReAct Agent
│   └── langgraph_multi_agent.py # LangGraph 多 Agent 系统
├── services/                     # 业务服务层
│   ├── sql/
│   │   ├── question_generator.py    # 题目生成器
│   │   ├── answer_validator.py      # 答案验证器
│   │   ├── progress_tracker.py      # 进度追踪器
│   │   └── sql_tools.py             # SQL 工具接口
│   ├── memory/
│   │   └── coach_memory.py          # 记忆管理系统
│   └── report/
│       └── report_generator.py      # 报告生成器
├── model/                        # 模型管理
│   └── factory.py                 # 模型工厂
├── utils/                        # 工具函数
│   └── path_tool.py              # 路径工具
├── data/                         # 数据文件
│   ├── sql_schemas/              # 数据库 schema
│   │   ├── ecommerce_schema.yaml     # 电商数据库
│   │   ├── hospital_schema.yaml      # 医院数据库
│   │   ├── library_schema.yaml       # 图书馆数据库
│   │   ├── school_schema.yaml        # 学校数据库
│   │   └── ...
│   └── sql_progress/             # 学习进度数据
├── config/                       # 配置文件
├── *.py                          # Streamlit 应用入口
└── requirements.txt              # 依赖列表
```

---

## 🚀 快速开始

### 1. 安装依赖

```bash
# 创建虚拟环境（可选但推荐）
python -m venv venv

# 激活虚拟环境
# Windows:
venv\Scripts\activate
# Linux/Mac:
source venv/bin/activate

# 安装依赖
pip install -r requirements.txt
```

### 2. 配置 API Key

在项目根目录创建 `.env` 文件：

```env
DASHSCOPE_API_KEY=your_api_key_here
AGENT_USER_ID=your_user_id
AGENT_USER_CITY=your_city
```

### 3. 启动应用

选择任意一个模式启动：

```bash
# 基础学习模式
streamlit run sql_app.py

# 对话式教练模式
streamlit run sql_coach_app.py

# AI 私教模式
streamlit run sql_tutor_app.py

# LangGraph 多 Agent 模式
streamlit run langgraph_agent_app.py
```

---

## 📖 支持的题目类型

| 类型 | 描述 | 示例 |
|------|------|------|
| SELECT | 基础查询 | 查询所有用户信息 |
| FILTER | 条件过滤 | 查询价格低于 1000 的商品 |
| JOIN | 多表连接 | 查询订单及对应用户名 |
| AGGREGATION | 聚合函数 | 统计各分类销售额 |
| GROUP BY | 分组统计 | 按城市统计用户数 |
| SUBQUERY | 子查询 | 找出消费超过平均值的用户 |

---

## 🎭 对话式教练 - 人格系统

| 人格 | 特点 | 适合人群 |
|------|------|---------|
| 😊 耐心老师 | 温和友好，善于鼓励，用类比解释概念 | 初学者、需要信心建立的用户 |
| 😎 严格考官 | 简洁直接，注重规范，像技术面试官 | 想要提高代码质量、准备面试的用户 |
| 😂 幽默伙伴 | 风趣幽默，善用程序员梗 | 喜欢轻松氛围、想快乐学习的用户 |

---

## 📊 成就系统

| 等级 | 条件 |
|------|------|
| 初级证书 | 完成 20+ 题，正确率≥60% |
| 中级证书 | 完成 20+ 题，正确率≥65% |
| 高级证书 | 完成 30+ 题，正确率≥80% |

---

## 🔧 技术栈

- **前端**: Streamlit
- **后端**: Python 3.10+
- **AI 框架**: LangChain, LangGraph
- **大模型**: 通义千问 (DashScope)
- **数据存储**: YAML, JSON
- **数据处理**: Pandas

---

## 📝 使用流程

### 基础学习模式

1. 选择题目难度（简单/中等/困难）
2. 点击"生成题目"获取练习题
3. 阅读题目并在文本框中编写 SQL
4. 点击"提交答案"进行验证
5. 查看批改结果和详细解析
6. 定期查看学习报告了解进步

### 对话式教练

1. 与 AI 导师自由交流，获取指导
2. 使用快捷指令："来道题"、"问概念"、"挑战"、"查进度"
3. 查看综合报告和可视化图表
4. 解锁成就徽章，获得学习认证

---

## 🗄️ 数据库 Schema

项目内置多个真实场景的数据库 schema：

- **ecommerce_schema.yaml** - 电商系统（商品、订单、用户等）
- **hospital_schema.yaml** - 医院管理系统（患者、医生、科室等）
- **library_schema.yaml** - 图书馆管理系统（图书、读者、借阅等）
- **school_schema.yaml** - 学校管理系统（学生、课程、成绩等）
- **酒店管理系统** - 酒店预订系统（房间、订单、客人等）
- **健身房管理系统** - 健身会员系统（会员、课程、预约等）

---

## 🤝 扩展建议

未来可以继续增强：

1. **RAG 知识库** - 导入 SQL 教程文档，提供更准确的解答
2. **语音交互** - 集成 DashScope TTS/STT
3. **SQL 可视化** - 将 SQL 语句转换为执行流程图
4. **游戏化学习** - RPG 模式、Boss 战挑战、PVP 对战
5. **PDF 报告导出** - 生成精美的 PDF 学习报告
6. **社交功能** - 好友排行榜、学习小组

---

## 📄 相关文档

- [SQL Tutor 使用说明](README_SQL_TUTOR.md)
- [Coach 功能说明](COACH_README.md)
- [LangGraph 技术架构](LANGGRAPH_README.md)
- [SQL 随身教练 - 技术报告](SQL 随身教练 - 技术报告.md)

---

## 📜 许可证

MIT License

---

## 🙏 致谢

- [LangChain](https://www.langchain.com/)
- [LangGraph](https://langchain-ai.github.io/langgraph/)
- [Streamlit](https://streamlit.io/)
- [通义千问](https://www.aliyun.com/product/dashscope)

---

<div align="center">

**Happy Coding! 🚀**

Made with ❤️ for SQL learners

</div>
