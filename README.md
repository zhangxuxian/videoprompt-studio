# VideoPrompt Studio

> 将参考视频拆解为结构化分镜，并生成可继续编辑的 AI 视频提示词。

VideoPrompt Studio 是一个面向创作者和开发者的开源 MVP。上传一段参考视频后，应用会读取视频元数据、检测镜头边界、输出镜头级 JSON，并生成一段可复制的中文提示词。项目优先保证本地运行、可解释输出和清晰的扩展边界。

![VideoPrompt Studio demo](docs/demo.svg)

## 项目亮点

- 支持 MP4、MOV、WEBM、M4V 和 AVI 上传
- 使用 `ffprobe` 读取时长、分辨率和帧率
- 使用 PySceneDetect 检测镜头切换，缺少依赖时自动回退到单镜头结果
- 输出稳定的镜头 JSON，包含时间范围、标题、描述和关键帧时间
- 生成并复制提示词，导出可复用的结构化分镜 JSON
- 前端与 FastAPI API 分离，后端不可用时仍可使用演示模式
- Docker Compose 一键启动，适合本地展示和简历项目演示

## 当前版本

`v0.3.0` 是一个可演示的 MVP。当前镜头描述使用规则化模板生成，不会声称已经完成完整的视觉语义理解。Whisper、OCR 和多模态模型接入属于后续扩展方向。

## 技术架构

```mermaid
flowchart LR
  A[浏览器前端] -->|POST /api/analyze| B[FastAPI]
  B --> C[ffprobe 元数据]
  B --> D[PySceneDetect 镜头检测]
  C --> E[结构化分镜 JSON]
  D --> E
  E --> F[提示词生成]
```

- 前端：原生 HTML、CSS、JavaScript
- API：FastAPI、Uvicorn、Python 3.11+
- 视频处理：ffprobe、PySceneDetect、OpenCV
- 测试：pytest、FastAPI TestClient
- 部署：Docker Compose、Nginx

## 快速开始

### 方式一：Docker Compose 一键启动

需要 Docker Desktop。执行：

```bash
docker compose up --build
```

然后打开：<http://localhost:5173>。FastAPI 交互文档位于 <http://localhost:8000/docs>。

API 健康检查地址：<http://localhost:8000/health>

停止服务：

```bash
docker compose down
```

Windows PowerShell 也可以直接运行：

```powershell
./start.ps1
```

macOS / Linux 运行：

```bash
./start.sh
```

关闭服务可执行 `./start.ps1 -Down`（Windows）或 `./start.sh down`（macOS / Linux）。

### 方式二：本地开发

需要 Python 3.11+。前端是原生静态文件，无需安装 Node.js。视频分析建议安装 FFmpeg，并确保 `ffprobe` 在 PATH 中。

启动后端：

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

macOS / Linux 请将激活命令替换为 `source .venv/bin/activate`。

另开一个终端，在仓库根目录启动前端：

```powershell
python -m http.server 5173
```

访问 <http://localhost:5173>。前端默认请求 `http://localhost:8000`；如果 API 部署在其他地址，请在加载 `app.js` 前设置 `window.VIDEOPROMPT_API`。

## 配置项

| 环境变量 | 默认值 | 说明 |
| --- | --- | --- |
| `VIDEO_PROMPT_MAX_UPLOAD_BYTES` | `209715200`（200 MB） | 单个上传文件的最大字节数，超过时返回 `413` |
| `VIDEO_PROMPT_ALLOWED_ORIGINS` | `*` | 允许的前端来源，多个来源用英文逗号分隔；Docker Compose 已限制为本地前端地址 |

## API 示例

```bash
curl -X POST http://localhost:8000/api/analyze \
  -F "file=@./sample.mp4"
```

成功响应的核心结构如下：

```json
{
  "status": "complete",
  "filename": "sample.mp4",
  "metadata": {
    "duration": 15.2,
    "width": 1920,
    "height": 1080,
    "frameRate": "30/1",
    "size": 2457600
  },
  "shots": [
    {
      "index": 1,
      "start": 0.0,
      "end": 4.8,
      "time": "00.00 — 04.80",
      "title": "建立镜头",
      "description": "用环境或主体建立空间关系，确定构图、光线和画面基调",
      "evidence": {"keyframeTime": 2.4}
    }
  ],
  "prompt": "电影感分镜：...",
  "analysis": {"sceneDetection": "pyscenedetect"}
}
```

`analysis.sceneDetection` 为 `pyscenedetect` 或 `fallback`。当系统未安装 `ffprobe` 但镜头检测成功时，`metadata.duration` 会从检测到的镜头边界推导。

## 测试

安装开发依赖后，在 `backend` 目录运行：

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m ruff check .
```

测试覆盖健康检查、文件格式校验、上传大小限制、分析失败后的临时文件清理、`ffprobe` 超时降级、场景时长回退、单镜头标记和提示词生成。GitHub Actions 会在 Python 3.11 和 3.12 上执行 Ruff 与 pytest。

## 项目结构

```text
video-prompt-studio/
├── index.html
├── styles.css
├── app.js
├── backend/
│   ├── main.py
│   ├── requirements.txt
│   ├── requirements-dev.txt
│   ├── Dockerfile
│   └── tests/test_main.py
├── docs/demo.svg
├── docker-compose.yml
├── Dockerfile.frontend
├── nginx.conf
├── start.ps1
├── start.sh
├── .github/workflows/ci.yml
├── CONTRIBUTING.md
├── SECURITY.md
├── LICENSE
└── README.md
```

## 设计取舍与限制

- 当前版本不保存用户视频，API 分析完成后会删除临时上传文件。
- 没有账号、数据库和异步任务队列，适合本地演示和单机使用。
- 镜头描述是模板化结果，不能替代多模态视觉模型的内容理解。
- 生产环境应把 CORS 限制为明确的前端域名，并在反向代理层增加鉴权和速率限制。

## 后续路线

- 接入可选的视觉模型，对主体、动作、构图和光线进行语义分析
- 生成关键帧缩略图，并把每个描述关联到证据帧
- 增加 Whisper 字幕和 OCR 文本层
- 增加异步任务、历史项目和可选对象存储

## 简历描述

> 基于原生 JavaScript、FastAPI 和 PySceneDetect 开发视频分镜分析工具，完成视频上传、ffprobe 元数据提取、镜头切分、结构化 JSON 输出、提示词生成、前后端联调、Docker Compose 部署和 pytest 自动化测试。

## License

[MIT](LICENSE)
