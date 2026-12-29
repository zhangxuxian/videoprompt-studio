# VideoPrompt Studio

> 将参考视频拆解为结构化分镜，并生成可复用的 AI 视频提示词。

VideoPrompt Studio 是一个面向创作者和开发者的本地视频分镜 MVP（当前版本 `v0.3.0`）。上传参考视频后，它会读取元数据、检测镜头边界、输出镜头级 JSON，并生成可复制的中文提示词。

下图是实际运行录屏：上传示例视频、自动识别 4 个镜头、优化并复制提示词、导出 JSON。

![实际操作演示](docs/demo.gif)

[观看 1280×800 演示视频](docs/demo.mp4) · [获取 8 秒示例视频](docs/sample-walk.mp4)（合成素材，4 个镜头）

## 功能

- 支持 MP4、MOV、WEBM、M4V 和 AVI，校验扩展名与文件头，默认上限 200 MB
- 使用 `ffprobe` 读取时长、分辨率和帧率，使用 PySceneDetect 检测镜头切换
- 输出包含时间范围、标题、描述和镜头中点时间的 JSON
- 生成并复制提示词，导出分镜 JSON
- 前后端可分开本地运行；后端不可用时前端自动进入演示模式

## 技术架构

```mermaid
flowchart LR
  UI[原生前端] -->|POST /api/analyze| API[FastAPI]
  API --> META[ffprobe 元数据]
  API --> SCENE[PySceneDetect 镜头检测]
  META --> OUT[结构化分镜与提示词]
  SCENE --> OUT
```

原生 HTML/CSS/JavaScript · FastAPI/Uvicorn · PySceneDetect/OpenCV · Nginx · Docker Compose · pytest

## 快速开始

### Docker Compose（推荐）

需要 Docker。端口仅绑定本机 `127.0.0.1`。Windows PowerShell 与 macOS/Linux 分别运行：

```powershell
./start.ps1
```

```bash
./start.sh
```

启动后访问 <http://localhost:5173>；API 文档在 <http://localhost:8000/docs>，健康检查在 <http://localhost:8000/health>。停止服务：`./start.ps1 -Down` 或 `./start.sh down`。

也可以直接执行 `docker compose up --build` 和 `docker compose down`。

### 本地开发

需要 Python 3.11+；建议安装 FFmpeg 以启用 `ffprobe` 元数据读取（缺少时自动降级）。

Debian/Ubuntu 还需安装 OpenCV 的系统库：`sudo apt-get install -y libgl1 libglib2.0-0`。

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1   # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

另开终端，在仓库根目录启动前端：

```bash
python -m http.server 5173 --bind 127.0.0.1
```

前端默认请求 `http://localhost:8000`；如 API 在其他地址，请在加载 `app.js` 前设置 `window.VIDEOPROMPT_API`。

## 配置

| 环境变量 | 默认值 | 说明 |
| --- | --- | --- |
| `VIDEO_PROMPT_MAX_UPLOAD_BYTES` | `209715200`（200 MB） | 上传文件的最大字节数；前端从 `/api/config` 读取并同步提示，超过时返回 `413` |
| `VIDEO_PROMPT_ALLOWED_ORIGINS` | `*` | 允许的前端来源，多个来源用英文逗号分隔；Docker Compose 默认只允许本地前端地址 |

## API

```bash
curl -X POST http://localhost:8000/api/analyze -F "file=@./sample.mp4"
```

成功响应包含 `status`、`filename`、`metadata`、`shots`、`prompt` 和 `analysis`。`shots[]` 提供 `index`、`start`、`end`、`time`、`title`、`description` 与 `evidence.keyframeTime`；该时间取镜头中点，仅作为时间标记，不是已经抽取的关键帧图片。`analysis.sceneDetection` 为 `pyscenedetect` 或 `fallback`。当 `ffprobe` 不可用但镜头检测成功时，`metadata.duration` 会由镜头边界推导。校验失败返回 `400`，超出大小返回 `413`，无法解码返回 `422`。完整字段见 <http://localhost:8000/docs>。

## 测试

安装开发依赖后，在 `backend` 目录运行：

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m ruff check .
```

测试覆盖扩展名与文件头校验、上传清理、`ffprobe` 超时与缺失降级、镜头检测、JSON 输出和提示词生成。GitHub Actions 在 Python 3.11 与 3.12 上运行 Ruff 和 pytest，并启动真实 Docker Compose 服务，上传示例视频验证 4 个镜头和 `ffprobe` 元数据。

## 项目结构（主要文件）

```text
video-prompt-studio/
├── app.js / index.html / styles.css    # 原生前端
├── backend/main.py                    # FastAPI 分析接口
├── backend/tests/test_main.py         # pytest
├── docs/demo.gif / demo.mp4           # 实际操作演示
├── docs/sample-walk.mp4               # 8 秒示例视频（4 个镜头）
├── .github/workflows/ci.yml           # GitHub Actions
├── docker-compose.yml, start.*        # 一键启动
└── backend/requirements*.txt
```

## 边界与后续

- 当前镜头描述由规则模板生成，并非真正的视觉语义理解，也不包含 OCR、Whisper 或关键帧图片。
- 后端不可用时展示的“演示模式”是固定的示例结果，不代表真实视频分析；导出的 JSON 会带 `source: "demo"`。
- AVI 可以上传和分析，但浏览器能否预览取决于具体编码与浏览器支持。
- 项目没有数据库、账号、异步任务队列或历史项目；上传文件会在分析结束后删除。
- 默认 CORS 为 `*`，只适合本地演示；生产部署应限制来源并增加鉴权、限流。
- 后续方向：可选视觉模型、关键帧缩略图、Whisper/OCR、异步任务、历史项目和对象存储。

## License

[MIT](LICENSE)
