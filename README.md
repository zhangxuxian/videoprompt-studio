# VideoPrompt Studio

> 将参考视频拆解为结构化分镜，并生成可复用的 AI 视频提示词。

VideoPrompt Studio 是一个面向创作者和开发者的本地视频分镜 MVP（当前版本 `v0.5.0`）。上传参考视频后，它会读取元数据、检测镜头边界；配置视觉模型后，会按镜头时长抽取多帧覆盖全片时间轴，再按画面内容生成分镜和提示词，未配置时明确回退到规则模板。

下图是实际运行录屏：上传示例视频、自动识别 4 个镜头、AI 描述画面、优化并复制提示词、导出 JSON。

![实际操作演示](docs/demo.gif)

[观看 1280×800 演示视频](docs/demo.mp4) · [获取 8 秒示例视频](docs/sample-walk.mp4)（合成素材，4 个镜头）

## 样例

实际运行截图：**34 秒视频、21 个镜头、全片抽样 39 帧**，每个镜头都由视觉模型生成了对应的画面描述。

[![全片 21 个镜头的视觉分析截图](docs/examples/full-timeline-21-shots.png)](docs/examples/full-timeline-21-shots.png)

[查看原图](docs/examples/full-timeline-21-shots.png)

## 功能

- 支持 MP4、MOV、WEBM、M4V 和 AVI，校验扩展名与文件头，默认上限 200 MB
- 使用 `ffprobe` 读取时长、分辨率和帧率，使用 PySceneDetect 检测镜头切换
- 输出包含时间范围、标题、描述和镜头中点时间的 JSON
- 可选接入 OpenAI Responses API 兼容的视觉模型，按镜头时长抽取 1–12 帧并覆盖全片时间轴，生成画面描述、关键词和光线信息
- 生成并复制提示词，导出分镜 JSON
- 前后端可分开本地运行；后端不可用时前端自动进入演示模式

## 技术架构

```mermaid
flowchart LR
  UI[原生前端] -->|POST /api/analyze| API[FastAPI]
  API --> META[ffprobe 元数据]
  API --> SCENE[PySceneDetect 镜头检测]
  SCENE --> FRAMES[代表帧]
  FRAMES --> VISION[可选视觉模型]
  VISION --> OUT[结构化分镜与提示词]
  META --> OUT
```

原生 HTML/CSS/JavaScript · FastAPI/Uvicorn · PySceneDetect/OpenCV · OpenAI Responses API 兼容视觉模型（可选） · Docker Compose · pytest

## 快速开始

### 获取代码

```bash
git clone https://github.com/zhangxuxian/videoprompt-studio.git
cd video-prompt-studio
```

下面的命令都在仓库根目录开始执行。

### Docker Compose（推荐）

需要已安装并启动 Docker（Windows/macOS 用 Docker Desktop，Linux 用 Docker Engine 和 Compose 插件）。不配置视觉模型也可以直接启动；如需 AI 视觉描述，先在仓库根目录创建 `.env`：

```powershell
Copy-Item .env.example .env
```

```bash
cp .env.example .env
```

打开 `.env` 填入 `VIDEO_PROMPT_VISION_API_KEY` 等配置（见下方“配置”）。端口仅绑定本机 `127.0.0.1`。Windows PowerShell 与 macOS/Linux 分别运行：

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

在仓库根目录复制 `.env.example` 为 `.env`，填写视觉模型 API key 即可启用（后端通过 `python-dotenv` 自动读取，Docker Compose 也会使用根目录 `.env`）。未配置 key 时仍可运行，但只输出规则模板，界面会提示描述与画面无关。

| 环境变量 | 默认值 | 说明 |
| --- | --- | --- |
| `VIDEO_PROMPT_MAX_UPLOAD_BYTES` | `209715200`（200 MB） | 上传文件的最大字节数；前端从 `/api/config` 读取并同步提示，超过时返回 `413` |
| `VIDEO_PROMPT_ALLOWED_ORIGINS` | `*` | 允许的前端来源，多个来源用英文逗号分隔；Docker Compose 默认只允许本地前端地址 |
| `VIDEO_PROMPT_VISION_API_KEY` | 未设置 | 视觉模型 API key；不设置则仅使用规则模板，不会发起外部请求 |
| `VIDEO_PROMPT_VISION_BASE_URL` | `https://api.openai.com/v1` | 兼容 OpenAI Responses API 的服务地址，例如 API易为 `https://api.apiyi.com/v1` |
| `VIDEO_PROMPT_VISION_MODEL` | `gpt-5.4-mini` | 支持图像输入的模型名称；API易还可用 `gpt-6.3-astra` 或 `gpt-5.4` |
| `VIDEO_PROMPT_VISION_REASONING` | 空 | 可选推理强度，如 `low`；仅对支持的模型发送 |
| `VIDEO_PROMPT_VISION_TIMEOUT_SECONDS` | `120` | 单次视觉模型请求超时秒数 |
| `VIDEO_PROMPT_VISION_MAX_FRAMES` | `96` | 全片目标抽帧预算；优先保证每个镜头至少 1 帧，镜头数超过预算时不会跳过镜头 |

