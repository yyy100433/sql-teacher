"""
SQL 对话式教练 - Streamlit 应用

功能：
1. 对话式学习界面（类似 Duolingo 的 AI 导师）
2. 多种 Persona 切换（耐心老师/严格考官/幽默伙伴）
3. 实时智能提醒
4. 学习报告生成与可视化
5. 成就系统展示
"""

import streamlit as st
from datetime import datetime
import json

from model.factory import get_chat_model
from agent.coach_agent import ConversationalCoachAgent, Persona
from services.memory.coach_memory import get_memory_manager
from services.report.report_generator import ReportGenerator
from services.sql.progress_tracker import LearningProgress


# 页面配置
st.set_page_config(
    page_title="SQL 对话式教练",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded"
)

# 自定义 CSS
st.markdown("""
<style>
    .chat-message {
        padding: 1rem;
        border-radius: 1rem;
        margin-bottom: 0.5rem;
    }
    .user-message {
        background-color: #64748b;
        color: white;
        margin-left: 2rem;
    }
    .assistant-message {
        background-color: #f0fdf4;
        color: #166534;
        margin-right: 2rem;
    }
    .persona-card {
        padding: 1rem;
        border-radius: 0.5rem;
        cursor: pointer;
        transition: all 0.3s;
    }
    .persona-card:hover {
        transform: translateY(-2px);
        box-shadow: 0 4px 12px rgba(0,0,0,0.1);
    }
    .reminder-box {
        background: linear-gradient(135deg, #fef3c7 0%, #fde68a 100%);
        border-left: 4px solid #f59e0b;
        padding: 1rem;
        border-radius: 0.5rem;
        margin: 1rem 0;
    }
    .achievement-badge {
        display: inline-block;
        padding: 0.25rem 0.75rem;
        background: linear-gradient(135deg, #dbeafe 0%, #bfdbfe 100%);
        border-radius: 1rem;
        margin: 0.25rem;
        font-size: 0.875rem;
    }
</style>
""", unsafe_allow_html=True)


def main():
    # Sidebar
    with st.sidebar:
        st.header("🎓 SQL 对话式教练")

        # 用户信息
        user_id = st.text_input("用户 ID", value="default", help="用于区分不同用户的进度")

        if user_id:
            # 初始化组件
            try:
                llm = get_chat_model()
                coach = ConversationalCoachAgent(llm, user_id)
                memory = get_memory_manager(user_id, llm)
                progress = LearningProgress(user_id)
            except Exception as e:
                st.error(f"初始化失败：{e}")
                return

            # 获取用户昵称，如果没有则设置
            user_name = memory.long_term_memory["user_profile"].get("name")
            if not user_name:
                saved_name = st.text_input("设置你的昵称", help="方便教练称呼你")
                if saved_name:
                    memory.long_term_memory["user_profile"]["name"] = saved_name
                    memory.save_long_term_memory()
                    user_name = saved_name
            else:
                st.success(f"欢迎回来，{user_name}！✨")

            st.divider()

            # Persona 选择
            st.subheader("👤 选择导师风格")

            persona_options = {
                "耐心老师": "patient_teacher",
                "严格考官": "strict_examiner",
                "幽默伙伴": "humorous_partner",
            }

            selected_persona = st.radio(
                "",
                list(persona_options.keys()),
                index=["patient_teacher", "strict_examiner", "humorous_partner"].index(coach.current_persona_id),
                format_func=lambda x: f"{'😊' if x == '耐心老师' else '😎' if x == '严格考官' else '😂'} {x}"
            )

            if st.button("切换风格"):
                coach.set_persona(persona_options[selected_persona])
                st.success(f"已切换到{selected_persona}模式！")
                st.rerun()

            # 显示当前人格描述
            st.caption(f"_当前：{coach.current_persona['description']}_")

            st.divider()

            # 快速统计
            st.subheader("📊 学习概览")
            summary = progress.get_summary()

            col1, col2 = st.columns(2)
            with col1:
                st.metric("总题数", summary["total_questions"])
                st.metric("正确率", f"{summary['accuracy']}%")
            with col2:
                st.metric("当前连胜", summary["current_streak"])
                st.metric("最佳连胜", summary["best_streak"])

            st.divider()

            # 导航
            page = st.radio(
                "📁 功能",
                ["💬 对话学习", "📈 学习报告", "🏆 成就中心"],
                index=0
            )

    # 主内容区
    if page == "💬 对话学习":
        chat_interface(coach, memory, progress)
    elif page == "📈 学习报告":
        report_page(user_id, coach)
    elif page == "🏆 成就中心":
        achievement_page(user_id)


