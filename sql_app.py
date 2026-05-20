"""SQL 随身教练 - SQL 辅助学习系统主界面"""

import os
os.environ["ANONYMIZED_TELEMETRY"] = "False"
os.environ["CHROMA_DISABLE_TELEMETRY"] = "True"
os.environ["CHROMA_SERVER_NOLOG"] = "True"

from dotenv import load_dotenv
from utils.path_tool import get_abs_path
load_dotenv(get_abs_path(".env"))

import sys

# Patch telemetry
class _DisabledPosthog:
    def __init__(self, *args, **kwargs):
        pass
    @staticmethod
    def capture(user_id, event_name=None, properties=None):
        return None
    disabled = True
    project_api_key = ""
    class Client:
        @staticmethod
        def capture(user_id, event_name=None, properties=None):
            return None

def _patch_telemetry():
    fake_ph = _DisabledPosthog()
    sys.modules['fake_posthog'] = fake_ph
    for mod_name in ['posthog', 'chromadb.telemetry.posthog']:
        if mod_name in sys.modules:
            mod = sys.modules[mod_name]
            if hasattr(mod, 'capture'):
                setattr(mod, 'capture', fake_ph.capture)
            if hasattr(mod, 'PosthogClient'):
                setattr(mod, 'PosthogClient', _DisabledPosthog.Client)
            setattr(mod, 'disabled', True)
    try:
        import posthog
        posthog.capture = fake_ph.capture
        posthog.disabled = True
    except Exception:
        pass
    try:
        import chromadb.telemetry.posthog as cpp
        cpp.capture = fake_ph.capture
        if hasattr(cpp, 'PosthogClient'):
            cpp.PosthogClient = _DisabledPosthog.Client
    except Exception:
        pass

_patch_telemetry()

import streamlit as st
from agent.sql_agent import SQLLearningAgent
from services.sql.sql_tools import (
    get_schema_info,
    validate_sql_answer,
    get_hint,
    show_reference_solution,
    get_learning_progress,
    show_weak_areas,
    execute_user_sql,
    get_available_databases,
    switch_database,
)
from services.sql.question_generator import question_generator
from services.sql.sql_executor import sql_executor
from services.sql.database_generator import database_generator


st.set_page_config(
    page_title="SQL 随身教练",
    page_icon="📚",
    layout="wide",
)

