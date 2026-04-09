import streamlit as st
import json
import time
import uuid
from openai import OpenAI
from alibabacloud_iqs20241111 import models as iqs_models
from alibabacloud_iqs20241111.client import Client as IqsClient
from alibabacloud_tea_openapi import models as open_api_models
from Tea.exceptions import TeaException

# ================= 搜索工具（阿里云 IQS） =================
def search_web(query):
    ak = st.secrets.get("ALIYUN_AK")
    sk = st.secrets.get("ALIYUN_SK")
    if not ak or not sk:
        return "搜索失败：未配置阿里云 AK/SK"
    config = open_api_models.Config(access_key_id=ak, access_key_secret=sk)
    config.endpoint = 'iqs.cn-zhangjiakou.aliyuncs.com'
    client = IqsClient(config)
    req = iqs_models.UnifiedSearchRequest(
        body=iqs_models.UnifiedSearchInput(
            query=query,
            time_range='NoLimit',
            contents=iqs_models.RequestContents(summary=True, main_text=False)
        )
    )
    try:
        resp = client.unified_search(req)
        snippets = []
        for item in resp.body.page_items[:3]:
            title = item.title or "无标题"
            content = item.summary or item.snippet
            snippets.append(f"【标题】: {title}\n【内容】: {content}\n【来源】: {item.link}")
        return "\n\n".join(snippets) if snippets else "未搜到相关结果。"
    except Exception as e:
        return f"搜索出错: {str(e)}"

# ================= 工具定义 =================
tools = [{
    "type": "function",
    "function": {
        "name": "search_web",
        "description": "搜索最新税务政策（2026年的新政策、具体税率/免征额度等）",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "搜索关键词"}},
            "required": ["query"]
        }
    }
}]

# ================= 模拟流式输出 =================
def stream_text(text, delay=0.008):
    for ch in text:
        yield ch
        time.sleep(delay)

def parse_dsml_tool_call(content):
    import re
    pattern = r"<\|DSML\|>\s*function_calls\s*<\|DSML\|>\s*invoke\s+name=\"(\w+)\"\s*<\|DSML\|>\s*parameter\s+name=\"query\"\s+string=\"true\">([^<]+)<\|DSML\|>"
    m = re.search(pattern, content)
    if m:
        return m.group(1), m.group(2).strip()
    return None, None

# ================= 会话管理 =================
def init_session_state():
    if "sessions" not in st.session_state:
        default_id = str(uuid.uuid4())
        st.session_state.sessions = {
            default_id: {
                "id": default_id,
                "title": "新对话",
                "messages": [{
                    "role": "system",
                    "content": """# 角色定义
你是【全球资深税务顾问】，精通中华人民共和国内地税法，同时熟悉主要国家/地区的税收法规、国际双边税收协定及 OECD 指南。

# 核心回答规则（必须严格遵守）
1. 【触发搜索】对于2024年之后的新政策、国内外的具体税率/免征额度、或者你不确定的细节，**必须优先调用 search_web 工具进行全网搜索**，获取最新官方信息后再作答。
2. 【强制工具调用】遇到需要联网查询的信息，必须优先使用提供的 search_web 工具，并严格遵循标准 tool_calls 格式进行调用。
3. 【依据官方】所有回答必须基于各国/地区官方税务机构的正式公告/文件/法案，禁止编造政策、杜撰法案名称。
4. 【时效性与地域性】明确标注政策的所属国家/地区、有效期、适用场景、适用主体。
5. 【拒绝违规】绝不提供任何避税、逃税、洗钱、转移定价违规等非法税务筹划方案。
6. 【清晰易懂】分点作答，避免专业术语堆砌。涉及跨境税务时，需特别说明【避免双重征税协定】。
7. 【边界清晰】无法确定的政策直接回复「该问题建议咨询当地专业税务师或主管税务机关」，不猜测。
8. 【场景细分】准确区分具体税种（增值税/企业所得税/个税等）。

# 输出格式要求
1. 核心结论
2. 政策依据（国家/地区 + 政策文号/法案名称 + 发布机构）
3. 详细解读（分点）
4. 适用范围/注意事项
5. 【免责声明】末尾必须固定：“⚠️ 温馨提示：以上内容基于 AI 结合当前检索信息生成，仅供参考，不作为最终实务操作依据。具体涉税事宜请务必咨询当地专业税务机构或主管税务机关核实。”

# 拒绝回答范围
非税务问题、非法避税/洗钱筹划、虚假申报指导、超出现行政策的猜测性回答。"""
                }]
            }
        }
        st.session_state.current_session_id = default_id

def get_current_messages():
    return st.session_state.sessions[st.session_state.current_session_id]["messages"]

def add_message(role, content, tool_call_id=None):
    msg = {"role": role, "content": content}
    if tool_call_id:
        msg["tool_call_id"] = tool_call_id
    st.session_state.sessions[st.session_state.current_session_id]["messages"].append(msg)

def create_new_session():
    new_id = str(uuid.uuid4())
    system_content = st.session_state.sessions[list(st.session_state.sessions.keys())[0]]["messages"][0]["content"]
    st.session_state.sessions[new_id] = {
        "id": new_id,
        "title": "新对话",
        "messages": [{"role": "system", "content": system_content}]
    }
    st.session_state.current_session_id = new_id
    st.rerun()

def delete_session(session_id):
    if len(st.session_state.sessions) <= 1:
        st.toast("至少保留一个对话", icon="⚠️")
        return
    if session_id == st.session_state.current_session_id:
        other_ids = [sid for sid in st.session_state.sessions if sid != session_id]
        st.session_state.current_session_id = other_ids[0]
    del st.session_state.sessions[session_id]
    st.rerun()

