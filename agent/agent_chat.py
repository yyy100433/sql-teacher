"""
多 Agent 对话组件 - 集成到 Streamlit 的聊天界面
"""

import streamlit as st
from typing import Generator
import json

from agent.multi_agent_system import (
    get_multi_agent_system,
    AgentIntent,
    AgentContext,
    QuestionAgent,
    ValidatorAgent,
    ExplainerAgent,
    ConversationalAgent,
)


class StreamlitAgentChat:
    """Streamlit 多 Agent 聊天组件"""

    def __init__(self):
        self.agent_system = get_multi_agent_system()
        self._init_session_state()

    def _init_session_state(self):
        """初始化 session state"""
        if "agent_chat_history" not in st.session_state:
            st.session_state["agent_chat_history"] = []

        if "agent_context" not in st.session_state:
            st.session_state["agent_context"] = AgentContext()

        if "show_agent_debug" not in st.session_state:
            st.session_state["show_agent_debug"] = False

    def render_sidebar(self):
        """渲染侧边栏控制面板"""
        with st.sidebar:
            st.markdown("### 🤖 Agent 设置")

            # 显示调试信息开关
            st.session_state["show_agent_debug"] = st.toggle(
                "显示 Agent 调试信息",
                value=st.session_state.get("show_agent_debug", False)
            )

            # 清除对话历史
            if st.button("🗑️ 清除对话", use_container_width=True):
                st.session_state["agent_chat_history"] = []
                st.session_state["agent_context"] = AgentContext()
                st.rerun()

            st.markdown("---")
            st.markdown("### 📊 Agent 状态")

            # 显示当前上下文信息
            context = st.session_state["agent_context"]
            if context.current_question:
                st.info(f"当前题目: {context.current_question.get('question', 'N/A')[:30]}...")
            else:
                st.info("暂无活跃题目")

            st.caption(f"当前数据库: {context.current_database}")
            st.caption(f"对话轮数: {len(context.chat_history) // 2}")

    def render_chat_interface(self):
        """渲染聊天界面"""
        st.markdown("### 💬 智能助手对话")

        # 显示历史消息
        for msg in st.session_state["agent_chat_history"]:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

                # 显示调试信息
                if st.session_state.get("show_agent_debug") and msg.get("metadata"):
                    with st.expander("🛠️ 调试信息"):
                        st.json(msg["metadata"])

        # 用户输入
        user_input = st.chat_input("输入你的问题...", key="agent_chat_input")

        if user_input:
            # 显示用户消息
            with st.chat_message("user"):
                st.markdown(user_input)

            # 保存用户消息
            st.session_state["agent_chat_history"].append({
                "role": "user",
                "content": user_input
            })

            # 更新 Agent 系统的上下文
            self.agent_system.context = st.session_state["agent_context"]

            # 获取当前题目（如果存在）
            if st.session_state.get("current_question"):
                self.agent_system.set_current_question(st.session_state["current_question"])

            # 显示助手响应（流式）
            with st.chat_message("assistant"):
                response_placeholder = st.empty()
                full_response = []

                try:
                    # 流式输出
                    for chunk in self.agent_system.chat_stream(user_input):
                        full_response.append(chunk)
                        response_placeholder.markdown("".join(full_response))

                    final_response = "".join(full_response)
                except Exception as e:
                    final_response = f"❌ Agent 执行出错：{str(e)}"
                    response_placeholder.markdown(final_response)

                # 获取路由信息（用于元数据）
                agent, intent, routing_info = self.agent_system.router.route(user_input, self.agent_system.context)

                # 保存元数据
                metadata = {
                    "agent": agent.name,
                    "intent": intent.name,
                    "confidence": routing_info.get("confidence", 0),
                    "reasoning": routing_info.get("reasoning", ""),
                }

                # 保存助手消息
                st.session_state["agent_chat_history"].append({
                    "role": "assistant",
                    "content": final_response,
                    "metadata": metadata
                })

                # 更新上下文
                st.session_state["agent_context"] = self.agent_system.context

                # 显示调试信息
                if st.session_state.get("show_agent_debug"):
                    with st.expander("🛠️ 调试信息"):
                        st.json(metadata)

            # 特殊处理：如果意图是生成题目，更新当前题目
            if intent == AgentIntent.GENERATE_QUESTION:
                # 从响应中提取题目信息（这需要改进）
                pass

    def render_quick_actions(self):
        """渲染快捷操作按钮"""
        st.markdown("### ⚡ 快捷操作")

        cols = st.columns(4)

        with cols[0]:
            if st.button("🎯 出简单题", use_container_width=True):
                self._send_preset_message("给我出一道简单的 SQL 练习题")

        with cols[1]:
            if st.button("🎯 出中等题", use_container_width=True):
                self._send_preset_message("给我出一道中等的 SQL 练习题")

        with cols[2]:
            if st.button("🎯 出困难题", use_container_width=True):
                self._send_preset_message("给我出一道困难的 SQL 练习题")

        with cols[3]:
            if st.button("📊 查看进度", use_container_width=True):
                self._send_preset_message("查看我的学习进度")

        # 第二行快捷按钮
        cols2 = st.columns(3)

        with cols2[0]:
            if st.button("🔍 查看数据库结构", use_container_width=True):
                self._send_preset_message("查看当前数据库的结构")

        with cols2[1]:
            if st.button("💡 获取提示", use_container_width=True):
                if st.session_state.get("current_question"):
                    self._send_preset_message("给我当前题目的提示")
                else:
                    st.warning("请先获取一道题目！")

        with cols2[2]:
            if st.button("📖 查看答案", use_container_width=True):
                if st.session_state.get("current_question"):
                    self._send_preset_message("查看当前题目的答案")
                else:
                    st.warning("请先获取一道题目！")

    def _send_preset_message(self, message: str):
        """发送预设消息"""
        # 添加到历史
        st.session_state["agent_chat_history"].append({
            "role": "user",
            "content": message
        })

        # 更新 Agent 系统的上下文
        self.agent_system.context = st.session_state["agent_context"]

        # 执行并获取响应
        response = self.agent_system.chat(message)

        # 保存响应
        st.session_state["agent_chat_history"].append({
            "role": "assistant",
            "content": response.content,
            "metadata": response.metadata
        })

        # 更新上下文
        st.session_state["agent_context"] = self.agent_system.context

        st.rerun()

    def render(self):
        """渲染完整的聊天组件"""
        self.render_sidebar()
        self.render_quick_actions()
        self.render_chat_interface()


