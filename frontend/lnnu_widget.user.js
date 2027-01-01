// ==UserScript==
// @name         辽宁师范大学智慧校园导办悬浮窗
// @namespace    https://lnnu-campus-agent.example.com/
// @version      0.3.0
// @description  在不修改学校网站源码前提下，为辽宁师范大学各官网页面注入云端/本地大模型 Agent 导办悬浮挂件
// @author       叶煊城
// @match        *://*.lnnu.edu.cn/*
// @match        *://lnnu.edu.cn/*
// @grant        none
// ==/UserScript==

(function () {
  "use strict";
  // 部署到云端后，将下方地址改为你的公网 HTTPS 域名（不要带末尾斜杠），例如：
  // const SERVER_ORIGIN = "https://lnnu-campus-agent.onrender.com";
  const SERVER_ORIGIN = "http://127.0.0.1:8000";

  window.CAMPUS_AGENT_API = SERVER_ORIGIN;
  const script = document.createElement("script");
  script.src = `${SERVER_ORIGIN}/static/widget.js`;
  script.async = true;
  document.body.appendChild(script);
})();
