const api = require('./api');

const CAT_LABELS = {
  top: '上衣',
  outer: '外套',
  bottom: '下装',
  dress: '连衣裙',
  shoes: '鞋子',
  bag: '包包',
  accessory: '配饰',
};

const MODE_LABELS = {
  smart: '去杂物精抠',
  smart_iron: 'AI 自动熨平',
  selfie: '自拍原样抠',
  selfie_flatlay: 'AI 熨平拉直',
  keep_all: '保留全部',
};

let _seq = 0;
let _tasks = [];
let _pumping = false;
const _listeners = new Set();
const _doneListeners = new Set();

function getSnapshot() {
  const total = _tasks.length;
  const doneCount = _tasks.filter((t) => t.status === 'done').length;
  const errorCount = _tasks.filter((t) => t.status === 'error').length;
  const pendingCount = _tasks.filter((t) => t.status === 'pending' || t.status === 'running').length;
  const activeTask = _tasks.find((t) => t.status === 'running') || _tasks.find((t) => t.status === 'pending') || null;
  const finishedCount = doneCount + errorCount;
  const progressPct = total ? Math.round(((doneCount + errorCount + (activeTask && activeTask.status === 'running' ? 0.45 : 0)) / total) * 100) : 0;

  return {
    tasks: _tasks.map((t) => ({ ...t })),
    total,
    doneCount,
    errorCount,
    pendingCount,
    finishedCount,
    isRunning: pendingCount > 0,
    progressPct: Math.min(100, progressPct),
    activeTask: activeTask ? { ...activeTask } : null,
  };
}

function _emit() {
  const snap = getSnapshot();
  _listeners.forEach((fn) => {
    try {
      fn(snap);
    } catch (e) {}
  });
}

function _emitDone(task, garment) {
  _doneListeners.forEach((fn) => {
    try {
      fn(task, garment);
    } catch (e) {}
  });
}

function subscribe(listener) {
  _listeners.add(listener);
  listener(getSnapshot());
  return () => _listeners.delete(listener);
}

function onTaskDone(listener) {
  _doneListeners.add(listener);
  return () => _doneListeners.delete(listener);
}

function _createTask({ frontImage, backImage = '', formData = {} }) {
  _seq += 1;
  const cat = formData.category || 'top';
  const catLabel = CAT_LABELS[cat] || '单品';
  const mode = formData.clean_mode || 'smart';
  const customName = (formData.name || '').trim();
  return {
    uid: `q_${Date.now()}_${_seq}`,
    frontImage,
    backImage: backImage || '',
    formData: { ...formData },
    label: customName || `${catLabel} #${_seq}`,
    catLabel,
    modeLabel: MODE_LABELS[mode] || '智能精抠',
    status: 'pending', // pending | running | done | error
    stageText: '排队等待处理',
    garmentId: null,
    cutoutUrl: '',
    colorName: '',
    finalName: '',
    errorMsg: '',
  };
}

function enqueue(item) {
  const task = _createTask(item);
  _tasks.unshift(task);
  // 队列列表最多保留最近 30 条记录，避免长期占用内存
  if (_tasks.length > 30) {
    const keep = _tasks.filter((t) => t.status === 'pending' || t.status === 'running');
    const rest = _tasks.filter((t) => t.status !== 'pending' && t.status !== 'running').slice(0, Math.max(5, 30 - keep.length));
    _tasks = [...keep, ...rest];
  }
  _emit();
  _pump();
  return task;
}

function enqueueBatch(items) {
  const created = [];
  // 按选择顺序依次排入队列（先选的先跑）
  for (let i = items.length - 1; i >= 0; i -= 1) {
    const task = _createTask(items[i]);
    _tasks.unshift(task);
    created.unshift(task);
  }
  _emit();
  _pump();
  return created;
}

function retryTask(uid) {
  const target = _tasks.find((t) => t.uid === uid);
  if (!target || target.status !== 'error') return;
  target.status = 'pending';
  target.stageText = '重新排队等待';
  target.errorMsg = '';
  _emit();
  _pump();
}

function clearFinished() {
  _tasks = _tasks.filter((t) => t.status === 'pending' || t.status === 'running');
  _emit();
}

function removeTask(uid) {
  _tasks = _tasks.filter((t) => t.uid !== uid || t.status === 'running');
  _emit();
}

async function _pump() {
  if (_pumping) return;
  _pumping = true;
  try {
    while (true) {
      // FIFO：找到最早加入且处于 pending 的任务
      let nextTask = null;
      for (let i = _tasks.length - 1; i >= 0; i -= 1) {
        if (_tasks[i].status === 'pending') {
          nextTask = _tasks[i];
          break;
        }
      }
      if (!nextTask) break;

      nextTask.status = 'running';
      nextTask.stageText = '正在上传原图';
      nextTask.errorMsg = '';
      _emit();

      try {
        const created = await api.uploadGarment(
          nextTask.frontImage,
          nextTask.formData,
          nextTask.backImage,
          (stage) => {
            nextTask.stageText = stage;
            _emit();
          }
        );
        nextTask.status = 'done';
        nextTask.garmentId = created.id;
        nextTask.cutoutUrl = created.cutout_full_url || nextTask.frontImage;
        nextTask.colorName = created.color_name || '';
        nextTask.finalName = created.name || nextTask.label;
        nextTask.stageText = `已入库 · ${created.color_name || '完成'}`;
        _emit();
        _emitDone(nextTask, created);
      } catch (err) {
        nextTask.status = 'error';
        nextTask.errorMsg = (err && err.message) || '处理失败';
        nextTask.stageText = nextTask.errorMsg;
        _emit();
      }
    }
  } finally {
    _pumping = false;
    _emit();
  }
}

module.exports = {
  getSnapshot,
  subscribe,
  onTaskDone,
  enqueue,
  enqueueBatch,
  retryTask,
  clearFinished,
  removeTask,
};
