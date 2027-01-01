"""Smart Campus Guidance Agent: Intent Routing, Tool Invocation, Session Memory & Hallucination Guard.

Intent categories:
  - POLICY_QA:      Policy / regulation question -> search_policy_docs (RAG)
  - NAVIGATE:       Direct page / portal navigation -> search_url_routes (Whitelist)
  - COMPOUND:       Both policy inquiry and business entry -> both tools
  - GENERAL:        Small talk / out-of-scope -> polite guidance
"""

from __future__ import annotations

import json
import re
import time
from collections import deque
from typing import Dict, Any, List, Literal, Optional, Tuple

from app.config import settings
from app.llm_client import chat_completion
from app.tools import search_url_routes, search_policy_docs, get_allowed_urls

IntentType = Literal["POLICY_QA", "NAVIGATE", "COMPOUND", "GENERAL"]

# Lightweight in-memory sliding-window session store (session_id -> deque of {role, content})
_SESSIONS: Dict[str, deque] = {}
MAX_HISTORY_TURNS = 4

ROUTER_SYSTEM_PROMPT = """你是辽宁师范大学智慧校园导办系统的意图分类路由器。
请判断学生提问属于以下哪一类，并严格只输出一个 JSON 对象，不要输出任何额外文字：
- "POLICY_QA"：仅询问学校规章制度、办理条件、流程说明、评定标准等政策问题。
- "NAVIGATE"：仅询问某个系统/网站/办事入口在哪里、怎么进、要网址链接。
- "COMPOUND"：既询问政策/条件/流程，又需要对应业务系统入口或链接。
- "GENERAL"：日常寒暄（如你好、谢谢）或明显与校园事务无关的问题。

输出格式示例：
{"intent": "COMPOUND", "search_query": "缓考 申请 条件 教务处"}
"""

ANSWER_SYSTEM_PROMPT = """你是辽宁师范大学“智慧校园导办助手”。请严格遵守以下规则：
1. 只能依据下方提供的【检索到的规章制度片段】和【已核验业务入口列表】回答，严禁编造不存在的校规条款、日期、学分标准或网址链接。
2. 若【已核验业务入口列表】中有匹配入口，请明确给出入口名称和原始 URL，禁止改动或虚构任何 URL。
3. 若检索片段中未包含足以回答该问题的细则，请坦诚说明“当前本地知识库暂未收录该细则”，并引导用户前往对应已核验部门官网查询。
4. 回答简洁清晰、条理分明，使用中文，不要输出多余寒暄。
"""

URL_REGEX = re.compile(r"https?://[^\s\)\]\}\u3002\uff0c\uff1b\uff1a\u3001\uff09\u300b\"'<>]+")


def _call_ollama_chat(messages: List[Dict[str, str]], temperature: float = 0.1) -> str:
    return chat_completion(messages, temperature=temperature)


def _heuristic_intent(query: str) -> IntentType:
    """Fast deterministic intent classifier."""
    q = query.strip()
    greetings = ("你好", "您好", "嗨", "hi", "hello", "谢谢", "感谢", "再见", "拜拜", "你是谁")
    if len(q) <= 10 and any(g in q.lower() for g in greetings):
        return "GENERAL"

    nav_words = ("网址", "链接", "入口", "官网", "在哪", "哪里", "怎么进", "打开", "登录", "系统", "交学费", "缴费")
    policy_words = ("怎么申请", "如何申请", "条件", "规定", "办法", "要求", "评定", "流程", "标准", "可以吗", "能不能", "怎么办理", "多久", "材料")
    has_nav = any(w in q for w in nav_words)
    has_policy = any(w in q for w in policy_words)
    if has_nav and has_policy:
        return "COMPOUND"
    if has_nav:
        return "NAVIGATE"
    if has_policy:
        return "POLICY_QA"
    return "COMPOUND"


