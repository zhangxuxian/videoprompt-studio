const state = { file: null, shots: [], result: null };
const $ = (id) => document.getElementById(id);
const toast = (message) => { const el = $('toast'); el.textContent = message; el.classList.add('show'); setTimeout(() => el.classList.remove('show'), 2200); };

function formatBytes(bytes) { if (!bytes) return '—'; const units = ['B','KB','MB','GB']; const i = Math.floor(Math.log(bytes) / Math.log(1024)); return `${(bytes / Math.pow(1024, i)).toFixed(i ? 1 : 0)} ${units[i]}`; }
function buildDemoResult(file) {
  const name = file.name.replace(/\.[^/.]+$/, '');
  const shots = [
    {time:'00:00 — 00:03', title:'环境建立', detail:'主体位于画面中央，暖色自然光，缓慢推进镜头', color:'violet'},
    {time:'00:03 — 00:07', title:'动作特写', detail:'主体向右移动，低机位跟拍，背景出现浅景深', color:'cyan'},
    {time:'00:07 — 00:11', title:'情绪停留', detail:'镜头轻微环绕，面部高光清晰，氛围安静克制', color:'orange'},
    {time:'00:11 — 00:15', title:'收束镜头', detail:'主体停下并看向镜头，慢慢拉远，保留环境声', color:'violet'}
  ];
  return { name, shots, prompt: `电影感短片，${shots[0].detail}。随后${shots[1].detail}，接着${shots[2].detail}，最后${shots[3].detail}。整体采用自然写实风格，细腻光影，稳定运动，画面节奏舒缓，保留真实环境声音。` };
}
function renderResult(file) {
  state.file = file; state.result = buildDemoResult(file); state.shots = state.result.shots;
  $('videoPreview').src = URL.createObjectURL(file); $('videoName').textContent = file.name; $('videoMeta').textContent = formatBytes(file.size);
  $('projectTitle').textContent = state.result.name || 'Untitled reference'; $('promptText').textContent = state.result.prompt; $('shotCount').textContent = `${state.shots.length} 个镜头`;
  $('timelineTrack').innerHTML = state.shots.map((s, i) => `<div class="timeline-segment" style="width:${[21,28,25,26][i]}%" title="${s.time}"><span>${String(i+1).padStart(2,'0')}</span></div>`).join('');
  $('shotList').innerHTML = state.shots.map((s, i) => `<div class="shot-item"><div class="shot-index">${String(i+1).padStart(2,'0')}</div><div><b>${s.title} <span style="color:#6f788b;font-weight:400">${s.time}</span></b><small>${s.detail}</small></div></div>`).join('');
  $('analysisPanel').classList.remove('hidden'); $('emptyState').classList.add('hidden'); $('analysisPanel').scrollIntoView({behavior:'smooth', block:'start'}); toast('分析完成，已生成 4 个镜头');
}
function handleFile(file) { if (!file || !file.type.startsWith('video/')) return toast('请选择 MP4、MOV 或 WEBM 视频'); renderResult(file); }
$('chooseVideo').addEventListener('click', () => $('videoInput').click()); $('videoInput').addEventListener('change', (e) => handleFile(e.target.files[0]));
['dragenter','dragover'].forEach(type => $('dropzone').addEventListener(type, e => { e.preventDefault(); $('dropzone').classList.add('dragging'); }));
['dragleave','drop'].forEach(type => $('dropzone').addEventListener(type, e => { e.preventDefault(); $('dropzone').classList.remove('dragging'); })); $('dropzone').addEventListener('drop', e => handleFile(e.dataTransfer.files[0]));
$('copyPrompt').addEventListener('click', async () => { if (!state.result) return; await navigator.clipboard.writeText(state.result.prompt); toast('提示词已复制'); });
$('regenerate').addEventListener('click', () => { if (!state.result) return; state.result.prompt += ' 画面保持主体一致，避免额外人物和文字叠加。'; $('promptText').textContent = state.result.prompt; toast('已生成新的提示词版本'); });
$('exportJson').addEventListener('click', () => { if (!state.result) return; const payload = {project: state.result.name, createdAt: new Date().toISOString(), shots: state.shots, prompt: state.result.prompt}; const blob = new Blob([JSON.stringify(payload, null, 2)], {type:'application/json'}); const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = `${state.result.name || 'video-prompt'}-storyboard.json`; a.click(); URL.revokeObjectURL(a.href); toast('分镜 JSON 已导出'); });
$('newProject').addEventListener('click', () => { $('videoInput').value = ''; $('analysisPanel').classList.add('hidden'); $('emptyState').classList.remove('hidden'); window.scrollTo({top:0, behavior:'smooth'}); toast('已创建新的分析'); });
document.querySelectorAll('.nav-item').forEach(btn => btn.addEventListener('click', () => { document.querySelectorAll('.nav-item').forEach(x=>x.classList.remove('active')); btn.classList.add('active'); document.querySelectorAll('.view').forEach(v=>v.classList.remove('active-view')); $(`${btn.dataset.view}View`).classList.add('active-view'); }));
