"""ModelScope Studio entry point (Gradio 6 + FastAPI unified server on port 7860).

Serves:
  - /               : Interactive Smart Campus Guidance Web UI (PC & Mobile)
  - /health         : Service health check JSON
  - /chat           : POST JSON API for external widgets & clients
  - /urls           : Verified LNNU URL whitelist JSON
  - /wecom/callback : WeChat / WeCom XML callback endpoint
  - /static/*       : PC floating widget JS (widget.js, lnnu_widget.user.js)
"""

from __future__ import annotations

import os
from typing import List, Dict, Any

import gradio as gr
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.agent import run_campus_agent
from app.config import settings, BASE_DIR
from app.main import ChatRequest, _check_rate_limit, health_check, list_urls
from app.wecom import router as wecom_router

INTENT_BADGES = {
    "NAVIGATE": "🔗 页面跳转",
    "POLICY_QA": "📘 政策咨询",
    "COMPOUND": "🧭 政策 + 直达",
    "GENERAL": "💬 日常引导",
    "N/A": "🧪 基准对比",
}

QUICK_EXAMPLES = [
    "我想查期末成绩和课表，教务系统入口在哪？",
    "生病考不了期末怎么申请缓考？给我教务处网址",
    "学校学费在哪交？",
    "国家奖学金和助学金在哪看评定通知，流程是什么？",
    "辽师保研推免政策去哪个网站查？",
]


def format_bot_reply(data: Dict[str, Any]) -> str:
    intent = data.get("intent", "")
    badge = INTENT_BADGES.get(intent, intent)
    latency_s = data.get("latency_ms", 0) / 1000.0
    header = f"**[{badge}]** · 耗时 `{latency_s:.2f}s`"

    parts = [header, "", data.get("answer", "")]

    links = data.get("links") or []
    if links:
        parts.append("\n---\n**已核验直达入口（点击跳转）：**")
        for lk in links:
            parts.append(f"- [{lk['name']}（{lk['category']}）]({lk['url']})")

    sources = data.get("sources") or []
    if sources:
        src_names = list(dict.fromkeys(s["source"] for s in sources))
        parts.append("\n*参考知识库依据：" + "、".join(src_names) + "*")

    blocked = data.get("blocked_urls") or []
    if blocked:
        parts.append(f"\n*安全护栏提示：已自动拦截 {len(blocked)} 条未在白名单中的链接*")

    return "\n".join(parts)


def handle_chat(
    user_message: str,
    history: List[Dict[str, str]] | None,
    mode: str,
):
    history = list(history or [])
    q = (user_message or "").strip()
    if not q:
        return "", history

    history.append({"role": "user", "content": q})
    try:
        res = run_campus_agent(q, session_id="studio_web", mode=mode)
        reply = format_bot_reply(res)
    except Exception as e:
        reply = f"推理服务调用失败：{e}"

    history.append({"role": "assistant", "content": reply})
    return "", history


def build_gradio_ui() -> gr.Blocks:
    with gr.Blocks(title="辽宁师范大学智慧校园导办系统") as demo:
        gr.Markdown(
            """
            # 🎓 辽宁师范大学智慧校园导办系统
            基于 **大语言模型 Agent + RAG 规章知识库 + URL 路由白名单防伪** 构建，支持自然语言口语提问、政策解答与高频业务入口一键直达。
            """
        )

        with gr.Row():
            mode_selector = gr.Radio(
                choices=[
                    ("完整 Agent 导办（推荐）", "agent_full"),
                    ("普通 RAG 对比", "naive_rag"),
                    ("纯大模型对比", "llm_only"),
                ],
                value="agent_full",
                label="推理模式（支持毕业论文消融对比体验）",
            )

        chatbot = gr.Chatbot(
            value=[
                {
                    "role": "assistant",
                    "content": (
                        "你好！我是**辽宁师范大学智慧校园导办助手**。\n\n"
                        "你可以直接输入口语化问题（例如查成绩、缓考申请、奖学金评定、网上交学费、学院或研究生院入口），"
                        "也可以点击下方示例问题快速体验。"
                    ),
                }
            ],
            height=460,
            label="智能导办对话窗口",
        )

        with gr.Row():
            msg_input = gr.Textbox(
                placeholder="输入你的校园问题，例如：生病考不了期末怎么申请缓考？给我教务处网址",
                show_label=False,
                scale=5,
            )
            send_btn = gr.Button("发送", variant="primary", scale=1)
            clear_btn = gr.Button("清空", scale=1)

        gr.Examples(
            examples=[[q] for q in QUICK_EXAMPLES],
            inputs=[msg_input],
            label="高频校园问题示例（点击填充）",
        )

        send_btn.click(
            handle_chat,
            inputs=[msg_input, chatbot, mode_selector],
            outputs=[msg_input, chatbot],
        )
        msg_input.submit(
            handle_chat,
            inputs=[msg_input, chatbot, mode_selector],
            outputs=[msg_input, chatbot],
        )
        clear_btn.click(lambda: ("", []), outputs=[msg_input, chatbot])

    return demo


def build_combined_app() -> FastAPI:
    api = FastAPI(title="辽宁师范大学智慧校园导办系统 API", version="0.4.0")
    api.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    api.include_router(wecom_router)

    frontend_dir = BASE_DIR / "frontend"
    if frontend_dir.exists():
        api.mount("/static", StaticFiles(directory=str(frontend_dir)), name="static")

    @api.get("/health")
    def _health():
        return health_check()

    @api.get("/urls")
    def _urls():
        return list_urls()

    @api.get("/widget-demo", include_in_schema=False)
    def _widget_demo():
        return FileResponse(str(frontend_dir / "demo.html"))

    @api.post("/chat")
    def _chat(req: ChatRequest, request: Request):
        client_ip = request.client.host if request.client else "unknown"
        _check_rate_limit(client_ip)
        try:
            return run_campus_agent(req.query, session_id=req.session_id, mode=req.mode)
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    gradio_ui = build_gradio_ui()
    return gr.mount_gradio_app(api, gradio_ui, path="/")


if __name__ == "__main__":
    port = int(os.getenv("PORT", "7860"))
    combined_app = build_combined_app()
    uvicorn.run(combined_app, host="0.0.0.0", port=port)
