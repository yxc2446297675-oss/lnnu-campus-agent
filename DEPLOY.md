# 云端独立部署指南（完全不依赖个人电脑，24 小时公网可用）

本指南帮助你将 `campus_agent` 部署到云端，获得公网 **HTTPS** 地址。部署完成后，你的电脑可以随时关机，同学手机/电脑打开网页、油猴脚本挂载辽师官网、微信测试号收发消息均可 24 小时正常使用。

---

## 第一步：获取云端开源模型 API Key（约 2 分钟）

云端模式采用 **OpenAI 兼容接口** 调用托管的开源模型 `Qwen/Qwen2.5-7B-Instruct` 与 `BAAI/bge-m3`（无需买 GPU 服务器，2 核 2G 最低配甚至免费云容器即可 1–2 秒响应）：

1. 注册 **硅基流动（SiliconFlow）**：https://cloud.siliconflow.cn/（国内直连，新用户送免费额度，且 `Qwen/Qwen2.5-7B-Instruct` 与 `BAAI/bge-m3` 均为开源免费/极低价模型）。
2. 在控制台 **API 密钥** 中新建一个 Key，复制保存（形如 `sk-xxxxxxxx`）。

> 也可以替换为阿里云百炼（通义千问）或 DeepSeek 的兼容接口，只需修改 `OPENAI_BASE_URL` 和模型名即可。

---

## 第二步：选择一种云端部署方式（二选一）

### 方式 A：零成本免费云托管（Render，自带公网 HTTPS，最简单）

1. 在 GitHub 新建一个仓库，把 `campus_agent` 目录推送上去（注意 `.env` 已被 `.gitignore` 排除，不会泄露密钥）。
2. 打开 https://render.com/ 用 GitHub 登录 → 点击 **New +** → **Blueprint**（或 **Web Service** 选择 Docker）。
3. 选择你的仓库，Render 会自动读取仓库里的 `render.yaml` 和 `Dockerfile`。
4. 在环境变量中填入你在第一步拿到的 `OPENAI_API_KEY`，点击 **Deploy**。
5. 等待约 3–5 分钟构建完成，Render 会分配一个免费公网 HTTPS 网址，例如：
   `https://lnnu-campus-agent.onrender.com`
6. 打开 `https://你的域名/health`，看到 `"backend_ready": true` 和 `"vector_chunks": 3` 即部署成功！（容器首次启动会自动把 `data/docs/` 建好向量索引）

### 方式 B：国内云服务器（阿里云 / 腾讯云学生机，国内访问最快、永不休眠）

适合准备在答辩现场或微信测试号高频演示（国内机房延迟低，2 核 2G 轻量应用服务器学生优惠约 ¥30–100/年）：

1. 登录云服务器（Ubuntu/Debian），安装 Docker 与 Docker Compose。
2. 上传 `campus_agent` 目录到服务器（或 `git clone`）。
3. 复制并编辑 `.env`：
   ```bash
   cp .env.example .env
   nano .env
   ```
   至少修改以下 4 项：
   ```env
   LLM_PROVIDER=openai_compatible
   EMBED_PROVIDER=openai_compatible
   OPENAI_BASE_URL=https://api.siliconflow.cn/v1
   OPENAI_API_KEY=你的硅基流动Key
   ```
4. 一键启动：
   ```bash
   docker compose up -d --build
   ```
5. 放行安全组 `8000` 端口（或用 Nginx / Caddy 绑定域名自动申请免费 HTTPS 证书）。

---

## 第三步：把公网 HTTPS 接入 PC 悬浮窗与微信测试号

1. **直接网页使用（PC & 手机通用）**：
   直接把 `https://你的公网域名/` 发给同学或自己手机打开即可对话。
2. **油猴脚本挂载到真实辽师官网**：
   打开 `frontend/lnnu_widget.user.js`，把 `SERVER_ORIGIN` 改为你的公网 HTTPS 域名，装进浏览器 Tampermonkey，打开 `https://www.lnnu.edu.cn/` 或 `https://jwc.lnnu.edu.cn/` 即可在右下角看到悬浮导办助手。
3. **微信公众平台测试号接入**：
   - 登录微信公众平台测试号管理页，在「接口配置信息」中填写：
     - **URL**：`https://你的公网域名/wecom/callback`
     - **Token**：`lnnu_campus_agent_token`（与 `.env` 中 `WECHAT_TOKEN` 一致）
   - 点击提交验证通过后，微信扫码关注测试号即可直接发消息体验校园导办。