st.markdown("""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Noto+Sans+SC:wght@400;500;700;800&display=swap');

    :root {
        --brand-primary: #4f46e5;
        --brand-secondary: #06b6d4;
        --brand-dark: #1e1b4b;
        --bg-light: #f8fafc;
        --card-bg: #ffffff;
        --text-main: #1e293b;
        --text-muted: #64748b;
        --success: #10b981;
        --warning: #f59e0b;
        --error: #ef4444;
    }

    html, body, [class*="css"] {
        font-family: 'Noto Sans SC', sans-serif;
        color: var(--text-main);
    }

    .stApp {
        background: linear-gradient(180deg, #f0f4ff 0%, #f8fafc 100%);
    }

    .hero-wrap {
        border: 1px solid #e2e8f0;
        border-radius: 16px;
        padding: 1.5rem 2rem;
        background: linear-gradient(135deg, rgba(79,70,229,0.08), rgba(6,182,212,0.08));
        box-shadow: 0 4px 20px rgba(79,70,229,0.1);
        margin-bottom: 2rem;
    }

    .hero-title {
        margin: 0;
        color: var(--brand-dark);
        font-size: 2rem;
        font-weight: 800;
    }

    .hero-sub {
        margin: 0.5rem 0 0;
        color: var(--text-muted);
        font-size: 1.1rem;
    }

    .stat-badge {
        display: inline-block;
        padding: 0.4rem 0.9rem;
        border-radius: 999px;
        background: rgba(79,70,229,0.1);
        color: var(--brand-primary);
        font-weight: 700;
        font-size: 0.9rem;
        margin-right: 0.5rem;
        margin-top: 1rem;
    }

    .question-card {
        border: 2px solid var(--brand-primary);
        border-radius: 12px;
        padding: 1.5rem;
        background: linear-gradient(135deg, #fefeff, #f5f3ff);
        margin: 1rem 0;
    }

    .question-title {
        color: var(--brand-dark);
        font-weight: 700;
        font-size: 1.1rem;
        margin-bottom: 0.5rem;
    }

    .difficulty-badge {
        display: inline-block;
        padding: 0.25rem 0.6rem;
        border-radius: 6px;
        font-size: 0.8rem;
        font-weight: 700;
        margin-bottom: 1rem;
    }

    .difficulty-easy { background: #d1fae5; color: #065f46; }
    .difficulty-medium { background: #fef3c7; color: #92400e; }
    .difficulty-hard { background: #fee2e2; color: #991b1b; }

    .sql-code {
        background: #1e293b;
        color: #e2e8f0;
        padding: 1rem;
        border-radius: 8px;
        font-family: 'Fira Code', monospace;
        font-size: 0.95rem;
        overflow-x: auto;
        margin: 1rem 0;
    }

    .feedback-correct {
        border-left: 4px solid var(--success);
        background: #ecfdf5;
        padding: 1rem;
        border-radius: 0 8px 8px 0;
        margin: 1rem 0;
    }

    .feedback-incorrect {
        border-left: 4px solid var(--error);
        background: #fef2f2;
        padding: 1rem;
        border-radius: 0 8px 8px 0;
        margin: 1rem 0;
    }

    div[data-testid="stChatMessage"] {
        border-radius: 12px;
    }

    div[data-testid="stChatInput"] {
        max-width: 800px;
        margin: 0 auto;
    }

    .quick-action-btn {
        display: inline-block;
        padding: 0.5rem 1rem;
        border: 1px solid var(--brand-primary);
        border-radius: 8px;
        background: white;
        color: var(--brand-primary);
        font-weight: 600;
        text-decoration: none;
        cursor: pointer;
        transition: all 0.2s;
    }

    .quick-action-btn:hover {
        background: var(--brand-primary);
        color: white;
    }
    </style>
""", unsafe_allow_html=True)

# Initialize session state
if "sql_agent" not in st.session_state:
    st.session_state["sql_agent"] = SQLLearningAgent()

if "current_question" not in st.session_state:
    st.session_state["current_question"] = None

if "learning_mode" not in st.session_state:
    st.session_state["learning_mode"] = True

if "current_database" not in st.session_state:
    st.session_state["current_database"] = question_generator.get_current_database_name()

