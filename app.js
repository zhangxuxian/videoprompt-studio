const API_BASE = (window.VIDEOPROMPT_API || 'http://localhost:8000').replace(/\/+$/, '');
const state = { result: null, objectUrl: null };
const $ = (id) => document.getElementById(id);
let activeRequest = 0;
let toastTimer;
let maxUploadBytes = 200 * 1024 * 1024;
let visionEnabled = false;

function toast(message, duration = 2600) {
  const el = $('toast');
  el.textContent = message;
  el.classList.add('show');
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => el.classList.remove('show'), duration);
}

function formatBytes(bytes) {
  if (!bytes) return '未知大小';
  const units = ['B', 'KB', 'MB', 'GB'];
  const index = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  return `${(bytes / 1024 ** index).toFixed(index ? 1 : 0)} ${units[index]}`;
}

function formatUploadLimit(bytes) {
  const megabytes = bytes / (1024 * 1024);
  return `${Number.isInteger(megabytes) ? megabytes : megabytes.toFixed(1)} MB`;
}

async function loadServerConfig() {
  try {
    const response = await fetch(`${API_BASE}/api/config`);
    if (!response.ok) return;
    const config = await response.json();
    if (Number.isFinite(config.maxUploadBytes) && config.maxUploadBytes > 0) {
      maxUploadBytes = config.maxUploadBytes;
      $('uploadLimit').textContent = `最大 ${formatUploadLimit(maxUploadBytes)}`;
    }
    if (typeof config.visionEnabled === 'boolean') {
      visionEnabled = config.visionEnabled;
      $('privacyLabel').textContent = config.visionEnabled
        ? '已启用视觉模型 · 将发送关键帧'
        : '默认本机处理 · 视觉分析可选';
    }
  } catch (_) { /* keep the default limit when the API is offline */ }
}

function formatTime(seconds) {
  const value = Number(seconds) || 0;
  const minutes = Math.floor(value / 60);
  const remaining = (value % 60).toFixed(2).padStart(5, '0');
  return `${String(minutes).padStart(2, '0')}:${remaining}`;
}

function escapeHtml(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;');
}

class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

function buildDemoResult(file) {
  const shots = [
    { index: 1, start: 0, end: 3, title: '建立镜头', description: '主体位于环境中央，暖色自然光从侧面进入画面', evidence: { keyframeTime: 1.5 } },
    { index: 2, start: 3, end: 7, title: '动作展开', description: '镜头缓慢向前推进，主体开始移动并与环境产生联系', evidence: { keyframeTime: 5 } },
    { index: 3, start: 7, end: 11, title: '细节停留', description: '镜头轻微跟随，光线强调主体表面的材质细节', evidence: { keyframeTime: 9 } },
    { index: 4, start: 11, end: 15, title: '收束镜头', description: '动作自然停下，镜头拉远保留完整的空间关系', evidence: { keyframeTime: 13 } },
  ].map((shot) => ({ ...shot, time: `${formatTime(shot.start)} — ${formatTime(shot.end)}` }));
  return {
    status: 'demo',
    source: 'demo',
    analysis: { sceneDetection: 'demo', descriptionSource: 'demo' },
    filename: file.name,
    metadata: { size: file.size, duration: 15 },
    shots,
    prompt: `视频分镜提示词：${shots.map((shot) => shot.description).join('；')}。保持主体造型、场景、光线与画面风格在各镜头间一致，镜头顺序与节奏自然连贯。`,
  };
}

function normalizeResult(result) {
  return {
    ...result,
    prompt: typeof result.prompt === 'string' ? result.prompt : '',
    shots: (result.shots || []).map((shot, index) => ({
      ...shot,
      index: shot.index || index + 1,
      time: shot.time || `${formatTime(shot.start)} — ${formatTime(shot.end)}`,
      description: shot.description || shot.detail || '镜头内容待补充',
    })),
  };
}

