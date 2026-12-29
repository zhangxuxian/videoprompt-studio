# VideoPrompt Studio

> 从参考视频反推镜头结构与可复用提示词的开源工具。

VideoPrompt Studio 面向需要分析参考视频、整理镜头语言和编写 AI 视频提示词的创作者。它会把视频拆解成镜头级信息，帮助用户理解主体、动作、场景、构图、光线和运镜，并生成可继续编辑的提示词。

## 当前状态

项目现在是一个可运行的 v0.2.0 MVP。

已经完成：

- 本地视频上传和预览
- 拖拽上传
- FastAPI 上传接口
- ffprobe 视频元数据读取
- PySceneDetect 镜头切换检测
- 镜头时间线和结构化分镜展示
- 提示词复制
- 分镜 JSON 导出
- 后端不可用时自动回退到演示分析

正在开发：

- Whisper 语音识别
- PaddleOCR 字幕识别
- 视觉模型镜头分析
- 关键帧文件生成和证据预览
- PostgreSQL 结果持久化
- Redis 和 Celery 异步任务

## 项目结构

~~~text
video-prompt-studio/
├── index.html
├── styles.css
├── app.js
├── backend/
│   ├── main.py
│   └── requirements.txt
├── LICENSE
├── CONTRIBUTING.md
├── SECURITY.md
└── README.md
~~~

## 本地运行

### 运行前端原型

~~~powershell
python -m http.server 5173
~~~

打开 <http://localhost:5173>。

### 运行后端

~~~powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
~~~

健康检查地址是 <http://localhost:8000/health>。

前端会优先请求 localhost:8000/api/analyze。如果后端未启动，上传仍可使用演示数据完成界面体验。

## 分析流程

~~~text
上传视频
  ↓
保存临时文件
  ↓
ffprobe 读取时长和尺寸
  ↓
PySceneDetect 检测镜头切换
  ↓
生成镜头级 JSON 和基础提示词
  ↓
前端展示、编辑和导出
~~~

## 许可证

本项目使用 MIT License，详情见 [LICENSE](LICENSE)。