# Sidebar
with st.sidebar:

    # 快速操作
    st.markdown("### ⚡ 快速操作")
    col1, col2 = st.columns(2)
    with col1:
        if st.button("🎯 出新题", use_container_width=True):
            # 清除之前的状态
            st.session_state["current_question"] = question_generator.generate_question("medium")
            st.session_state.pop("last_result", None)
            st.session_state.pop("show_solution", None)
            st.session_state.pop("exec_result", None)
            st.session_state["user_sql_input"] = ""
            st.rerun()
    with col2:
        if st.button("💡 要提示", use_container_width=True):
            q = st.session_state.get("current_question")
            if q:
                st.info(f"💡 提示：{q.get('hint', '暂无提示')}")
            else:
                st.warning("⚠️ 请先获取一道练习题！")

    st.markdown("---")

    # 难度选择
    st.markdown("### 🎚️ 难度设置")
    difficulty = st.selectbox(
        "题目难度",
        ["easy", "medium", "hard"],
        format_func=lambda x: {"easy": "简单", "medium": "中等", "hard": "困难"}[x],
        index=1
    )

    if st.button(f"生成{difficulty}难度题目"):
        # 清除之前的状态，生成新题目
        st.session_state["current_question"] = question_generator.generate_question(difficulty)
        st.session_state.pop("last_result", None)
        st.session_state.pop("show_solution", None)
        st.session_state.pop("exec_result", None)
        st.session_state["user_sql_input"] = ""
        st.rerun()

    st.markdown("---")

    # 数据库选择
    st.markdown("### 🗄️ 选择数据库")
    databases = get_available_databases()
    database_names = [db["name"] for db in databases]
    database_descriptions = {db["name"]: db["description"] for db in databases}

    current_db = st.session_state.get("current_database", database_names[0] if database_names else "电商数据库")

    selected_db = st.selectbox(
        "选择数据库",
        options=database_names,
        index=database_names.index(current_db) if current_db in database_names else 0,
        format_func=lambda x: f"{x}"
    )

    # 显示数据库描述
    if selected_db in database_descriptions:
        st.caption(database_descriptions[selected_db])

    # 切换数据库
    if selected_db != st.session_state.get("current_database"):
        if switch_database(selected_db):
            st.session_state["current_database"] = selected_db
            sql_executor.switch_database(selected_db)
            # 清除当前题目，需要在新数据库下重新生成
            st.session_state["current_question"] = None
            st.session_state.pop("last_result", None)
            st.session_state.pop("show_solution", None)
            st.session_state.pop("exec_result", None)
            st.success(f"✅ 已切换到 {selected_db}")
            st.rerun()
        else:
            st.error("❌ 数据库切换失败")

    st.markdown("---")

    # 生成新数据库
    st.markdown("### 🆕 生成新数据库")

    # 预定义主题
    themes = database_generator.get_predefined_themes()
    theme_names = [t["name"] for t in themes]
    theme_info = {t["name"]: t for t in themes}

    # 选择生成方式
    generation_mode = st.radio(
        "生成方式",
        ["选择主题", "自定义主题"],
        horizontal=True,
        key="gen_mode"
    )

    if generation_mode == "选择主题":
        selected_theme = st.selectbox(
            "选择数据库主题",
            options=theme_names,
            key="theme_select"
        )

        if selected_theme:
            theme = theme_info[selected_theme]
            st.caption(f"📋 {theme['description']}")
            st.caption(f"📊 包含表: {', '.join(theme['tables'])}")

        if st.button("🚀 生成数据库", use_container_width=True, key="gen_from_theme"):
            with st.spinner(f"正在生成 {selected_theme} 数据库，请稍候..."):
                result = database_generator.generate_database(
                    theme=selected_theme,
                    description=theme_info[selected_theme]["description"]
                )

            if result["success"]:
                st.success(f"✅ {result['message']}")
                st.info(f"📁 文件保存至: {result['file_path']}")

                # 重新加载数据库列表
                from services.sql.database_manager import database_manager
                database_manager._load_all_schemas()

                # 切换到新数据库
                new_db_name = result['schema']['name']
                if switch_database(new_db_name):
                    st.session_state["current_database"] = new_db_name
                    sql_executor.switch_database(new_db_name)
                    st.session_state["current_question"] = None
                    st.session_state.pop("last_result", None)
                    st.session_state.pop("show_solution", None)
                    st.session_state.pop("exec_result", None)
                    st.balloons()
                    st.rerun()
            else:
                st.error(f"❌ {result['message']}")
                if "error" in result:
                    st.error(f"错误详情: {result['error']}")

    else:  # 自定义主题
        custom_theme = st.text_input(
            "输入数据库主题",
            placeholder="例如：宠物店管理、汽车租赁、在线教育...",
            key="custom_theme_input"
        )

        custom_description = st.text_area(
            "详细描述（可选）",
            placeholder="描述这个数据库的用途和需要包含的表...",
            height=100,
            key="custom_desc"
        )

        if st.button("🚀 生成数据库", use_container_width=True, key="gen_custom"):
            if not custom_theme:
                st.warning("⚠️ 请输入数据库主题")
            else:
                with st.spinner(f"正在生成 '{custom_theme}' 数据库，请稍候..."):
                    result = database_generator.generate_database(
                        theme=custom_theme,
                        description=custom_description
                    )

                if result["success"]:
                    st.success(f"✅ {result['message']}")
                    st.info(f"📁 文件保存至: {result['file_path']}")

                    # 重新加载数据库列表
                    from services.sql.database_manager import database_manager
                    database_manager._load_all_schemas()

                    # 切换到新数据库
                    new_db_name = result['schema']['name']
                    if switch_database(new_db_name):
                        st.session_state["current_database"] = new_db_name
                        sql_executor.switch_database(new_db_name)
                        st.session_state["current_question"] = None
                        st.session_state.pop("last_result", None)
                        st.session_state.pop("show_solution", None)
                        st.session_state.pop("exec_result", None)
                        st.balloons()
                        st.rerun()
                else:
                    st.error(f"❌ {result['message']}")
                    if "error" in result:
                        st.error(f"错误详情: {result['error']}")

    st.markdown("---")

    # 用户信息
    st.markdown("### 👤 学习信息")
    from services.sql.progress_tracker import learning_progress
    accuracy = learning_progress.get_accuracy()
    total = learning_progress.progress_data["total_questions"]
    st.metric("总练习数", total)
    st.metric("正确率", f"{accuracy}%")