function renderResult(file, result, source = 'demo') {
  state.result = normalizeResult(result);
  state.result.source = source;

  if (state.objectUrl) URL.revokeObjectURL(state.objectUrl);
  state.objectUrl = URL.createObjectURL(file);
  $('videoPreview').src = state.objectUrl;
  $('videoName').textContent = file.name;
  $('videoMeta').textContent = formatBytes(file.size);
  $('projectTitle').textContent = file.name.replace(/\.[^/.]+$/, '') || 'Untitled reference';
  $('promptText').textContent = state.result.prompt;
  const analysis = state.result.analysis || {};
  let analysisLabel = '演示模式';
  if (source === 'api') {
    if (analysis.descriptionSource === 'vision') analysisLabel = 'AI 视觉描述';
    else if (analysis.descriptionSource === 'mixed') analysisLabel = '部分视觉描述';
    else analysisLabel = '规则模板';
    if (analysis.sceneDetection === 'fallback') analysisLabel += ' · 单镜头回退';
  }
  $('shotCount').textContent = `${state.result.shots.length} 个镜头 · ${analysisLabel}`;
  let notice = '';
  let noticeColor = '#ffbd89';
  const coverage = analysis.coverage || {};
  const frames = Number(coverage.sampledFrames) || 0;
  if (source === 'demo') {
    notice = '演示模式为固定的示例结果，不代表当前上传视频的内容。';
  } else if (analysis.descriptionSource === 'vision') {
    notice = `视觉模型覆盖全片 ${coverage.sampledShots ?? state.result.shots.length}/${coverage.totalShots ?? state.result.shots.length} 个镜头${frames ? `，抽样 ${frames} 帧` : ''}（不含音频）。`;
    noticeColor = '#8fdecb';
  } else if (analysis.descriptionSource === 'mixed') {
    const analyzed = coverage.sampledShots ?? 0;
    const total = coverage.totalShots ?? state.result.shots.length;
    notice = `视觉模型覆盖 ${analyzed}/${total} 个镜头${frames ? `，抽样 ${frames} 帧` : ''}，其余回退规则模板。`;
  } else if (analysis.descriptionSource !== 'vision') {
    notice = analysis.visionStatus === 'error'
      ? '视觉模型调用失败，当前回退为规则模板；请检查后端日志和视觉模型配置。'
      : '当前未启用视觉模型，镜头描述来自规则模板，与画面内容无关；请配置视觉模型后重新分析。';
  }
  $('analysisNotice').textContent = notice;
  $('analysisNotice').style.color = noticeColor;
  $('analysisNotice').classList.toggle('hidden', !notice);

  const lastShotEnd = Math.max(0, ...state.result.shots.map((shot) => Number(shot.end) || 0));
  const duration = Number(state.result.metadata?.duration) || lastShotEnd || 15;
  $('timelineTrack').innerHTML = state.result.shots.map((shot) => {
    const start = Number(shot.start) || 0;
    const end = Number(shot.end) || 0;
    const width = Math.min(Math.max(((end - start) / duration) * 100, 5), 100);
    return `<div class="timeline-segment" style="width:${width}%" title="${escapeHtml(shot.time)}"><span>${escapeHtml(String(shot.index).padStart(2, '0'))}</span></div>`;
  }).join('');

  $('shotList').innerHTML = state.result.shots.map((shot) => `
    <div class="shot-item">
      <div class="shot-index">${escapeHtml(String(shot.index).padStart(2, '0'))}</div>
      <div><b>${escapeHtml(shot.title)} <span class="shot-time">${escapeHtml(shot.time)}</span></b>
      <small>${escapeHtml(shot.description)}</small></div>
    </div>`).join('');

  $('analysisPanel').classList.remove('hidden');
  $('emptyState').classList.add('hidden');
  $('analysisPanel').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function clearResultView() {
  if (state.objectUrl) URL.revokeObjectURL(state.objectUrl);
  state.result = null;
  state.objectUrl = null;
  $('videoPreview').pause();
  $('videoPreview').removeAttribute('src');
  $('videoPreview').load();
  $('videoName').textContent = '未选择文件';
  $('videoMeta').textContent = '未知大小';
  $('projectTitle').textContent = 'Untitled reference';
  $('promptText').textContent = '';
  $('shotCount').textContent = '0 个镜头';
  $('timelineTrack').innerHTML = '';
  $('shotList').innerHTML = '';
  $('analysisNotice').textContent = '';
  $('analysisNotice').classList.add('hidden');
  $('analysisPanel').classList.add('hidden');
  $('emptyState').classList.remove('hidden');
}

function activateView(viewName) {
  document.querySelectorAll('.nav-item').forEach((item) => {
    const active = item.dataset.view === viewName;
    item.classList.toggle('active', active);
    if (active) item.setAttribute('aria-current', 'page');
    else item.removeAttribute('aria-current');
  });
  document.querySelectorAll('.view').forEach((view) => {
    const active = view.id === `${viewName}View`;
    view.classList.toggle('active-view', active);
    view.setAttribute('aria-hidden', String(!active));
  });
}

async function analyzeWithApi(file) {
  const form = new FormData();
  form.append('file', file);
  const response = await fetch(`${API_BASE}/api/analyze`, { method: 'POST', body: form });
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = await response.json();
      if (typeof body?.detail === 'string' && body.detail.trim()) detail = body.detail;
    } catch (_) { /* keep status */ }
    throw new ApiError(detail, response.status);
  }
  let payload;
  try {
    payload = await response.json();
  } catch (_) {
    throw new ApiError('分析服务返回了无效响应', 502);
  }
  if (!payload || !Array.isArray(payload.shots)) {
    throw new ApiError('分析服务返回了无效响应', 502);
  }
  return payload;
}

