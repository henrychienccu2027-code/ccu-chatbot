"""Streamlit UI；知識處理與 OpenAI 呼叫位於 knowledge.py、rag.py。"""
from datetime import datetime
from hashlib import sha256
import logging
import os
from pathlib import Path
from zoneinfo import ZoneInfo

from openai import OpenAI
import streamlit as st

from knowledge import CHUNK_VERSION, CHUNK_SIZE, CHUNK_OVERLAP, KNOWLEDGE_FILES, build_index
from rag import (DEFAULT_EMBEDDING_MODEL, DEFAULT_GENERATION_MODEL, DEFAULT_MIN_SCORE,
                 DEFAULT_TOP_K, HISTORY_NOTICE, ask, embed_texts)

BASE_DIR = Path(__file__).resolve().parent
MAX_QUESTIONS = 5  # Session 日期計數，並非身分驗證配額。
WELCOME = "你好！我是中正大學企業管理研究所（MBA）的 AI 小幫手。關於課程特色、師資或報考資訊，歡迎隨時問我！"
logger = logging.getLogger(__name__)

st.set_page_config(page_title="中正企研小幫手", layout="wide")
st.markdown("""
<style>
.stApp { background-color: #eff6ff; }
[data-testid="stHeader"] { background-color: #eff6ff; }
[data-testid="stMain"] p, [data-testid="stMain"] li { line-height: 1.75; }
[data-testid="stSidebar"] { background-color: #ffffff; border-right: 1px solid #e5e7eb; }
.main-header { font-size: 1.8rem; font-weight: 700; color: #1e3a8a !important; margin-bottom: 0.5rem; }
.sub-header { font-size: 1rem; color: #475569; margin-bottom: 2rem; }
.stChatMessage { background-color: #ffffff; border: 1px solid #dbe5f1; border-radius: 12px; }
.sidebar-title { font-size: 1.1rem; font-weight: bold; color: #1e3a8a !important; margin: 10px 0 15px; }
</style>
""", unsafe_allow_html=True)


def setting(name, default=""):
    value = os.environ.get(name)
    if value is not None:
        return value
    try:
        return st.secrets.get(name, default)
    except FileNotFoundError:
        return default


def show_sources(message):
    if not message.get("sources"):
        return
    with st.expander("查看回答來源"):
        st.caption("可展開比對原文；標示「已引用」的片段是本次回答所列的來源。")
        for number, source in enumerate(message["sources"], 1):
            citation = f"S{number}"
            used = "已引用" if citation in message.get("citations", []) else "參考片段"
            st.markdown(f"**[{citation}] {source['source']}｜{used}**")
            st.caption(f"行 {source['line_start']}–{source['line_end']} · {source['year']}")
            st.text(source["text"])


if "messages" not in st.session_state:
    st.session_state.messages = [{"role": "assistant", "content": WELCOME}]
today = datetime.now(ZoneInfo("Asia/Taipei")).date().isoformat()
if st.session_state.get("last_visit_date") != today:
    st.session_state.daily_count = 0
    st.session_state.last_visit_date = today

with st.sidebar:
    if (BASE_DIR / "ccu_logo.png").exists():
        st.image(str(BASE_DIR / "ccu_logo.png"), width=200)
    else:
        st.markdown("### 🎓 中正企研小幫手")
    st.write(" ")
    col_fb, col_ig, _ = st.columns([1, 1, 3])
    with col_fb:
        st.markdown("[![FB](https://img.icons8.com/color/48/facebook-new.png)](https://www.facebook.com/joinccumba/?locale=zh_TW)")
    with col_ig:
        st.markdown("[![IG](https://img.icons8.com/color/48/instagram-new.png)](https://www.instagram.com/ccu_mba/)")
    st.markdown("---")
    st.markdown('<div class="sidebar-title">📌 系所資訊</div>', unsafe_allow_html=True)
    st.link_button("中正企管系官方網站", "https://busadm.ccu.edu.tw/")
    st.markdown("---")
    st.caption(f"📅 今日提問：{st.session_state.daily_count}/{MAX_QUESTIONS}")
    if st.button("清除對話"):
        st.session_state.messages = [{"role": "assistant", "content": WELCOME}]
        st.rerun()

st.markdown('<div class="main-header">中正企研小幫手</div>', unsafe_allow_html=True)
st.markdown('<div class="sub-header">隨時為您回答問題</div>', unsafe_allow_html=True)
st.info(HISTORY_NOTICE)
for message in st.session_state.messages:
    with st.chat_message(message["role"], avatar="🤖" if message["role"] == "assistant" else "👤"):
        st.markdown(message["content"])
        show_sources(message)

try:
    api_key = setting("OPENAI_API_KEY")
    generation_model = str(setting("OPENAI_GENERATION_MODEL", DEFAULT_GENERATION_MODEL))
    embedding_model = str(setting("OPENAI_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL))
    top_k = int(setting("RAG_TOP_K", DEFAULT_TOP_K))
    min_score = float(setting("RAG_MIN_SCORE", DEFAULT_MIN_SCORE))
    if not 1 <= top_k <= 8 or not 0 <= min_score <= 1:
        raise ValueError("Invalid retrieval settings")
except Exception as exc:
    logger.error("Configuration failed (%s)", type(exc).__name__)
    st.error("設定檔格式無法讀取，請檢查本機或 Streamlit Cloud Secrets。")
    st.stop()
if not api_key:
    st.warning("尚未設定 OPENAI_API_KEY。請在環境變數或 Streamlit Secrets 安全設定，無須在對話中提供金鑰。")
    st.stop()

if st.session_state.daily_count >= MAX_QUESTIONS:
    st.info("🔔 本 Session 今日提問額度已達上限。")
    st.stop()

question = st.chat_input("請輸入關於中正企研所的問題...", max_chars=2000)
if question:
    with st.chat_message("user", avatar="👤"):
        st.markdown(question)
    try:
        fingerprint = tuple(sha256((BASE_DIR / name).read_bytes()).hexdigest() for name in KNOWLEDGE_FILES)
        signature = (embedding_model, CHUNK_VERSION, CHUNK_SIZE, CHUNK_OVERLAP, fingerprint)
        with OpenAI(api_key=api_key, timeout=40.0, max_retries=1) as client:
            with st.spinner("正在查找資料並整理回答..."):
                if st.session_state.get("index_signature") != signature:
                    index = build_index(BASE_DIR, BASE_DIR / ".cache" / "rag", embedding_model,
                                        lambda texts, model: embed_texts(client, texts, model))
                    st.session_state.rag_index = index
                    st.session_state.index_signature = signature
                answer = ask(client, st.session_state.rag_index, question, st.session_state.messages,
                             generation_model, embedding_model, top_k, min_score)
        # 成功後才保存整輪；API 失敗不留下孤立問題或扣除額度。
        st.session_state.messages.extend([
            {"role": "user", "content": question},
            {"role": "assistant", "content": answer.text,
             "sources": [hit.to_dict() for hit in answer.hits], "citations": answer.citations},
        ])
        st.session_state.daily_count += 1
    except Exception as exc:
        logger.error("RAG request failed (%s)", type(exc).__name__)
        st.error("暫時無法完成回答。請確認 API 金鑰、模型權限、額度、網路及五份知識文件後再試；本次未扣提問額度。")
    else:
        st.rerun()