# Main content
current_db = st.session_state.get("current_database", "电商数据库")
st.markdown(f"""
    <div class="hero-wrap">
        <h1 class="hero-title">📚 SQL 随身教练</h1>
        <p class="hero-sub">基于大模型 Agent 的智能 SQL 学习系统，陪你从入门到精通</p>
        <span class="stat-badge">智能出题</span>
        <span class="stat-badge">实时批改</span>
        <span class="stat-badge">错题解析</span>
        <span class="stat-badge" style="background: rgba(245, 158, 11, 0.2); color: #92400e;">当前数据库: {current_db}</span>
    </div>
""", unsafe_allow_html=True)

# Tab switching
tab1, tab2, tab3 = st.tabs(["🎓 学习大厅", "📝 我的题目", "📊 学习报告"])

with tab1:
    st.markdown("### 开始学习")

    if not st.session_state.get("current_question"):
        st.info("💡 点击下方按钮开始第一道练习题")

        col1, col2, col3 = st.columns(3)
        with col1:
            if st.button("🟢 简单起步"):
                st.session_state["current_question"] = question_generator.generate_question("easy")
                st.session_state.pop("last_result", None)
                st.session_state.pop("show_solution", None)
                st.session_state.pop("exec_result", None)
                st.session_state["user_sql_input"] = ""
                st.rerun()
        with col2:
            if st.button("🟡 中等挑战"):
                st.session_state["current_question"] = question_generator.generate_question("medium")
                st.session_state.pop("last_result", None)
                st.session_state.pop("show_solution", None)
                st.session_state.pop("exec_result", None)
                st.session_state["user_sql_input"] = ""
                st.rerun()
        with col3:
            if st.button("🔴 困难闯关"):
                st.session_state["current_question"] = question_generator.generate_question("hard")
                st.session_state.pop("last_result", None)
                st.session_state.pop("show_solution", None)
                st.session_state.pop("exec_result", None)
                st.session_state["user_sql_input"] = ""
                st.rerun()

    else:
        question = st.session_state["current_question"]
        diff_class = f"difficulty-{question.get('difficulty', 'medium')}"
        diff_label = {"easy": "简单", "medium": "中等", "hard": "困难"}

        # 显示数据库结构（Markdown 表格）
        schema_info = question.get("schema_info", "")
        if schema_info:
            with st.expander("📊 查看数据库结构（点击展开）", expanded=False):
                st.markdown(schema_info)

        st.markdown(f"""
            <div class="question-card">
                <span class="difficulty-badge {diff_class}">{diff_label.get(question.get('difficulty'), '中等')}</span>
                <div class="question-title">📌 题目</div>
                {question.get('question', '')}
                <div style="margin-top: 1rem;">
                    <details>
                        <summary style="cursor: pointer; color: var(--brand-primary);">💡 查看提示</summary>
                        <p style="color: var(--text-muted); margin-top: 0.5rem;">{question.get('hint', '')}</p>
                    </details>
                </div>
            </div>
        """, unsafe_allow_html=True)

        # SQL 输入框
        user_sql = st.text_area(
            "✏️ 在这里写下你的 SQL 答案",
            height=150,
            placeholder="-- 输入你的 SQL 查询语句...\n-- SELECT * FROM ...",
            key="user_sql_input"
        )

        col1, col2, col3, col4 = st.columns([1, 1, 1, 2])
        with col1:
            if st.button("▶️ 运行 SQL"):
                if user_sql.strip():
                    # 执行用户的 SQL 并显示结果
                    exec_result = execute_user_sql(user_sql)
                    st.session_state["exec_result"] = exec_result
                    st.rerun()
                else:
                    st.warning("请先输入 SQL 语句")
        with col2:
            if st.button("✅ 提交答案"):
                if user_sql.strip():
                    # 使用当前题目进行验证
                    current_q = st.session_state.get("current_question")
                    if current_q:
                        result = validate_sql_answer(user_sql, current_q)
                        st.session_state["last_result"] = result
                        st.session_state["last_user_sql"] = user_sql
                        st.rerun()
                    else:
                        st.warning("⚠️ 请先生成题目！")
                else:
                    st.warning("请先输入 SQL 答案")
        with col3:
            if st.button("📖 查看答案"):
                st.session_state["show_solution"] = True
                st.rerun()

        # 显示 SQL 执行结果
        if st.session_state.get("exec_result"):
            exec_res = st.session_state["exec_result"]
            if exec_res["success"]:
                st.markdown("### 📊 SQL 执行结果")
                if exec_res["rows"]:
                    # 使用 Streamlit 的 dataframe 显示结果
                    import pandas as pd
                    df = pd.DataFrame(exec_res["rows"], columns=exec_res["columns"])
                    st.dataframe(df, use_container_width=True)
                    st.caption(f"共 {exec_res['row_count']} 行结果")
                else:
                    st.info("✅ SQL 执行成功，但返回 0 行结果")
            else:
                st.error(f"❌ SQL 执行错误: {exec_res['error_message']}")

        # 显示结果
        if st.session_state.get("last_result"):
            result = st.session_state["last_result"]
            is_correct = "✅" in result

            if is_correct:
                st.markdown(f"""
                    <div class="feedback-correct">
                        <strong>🎉 回答正确!</strong><br>
                        {result}
                    </div>
                """, unsafe_allow_html=True)
            else:
                st.markdown(f"""
                    <div class="feedback-incorrect">
                        <strong>📝 答案解析</strong><br>
                        {result}
                    </div>
                """, unsafe_allow_html=True)

        if st.session_state.get("show_solution"):
            q = st.session_state.get("current_question")
            if q:
                st.markdown(f"""
📝 参考答案:
```sql
{q.get('reference_sql', '')}
```

📖 详细解析:
{q.get('explanation', '')}
""")
            else:
                st.info("目前没有活跃的题目！")