class AgentModeSwitcher:
    """Agent 模式切换器 - 在原有界面和 Agent 对话模式之间切换"""

    def __init__(self):
        self._init_session_state()

    def _init_session_state(self):
        """初始化 session state"""
        if "app_mode" not in st.session_state:
            st.session_state["app_mode"] = "traditional"  # traditional 或 agent

    def render_mode_switcher(self):
        """渲染模式切换器"""
        st.markdown("### 🔄 使用模式")

        mode = st.radio(
            "选择交互模式",
            options=["traditional", "agent"],
            format_func=lambda x: {
                "traditional": "📝 传统模式（原界面）",
                "agent": "🤖 Agent 模式（智能对话）"
            }[x],
            key="app_mode_radio",
            index=0 if st.session_state["app_mode"] == "traditional" else 1
        )

        if mode != st.session_state["app_mode"]:
            st.session_state["app_mode"] = mode
            st.rerun()

        return mode

    def is_agent_mode(self) -> bool:
        """判断是否处于 Agent 模式"""
        return st.session_state.get("app_mode") == "agent"


# 便捷函数
def render_agent_chat():
    """便捷函数：渲染 Agent 聊天组件"""
    chat = StreamlitAgentChat()
    chat.render()


def render_mode_switcher() -> str:
    """便捷函数：渲染模式切换器，返回当前模式"""
    switcher = AgentModeSwitcher()
    return switcher.render_mode_switcher()


if __name__ == "__main__":
    # 测试
    st.set_page_config(page_title="Agent Chat Test", layout="wide")
    render_agent_chat()
