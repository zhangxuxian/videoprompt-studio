const API_BASE = (window.VIDEOPROMPT_API || 'http://localhost:8000').replace(/\/+$/, '');
const state = { result: null, objectUrl: null, lastFile: null, activeTemplate: '' };
const $ = (id) => document.getElementById(id);
let activeRequest = 0;
let toastTimer;
let progressTimer;
let maxUploadBytes = 200 * 1024 * 1024;
let visionEnabled = false;
let serviceOnline = false;
const HISTORY_KEY = 'videoprompt-studio-history-v1';

function toast(message, duration = 2800) {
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
function formatTime(seconds) {
  const value = Number(seconds) || 0;
  const minutes = Math.floor(value / 60);
  const remaining = (value % 60).toFixed(2).padStart(5, '0');
  return `${String(minutes).padStart(2, '0')}:${remaining}`;
}
function escapeHtml(value) {
  return String(value ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll("'", '&#039;');
}
function isImage(file) {
  return Boolean(file && (file.type.startsWith('image/') || /\.(jpe?g|png|webp)$/i.test(file.name)));
}
function isSupportedMedia(file) {
  return Boolean(file && (isImage(file) || /\.(mp4|mov|webm|m4v|avi)$/i.test(file.name)));
}
function setProgress(percent, title, subtitle) {
  $('progressCard').classList.remove('hidden');
  $('progressBar').style.width = `${percent}%`;
  $('progressPercent').textContent = `${Math.round(percent)}%`;
  $('progressTitle').textContent = title;
  $('progressSubtitle').textContent = subtitle;
}
function startProgress(mediaType) {
  let value = 8;
  setProgress(value, '正在分析素材', mediaType === 'image' ? '正在读取画面并提取视觉要素…' : '正在检测镜头边界并抽取关键帧…');
  window.clearInterval(progressTimer);
  progressTimer = window.setInterval(() => {
    value = Math.min(value + (value < 55 ? 9 : 3), 88);
    setProgress(value, '正在分析素材', value < 45 ? '正在识别主体与场景…' : value < 75 ? '正在整理镜头和光线变化…' : '正在生成可执行提示词…');
  }, 650);
}
function stopProgress(success = true) {
  window.clearInterval(progressTimer);
  if (success) setProgress(100, '分析完成', '结果已经准备好，可以复制或下载。');
  window.setTimeout(() => $('progressCard').classList.add('hidden'), success ? 700 : 1200);
}
function setServiceUi(online) {
  serviceOnline = online;
  $('serviceStatusText').textContent = online ? '服务运行正常' : '后端未连接 · 演示模式';
  $('serviceStatus').classList.toggle('offline', !online);
  $('privacyText').textContent = online
    ? (visionEnabled ? '已启用视觉模型 · 将发送关键帧' : '默认本机处理 · 视觉分析可选')
    : '离线演示模式 · 不代表上传内容';
}
async function loadServerConfig() {
  try {
    const response = await fetch(`${API_BASE}/api/config`);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const config = await response.json();
    if (Number.isFinite(config.maxUploadBytes) && config.maxUploadBytes > 0) {
      maxUploadBytes = config.maxUploadBytes;
      $('uploadLimit').textContent = `最大 ${formatUploadLimit(maxUploadBytes)}`;
    }
    visionEnabled = Boolean(config.visionEnabled);
    setServiceUi(true);
  } catch (_) {
    visionEnabled = false;
    setServiceUi(false);
  }
}
class ApiError extends Error {
  constructor(message, status) { super(message); this.name = 'ApiError'; this.status = status; }
}
function buildDemoResult(file, mediaType = 'video') {
  const shots = mediaType === 'image' ? [{ index: 1, start: 0, end: 0, title: '暖光中的主体构图', description: '主体位于画面中心偏右，背景保持克制的层次关系，暖色侧光勾勒出轮廓与材质细节。', keywords: ['主体', '暖色侧光', '浅景深'], camera: '静态中景', lighting: '暖色侧光，柔和阴影', evidence: { keyframeTime: 0 } }] : [
    { index: 1, start: 0, end: 3, title: '建立环境与主体关系', description: '主体位于画面中央，暖色自然光从侧面进入，背景保留清晰的空间层次。', keywords: ['主体', '环境', '暖色自然光'], camera: '固定中景', lighting: '暖色自然光', evidence: { keyframeTime: 1.5 } },
    { index: 2, start: 3, end: 7, title: '主体动作逐渐展开', description: '镜头缓慢向前推进，主体开始移动并与周围环境产生联系，画面节奏保持平稳。', keywords: ['动作', '推进', '环境关系'], camera: '缓慢推进', lighting: '柔和暖光', evidence: { keyframeTime: 5 } },
    { index: 3, start: 7, end: 11, title: '材质细节短暂停留', description: '镜头轻微跟随，光线强调主体表面的材质细节，背景自然虚化。', keywords: ['细节', '材质', '浅景深'], camera: '轻微跟随', lighting: '局部高光', evidence: { keyframeTime: 9 } },
    { index: 4, start: 11, end: 15, title: '动作收束并拉远', description: '动作自然停下，镜头向后拉远，重新保留主体与环境的完整空间关系。', keywords: ['收束', '拉远', '空间'], camera: '缓慢拉远', lighting: '自然过渡', evidence: { keyframeTime: 13 } },
  ].map((shot) => ({ ...shot, time: `${formatTime(shot.start)} — ${formatTime(shot.end)}` }));
  const structured = mediaType === 'image'
    ? { subject: '画面主体与外观', scene: '简洁环境与空间层次', action: '保持自然静止状态', camera: '静态中景，主体居中偏右', lighting: '暖色侧光，柔和阴影', style: '电影感写实，浅景深', negativePrompt: '低清晰度、过曝、畸形、杂乱背景' }
    : { subject: '画面主体与外观', scene: '具有层次的自然环境', action: '动作从展开到自然收束', camera: '推进、跟随与拉远组合', lighting: '暖色自然光与局部高光', style: '电影感写实，稳定节奏', negativePrompt: '低清晰度、抖动、主体变形、突然跳切' };
  const prompt = mediaType === 'image'
    ? '电影感写实画面，主体位于画面中心偏右，暖色侧光勾勒轮廓与材质细节，背景保持克制的空间层次，浅景深，柔和阴影，稳定构图，高质量细节。'
    : `电影感写实短视频，${shots.map((shot) => shot.description).join('；')}。保持主体外观、场景关系、光线色彩与画面风格在各镜头间一致，镜头运动自然连贯，节奏稳定。`;
  return { status: 'demo', source: 'demo', mediaType, filename: file?.name || `sample-reference.${mediaType === 'image' ? 'png' : 'mp4'}`, metadata: { size: file?.size || 0, duration: mediaType === 'image' ? 0 : 15, width: mediaType === 'image' ? 1280 : 1280, height: mediaType === 'image' ? 720 : 720 }, shots, structured, prompt, englishPrompt: mediaType === 'image' ? 'Cinematic realistic frame, subject positioned slightly right of center, warm side light defining the silhouette and material details, restrained layered background, shallow depth of field, soft shadows, stable composition, high-detail finish.' : 'Cinematic realistic short video with a consistent subject, environment, lighting and visual style. The camera slowly pushes in as the subject moves, pauses on material details, then gently pulls back to restore the full spatial relationship. Smooth natural motion, stable pacing, coherent continuity.', analysis: { sceneDetection: mediaType === 'image' ? 'image' : 'demo', descriptionSource: 'demo', visionStatus: 'disabled' } };
}
function buildStructuredFromShots(shots) {
  const unique = (key, limit = 5) => {
    const values = [];
    shots.forEach((shot) => {
      const candidates = Array.isArray(shot[key]) ? shot[key] : [shot[key]];
      candidates.forEach((value) => {
        if (typeof value !== 'string') return;
        const cleaned = value.trim();
        if (cleaned && cleaned !== '无法确定' && cleaned !== '待补充' && !values.includes(cleaned) && values.length < limit) values.push(cleaned);
      });
    });
    return values;
  };
  const keywords = unique('keywords');
  const titles = unique('title');
  const cameras = unique('camera');
  const lighting = unique('lighting');
  return {
    subject: keywords.join('、') || shots[0]?.description || '待补充',
    scene: titles.join('、') || '待补充',
    action: titles.join('；') || '待补充',
    camera: cameras.join('；') || '待补充',
    lighting: lighting.join('；') || '待补充',
    style: '连续分镜，保持主体、场景、光线和色彩在镜头间一致',
    negativePrompt: '主体身份变化、镜头顺序混乱、光线跳变、画面抖动、低清晰度、过曝、畸形、杂乱背景',
  };
}
function normalizeResult(result) {
  const shots = (result.shots || []).map((shot, index) => ({ ...shot, index: shot.index || index + 1, time: shot.time || `${formatTime(shot.start)} — ${formatTime(shot.end)}`, title: shot.title || `镜头 ${index + 1}`, description: shot.description || shot.detail || '镜头内容待补充' }));
  const structured = result.structured && Object.keys(result.structured).length ? result.structured : (result.mediaType === 'video' ? buildStructuredFromShots(shots) : {});
  return { ...result, prompt: typeof result.prompt === 'string' ? result.prompt : '', englishPrompt: typeof result.englishPrompt === 'string' ? result.englishPrompt : '', shots, structured };
}
function mediaTypeLabel(type) { return type === 'image' ? '图片' : '短视频'; }
function renderStructured(structured) {
  const labels = [['subject', '主体与外观'], ['scene', '场景与环境'], ['action', '动作与变化'], ['camera', '镜头语言'], ['lighting', '光线与色彩'], ['style', '视觉风格'], ['negativePrompt', '负面提示词']];
  $('structuredGrid').innerHTML = labels.map(([key, label]) => `<div class="structured-item"><span>${label}</span><b>${escapeHtml(structured[key] || '待补充')}</b></div>`).join('');
}
function renderResult(file, rawResult, source = 'api') {
  const result = normalizeResult(rawResult);
  state.result = { ...result, source };
  state.lastFile = file || null;
  if (state.objectUrl) URL.revokeObjectURL(state.objectUrl);
  state.objectUrl = file ? URL.createObjectURL(file) : null;
  const type = result.mediaType || (file && isImage(file) ? 'image' : 'video');
  const video = $('videoPreview');
  const image = $('imagePreview');
  video.pause(); video.removeAttribute('src'); video.classList.remove('visible');
  image.removeAttribute('src'); image.classList.remove('visible');
  $('mediaFrame').classList.toggle('demo-frame', !file && source === 'demo');
  $('mediaFrame').classList.toggle('history-frame', !file && source !== 'demo');
  if (state.objectUrl && type === 'image') { image.src = state.objectUrl; image.classList.add('visible'); }
  if (state.objectUrl && type !== 'image') { video.src = state.objectUrl; video.classList.add('visible'); }
  $('mediaName').textContent = result.filename || file?.name || '示例素材';
  $('mediaMeta').textContent = file ? formatBytes(file.size) : `${result.metadata?.width || 1280} × ${result.metadata?.height || 720}`;
  $('projectTitle').textContent = (result.filename || '参考素材').replace(/\.[^/.]+$/, '') || '参考素材';
  const analysis = result.analysis || {};
  const sourceLabel = source === 'demo' ? '示例模式' : analysis.descriptionSource === 'vision' ? 'AI 视觉分析' : analysis.descriptionSource === 'mixed' ? '混合分析' : '规则回退';
  $('resultMeta').textContent = `${mediaTypeLabel(type)} · ${sourceLabel} · ${new Date().toLocaleString('zh-CN', { hour12: false })}`;
  const duration = Number(result.metadata?.duration) || 0;
  $('resultOverview').innerHTML = [['媒体类型', mediaTypeLabel(type)], ['画面尺寸', result.metadata?.width && result.metadata?.height ? `${result.metadata.width} × ${result.metadata.height}` : '待读取'], ['时长', duration ? formatTime(duration) : '单帧画面'], ['镜头数量', `${result.shots.length} 个`]].map(([label, value], index) => `<div class="overview-card"><span>${label}</span><b class="${index === 3 ? 'accent' : ''}">${escapeHtml(value)}</b></div>`).join('');
  $('promptText').textContent = result.prompt;
  $('promptLanguage').textContent = state.activeTemplate ? `中文提示词 · ${state.activeTemplate}` : '中文提示词';
  renderStructured(result.structured);
  const hasEnglish = typeof result.englishPrompt === 'string' && result.englishPrompt.trim().length > 0;
  $('copyEnglish').disabled = !hasEnglish;
  $('copyEnglish').textContent = hasEnglish ? '复制英文版' : '暂无英文版';
  $('copyEnglish').title = hasEnglish ? '' : '当前结果没有返回英文提示词';
  $('shotCount').textContent = `${result.shots.length} 个镜头 · ${sourceLabel}`;
  $('timelineSection').classList.toggle('hidden', type === 'image');
  const lastShotEnd = Math.max(0, ...result.shots.map((shot) => Number(shot.end) || 0));
  const totalDuration = duration || lastShotEnd || 15;
  $('timelineTrack').innerHTML = result.shots.map((shot) => { const start = Number(shot.start) || 0; const end = Number(shot.end) || totalDuration; const width = Math.min(Math.max(((end - start) / totalDuration) * 100, 5), 100); return `<div class="timeline-segment" style="width:${width}%" title="${escapeHtml(shot.time)}"><span>${escapeHtml(String(shot.index).padStart(2, '0'))}</span></div>`; }).join('');
  $('shotList').innerHTML = result.shots.map((shot) => `<div class="shot-item"><div class="shot-index">${escapeHtml(String(shot.index).padStart(2, '0'))}</div><div><b>${escapeHtml(shot.title)} <span class="shot-time">${escapeHtml(shot.time)}</span></b><small>${escapeHtml(shot.description)}</small></div></div>`).join('');
  let notice = '';
  let noticeSuccess = false;
  const coverage = analysis.coverage || {};
  if (source === 'demo') {
    notice = '这是示例结果，用于体验产品流程。上传自己的素材后会根据实际画面重新分析。';
  } else if (analysis.descriptionSource === 'vision') {
    notice = type === 'image'
      ? '视觉模型已完成图片分析，并生成了结构化提示词。'
      : `视觉模型已覆盖全片 ${coverage.sampledShots ?? result.shots.length}/${coverage.totalShots ?? result.shots.length} 个镜头${coverage.sampledFrames ? `，抽样 ${coverage.sampledFrames} 帧` : ''}（不含音频）。`;
    noticeSuccess = true;
  } else if (analysis.descriptionSource === 'mixed') {
    notice = `视觉模型覆盖 ${coverage.sampledShots ?? 0}/${coverage.totalShots ?? result.shots.length} 个镜头${coverage.sampledFrames ? `，抽样 ${coverage.sampledFrames} 帧` : ''}，其余回退规则模板。`;
  } else if (analysis.visionStatus === 'error') {
    notice = '视觉模型调用失败，当前回退为规则模板；请检查配置与后端日志后重试。';
  } else {
    notice = '当前未启用视觉模型，当前使用规则模板生成结果；配置后可重新分析，获得基于真实画面的描述。';
  }
  $('analysisNotice').textContent = notice;
  $('analysisNotice').classList.toggle('success', noticeSuccess);
  $('analysisNotice').classList.remove('hidden');
  $('analysisPanel').classList.remove('hidden'); $('emptyState').classList.add('hidden');
  saveHistory(state.result); renderHistory();
  $('analysisPanel').scrollIntoView({ behavior: 'smooth', block: 'start' });
}
function clearResultView() {
  if (state.objectUrl) URL.revokeObjectURL(state.objectUrl);
  state.objectUrl = null; state.result = null; state.lastFile = null;
  $('videoPreview').pause(); $('videoPreview').removeAttribute('src'); $('videoPreview').classList.remove('visible'); $('imagePreview').removeAttribute('src'); $('imagePreview').classList.remove('visible');
  $('analysisPanel').classList.add('hidden'); $('emptyState').classList.remove('hidden'); $('progressCard').classList.add('hidden');
}
async function analyzeWithApi(file) {
  const form = new FormData(); form.append('file', file);
  const endpoint = isImage(file) ? '/api/analyze-image' : '/api/analyze';
  const response = await fetch(`${API_BASE}${endpoint}`, { method: 'POST', body: form });
  if (!response.ok) { let detail = `HTTP ${response.status}`; try { const body = await response.json(); if (typeof body?.detail === 'string') detail = body.detail; } catch (_) {} throw new ApiError(detail, response.status); }
  const payload = await response.json();
  if (!payload || !Array.isArray(payload.shots)) throw new ApiError('分析服务返回了无效响应', 502);
  return payload;
}
async function handleFile(file) {
  if (!isSupportedMedia(file)) { toast('请选择 JPG、PNG、WEBP 图片或 MP4、MOV、WEBM 视频'); return; }
  if (file.size > maxUploadBytes) { toast(`素材不能超过 ${formatUploadLimit(maxUploadBytes)}`); return; }
  const requestId = ++activeRequest; clearResultView(); const type = isImage(file) ? 'image' : 'video'; startProgress(type);
  try { const result = await analyzeWithApi(file); if (requestId !== activeRequest) return; stopProgress(true); renderResult(file, result, 'api'); toast('分析完成，提示词已经生成'); }
  catch (error) { if (requestId !== activeRequest) return; console.warn('API analysis failed.', error); stopProgress(false); if (error instanceof ApiError && error.status < 500) { toast(`分析失败：${error.message}`); return; } renderResult(file, buildDemoResult(file, type), 'demo'); toast('分析服务暂不可用，已切换到演示模式'); }
}
function getHistory() { try { return JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]'); } catch (_) { return []; } }
function saveHistory(result) {
  if (!result || result.source === 'demo') return;
  try {
    const history = getHistory().filter((item) => item.filename !== result.filename || item.createdAt !== result.createdAt);
    const entry = { ...result, createdAt: result.createdAt || new Date().toISOString() };
    history.unshift(entry);
    localStorage.setItem(HISTORY_KEY, JSON.stringify(history.slice(0, 12)));
  } catch (_) {
    console.warn('Could not save local analysis history.');
  }
}
function renderHistory() { const list = getHistory(); $('historyEmpty').classList.toggle('hidden', list.length > 0); $('historyList').innerHTML = list.map((item, index) => `<div class="history-card"><div><h3>${escapeHtml(item.filename || '未命名素材')}</h3><p>${mediaTypeLabel(item.mediaType || 'video')} · ${new Date(item.createdAt || Date.now()).toLocaleString('zh-CN', { hour12: false })} · ${item.shots?.length || 0} 个镜头</p></div><div class="history-actions"><button class="ghost-button" data-history-index="${index}" type="button">查看结果</button><button class="tiny-button" data-remove-history="${index}" type="button">删除</button></div></div>`).join('');
  document.querySelectorAll('[data-history-index]').forEach((button) => button.addEventListener('click', () => { const item = getHistory()[Number(button.dataset.historyIndex)]; if (item) { activateView('workspace'); renderResult(null, item, 'api'); } }));
  document.querySelectorAll('[data-remove-history]').forEach((button) => button.addEventListener('click', () => { const history = getHistory(); history.splice(Number(button.dataset.removeHistory), 1); localStorage.setItem(HISTORY_KEY, JSON.stringify(history)); renderHistory(); toast('已删除分析记录'); }));
}
function activateView(viewName) { document.querySelectorAll('.nav-item').forEach((item) => item.classList.toggle('active', item.dataset.view === viewName)); document.querySelectorAll('.view').forEach((view) => view.classList.toggle('active-view', view.id === `${viewName}View`)); if (viewName === 'history') renderHistory(); }
async function copyText(text, success) { try { await navigator.clipboard.writeText(text); toast(success); } catch (_) { toast('复制失败，请手动选择文本'); } }
$('chooseMedia').addEventListener('click', () => $('mediaInput').click());
$('mediaInput').addEventListener('change', (event) => { const file = event.target.files[0]; event.target.value = ''; if (file) handleFile(file); });
['dragenter', 'dragover'].forEach((type) => $('dropzone').addEventListener(type, (event) => { event.preventDefault(); $('dropzone').classList.add('dragging'); }));
['dragleave', 'drop'].forEach((type) => $('dropzone').addEventListener(type, (event) => { event.preventDefault(); $('dropzone').classList.remove('dragging'); }));
$('dropzone').addEventListener('drop', (event) => handleFile(event.dataTransfer.files[0]));
$('copyPrompt').addEventListener('click', () => state.result && copyText(state.result.prompt, '中文提示词已复制'));
$('copyEnglish').addEventListener('click', () => {
  if (!state.result) return;
  if (!state.result.englishPrompt) { toast('当前结果没有英文提示词'); return; }
  copyText(state.result.englishPrompt, '英文提示词已复制');
});
$('regenerate').addEventListener('click', () => { if (!state.result) return; const suffix = ' 保持主体外观、空间关系和光线方向连续，避免不必要的跳切与形变。'; if (!state.result.prompt.includes(suffix.trim())) state.result.prompt += suffix; $('promptText').textContent = state.result.prompt; toast('已生成优化后的提示词版本'); });
$('exportJson').addEventListener('click', () => { if (!state.result) return; const payload = { ...state.result, createdAt: new Date().toISOString() }; const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' }); const link = document.createElement('a'); const url = URL.createObjectURL(blob); link.href = url; link.download = `${String(state.result.filename || 'video-prompt').replace(/\.[^/.]+$/, '').replace(/[<>:"/\\|?*\u0000-\u001f]/g, '_')}-analysis.json`; document.body.appendChild(link); link.click(); link.remove(); window.setTimeout(() => URL.revokeObjectURL(url), 0); toast('分析 JSON 已下载'); });
$('showSample').addEventListener('click', () => { activeRequest += 1; clearResultView(); renderResult(null, buildDemoResult(null, 'image'), 'demo'); toast('已打开示例结果'); });
$('newProject').addEventListener('click', () => { activeRequest += 1; clearResultView(); activateView('workspace'); window.scrollTo({ top: 0, behavior: 'smooth' }); $('chooseMedia').focus({ preventScroll: true }); toast('已创建新的分析任务'); });
$('videoPreview').addEventListener('error', () => { if (state.result) toast('当前浏览器无法预览该格式，但分析结果仍可查看'); });
document.querySelectorAll('.nav-item').forEach((button) => button.addEventListener('click', () => activateView(button.dataset.view)));
document.querySelectorAll('.template-button').forEach((button) => button.addEventListener('click', () => { state.activeTemplate = button.dataset.template; toast(`已选择「${state.activeTemplate}」模板，下一次分析会标记该方向`); }));
window.addEventListener('keydown', (event) => { if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'o') { event.preventDefault(); $('mediaInput').click(); } });
activateView('workspace'); loadServerConfig(); renderHistory();