启用视觉模型后，会按镜头时长在 8%–92% 的时间范围内均匀抽样 1–12 张压缩 JPEG 关键帧；默认全片预算 96 帧。关键帧会发送到 `VIDEO_PROMPT_VISION_BASE_URL` 指向的服务；完整视频不会上传，但关键帧仍可能包含敏感信息。

## API

```bash
curl -X POST http://localhost:8000/api/analyze -F "file=@./sample.mp4"
```

成功响应包含 `status`、`filename`、`metadata`、`shots`、`prompt` 和 `analysis`。`shots[]` 提供 `index`、`start`、`end`、`time`、`title`、`description` 与 `evidence.keyframeTime`；该时间取镜头中点，仅作为时间标记。视觉模型成功时 `shots[]` 还会包含 `keywords`、`camera`、`lighting`。

`analysis.sceneDetection` 为 `pyscenedetect` 或 `fallback`；`analysis.descriptionSource` 为 `vision`、`mixed` 或 `template`；`analysis.visionStatus` 为 `disabled`、`ok`、`partial` 或 `error`，成功时附带 `visionModel`。`analysis.coverage` 报告抽帧数和已覆盖镜头数。当 `ffprobe` 不可用但镜头检测成功时，`metadata.duration` 会由镜头边界推导。校验失败返回 `400`，超出大小返回 `413`，无法解码返回 `422`。完整字段见 <http://localhost:8000/docs>。

## 测试

安装开发依赖后，在 `backend` 目录运行：

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m ruff check .
```

测试覆盖扩展名与文件头校验、上传清理、`ffprobe` 超时与缺失降级、镜头检测、视觉模型配置与响应解析、全片抽帧预算、结果合并、JSON 输出和提示词生成。GitHub Actions 在 Python 3.11 与 3.12 上运行 Ruff 和 pytest，并启动真实 Docker Compose 服务，上传示例视频验证 4 个镜头和 `ffprobe` 元数据。

## 项目结构（主要文件）

```text
video-prompt-studio/
├── app.js / index.html / styles.css    # 原生前端
├── backend/main.py                    # FastAPI 分析接口
├── backend/vision.py                  # 关键帧抽样与视觉模型调用
├── backend/tests/                     # pytest
├── .env.example                       # 视觉模型配置示例
├── docs/demo.gif / demo.mp4           # 实际操作演示
├── docs/sample-walk.mp4               # 8 秒示例视频（4 个镜头）
├── docs/examples/                      # 实际运行样例截图
├── .github/workflows/ci.yml           # GitHub Actions
├── docker-compose.yml, start.*        # 一键启动
└── backend/requirements*.txt
```

## 边界与后续

- 未配置视觉模型或模型调用失败时，镜头描述回退为规则模板，界面会明确提示；此时描述与画面内容无关。
- 视觉分析覆盖全片的每个镜头，按镜头时长抽样 1–12 帧，但不是逐帧理解；快速动作或短暂细节仍可能漏检。当前版本不分析音频/对白。第三方模型调用会产生延迟和费用。
- 后端不可用时展示的“演示模式”是固定的示例结果，不代表真实视频分析；导出的 JSON 会带 `source: "demo"`。
- AVI 可以上传和分析，但浏览器能否预览取决于具体编码与浏览器支持。
- 项目没有数据库、账号、异步任务队列或历史项目；上传文件会在分析结束后删除。
- 默认 CORS 为 `*`，只适合本地演示；生产部署应限制来源并增加鉴权、限流。
- 后续方向：更细的多帧时序理解、关键帧缩略图、Whisper/OCR、异步任务、历史项目和对象存储。

## License

[MIT](LICENSE)