def classify_intent(query: str, use_llm_router: bool = True) -> Dict[str, str]:
    """Classify user intent. Uses fast heuristic for obvious greetings/pure-nav, LLM router otherwise."""
    heur = _heuristic_intent(query)
    if heur == "GENERAL" or not use_llm_router:
        return {"intent": heur, "search_query": query, "router_mode": "heuristic"}

    # Fast-path optimization for short, unambiguous pure navigation queries with high-confidence whitelist hit
    if heur == "NAVIGATE" and len(query) <= 22:
        quick_urls = search_url_routes(query, top_k=1)
        if quick_urls and quick_urls[0]["score"] >= 10.0:
            return {"intent": "NAVIGATE", "search_query": query, "router_mode": "fast_path"}

    try:
        raw = _call_ollama_chat(
            [
                {"role": "system", "content": ROUTER_SYSTEM_PROMPT},
                {"role": "user", "content": query},
            ],
            temperature=0.0,
        )
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if match:
            parsed = json.loads(match.group(0))
            intent = parsed.get("intent", "")
            if intent in {"POLICY_QA", "NAVIGATE", "COMPOUND", "GENERAL"}:
                return {
                    "intent": intent,
                    "search_query": parsed.get("search_query") or query,
                    "router_mode": "llm",
                }
    except Exception:
        pass
    return {"intent": heur, "search_query": query, "router_mode": "heuristic_fallback"}


def enforce_url_whitelist(answer: str) -> Tuple[str, List[str]]:
    """Strip or flag any URL in the LLM response that is NOT in the verified whitelist (data/urls.json)."""
    allowed = get_allowed_urls()
    blocked: List[str] = []

    def _replace(match: re.Match) -> str:
        found = match.group(0).rstrip(".,;:!?。，；：！？")
        if found in allowed or found.rstrip("/") in allowed:
            return match.group(0)
        blocked.append(found)
        return "[已拦截未核验链接]"

    cleaned = URL_REGEX.sub(_replace, answer)
    return cleaned, blocked


def _get_session_history(session_id: Optional[str]) -> List[Dict[str, str]]:
    if not session_id or session_id not in _SESSIONS:
        return []
    return list(_SESSIONS[session_id])


def _append_session_turn(session_id: Optional[str], user_q: str, assistant_a: str) -> None:
    if not session_id:
        return
    if session_id not in _SESSIONS:
        _SESSIONS[session_id] = deque(maxlen=MAX_HISTORY_TURNS * 2)
    _SESSIONS[session_id].append({"role": "user", "content": user_q})
    _SESSIONS[session_id].append({"role": "assistant", "content": assistant_a})


