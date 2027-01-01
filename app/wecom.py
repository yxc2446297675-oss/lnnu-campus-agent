"""WeChat / Enterprise WeChat (企业微信/微信测试号) callback adapter.

Supports standard plaintext mode used by WeChat Official Account Test Platform (微信公众平台测试号)
and local debugging, returning passive XML replies containing grounded answers and verified links.
"""

from __future__ import annotations

import hashlib
import os
import time
import xml.etree.ElementTree as ET
from fastapi import APIRouter, Query, Request, Response

from app.agent import run_campus_agent

router = APIRouter(prefix="/wecom", tags=["WeChat/WeCom"])

WECHAT_TOKEN = os.getenv("WECHAT_TOKEN", "lnnu_campus_agent_token")


def _verify_signature(signature: str, timestamp: str, nonce: str) -> bool:
    items = sorted([WECHAT_TOKEN, timestamp, nonce])
    digest = hashlib.sha1("".join(items).encode("utf-8")).hexdigest()
    return digest == signature


def _build_text_reply_xml(to_user: str, from_user: str, content: str) -> str:
    now = int(time.time())
    safe_content = content.replace("]]>", "]]]]><![CDATA[>")
    return (
        "<xml>"
        f"<ToUserName><![CDATA[{to_user}]]></ToUserName>"
        f"<FromUserName><![CDATA[{from_user}]]></FromUserName>"
        f"<CreateTime>{now}</CreateTime>"
        "<MsgType><![CDATA[text]]></MsgType>"
        f"<Content><![CDATA[{safe_content}]]></Content>"
        "</xml>"
    )


@router.get("/callback")
def wechat_verify(
    signature: str = Query(""),
    timestamp: str = Query(""),
    nonce: str = Query(""),
    echostr: str = Query(""),
):
    """Handle WeChat test account server URL verification."""
    if _verify_signature(signature, timestamp, nonce):
        return Response(content=echostr, media_type="text/plain")
    return Response(content="invalid signature", status_code=403, media_type="text/plain")


@router.post("/callback")
async def wechat_message(request: Request):
    """Receive user text message XML, invoke local Campus Agent, and reply with XML."""
    raw_xml = (await request.body()).decode("utf-8", errors="ignore")
    try:
        root = ET.fromstring(raw_xml)
    except ET.ParseError:
        return Response(content="invalid xml", status_code=400, media_type="text/plain")

    to_user = (root.findtext("ToUserName") or "").strip()
    from_user = (root.findtext("FromUserName") or "").strip()
    msg_type = (root.findtext("MsgType") or "").strip()

    if msg_type != "text":
        reply_text = "目前支持发送文字消息咨询校园政策与业务入口，例如“缓考怎么申请”或“交学费网址”。"
    else:
        user_text = (root.findtext("Content") or "").strip()
        result = run_campus_agent(user_text, session_id=f"wx_{from_user}")
        lines = [result["answer"]]
        if result.get("links"):
            lines.append("\n【快捷入口】")
            for lk in result["links"][:2]:
                lines.append(f"• {lk['name']}：{lk['url']}")
        reply_text = "\n".join(lines)

    xml_out = _build_text_reply_xml(to_user=from_user, from_user=to_user, content=reply_text)
    return Response(content=xml_out, media_type="application/xml; charset=utf-8")
