"""
SQL 随身教练 - 整合版

整合了传统学习模式和 Agent 对话模式的统一入口
功能：
1. 传统模式 - 题目练习、答案验证、执行 SQL
2. Agent 模式 - 多 Agent 智能对话
3. 数据库管理 - 切换/生成数据库
4. 学习报告 - 进度追踪、薄弱环节分析
"""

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
import pandas as pd
from services.sql.sql_tools import (
    get_schema_info,
    validate_sql_answer,
    execute_user_sql,
    get_learning_progress,
    show_weak_areas,
    get_available_databases,
    switch_database,
)
from services.sql.question_generator import question_generator
from services.sql.sql_executor import sql_executor
from services.sql.database_generator import database_generator
from services.sql.progress_tracker import LearningProgress
from agent.multi_agent_system import get_multi_agent_system


# ==================== Page Config ====================
st.set_page_config(
    page_title="SQL 随身教练",
    page_icon="📚",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ==================== CSS Styles ====================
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

    .agent-badge {
        display: inline-block;
        padding: 0.2rem 0.6rem;
        border-radius: 999px;
        font-size: 0.75rem;
        font-weight: 600;
        margin-right: 0.5rem;
    }

    .agent-question { background: #dbeafe; color: #1e40af; }
    .agent-validator { background: #dcfce7; color: #166534; }
    .agent-explainer { background: #fef3c7; color: #92400e; }
    .agent-conversational { background: #f3e8ff; color: #6b21a8; }
    </style>
""", unsafe_allow_html=True)

# ==================== Session State Init ====================
def init_session_state():
    """初始化 session state"""
    if "current_question" not in st.session_state:
        st.session_state["current_question"] = None

    if "current_database" not in st.session_state:
        st.session_state["current_database"] = question_generator.get_current_database_name()

    if "agent_system" not in st.session_state:
        st.session_state["agent_system"] = get_multi_agent_system()
        st.session_state["agent_system"].initialize()

    if "chat_messages" not in st.session_state:
        st.session_state["chat_messages"] = []

init_session_state()

# ==================== Sidebar ====================
with st.sidebar:
    st.markdown("### 🎯 模式切换")

    mode = st.radio(
        "选择学习模式",
        ["传统模式", "Agent 模式"],
        index=0,
        help="传统模式：结构化练习题 | Agent 模式：自由对话学习"
    )

    st.markdown("---")

    # 数据库选择
    st.markdown("### 🗄️ 数据库设置")
    databases = get_available_databases()
    database_names = [db["name"] for db in databases]
    database_descriptions = {db["name"]: db["description"] for db in databases}

    current_db = st.session_state.get("current_database", database_names[0] if database_names else "电商数据库")

    selected_db = st.selectbox(
        "选择数据库",
        options=database_names,
        index=database_names.index(current_db) if current_db in database_names else 0,
    )

    if selected_db in database_descriptions:
        st.caption(database_descriptions[selected_db])

    if selected_db != st.session_state.get("current_database"):
        if switch_database(selected_db):
            st.session_state["current_database"] = selected_db
            sql_executor.switch_database(selected_db)
            st.session_state["agent_system"].set_database(selected_db)
            st.session_state["current_question"] = None
            st.success(f"✅ 已切换到 {selected_db}")
            st.rerun()

    st.markdown("---")

    # 生成新数据库
    st.markdown("### 🆕 生成新数据库")

    themes = database_generator.get_predefined_themes()
    theme_names = [t["name"] for t in themes]
    theme_info = {t["name"]: t for t in themes}

    gen_mode = st.radio(
        "生成方式",
        ["选择主题", "自定义主题"],
        horizontal=True,
        key="gen_mode"
    )

    if gen_mode == "选择主题":
        selected_theme = st.selectbox("选择主题", theme_names, key="theme_select")
        if selected_theme:
            theme = theme_info[selected_theme]
            st.caption(f"📋 {theme['description']}")

        if st.button("🚀 生成", use_container_width=True, key="gen_from_theme"):
            with st.spinner("生成中..."):
                result = database_generator.generate_database(
                    theme=selected_theme,
                    description=theme_info[selected_theme]["description"]
                )
            if result["success"]:
                from services.sql.database_manager import database_manager
                database_manager._load_all_schemas()
                new_db_name = result['schema']['name']
                if switch_database(new_db_name):
                    st.session_state["current_database"] = new_db_name
                    sql_executor.switch_database(new_db_name)
                    st.balloons()
                    st.rerun()
            else:
                st.error(f"❌ {result['message']}")
    else:
        custom_theme = st.text_input("主题", placeholder="如：宠物店管理", key="custom_theme")
        custom_desc = st.text_area("描述（可选）", height=60, key="custom_desc")

        if st.button("🚀 生成", use_container_width=True, key="gen_custom"):
            if custom_theme:
                with st.spinner("生成中..."):
                    result = database_generator.generate_database(
                        theme=custom_theme,
                        description=custom_desc
                    )
                if result["success"]:
                    from services.sql.database_manager import database_manager
                    database_manager._load_all_schemas()
                    new_db_name = result['schema']['name']
                    if switch_database(new_db_name):
                        st.session_state["current_database"] = new_db_name
                        sql_executor.switch_database(new_db_name)
                        st.balloons()
                        st.rerun()
                else:
                    st.error(f"❌ {result['message']}")

    st.markdown("---")

    # 学习统计
    st.markdown("### 📊 学习统计")
    progress = LearningProgress("default")
    st.metric("总题数", progress.progress_data["total_questions"])
    st.metric("正确率", f"{progress.get_accuracy()}%")

# ==================== Main Content ====================
current_db = st.session_state.get("current_database", "电商数据库")

if mode == "传统模式":
    # ========== 传统模式 ==========
    st.markdown(f"""
        <div class="hero-wrap">
            <h1 class="hero-title">📚 SQL 随身教练</h1>
            <p class="hero-sub">结构化练习题模式 · 当前数据库：{current_db}</p>
            <span class="stat-badge">智能出题</span>
            <span class="stat-badge">实时批改</span>
            <span class="stat-badge">错题解析</span>
        </div>
    """, unsafe_allow_html=True)

    # Tabs
    tab1, tab2, tab3 = st.tabs(["🎓 练习大厅", "📝 当前题目", "📊 学习报告"])

    with tab1:
        # 快速出题
        col1, col2 = st.columns(2)
        with col1:
            st.markdown("#### ⚡ 快速操作")
            if st.button("🔄 出新题", use_container_width=True):
                st.session_state["current_question"] = question_generator.generate_question("medium")
                st.session_state.pop("last_result", None)
                st.session_state.pop("show_solution", None)
                st.session_state.pop("exec_result", None)
                st.session_state["user_sql_input"] = ""
                st.rerun()
        with col2:
            difficulty = st.selectbox(
                "难度",
                ["easy", "medium", "hard"],
                format_func=lambda x: {"easy": "简单", "medium": "中等", "hard": "困难"}[x],
            )
            if st.button(f"生成{difficulty}题", use_container_width=True):
                st.session_state["current_question"] = question_generator.generate_question(difficulty)
                st.session_state.pop("last_result", None)
                st.session_state.pop("show_solution", None)
                st.session_state.pop("exec_result", None)
                st.session_state["user_sql_input"] = ""
                st.rerun()

        st.markdown("---")

        if not st.session_state.get("current_question"):
            st.info("💡 点击上方按钮开始第一道练习题")

            col1, col2, col3 = st.columns(3)
            with col1:
                if st.button("🟢 简单起步", use_container_width=True):
                    st.session_state["current_question"] = question_generator.generate_question("easy")
                    st.rerun()
            with col2:
                if st.button("🟡 中等挑战", use_container_width=True):
                    st.session_state["current_question"] = question_generator.generate_question("medium")
                    st.rerun()
            with col3:
                if st.button("🔴 困难闯关", use_container_width=True):
                    st.session_state["current_question"] = question_generator.generate_question("hard")
                    st.rerun()
        else:
            question = st.session_state["current_question"]
            diff_class = f"difficulty-{question.get('difficulty', 'medium')}"
            diff_label = {"easy": "简单", "medium": "中等", "hard": "困难"}

            # 数据库结构
            schema_info = question.get("schema_info", "")
            if schema_info:
                with st.expander("📊 查看数据库结构", expanded=False):
                    st.markdown(schema_info)

            # 题目卡片
            st.markdown(f"""
                <div class="question-card">
                    <span class="difficulty-badge {diff_class}">{diff_label.get(question.get('difficulty'), '中等')}</span>
                    <div class="question-title">📌 题目</div>
                    {question.get('question', '')}
                </div>
            """, unsafe_allow_html=True)

            # SQL 输入
            user_sql = st.text_area(
                "✏️ 输入你的 SQL 答案",
                height=120,
                placeholder="SELECT * FROM ...",
                key="user_sql_input"
            )

            # 操作按钮
            col1, col2, col3, col4 = st.columns([1, 1, 1, 1])
            with col1:
                if st.button("▶️ 运行"):
                    if user_sql.strip():
                        exec_result = execute_user_sql(user_sql)
                        st.session_state["exec_result"] = exec_result
                        st.rerun()
            with col2:
                if st.button("✅ 提交"):
                    if user_sql.strip() and st.session_state.get("current_question"):
                        result = validate_sql_answer(user_sql, st.session_state["current_question"])
                        st.session_state["last_result"] = result
                        st.rerun()
            with col3:
                if st.button("💡 提示"):
                    st.info(f"💡 {question.get('hint', '暂无提示')}")
            with col4:
                if st.button("📖 答案"):
                    st.session_state["show_solution"] = True
                    st.rerun()

            # 执行结果
            if st.session_state.get("exec_result"):
                exec_res = st.session_state["exec_result"]
                if exec_res["success"]:
                    st.markdown("### 📊 执行结果")
                    if exec_res["rows"]:
                        df = pd.DataFrame(exec_res["rows"], columns=exec_res["columns"])
                        st.dataframe(df, use_container_width=True)
                    else:
                        st.info("✅ 执行成功，但返回 0 行")
                else:
                    st.error(f"❌ {exec_res['error_message']}")

            # 验证结果
            if st.session_state.get("last_result"):
                result = st.session_state["last_result"]
                is_correct = "✅" in result

                if is_correct:
                    st.markdown(f"<div class='feedback-correct'><strong>🎉 正确!</strong><br>{result}</div>", unsafe_allow_html=True)
                else:
                    st.markdown(f"<div class='feedback-incorrect'><strong>📝 解析</strong><br>{result}</div>", unsafe_allow_html=True)

            # 参考答案
            if st.session_state.get("show_solution"):
                q = st.session_state.get("current_question")
                if q:
                    st.markdown(f"**参考答案:**\n```sql\n{q.get('reference_sql', '')}\n```\n**解析:** {q.get('explanation', '')}")

    with tab2:
        st.markdown("### 当前题目信息")
        if st.session_state.get("current_question"):
            q = st.session_state["current_question"]
            st.write(f"**难度**: {q.get('difficulty')}")
            st.write(f"**类型**: {q.get('question_type')}")
            st.write(f"**题目**: {q.get('question')}")
        else:
            st.info("暂无活跃题目")

        st.markdown("### 数据库结构")
        st.markdown(get_schema_info())

    with tab3:
        st.markdown("### 学习报告")
        st.markdown(get_learning_progress())
        st.markdown("### 薄弱环节")
        st.markdown(show_weak_areas())

elif mode == "Agent 模式":
    # ========== Agent 模式 ==========
    st.markdown("""
        <div class="hero-wrap">
            <h1 class="hero-title">🤖 SQL 随身教练 - Agent 模式</h1>
            <p class="hero-sub">多 Agent 智能对话 · 自然语言交互学习 SQL</p>
            <span class="stat-badge">意图识别</span>
            <span class="stat-badge">Agent 路由</span>
            <span class="stat-badge">流式响应</span>
        </div>
    """, unsafe_allow_html=True)

    # Agent 信息
    with st.container():
        col1, col2, col3, col4 = st.columns(4)
        agents_info = [
            ("🎯 Question", "出题 Agent", "#dbeafe", "#1e40af"),
            ("✅ Validator", "批改 Agent", "#dcfce7", "#166534"),
            ("📚 Explainer", "讲解 Agent", "#fef3c7", "#92400e"),
            ("💬 Conversational", "对话 Agent", "#f3e8ff", "#6b21a8"),
        ]
        for i, (icon, name, bg, color) in enumerate(agents_info):
            with col1 if i==0 else col2 if i==1 else col3 if i==2 else col4:
                st.markdown(f"""
                    <div style="padding:1rem;background:{bg};border-radius:8px;text-align:center;">
                        <div style="font-size:1.5rem;">{icon}</div>
                        <div style="font-weight:600;color:{color};margin-top:0.5rem;">{name}</div>
                    </div>
                """, unsafe_allow_html=True)

    st.markdown("---")


    # 聊天区域
    st.markdown("### 💬 智能对话")

    # 欢迎消息
    if len(st.session_state["chat_messages"]) == 0:
        welcome = """👋 欢迎来到 Agent 模式！我可以帮你：

• **生成练习题** - "给我出一道 JOIN 的题目"
• **验证答案** - 提交 SQL 让我检查
• **讲解概念** - "什么是 GROUP BY"
• **查询进度** - "我的学习情况怎么样"

直接输入你的问题吧！"""
        st.session_state["chat_messages"].append({"role": "assistant", "content": welcome, "agent": "conversational_agent"})

    # 显示历史
    for msg in st.session_state["chat_messages"]:
        with st.chat_message(msg["role"]):
            if msg.get("agent") and msg["role"] == "assistant":
                agent_name = msg["agent"].replace("_agent", "").title()
                css_class = f"agent-{msg['agent'].replace('_agent', '')}"
                st.markdown(f'<span class="agent-badge {css_class}">{agent_name}</span>', unsafe_allow_html=True)
            st.markdown(msg["content"])

    # 输入框
    if prompt := st.chat_input("输入你的问题..."):
        st.session_state["chat_messages"].append({"role": "user", "content": prompt})

        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            placeholder = st.empty()

            # 路由
            agent, intent, routing_info = st.session_state["agent_system"].router.route(
                prompt,
                st.session_state["agent_system"].context
            )
            agent_name = agent.name
            agent_display = agent_name.replace("_agent", "").title()
            css_class = f"agent-{agent_name.replace('_agent', '')}"

            placeholder.markdown(f'<span class="agent-badge {css_class}">{agent_display}</span> 思考中...', unsafe_allow_html=True)

            # 流式响应
            full_response = []
            for chunk in st.session_state["agent_system"].chat_stream(prompt):
                full_response.append(chunk)
                response_text = "".join(full_response)
                placeholder.markdown(f'<span class="agent-badge {css_class}">{agent_display}</span> {response_text}', unsafe_allow_html=True)

            final_content = "".join(full_response)
            st.session_state["chat_messages"].append({
                "role": "assistant",
                "content": final_content,
                "agent": agent_name
            })

# Footer
st.markdown("---")
st.markdown('<div style="text-align:center;color:#64748b;padding:1rem;">SQL 随身教练 - 智能 SQL 学习系统</div>', unsafe_allow_html=True)
