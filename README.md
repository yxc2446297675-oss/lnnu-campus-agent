# 基于大模型 Agent 的智慧校园导办系统

辽宁师范大学本科毕业设计工程仓库（题目：《基于大模型 Agent 的智慧校园导办系统设计与实现》）。

## 目录结构

```text
campus_agent/
├── app/                 # FastAPI 后端、Agent 路由、RAG 与工具函数
├── data/
│   ├── docs/            # 公开规章制度文档（PDF / DOCX / TXT / MD）
│   ├── urls.json        # 高频业务 URL 结构化路由索引库（白名单）
│   └── chroma_db/       # Chroma 本地向量数据库（自动生成，不提交 Git）
├── scripts/             # 数据清洗、入库建索引、对比评测脚本
├── frontend/            # PC 网页悬浮挂件注入脚本（后续步骤开发）
├── tests/               # 单元测试与校园问答评测集（后续步骤开发）
├── .env.example         # 环境变量配置模板
└── requirements.txt     # Python 3.12 依赖清单
```

## 当前环境建议（已针对本机检测）

- **Python**：使用本机已安装的 **Python 3.12**（`py -3.12`），勿使用默认 PATH 中的 Python 3.8。
- **磁盘空间**：C 盘仅剩约 13.5 GB，D 盘剩约 48 GB。**已将 Ollama 模型目录设为 `D:\yxc18\ollama_models`**。
- **算力与模型**：本机无 NVIDIA 独显（i5-1155G7, 16 GB RAM），开发联调阶段建议优先使用 `qwen2.5:3b`（CPU 推理流畅）；毕业论文对比实验阶段再按需切换 `qwen2.5:7b`（4-bit 量化）做耗时与准确率对比。
- **Embedding 方案**：通过 Ollama 调用 `bge-m3`（或 `nomic-embed-text`）生成中文向量，免去安装体积数 GB 的 PyTorch。

## 快速开始（待安装 Ollama 后）

```powershell
# 1. 创建并激活 Python 3.12 虚拟环境
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# 2. 复制配置文件
Copy-Item .env.example .env

# 3. 拉取本地模型（确认 OLLAMA_MODELS 已指向 D:\ollama_models）
ollama pull qwen2.5:3b
ollama pull bge-m3
```