def chat_interface(coach: ConversationalCoachAgent, memory, progress):
    """对话学习界面"""
    st.header("💬 对话学习")

    # 检查是否有主动提醒
    reminder = coach.get_active_reminder()
    if reminder:
        st.markdown(f"<div class='reminder-box'>🔔 {reminder}</div>", unsafe_allow_html=True)

    # 显示推荐练习
    rec = coach.recommend_practice()
    if rec["type"] == "targeted":
        st.info(f"💡 推荐练习：{rec['reason']}")

    # 如果是第一次访问，显示问候
    if "greeted" not in st.session_state:
        st.session_state.greeted = True
        # 在消息历史中添加问候
        if "messages" not in st.session_state:
            st.session_state.messages = []
        st.session_state.messages.append({
            "role": "assistant",
            "content": coach.greet(),
            "persona": coach.current_persona["name"]
        })

    # 显示对话历史
    if "messages" in st.session_state:
        for msg in st.session_state.messages:
            alignment = "right" if msg["role"] == "user" else "left"
            msg_class = "user-message" if msg["role"] == "user" else "assistant-message"

            persona_badge = f"<small style='opacity:0.7'>{msg.get('persona', '')}</small>" if msg["role"] == "assistant" else ""

            st.markdown(f"""
            <div class='chat-message {msg_class}' style='text-align:{alignment}'>
                {persona_badge}
                <p>{msg['content']}</p>
            </div>
            """, unsafe_allow_html=True)

    # 显示快捷操作按钮
    st.divider()

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        if st.button("📝 来道题", use_container_width=True):
            handle_quick_action("生成一道适合我的题目")
    with col2:
        if st.button("❓ 问概念", use_container_width=True):
            handle_quick_action("帮我解释一下 SQL 中的 JOIN 是什么")
    with col3:
        if st.button("💪 挑战", use_container_width=True):
            handle_quick_action("给我出一道有挑战性的题目")
    with col4:
        if st.button("📊 查进度", use_container_width=True):
            handle_quick_action("我的学习进度怎么样？")

    # 输入框
    prompt_container = st.container()
    with prompt_container:
        cols = st.columns([3, 1])
        with cols[0]:
            user_input = st.chat_input("问点什么...比如'教我 GROUP BY'或'来道 JOIN 的题'")
        with cols[1]:
            clear_btn = st.button("🗑️ 清空对话")

    if clear_btn:
        st.session_state.messages = []
        st.rerun()

    if user_input:
        # 添加用户消息
        st.session_state.messages.append({
            "role": "user",
            "content": user_input
        })

        # 显示用户消息
        st.markdown(f"""
        <div class='chat-message user-message' style='text-align:right'>
            <p>{user_input}</p>
        </div>
        """, unsafe_allow_html=True)

        # 获取助手回复
        with st.spinner(f"{coach.current_persona['name']}正在思考..."):
            response = coach.respond(user_input)

            # 记录是否需要更新薄弱点（这里简化处理）
            # 实际应该结合题目验证结果

        # 添加助手消息
        st.session_state.messages.append({
            "role": "assistant",
            "content": response.content,
            "persona": coach.current_persona["name"]
        })

        # 显示助手消息
        st.markdown(f"""
        <div class='chat-message assistant-message' style='text-align:left'>
            <small style='opacity:0.7'>{response.persona}</small>
            <p>{response.content}</p>
        </div>
        """, unsafe_allow_html=True)

        # 显示提醒（如果有）
        if response.should_remind and response.reminder_content:
            st.warning(f"⚠️ {response.reminder_content}")

        # 显示建议操作
        if response.suggestions:
            with st.expander("💡 建议下一步"):
                for i, sug in enumerate(response.suggestions, 1):
                    st.write(f"{i}. {sug}")

        st.rerun()


def handle_quick_action(action_text: str):
    """处理快捷操作"""
    if "messages" not in st.session_state:
        st.session_state.messages = []

    # 添加用户消息
    st.session_state.messages.append({
        "role": "user",
        "content": action_text
    })

    # 获取助手回复（立即处理，而不是等待 rerun）
    try:
        llm = get_chat_model()
        user_id = st.session_state.get("current_user_id", "default")
        coach = ConversationalCoachAgent(llm, user_id)
        memory = get_memory_manager(user_id, llm)

        response = coach.respond(action_text)

        # 添加助手消息
        st.session_state.messages.append({
            "role": "assistant",
            "content": response.content,
            "persona": coach.current_persona["name"]
        })
    except Exception as e:
        # 如果出错，添加错误消息
        st.session_state.messages.append({
            "role": "assistant",
            "content": f"⚠️ 处理请求时出错：{str(e)}",
            "persona": coach.current_persona["name"] if 'coach' in locals() else "系统"
        })

    st.rerun()


