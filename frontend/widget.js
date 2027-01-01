(function () {
  if (window.__LNNU_CAMPUS_WIDGET_LOADED__) return;
  window.__LNNU_CAMPUS_WIDGET_LOADED__ = true;

  function resolveApiBase() {
    if (window.CAMPUS_AGENT_API) return String(window.CAMPUS_AGENT_API).replace(/\/+$/, "");
    try {
      if (document.currentScript && document.currentScript.src) {
        return new URL(document.currentScript.src).origin;
      }
    } catch (_) {}
    return window.location.origin;
  }

  const API_BASE = resolveApiBase();
  const SESSION_ID = "web_" + Math.random().toString(36).slice(2, 10);

  const INTENT_LABELS = {
    NAVIGATE: { text: "页面跳转", bg: "#e8f3ff", color: "#1b4f9c" },
    POLICY_QA: { text: "政策咨询", bg: "#edf7ed", color: "#1e6b34" },
    COMPOUND: { text: "政策+直达", bg: "#fff4e5", color: "#9a4b00" },
    GENERAL: { text: "日常引导", bg: "#f3f4f6", color: "#4b5563" },
  };

  const QUICK_QUESTIONS = [
    "教务系统入口在哪？",
    "生病考不了期末怎么申请缓考？给我教务处网址",
    "学校学费在哪交？",
    "奖学金评定通知在哪看？",
  ];

  const host = document.createElement("div");
  host.id = "lnnu-campus-agent-root";
  host.style.cssText = "position:fixed;bottom:24px;right:24px;z-index:2147483647;font-family:-apple-system,BlinkMacSystemFont,'Microsoft YaHei',sans-serif;";
  document.body.appendChild(host);

  const shadow = host.attachShadow({ mode: "open" });

  shadow.innerHTML = `
    <style>
      * { box-sizing: border-box; margin: 0; padding: 0; }
      .fab {
        display: flex; align-items: center; gap: 8px;
        background: linear-gradient(135deg, #1b4f9c, #2563eb);
        color: #fff; border: none; border-radius: 999px;
        padding: 12px 18px; font-size: 14px; font-weight: 600;
        cursor: pointer; box-shadow: 0 8px 24px rgba(27,79,156,0.35);
        transition: transform .15s ease, box-shadow .15s ease;
      }
      .fab:hover { transform: translateY(-2px); box-shadow: 0 12px 28px rgba(27,79,156,0.45); }
      .panel {
        display: none; flex-direction: column;
        width: 380px; max-width: calc(100vw - 32px);
        height: 540px; max-height: calc(100vh - 96px);
        background: #ffffff; border-radius: 16px;
        box-shadow: 0 16px 48px rgba(15, 23, 42, 0.22);
        border: 1px solid #e2e8f0; overflow: hidden;
        margin-bottom: 12px;
      }
      .panel.open { display: flex; }
      .header {
        background: linear-gradient(135deg, #1b4f9c, #2563eb);
        color: #fff; padding: 14px 16px;
        display: flex; align-items: center; justify-content: space-between;
      }
      .header-title { font-size: 15px; font-weight: 600; }
      .header-sub { font-size: 11px; opacity: 0.85; margin-top: 2px; }
      .close-btn {
        background: rgba(255,255,255,0.18); color: #fff; border: none;
        width: 28px; height: 28px; border-radius: 8px; cursor: pointer;
        font-size: 16px; line-height: 28px;
      }
      .close-btn:hover { background: rgba(255,255,255,0.3); }
      .messages {
        flex: 1; overflow-y: auto; padding: 14px; background: #f8fafc;
        display: flex; flex-direction: column; gap: 12px;
      }
      .msg { max-width: 88%; padding: 10px 12px; border-radius: 12px; font-size: 13.5px; line-height: 1.55; word-break: break-word; }
      .msg.user { align-self: flex-end; background: #1b4f9c; color: #fff; border-bottom-right-radius: 4px; }
      .msg.bot { align-self: flex-start; background: #fff; color: #1e293b; border: 1px solid #e2e8f0; border-bottom-left-radius: 4px; }
      .meta { display: flex; align-items: center; gap: 6px; margin-bottom: 6px; flex-wrap: wrap; }
      .badge { font-size: 11px; padding: 2px 7px; border-radius: 999px; font-weight: 600; }
      .latency { font-size: 11px; color: #64748b; }
      .answer-text { white-space: pre-wrap; }
      .links { margin-top: 8px; display: flex; flex-direction: column; gap: 6px; }
      .link-card {
        display: flex; align-items: center; justify-content: space-between;
        padding: 7px 10px; border-radius: 8px; background: #eff6ff;
        border: 1px solid #bfdbfe; color: #1d4ed8; text-decoration: none;
        font-size: 12.5px; font-weight: 600; transition: background .12s;
      }
      .link-card:hover { background: #dbeafe; }
      .sources { margin-top: 6px; font-size: 11px; color: #64748b; border-top: 1px dashed #e2e8f0; padding-top: 5px; }
      .quick-bar {
        padding: 8px 12px; background: #fff; border-top: 1px solid #f1f5f9;
        display: flex; gap: 6px; overflow-x: auto; scrollbar-width: none;
      }
      .quick-chip {
        flex: 0 0 auto; font-size: 11.5px; padding: 5px 10px;
        border-radius: 999px; border: 1px solid #cbd5e1; background: #f8fafc;
        color: #334155; cursor: pointer;
      }
      .quick-chip:hover { border-color: #1b4f9c; color: #1b4f9c; background: #eff6ff; }
      .input-row {
        display: flex; gap: 8px; padding: 10px 12px; background: #fff;
        border-top: 1px solid #e2e8f0;
      }
      .input-row input {
        flex: 1; border: 1px solid #cbd5e1; border-radius: 10px;
        padding: 8px 12px; font-size: 13.5px; outline: none;
      }
      .input-row input:focus { border-color: #1b4f9c; }
      .send-btn {
        background: #1b4f9c; color: #fff; border: none; border-radius: 10px;
        padding: 0 14px; font-size: 13.5px; font-weight: 600; cursor: pointer;
      }
      .send-btn:disabled { opacity: 0.5; cursor: not-allowed; }
    </style>
    <div class="panel" id="panel">
      <div class="header">
        <div>
          <div class="header-title">辽师智慧校园导办助手</div>
          <div class="header-sub">本地开源大模型 Agent · 零外传 · 白名单防伪跳转</div>
        </div>
        <button class="close-btn" id="closeBtn" title="收起">×</button>
      </div>
      <div class="messages" id="messages"></div>
      <div class="quick-bar" id="quickBar"></div>
      <div class="input-row">
        <input id="queryInput" type="text" placeholder="输入校园问题，如：缓考怎么申请？" />
        <button class="send-btn" id="sendBtn">发送</button>
      </div>
    </div>
    <button class="fab" id="fab">
      <span>🎓</span>
      <span>校园导办助手</span>
    </button>
  `;

  const panel = shadow.getElementById("panel");
  const fab = shadow.getElementById("fab");
  const closeBtn = shadow.getElementById("closeBtn");
  const messagesEl = shadow.getElementById("messages");
  const quickBar = shadow.getElementById("quickBar");
  const inputEl = shadow.getElementById("queryInput");
  const sendBtn = shadow.getElementById("sendBtn");

  function appendUserMsg(text) {
    const div = document.createElement("div");
    div.className = "msg user";
    div.textContent = text;
    messagesEl.appendChild(div);
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  function appendBotMsg(data, isLoading = false) {
    const div = document.createElement("div");
    div.className = "msg bot";
    if (isLoading) {
      div.textContent = "正在检索制度与业务入口，请稍候…";
      messagesEl.appendChild(div);
      messagesEl.scrollTop = messagesEl.scrollHeight;
      return div;
    }

    if (data.intent && INTENT_LABELS[data.intent]) {
      const meta = document.createElement("div");
      meta.className = "meta";
      const info = INTENT_LABELS[data.intent];
      const badge = document.createElement("span");
      badge.className = "badge";
      badge.style.background = info.bg;
      badge.style.color = info.color;
      badge.textContent = info.text;
      meta.appendChild(badge);
      if (typeof data.latency_ms === "number") {
        const lat = document.createElement("span");
        lat.className = "latency";
        lat.textContent = `${(data.latency_ms / 1000).toFixed(2)}s`;
        meta.appendChild(lat);
      }
      div.appendChild(meta);
    }

    const ans = document.createElement("div");
    ans.className = "answer-text";
    ans.textContent = (data.answer || "").replace(/\*\*/g, "");
    div.appendChild(ans);

    if (Array.isArray(data.links) && data.links.length > 0) {
      const linksBox = document.createElement("div");
      linksBox.className = "links";
      data.links.forEach((lk) => {
        const a = document.createElement("a");
        a.className = "link-card";
        a.href = lk.url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.innerHTML = `<span>🔗 ${lk.name}</span><span>前往办理 ↗</span>`;
        linksBox.appendChild(a);
      });
      div.appendChild(linksBox);
    }

    if (Array.isArray(data.sources) && data.sources.length > 0) {
      const srcNames = [...new Set(data.sources.map((s) => s.source))];
      const srcDiv = document.createElement("div");
      srcDiv.className = "sources";
      srcDiv.textContent = "参考依据：" + srcNames.join("、");
      div.appendChild(srcDiv);
    }

    messagesEl.appendChild(div);
    messagesEl.scrollTop = messagesEl.scrollHeight;
    return div;
  }

  async function sendQuery(text) {
    const q = (text || "").trim();
    if (!q) return;
    appendUserMsg(q);
    inputEl.value = "";
    sendBtn.disabled = true;
    const loadingNode = appendBotMsg(null, true);

    try {
      const resp = await fetch(`${API_BASE}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query: q, session_id: SESSION_ID }),
      });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${resp.status}`);
      }
      const data = await resp.json();
      loadingNode.remove();
      appendBotMsg(data);
    } catch (e) {
      loadingNode.textContent = `连接导办服务失败：${e.message}。请检查服务是否正常运行。`;
    } finally {
      sendBtn.disabled = false;
      inputEl.focus();
    }
  }

  QUICK_QUESTIONS.forEach((q) => {
    const btn = document.createElement("button");
    btn.className = "quick-chip";
    btn.textContent = q;
    btn.addEventListener("click", () => sendQuery(q));
    quickBar.appendChild(btn);
  });

  fab.addEventListener("click", () => panel.classList.toggle("open"));
  closeBtn.addEventListener("click", () => panel.classList.remove("open"));
  window.__LNNU_OPEN_WIDGET__ = () => panel.classList.add("open");
  sendBtn.addEventListener("click", () => sendQuery(inputEl.value));
  inputEl.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendQuery(inputEl.value);
    }
  });

  // Initial welcome message
  appendBotMsg({
    intent: "GENERAL",
    answer: "你好！直接输入你想咨询的校园政策或要找的业务入口，也可以点击下方快捷问题体验。",
  });
})();