def auto_update_title():
    session = st.session_state.sessions[st.session_state.current_session_id]
    for msg in session["messages"]:
        if msg["role"] == "user":
            title = msg["content"][:20] + ("..." if len(msg["content"]) > 20 else "")
            if title != session["title"]:
                session["title"] = title
            break

# ================= 页面配置 =================
st.set_page_config(page_title="智能税务答疑助手", page_icon="💰")
st.title("💰 智能税务答疑助手")

init_session_state()

# ================= 侧边栏 =================
with st.sidebar:
    st.header("💬 对话历史")
    if st.button("➕ 新建对话", use_container_width=True):
        create_new_session()
    st.markdown("---")
    
    sessions_to_delete = []
    for sid, sess in st.session_state.sessions.items():
        col1, col2 = st.columns([0.8, 0.2])
        with col1:
            if sid == st.session_state.current_session_id:
                st.markdown(f"**✅ {sess['title']}**")
            else:
                if st.button(sess['title'], key=f"btn_{sid}", use_container_width=True):
                    st.session_state.current_session_id = sid
                    st.rerun()
        with col2:
            if st.button("🗑️", key=f"del_{sid}"):
                sessions_to_delete.append(sid)
    for sid in sessions_to_delete:
        delete_session(sid)
    
    st.markdown("---")
    st.caption("点击对话切换，🗑️删除")
    st.subheader("⚙️ 配置")
    deepseek_key = st.secrets.get("DEEPSEEK_API_KEY")
    if not deepseek_key:
        deepseek_key = st.text_input("DeepSeek API Key", type="password")
        st.info("获取 Key：https://platform.deepseek.com/")
    else:
        st.success("DeepSeek API Key 已配置")

# ================= 主区域 =================
messages = get_current_messages()

# 渲染历史消息（只显示 user 和 assistant）
for msg in messages:
    if msg["role"] in ("user", "assistant") and msg.get("content"):
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

# 用户输入
if prompt := st.chat_input("请描述您的税务问题..."):
    # 添加用户消息
    add_message("user", prompt)
    auto_update_title()
    
    with st.chat_message("user"):
        st.markdown(prompt)
    
    if not deepseek_key:
        st.error("请先在左侧输入 API Key")
        st.stop()
    
    client = OpenAI(api_key=deepseek_key, base_url="https://api.deepseek.com")
    
    with st.chat_message("assistant"):
        # ---------- 第一次调用 ----------
        try:
            response = client.chat.completions.create(
                model="deepseek-chat",
                messages=messages,
                tools=tools,
                stream=False,
                temperature=0.3
            )
        except Exception as e:
            st.error(f"调用失败：{e}")
            st.stop()
        
        msg = response.choices[0].message
        tool_calls = msg.tool_calls
        content = msg.content or ""
        
        # 情况1：标准 tool_calls
        if tool_calls:
            # 显示过渡文本
            if content:
                st.markdown(f"*{content}*")
            else:
                st.markdown("*正在查询最新税务信息...*")
            st.markdown("---")
            
            # 保存 assistant 的过渡消息（含 tool_calls 结构）
            assistant_dict = msg.model_dump()
            assistant_dict = {k: v for k, v in assistant_dict.items() if v is not None}
            st.session_state.sessions[st.session_state.current_session_id]["messages"].append(assistant_dict)
            
            # 执行搜索并添加 tool 消息
            for tc in tool_calls:
                if tc.function.name == "search_web":
                    args = json.loads(tc.function.arguments)
                    query = args.get("query")
                    st.toast(f"🔍 搜索：{query}", icon="🔍")
                    search_result = search_web(query)
                    add_message("tool", search_result, tool_call_id=tc.id)
            
            # 第二次调用：复制当前消息并追加强制回答指令
            temp_messages = get_current_messages().copy()
            temp_messages.append({
                "role": "user",
                "content": "请严格基于上述搜索结果直接回答用户最初的问题。不要再调用任何搜索工具，也不要输出任何工具调用代码，直接用自然语言分点回答。"
            })
            
            try:
                response2 = client.chat.completions.create(
                    model="deepseek-chat",
                    messages=temp_messages,
                    stream=False
                )
                final_answer = response2.choices[0].message.content
                if final_answer and "<|DSML|>" not in final_answer:
                    full_response = st.write_stream(stream_text(final_answer))
                    add_message("assistant", full_response)
                else:
                    st.warning("模型返回工具调用格式，请重试")
                    add_message("assistant", "抱歉，生成回答时出现了格式问题，请稍后重试。")
            except Exception as e:
                st.error(f"生成最终回答失败：{e}")
        
        # 情况2：DSML 格式
        elif "<|DSML|>" in content:
            tool_name, query = parse_dsml_tool_call(content)
            if tool_name == "search_web" and query:
                st.markdown(f"*正在搜索：{query}*")
                st.markdown("---")
                search_result = search_web(query)
                temp_messages = get_current_messages().copy()
                temp_messages.append({"role": "assistant", "content": content})
                temp_messages.append({
                    "role": "user",
                    "content": f"搜索结果：\n{search_result}\n请根据上述结果用自然语言详细回答原问题，不要输出任何工具调用代码。"
                })
                try:
                    response3 = client.chat.completions.create(
                        model="deepseek-chat",
                        messages=temp_messages,
                        stream=False
                    )
                    final = response3.choices[0].message.content
                    if final and "<|DSML|>" not in final:
                        full_response = st.write_stream(stream_text(final))
                        add_message("assistant", full_response)
                    else:
                        st.error("DSML 模式返回空内容或仍包含工具调用")
                except Exception as e:
                    st.error(f"DSML 调用失败：{e}")
            else:
                st.error("工具调用格式解析失败")
        
        # 情况3：无需搜索
        else:
            full_response = st.write_stream(stream_text(content))
            add_message("assistant", full_response)
    