def report_page(user_id: str, coach):
    """学习报告页面"""
    st.header("📈 学习报告")

    generator = ReportGenerator(user_id)

    # 选项卡
    tab1, tab2, tab3 = st.tabs(["综合报告", "数据可视化", "证书"])

    with tab1:
        # 文本报告
        text_report = generator.generate_text_report()
        st.code(text_report, language="text")

        # Markdown 下载
        md_report = generator.generate_markdown_report()
        st.download_button(
            "📥 下载 Markdown 报告",
            data=md_report,
            file_name=f"sql_learning_report_{datetime.now().strftime('%Y%m%d')}.md",
            mime="text/markdown"
        )

    with tab2:
        # 图表数据
        chart_data = generator.get_chart_data()

        # 关键指标
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric("总练习数", chart_data["summary"]["total"])
        with col2:
            st.metric("正确率", f"{chart_data['summary']['accuracy']}%")
        with col3:
            st.metric("当前连胜", chart_data["summary"]["streak"])
        with col4:
            st.metric("最佳连胜", chart_data["summary"]["best_streak"])

        st.divider()

        # 难度分布图
        st.subheader("各难度答题情况")
        diff_data = chart_data["difficulty"]

        # 使用简单的柱状图表示
        import pandas as pd

        diff_df = pd.DataFrame({
            "难度": diff_data["labels"],
            "答题数": diff_data["attempted"],
            "正确数": diff_data["correct"],
        })

        st.bar_chart(diff_df.set_index("难度")[["答题数", "正确数"]])

        # 题型分布
        if chart_data["question_type"]["labels"]:
            st.subheader("各题型答题情况")
            type_data = chart_data["question_type"]

            type_df = pd.DataFrame({
                "题型": type_data["labels"],
                "答题数": type_data["attempted"],
                "正确数": type_data["correct"],
            })

            st.bar_chart(type_df.set_index("题型")[["答题数", "正确数"]])

        # 学习洞察
        st.divider()
        st.subheader("💡 学习洞察")
        insights = generator._generate_insights()
        for insight in insights:
            st.write(f"• {insight}")

    with tab3:
        # 证书
        cert = generator.generate_certificate_content()

        if cert:
            st.success("🎉 恭喜你已达到颁发证书的标准！")

            st.markdown(f"""
            ### {cert['title']}

            ---

            **兹证明**

            **{cert['recipient']}** 同学

            已完成 {cert['achievement']}

            特颁发此 {cert['level']} 认证证书

            ---

            日期：{cert['date']}
            证书编号：{cert['certificate_id']}

            **已掌握技能：**
            {', '.join(cert['skills_mastered']) if cert['skills_mastered'] else '继续加油解锁更多技能！'}
            """)

            st.download_button(
                "📥 下载证书",
                data=json.dumps(cert, ensure_ascii=False, indent=2),
                file_name=f"SQL_Certificate_{user_id}.json",
                mime="application/json"
            )
        else:
            st.info("""
            📌 获得证书需要满足以下条件：
            - 完成至少 20 道练习题
            - 正确率达到 60% 以上

            继续努力，证书在等你！💪
            """)


def achievement_page(user_id: str):
    """成就中心页面"""
    st.header("🏆 成就中心")

    memory = get_memory_manager(user_id)
    generator = ReportGenerator(user_id)

    achievements = memory.long_term_memory.get("achievements", [])
    weak_points = memory.long_term_memory.get("weak_points", [])

    # 成就墙
    st.subheader("已解锁成就")

    if achievements:
        cols = st.columns(min(3, len(achievements)))
        for i, ach in enumerate(achievements):
            with cols[i % len(cols)]:
                st.markdown(f"""
                <div class='achievement-badge'>
                    🏅 {ach.get('description', ach.get('type', '成就'))}
                </div>
                """, unsafe_allow_html=True)
                st.caption(ach.get("unlocked_at", "")[:10])
    else:
        st.info("还没有解锁成就哦~开始练习来解锁第一个成就吧！")

    st.divider()

    # 待解锁成就
    st.subheader("待解锁成就")

    pending_achievements = [
        {"icon": "📚", "name": "初出茅庐", "desc": "完成第一道题目"},
        {"icon": "🔥", "name": "火热开局", "desc": "连续答对 5 题"},
        {"icon": "⭐", "name": "百炼成钢", "desc": "完成 100 道题目"},
        {"icon": "💯", "name": "完美主义", "desc": "达到 100% 正确率（至少 10 题）"},
        {"icon": "🎯", "name": "全才", "desc": "所有题型都练习过"},
        {"icon": "🧠", "name": "大师之路", "desc": "完成 10 道困难题目"},
    ]

    # 简单判断哪些已解锁
    progress = LearningProgress(user_id)
    total = progress.progress_data["total_questions"]
    streak = progress.progress_data["best_streak"]

    for ach in pending_achievements:
        unlocked = False
        if ach["name"] == "初出茅庐" and total >= 1:
            unlocked = True
        elif ach["name"] == "火热开局" and streak >= 5:
            unlocked = True
        elif ach["name"] == "百炼成钢" and total >= 100:
            unlocked = True

        status = "✅" if unlocked else "🔒"
        opacity = 1.0 if unlocked else 0.5

        st.markdown(f"**{status} {ach['icon']} {ach['name']}** - _{ach['desc']}_")

    st.divider()

    # 薄弱点追踪
    st.subheader("📉 需要加强的地方")

    if weak_points:
        for wp in sorted(weak_points, key=lambda x: x.get("error_count", 0), reverse=True)[:5]:
            progress_bar = wp.get("error_count", 0) / 10  # 假设 10 次后算掌握
            st.progress(min(1.0, progress_bar))
            st.caption(f"{wp['skill']}: 已错{wp.get('error_count', 0)}次")
    else:
        st.success("目前没有明显的薄弱点，继续保持！🎉")


if __name__ == "__main__":
    main()