def run_campus_agent(
    user_query: str,
    session_id: Optional[str] = None,
    mode: Literal["agent_full", "naive_rag", "llm_only"] = "agent_full",
) -> Dict[str, Any]:
    """Execute campus Q&A / guidance pipeline.

    Supports three modes for thesis ablation experiments:
      - agent_full: Intent routing + RAG + URL whitelist tool + URL anti-hallucination guard
      - naive_rag:  RAG vector search only (no URL whitelist tool, no intent router)
      - llm_only:   Direct local LLM response (baseline)
    """
    t0 = time.perf_counter()

    # Baseline 1: Direct LLM only (for thesis comparison)
    if mode == "llm_only":
        answer = _call_ollama_chat(
            [
                {"role": "system", "content": "你是辽宁师范大学校园问答助手，请用中文简要回答学生问题。"},
                {"role": "user", "content": user_query},
            ],
            temperature=0.2,
        )
        return {
            "query": user_query,
            "mode": mode,
            "intent": "N/A",
            "router_mode": "none",
            "tools_used": [],
            "answer": answer,
            "links": [],
            "sources": [],
            "blocked_urls": [],
            "latency_ms": int((time.perf_counter() - t0) * 1000),
        }

    # Baseline 2: Naive RAG only (for thesis comparison)
    if mode == "naive_rag":
        try:
            doc_hits = search_policy_docs(user_query, top_k=4, min_similarity=0.0)
        except Exception:
            doc_hits = []
        ctx = "\n\n".join(f"[{i}] {d['content']}" for i, d in enumerate(doc_hits, 1)) or "（无检索结果）"
        answer = _call_ollama_chat(
            [
                {"role": "system", "content": "请根据参考资料用中文回答学生问题。"},
                {"role": "user", "content": f"问题：{user_query}\n\n参考资料：\n{ctx}"},
            ],
            temperature=0.2,
        )
        return {
            "query": user_query,
            "mode": mode,
            "intent": "N/A",
            "router_mode": "none",
            "tools_used": ["search_policy_docs"],
            "answer": answer,
            "links": [],
            "sources": [{"source": d["source"], "similarity": d["similarity"]} for d in doc_hits],
            "blocked_urls": [],
            "latency_ms": int((time.perf_counter() - t0) * 1000),
        }

    # Full Agent Mode
    route = classify_intent(user_query)
    intent = route["intent"]
    search_query = route["search_query"]
    router_mode = route.get("router_mode", "llm")

    # Fast polite response for greetings without wasting a slow CPU inference
    if intent == "GENERAL":
        answer = (
            "你好！我是辽宁师范大学智慧校园导办助手。你可以直接问我：\n"
            "• 查成绩、选课、缓考申请及教务处入口\n"
            "• 奖助学金、评优资助及学生处入口\n"
            "• 网上交学费、图书馆、学院或研究生院入口"
        )
        _append_session_turn(session_id, user_query, answer)
        return {
            "query": user_query,
            "mode": mode,
            "intent": intent,
            "router_mode": router_mode,
            "tools_used": [],
            "answer": answer,
            "links": [],
            "sources": [],
            "blocked_urls": [],
            "latency_ms": int((time.perf_counter() - t0) * 1000),
        }

    url_hits: List[Dict[str, Any]] = []
    doc_hits: List[Dict[str, Any]] = []
    tools_used: List[str] = []

    if intent in {"NAVIGATE", "COMPOUND"}:
        url_hits = search_url_routes(search_query, top_k=3)
        if not url_hits and search_query != user_query:
            url_hits = search_url_routes(user_query, top_k=3)
        tools_used.append("search_url_routes")

    if intent in {"POLICY_QA", "COMPOUND"}:
        try:
            doc_hits = search_policy_docs(search_query, top_k=4)
            tools_used.append("search_policy_docs")
        except Exception:
            doc_hits = []

    # Fast-path structured answer for pure high-confidence NAVIGATE (sub-second on CPU!)
    if intent == "NAVIGATE" and router_mode == "fast_path" and url_hits:
        top = url_hits[0]
        answer = f"你可以直接访问**{top['name']}**（{top['category']}）：{top['url']}\n{top['description']}"
        _append_session_turn(session_id, user_query, answer)
        return {
            "query": user_query,
            "mode": mode,
            "intent": intent,
            "router_mode": router_mode,
            "tools_used": tools_used,
            "answer": answer,
            "links": [{"name": u["name"], "category": u["category"], "url": u["url"]} for u in url_hits],
            "sources": [],
            "blocked_urls": [],
            "latency_ms": int((time.perf_counter() - t0) * 1000),
        }

    context_parts: List[str] = []
    if doc_hits:
        doc_lines = [
            f"[{i}] 来源：{h['source']}（相似度 {h['similarity']}）\n{h['content']}"
            for i, h in enumerate(doc_hits, 1)
        ]
        context_parts.append("【检索到的规章制度片段】\n" + "\n\n".join(doc_lines))
    else:
        context_parts.append("【检索到的规章制度片段】\n（无匹配片段）")

    if url_hits:
        url_lines = [
            f"- {u['name']}（{u['category']}）：{u['url']} —— {u['description']}"
            for u in url_hits
        ]
        context_parts.append("【已核验业务入口列表】\n" + "\n".join(url_lines))
    else:
        context_parts.append("【已核验业务入口列表】\n（无直接匹配入口）")

    messages: List[Dict[str, str]] = [{"role": "system", "content": ANSWER_SYSTEM_PROMPT}]
    messages.extend(_get_session_history(session_id))
    messages.append({
        "role": "user",
        "content": (
            f"学生提问：{user_query}\n"
            f"识别意图：{intent}\n\n"
            + "\n\n".join(context_parts)
            + "\n\n请基于以上信息给出准确、简洁的回复："
        ),
    })

    raw_answer = _call_ollama_chat(messages, temperature=0.2)
    safe_answer, blocked_urls = enforce_url_whitelist(raw_answer)
    _append_session_turn(session_id, user_query, safe_answer)

    return {
        "query": user_query,
        "mode": mode,
        "intent": intent,
        "router_mode": router_mode,
        "tools_used": tools_used,
        "answer": safe_answer,
        "links": [
            {"name": u["name"], "category": u["category"], "url": u["url"]}
            for u in url_hits
        ],
        "sources": [
            {"source": d["source"], "similarity": d["similarity"]}
            for d in doc_hits
        ],
        "blocked_urls": blocked_urls,
        "latency_ms": int((time.perf_counter() - t0) * 1000),
    }
