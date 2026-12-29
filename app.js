const API_BASE = window.VIDEOPROMPT_API || 'http://localhost:8000';
const state = { file: null, shots: [], result: null, source: 'demo' };
const $ = (id) => document.getElementById(id);

function toast(message) {
  const el = $('toast');
  el.textContent = message;
  el.classList.add('show');
  setTimeout(() => el.classList.remove('show'), 2600);
}

function formatBytes(bytes) {
  if (!bytes) return '—';
  const units = ['B', 'KB', 'MB', 'GB'];
  const i = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  return `${(bytes / Math.pow(1024, i)).toFixed(i ? 1 : 0)} ${units[i]}`;
}

function formatTime(seconds) {
  const value = Number(seconds) || 0;
  const minutes = Math.floor(value / 60);
  const remaining = (value % 60).toFixed(2).padStart(5, '0');
  return `${String(minutes).padStart(2, '0')}:${remaining}`;
}

function buildDemoResult(file) {
  const name = file.name.replace(/\.[^/.]+$/, '');
  const shots = [
    { index: 1, start: 0, end: 3, title: '环境建立', description: '主体位于画面中央，暖色自然光，缓慢推进镜头', evidence: { keyframeTime: 1.5 } },
    { index: 2, start: 3, end: 7, title: '动作发展', description: '主体向右移动，低机位跟拍，背景出现浅景深', evidence: { keyframeTime: 5 } },
    { index: 3, start: 7, end: 11, title: '情绪停留', description: '镜头轻微环绕，面部高光清晰，氛围安静克制', evidence: { keyframeTime: 9 } },
    { index: 4, start: 11, end: 15, title: '收束镜头', description: '主体停下并看向镜头，慢慢拉远，保留环境声', evidence: { keyframeTime: 13 } },
  ].map((shot) => ({ ...shot, time: `${formatTime(shot.start)} — ${formatTime(shot.end)}` }));
  return {
    status: 'complete',
    filename: file.name,
    metadata: { size: file.size, duration: 15 },
    shots,
    prompt: `电影感短片，${shots.map((shot) => shot.description).join('。随后')}。整体采用自然写实风格，细腻光影，稳定运动，画面节奏舒缓，保留真实环境声音。`,
  };
}

function normalizeResult(result) {
  return {
    ...result,
    shots: (result.shots || []).map((shot, index) => ({
      ...shot,
      index: shot.index || index + 1,
      time: shot.time || `${formatTime(shot.start)} — ${formatTime(shot.end)}`,
      description: shot.description || shot.detail || '镜头内容待补充',
    })),
  };
}

function renderResult(file, result, source = 'demo') {
  state.file = file;
  state.result = normalizeResult(result);
  state.shots = state.result.shots;
  state.source = source;

  $('videoPreview').src = URL.createObjectURL(file);
  $('videoName').textContent = file.name;
  $('videoMeta').textContent = formatBytes(file.size);
  $('projectTitle').textContent = file.name.replace(/\.[^/.]+$/, '') || 'Untitled reference';
  $('promptText').textContent = state.result.prompt;
  $('shotCount').textContent = `${state.shots.length} 个镜头 · ${source === 'api' ? '真实检测' : '演示数据'}`;

  const duration = Number(state.result.metadata?.duration) || Math.max(...state.shots.map((shot) => shot.end || 0), 15);
  $('timelineTrack').innerHTML = state.shots.map((shot) => {
    const width = Math.max(((shot.end - shot.start) / duration) * 100, 5);
    return `<div class="timeline-segment" style="width:${width}%" title="${shot.time}"><span>${String(shot.index).padStart(2, '0')}</span></div>`;
  }).join('');

  $('shotList').innerHTML = state.shots.map((shot) => `
    <div class="shot-item">
      <div class="shot-index">${String(shot.index).padStart(2, '0')}</div>
      <div><b>${shot.title} <span style="color:#6f788b;font-weight:400">${shot.time}</span></b>
      <small>${shot.description}</small></div>
    </div>`).join('');

  $('analysisPanel').classList.remove('hidden');
  $('emptyState').classList.add('hidden');
  $('analysisPanel').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

async function analyzeWithApi(file) {
  const form = new FormData();
  form.append('file', file);
  const response = await fetch(`${API_BASE}/api/analyze`, { method: 'POST', body: form });
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

async function handleFile(file) {
  if (!file || !file.type.startsWith('video/')) {
    toast('请选择 MP4、MOV 或 WEBM 视频');
    return;
  }
  toast('正在检测镜头并生成分镜…');
  try {
    const result = await analyzeWithApi(file);
    renderResult(file, result, 'api');
    toast('分析完成，已生成真实镜头结果');
  } catch (error) {
    console.warn('API analysis unavailable, using demo fallback.', error);
    renderResult(file, buildDemoResult(file), 'demo');
    toast('后端未连接，已使用演示分析结果');
  }
}

$('chooseVideo').addEventListener('click', () => $('videoInput').click());
$('videoInput').addEventListener('change', (event) => handleFile(event.target.files[0]));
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
  await navigator.clipboard.writeText(state.result.prompt);
  toast('提示词已复制');
});
$('regenerate').addEventListener('click', () => {
  if (!state.result) return;
  state.result.prompt += ' 画面保持主体一致，避免额外人物和文字叠加。';
  $('promptText').textContent = state.result.prompt;
  toast('已生成新的提示词版本');
});
$('exportJson').addEventListener('click', () => {
  if (!state.result) return;
  const payload = { ...state.result, createdAt: new Date().toISOString() };
  const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = `${state.result.filename || 'video-prompt'}-storyboard.json`;
  link.click();
  URL.revokeObjectURL(link.href);
  toast('分镜 JSON 已导出');
});
$('newProject').addEventListener('click', () => {
  $('videoInput').value = '';
  $('analysisPanel').classList.add('hidden');
  $('emptyState').classList.remove('hidden');
  window.scrollTo({ top: 0, behavior: 'smooth' });
  toast('已创建新的分析');
});
document.querySelectorAll('.nav-item').forEach((button) => button.addEventListener('click', () => {
  document.querySelectorAll('.nav-item').forEach((item) => item.classList.remove('active'));
  button.classList.add('active');
  document.querySelectorAll('.view').forEach((view) => view.classList.remove('active-view'));
  $(`${button.dataset.view}View`).classList.add('active-view');
}));
