"""
多 Agent 模式 SQL 学习应用
使用 Agent 系统作为核心交互方式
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
from agent.agent_chat import StreamlitAgentChat, AgentModeSwitcher
from agent.multi_agent_system import get_multi_agent_system, AgentIntent
from services.sql.sql_tools import get_available_databases, switch_database


st.set_page_config(
    page_title="SQL 随身教练 - Agent 模式",
    page_icon="🤖",
    layout="wide",
)

# CSS 样式
st.markdown("""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Noto+Sans+SC:wght@400;500;700;800&display=swap');

    :root {
        --brand-primary: #4f46e5;
        --brand-secondary: #06b6d4;
        --bg-light: #f8fafc;
    }

    html, body, [class*="css"] {
        font-family: 'Noto Sans SC', sans-serif;
    }

    .stApp {
        background: linear-gradient(180deg, #f0f4ff 0%, #f8fafc 100%);
    }

    .agent-badge {
        display: inline-block;
        padding: 0.2rem 0.6rem;
        border-radius: 999px;
        font-size: 0.75rem;
        font-weight: 600;
        margin-left: 0.5rem;
    }

    .agent-question { background: #dbeafe; color: #1e40af; }
    .agent-validator { background: #dcfce7; color: #166534; }
    .agent-explainer { background: #fef3c7; color: #92400e; }
    .agent-chat { background: #f3e8ff; color: #6b21a8; }

    .chat-container {
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        background: white;
        padding: 1rem;
        margin: 1rem 0;
    }
    </style>
""", unsafe_allow_html=True)


def init_session_state():
    """初始化 session state"""
    if "agent_system" not in st.session_state:
        st.session_state["agent_system"] = get_multi_agent_system()
        st.session_state["agent_system"].initialize()

    if "current_database" not in st.session_state:
        st.session_state["current_database"] = "电商数据库"


def render_header():
    """渲染页面头部"""
    st.markdown("""
        <div style="text-align: center; padding: 2rem; background: linear-gradient(135deg, rgba(79,70,229,0.1), rgba(6,182,212,0.1)); border-radius: 16px; margin-bottom: 2rem;">
            <h1 style="color: #1e1b4b; font-weight: 800; margin: 0;">🤖 SQL 随身教练 - Agent 模式</h1>
            <p style="color: #64748b; margin-top: 0.5rem;">基于多 Agent 架构的智能 SQL 学习助手</p>
        </div>
    """, unsafe_allow_html=True)


def render_agent_info():
    """渲染 Agent 信息"""
    with st.sidebar:
        st.markdown("### 🤖 可用 Agent")

        agents_info = [
            ("Question Agent", "出题 Agent", "生成 SQL 练习题", "agent-question"),
            ("Validator Agent", "批改 Agent", "验证答案正确性", "agent-validator"),
            ("Explainer Agent", "讲解 Agent", "解释 SQL 概念", "agent-explainer"),
            ("Conversational Agent", "对话 Agent", "自由对话问答", "agent-chat"),
        ]

        for name, title, desc, css_class in agents_info:
            st.markdown(f"""
                <div style="padding: 0.75rem; background: white; border-radius: 8px; margin-bottom: 0.5rem; border: 1px solid #e2e8f0;">
                    <div style="font-weight: 600; color: #1e293b;">{title}</div>
                    <div style="font-size: 0.85rem; color: #64748b;">{desc}</div>
                </div>
            """, unsafe_allow_html=True)

        st.markdown("---")

        st.markdown("### 🗄️ 数据库设置")
        databases = get_available_databases()
        database_names = [db["name"] for db in databases]

        current_db = st.session_state.get("current_database", database_names[0] if database_names else "电商数据库")

        selected_db = st.selectbox(
            "选择数据库",
            options=database_names,
            index=database_names.index(current_db) if current_db in database_names else 0,
        )

        if selected_db != st.session_state.get("current_database"):
            if switch_database(selected_db):
                st.session_state["current_database"] = selected_db
                st.session_state["agent_system"].set_database(selected_db)
                st.success(f"✅ 已切换到 {selected_db}")
                st.rerun()


def render_chat_with_agents():
    """渲染带 Agent 标识的聊天界面"""
    st.markdown("### 💬 智能对话")

    # 初始化聊天历史
    if "messages" not in st.session_state:
        st.session_state["messages"] = []

        # 添加欢迎消息
        welcome_msg = """👋 欢迎来到 SQL 随身教练的 Agent 模式！

我是你的智能 SQL 学习助手，可以根据你的需求调用不同的 Agent 来帮助你：

🎯 **Question Agent** - 生成练习题
✅ **Validator Agent** - 验证你的答案
📚 **Explainer Agent** - 讲解 SQL 概念
💬 **Conversational Agent** - 自由对话

你可以这样开始：
- "给我出一道简单的题目"
- "解释什么是 JOIN"
- "查看我的学习进度"
- 或者直接输入你的问题

准备好了吗？让我们开始学习吧！"""

        st.session_state["messages"].append({
            "role": "assistant",
            "content": welcome_msg,
            "agent": "conversational_agent"
        })

    # 显示历史消息
    for msg in st.session_state["messages"]:
        with st.chat_message(msg["role"]):
            # 添加 Agent 标识
            if msg.get("agent") and msg["role"] == "assistant":
                agent_name = msg["agent"].replace("_agent", "").title()
                css_class = f"agent-{msg['agent'].replace('_agent', '')}"
                st.markdown(f"""
                    <span class="agent-badge {css_class}">{agent_name} Agent</span>
                """, unsafe_allow_html=True)

            st.markdown(msg["content"])

    # 用户输入
    if prompt := st.chat_input("输入你的问题..."):
        # 添加用户消息
        st.session_state["messages"].append({"role": "user", "content": prompt})

        with st.chat_message("user"):
            st.markdown(prompt)

        # 获取 Agent 响应
        with st.chat_message("assistant"):
            response_placeholder = st.empty()

            # 流式响应
            full_response = []
            agent_name = None

            # 先路由确定 Agent
            agent, intent = st.session_state["agent_system"].router.route(
                prompt,
                st.session_state["agent_system"].context
            )
            agent_name = agent.name

            # 显示 Agent 标识
            agent_display = agent_name.replace("_agent", "").title()
            css_class = f"agent-{agent_name.replace('_agent', '')}"

            response_placeholder.markdown(f"""
                <span class="agent-badge {css_class}">{agent_display} Agent</span>
                <span style="color: #94a3b8;">思考中...</span>
            """, unsafe_allow_html=True)

            # 执行流式响应
            full_response = []
            for chunk in st.session_state["agent_system"].chat_stream(prompt):
                full_response.append(chunk)
                response_placeholder.markdown(f"""
                    <span class="agent-badge {css_class}">{agent_display} Agent</span>
                    {''.join(full_response)}
                """, unsafe_allow_html=True)

            final_content = "".join(full_response)

            # 添加助手消息
            st.session_state["messages"].append({
                "role": "assistant",
                "content": final_content,
                "agent": agent_name
            })


def render_quick_actions():
    """渲染快捷操作"""
    st.markdown("### ⚡ 快捷操作")

    cols = st.columns(4)

    quick_actions = [
        ("🎯 简单题", "给我出一道简单的 SQL 练习题"),
        ("🎯 中等题", "给我出一道中等的 SQL 练习题"),
        ("🎯 困难题", "给我出一道困难的 SQL 练习题"),
        ("📊 进度", "查看我的学习进度"),
    ]

    for i, (label, message) in enumerate(quick_actions):
        with cols[i]:
            if st.button(label, use_container_width=True):
                # 添加到消息历史
                st.session_state["messages"].append({
                    "role": "user",
                    "content": message
                })
                st.rerun()


def main():
    """主函数"""
    init_session_state()
    render_header()
    render_agent_info()
    render_quick_actions()
    render_chat_with_agents()

    # 页脚
    st.markdown("---")
    st.markdown(
        """
        <div style="text-align: center; color: #64748b; padding: 1rem;">
            SQL 随身教练 - 多 Agent 智能学习系统
        </div>
        """,
        unsafe_allow_html=True
    )


if __name__ == "__main__":
    main()