with tab2:
    st.markdown("### 当前题目")

    if st.session_state.get("current_question"):
        q = st.session_state["current_question"]
        st.markdown(f"**难度**: {q.get('difficulty', 'medium')}")
        st.markdown(f"**类型**: {q.get('question_type', 'unknown')}")
        st.markdown(f"**题目**: {q.get('question', '')}")

        if st.button("刷新题目"):
            st.session_state["current_question"] = question_generator.generate_question(difficulty)
            st.rerun()
    else:
        st.info("暂无活跃题目，请前往学习大厅获取题目")

    st.markdown("---")

    st.markdown("### 数据库结构")
    st.markdown(get_schema_info())

with tab3:
    st.markdown("### 学习报告")

    progress_text = get_learning_progress()
    st.markdown(progress_text)

    st.markdown("---")

    weak_areas = show_weak_areas()
    st.markdown("### 学习建议")
    st.markdown(weak_areas)

    if st.button("🔄 重置进度"):
        from services.sql.progress_tracker import LearningProgress
        st.session_state["learning_progress"] = LearningProgress("default")
        st.success("进度已重置")
        st.rerun()

# Footer
st.markdown("---")
st.markdown(
    """
    <div style="text-align: center; color: var(--text-muted); padding: 1rem;">
        SQL 随身教练 - 基于大模型 Agent 的 SQL 辅助学习系统
    </div>
    """,
    unsafe_allow_html=True
)
