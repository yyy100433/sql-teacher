"""
LangGraph 高级 Agent 模式 - Streamlit 应用

展示基于 LangGraph 图状态机的多 Agent 系统，支持：
1. 可视化 Agent 执行流程
2. 流式对话响应
3. 对话历史管理
4. 意图识别调试信息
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

def _patch_telemetry():
    fake_ph = _DisabledPosthog()
    sys.modules['fake_posthog'] = fake_ph
    for mod_name in ['posthog', 'chromadb.telemetry.posthog']:
        if mod_name in sys.modules:
            mod = sys.modules[mod_name]
            if hasattr(mod, 'capture'):
                setattr(mod, 'capture', fake_ph.capture)

_patch_telemetry()

import streamlit as st
from agent.langgraph_multi_agent import get_advanced_multi_agent_system, SQLAgentState
from services.sql.sql_tools import get_available_databases, switch_database


st.set_page_config(
    page_title="SQL 随身教练 - LangGraph Agent",
    page_icon="🕸️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# CSS 样式
st.markdown("""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Noto+Sans+SC:wght@400;500;700;800&display=swap');

    html, body, [class*="css"] {
        font-family: 'Noto Sans SC', sans-serif;
    }

    .stApp {
        background: linear-gradient(180deg, #f0f4ff 0%, #f8fafc 100%);
    }

    .agent-flow {
        background: linear-gradient(135deg, rgba(99,102,241,0.1), rgba(168,85,247,0.1));
        border: 2px solid rgba(99,102,241,0.3);
        border-radius: 12px;
        padding: 1.5rem;
        margin: 1rem 0;
    }

    .flow-node {
        display: inline-block;
        padding: 0.5rem 1rem;
        background: white;
        border: 2px solid #6366f1;
        border-radius: 8px;
        margin: 0.25rem;
        font-weight: 600;
        font-size: 0.875rem;
    }

    .flow-arrow {
        display: inline-block;
        color: #6366f1;
        font-size: 1.25rem;
        margin: 0 0.5rem;
    }

    .intent-badge {
        display: inline-block;
        padding: 0.25rem 0.75rem;
        border-radius: 999px;
        font-size: 0.75rem;
        font-weight: 600;
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        color: white;
    }

    .confidence-meter {
        height: 8px;
        background: #e2e8f0;
        border-radius: 4px;
        overflow: hidden;
        margin-top: 0.5rem;
    }

    .confidence-fill {
        height: 100%;
        background: linear-gradient(90deg, #667eea, #764ba2);
        transition: width 0.3s;
    }

    .chat-message assistant {
        background: linear-gradient(135deg, #f0f9ff 0%, #e0f2fe 100%);
    }
    </style>
""", unsafe_allow_html=True)


# ==================== Sidebar ====================
with st.sidebar:
    st.markdown("### 🕸️ LangGraph Agent")

    st.info("""
    **高级特性：**
    • 图状态机架构
    • 条件路由
    • 工具调用
    • 流式响应
    • 对话记忆
    """)

    st.markdown("---")

    # 数据库选择
    st.markdown("### 🗄️ 数据库设置")
    databases = get_available_databases()
    database_names = [db["name"] for db in databases]

    current_db = st.selectbox(
        "选择数据库",
        options=database_names,
        index=0 if database_names else 0,
    )

    if st.button("切换数据库"):
        if switch_database(current_db):
            st.success(f"✅ 已切换到 {current_db}")
            st.rerun()

    st.markdown("---")

    # 线程管理
    st.markdown("### 🧵 对话线程")
    thread_id = st.text_input("线程 ID", value="default", help="用于区分不同对话会话")

    if st.button("🗑️ 重置对话"):
        if "messages" in st.session_state:
            del st.session_state["messages"]
        st.rerun()

    st.markdown("---")

    # 架构图示
    st.markdown("### 📊 Agent 流程图")
    st.markdown("""
    <div class="agent-flow">
        <div class="flow-node">START</div>
        <span class="flow-arrow">→</span>
        <div class="flow-node">Router</div>
        <span class="flow-arrow">→</span>
        <div style="display:block;text-align:center;">
            <div class="flow-node">Question</div>
            <div class="flow-node">Validator</div>
            <div class="flow-node">Explainer</div>
            <div class="flow-node">Chat</div>
        </div>
        <span class="flow-arrow">→</span>
        <div class="flow-node">Refiner</div>
        <span class="flow-arrow">→</span>
        <div class="flow-node">END</div>
    </div>
    """, unsafe_allow_html=True)


# ==================== Main Content ====================
st.markdown("""
    <div style="text-align:center;padding:2rem;background:linear-gradient(135deg,rgba(99,102,241,0.1),rgba(168,85,247,0.1));border-radius:16px;margin-bottom:2rem;">
        <h1 style="margin:0;font-weight:800;color:#1e1b4b;">🕸️ SQL 随身教练 - LangGraph 版</h1>
        <p style="margin-top:0.5rem;color:#64748b;">基于图状态机的高级多 Agent 架构</p>
    </div>
""", unsafe_allow_html=True)

# 初始化
if "messages" not in st.session_state:
    st.session_state["messages"] = []

if "agent_system" not in st.session_state:
    try:
        st.session_state["agent_system"] = get_advanced_multi_agent_system()
    except Exception as e:
        st.error(f"❌ 初始化 Agent 失败：{e}")
        st.stop()

# 欢迎消息
if len(st.session_state["messages"]) == 0:
    st.chat_message("assistant").markdown("""
    👋 **欢迎来到 LangGraph Agent 模式！**

    我基于**图状态机**架构，具有以下高级特性：

    • 🎯 **智能路由** - LLM 驱动的意图识别
    • 🔧 **工具调用** - 自主调用 SQL 工具
    • 🔄 **条件分支** - 动态决定执行路径
    • 💾 **对话记忆** - 持久化对话历史
    • ⚡ **流式响应** - 实时生成回复

    **你可以这样使用我：**
    - "给我出一道中等难度的 JOIN 题目"
    - "什么是窗口函数？"
    - 直接输入 SQL 让我验证
    - "查看我的学习进度"

    开始你的对话吧！
    """)

# 显示对话历史
for msg in st.session_state["messages"]:
    with st.chat_message(msg["role"]):
        if msg["role"] == "assistant":
            # 显示响应内容
            st.markdown(msg["content"])

            # 显示调试信息（如果有）
            if msg.get("debug"):
                with st.expander("🔍 调试信息"):
                    debug = msg["debug"]
                    st.write(f"**意图**: {debug.get('intent', 'N/A')}")

                    # 置信度条
                    confidence = debug.get('confidence', 0)
                    st.markdown(f"**置信度**: {confidence:.2%}")
                    st.markdown(f"""
                    <div class="confidence-meter">
                        <div class="confidence-fill" style="width:{confidence*100}%"></div>
                    </div>
                    """, unsafe_allow_html=True)

                    st.write(f"**推理**: {debug.get('reasoning', 'N/A')}")
        else:
            st.markdown(msg["content"])

# 用户输入
if prompt := st.chat_input("输入你的问题..."):
    # 添加用户消息
    st.session_state["messages"].append({"role": "user", "content": prompt})

    with st.chat_message("user"):
        st.markdown(prompt)

    # Agent 响应
    with st.chat_message("assistant"):
        message_container = st.empty()
        debug_container = st.empty()

        full_response = ""

        try:
            # 流式响应
            agent = st.session_state["agent_system"]
            agent.set_database(current_db)

            # 获取完整响应（包含调试信息）
            result = agent.chat(prompt, thread_id=thread_id)
            response_text = result.get("response", "")

            # 打字机效果
            for char in response_text:
                full_response += char
                message_container.markdown(full_response)

            # 保存消息
            st.session_state["messages"].append({
                "role": "assistant",
                "content": full_response,
                "debug": {
                    "intent": result.get("intent", ""),
                    "confidence": result.get("confidence", 0),
                    "reasoning": result.get("reasoning", ""),
                }
            })

        except Exception as e:
            error_msg = f"❌ Agent 执行错误：{str(e)}"
            message_container.markdown(error_msg)
            st.session_state["messages"].append({
                "role": "assistant",
                "content": error_msg
            })


# ==================== 快捷操作 ====================
st.markdown("---")
st.markdown("### ⚡ 快捷指令")

cols = st.columns(4)
quick_actions = [
    ("🎯 出简单题", "给我出一道简单的 SQL 练习题"),
    ("🎯 出中等题", "给我出一道中等的 SQL 练习题"),
    ("🎯 出困难题", "给我出一道困难的 SQL 练习题"),
    ("📚 解释概念", "解释一下 SQL 中的 LEFT JOIN"),
    ("📊 查进度", "查看我的学习进度"),
    ("💡 薄弱点", "分析我的薄弱环节"),
    ("🗄️ 看结构", "查看当前数据库结构"),
    ("👋 打招呼", "你好"),
]

for i, (label, message) in enumerate(quick_actions):
    col_idx = i % 4
    with cols[col_idx]:
        if st.button(label, use_container_width=True, key=f"quick_{i}"):
            st.session_state["messages"].append({"role": "user", "content": message})
            st.rerun()


# ==================== Footer ====================
st.markdown("---")
st.markdown("""
    <div style="text-align:center;color:#64748b;padding:1rem;">
        <p>Powered by <strong>LangGraph</strong> | 高级多 Agent 编排框架</p>
        <p style="font-size:0.875rem;">支持图状态机 · 条件路由 · 工具调用 · 人类反馈</p>
    </div>
""", unsafe_allow_html=True)
