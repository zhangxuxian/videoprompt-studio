# VideoPrompt Studio

> 从参考视频反推镜头结构与可复用提示词的开源工具。

VideoPrompt Studio 面向需要分析参考视频、整理镜头语言和编写 AI 视频提示词的创作者。它会把视频拆解成镜头级信息，帮助用户理解主体、动作、场景、构图、光线和运镜，并生成可继续编辑的提示词。

## 当前状态

项目目前处于 MVP 阶段。

已经完成

- 本地视频上传和预览
- 拖拽上传
- 镜头时间线界面
- 分镜结果展示
- 提示词复制
- 分镜 JSON 导出
- FastAPI 后端接口骨架

正在开发

- FFmpeg 视频处理
- PySceneDetect 镜头检测
- Whisper 语音识别
- PaddleOCR 字幕识别
- 视觉模型镜头分析
- PostgreSQL 结果持久化
- Redis 和 Celery 异步任务

当前演示界面使用模拟分析结果。真实的视频分析管线会在后续版本接入。

## 项目结构

\`\`\`text
video-prompt-studio/
├── index.html
├── styles.css
├── app.js
├── backend/
│   ├── main.py
│   └── requirements.txt
├── LICENSE
├── CONTRIBUTING.md
└── README.md
\`\`\`

## 本地运行

### 运行前端原型

\`\`\`powershell
python -m http.server 5173
\`\`\`

打开 http://localhost:5173。

### 运行后端骨架

\`\`\`powershell
cd backend
python -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
\`\`\`

健康检查地址是 http://localhost:8000/health。

## 计划中的真实分析流程

\`\`\`text
上传视频 → FFmpeg 提取关键帧 → PySceneDetect 检测镜头
→ Whisper 识别语音 → OCR 识别文字 → 视觉模型分析
→ 生成分镜 JSON 和提示词 → 前端编辑与导出
\`\`\`

## 贡献方式

欢迎提交 Issue 和 Pull Request。建议先阅读 CONTRIBUTING.md。

## 许可证

本项目使用 MIT License。详情见 LICENSE。