function isSupportedVideo(file) {
  const allowed = ['.mp4', '.mov', '.webm', '.m4v', '.avi'];
  return file && allowed.includes(file.name.slice(file.name.lastIndexOf('.')).toLowerCase());
}

async function handleFile(file) {
  if (!isSupportedVideo(file)) {
    toast('请选择 MP4、MOV、WEBM、M4V 或 AVI 视频');
    return;
  }
  if (file.size > maxUploadBytes) {
    toast(`视频不能超过 ${formatUploadLimit(maxUploadBytes)}`);
    return;
  }
  const requestId = ++activeRequest;
  clearResultView();
  toast(
    visionEnabled ? '正在抽取关键帧并请求视觉模型，可能需要几十秒…' : '正在检测镜头并生成分镜…',
    120000,
  );
  try {
    const result = await analyzeWithApi(file);
    if (requestId !== activeRequest) return;
    renderResult(file, result, 'api');
    toast('分析完成，已生成结构化分镜');
  } catch (error) {
    if (requestId !== activeRequest) return;
    console.warn('API analysis failed.', error);
    if (error instanceof ApiError && error.status < 500) {
      toast(`分析失败：${error.message}`);
      return;
    }
    renderResult(file, buildDemoResult(file), 'demo');
    toast(error instanceof ApiError ? '分析服务异常，已切换到演示模式' : '后端未连接，已切换到演示模式');
  }
}

$('chooseVideo').addEventListener('click', () => $('videoInput').click());
$('videoInput').addEventListener('change', (event) => {
  const file = event.target.files[0];
  event.target.value = '';
  handleFile(file);
});
['dragenter', 'dragover'].forEach((type) => $('dropzone').addEventListener(type, (event) => {
  event.preventDefault();
  $('dropzone').classList.add('dragging');
}));
['dragleave', 'drop'].forEach((type) => $('dropzone').addEventListener(type, (event) => {
  event.preventDefault();
  $('dropzone').classList.remove('dragging');
}));
$('dropzone').addEventListener('drop', (event) => handleFile(event.dataTransfer.files[0]));
$('copyPrompt').addEventListener('click', async () => {
  if (!state.result) return;
  try {
    await navigator.clipboard.writeText(state.result.prompt);
    toast('提示词已复制');
  } catch (_) {
    toast('复制失败，请手动选择文本');
  }
});
$('regenerate').addEventListener('click', () => {
  if (!state.result) return;
  const refinement = ' 保持主体一致，避免不必要的场景跳切。';
  if (state.result.prompt.includes(refinement.trim())) {
    toast('当前提示词已包含这项优化');
    return;
  }
  state.result.prompt += refinement;
  $('promptText').textContent = state.result.prompt;
  toast('已生成新的提示词版本');
});
$('exportJson').addEventListener('click', () => {
  if (!state.result) return;
  const payload = { ...state.result, createdAt: new Date().toISOString() };
  const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
  const link = document.createElement('a');
  const objectUrl = URL.createObjectURL(blob);
  const safeName = String(state.result.filename || 'video-prompt')
    .replace(/\.[^/.]+$/, '')
    .replace(/[<>:"/\\|?*\u0000-\u001f]/g, '_') || 'video-prompt';
  link.href = objectUrl;
  link.download = `${safeName}-storyboard.json`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 0);
  toast('分镜 JSON 已导出');
});
$('newProject').addEventListener('click', () => {
  activeRequest += 1;
  clearResultView();
  $('videoInput').value = '';
  activateView('workspace');
  window.scrollTo({ top: 0, behavior: 'smooth' });
  $('chooseVideo').focus({ preventScroll: true });
  toast('已创建新的分析项目');
});
$('videoPreview').addEventListener('error', () => {
  if (state.result) toast('当前浏览器无法预览该格式，分镜结果仍可查看');
});
window.addEventListener('keydown', (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'o') {
    event.preventDefault();
    $('videoInput').click();
  }
});
document.querySelectorAll('.nav-item').forEach((button) => button.addEventListener('click', () => {
  activateView(button.dataset.view);
}));
activateView('workspace');
loadServerConfig();
