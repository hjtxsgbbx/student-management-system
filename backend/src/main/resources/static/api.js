/* ============================================================
   前端原型 · API 客户端与工具
   设计稿接口和成绩册扩展共用错误体 {code,error,message,...}
   ============================================================ */

// Remove the previous release's Bearer credential, including on shared devices.
try { localStorage.removeItem('sms.token'); } catch (_) { /* Storage may be blocked. */ }
const sessionEvents = typeof BroadcastChannel === 'function' ? new BroadcastChannel('folio.session') : null;
let sessionSequence = 0;

const Store = {
  // Local view identity only. No code sends this counter to the server.
  token: null,
  csrf: null,
  start() { this.token = ++sessionSequence; this.csrf = null; this.me = null; },
  headers() {
    const headers = {'Content-Type':'application/json', 'X-SMS-Client':'browser'};
    if (this.csrf) headers['X-CSRF-Token'] = this.csrf;
    return headers;
  },
  me: null,
  reset() { this.token = null; this.me = null; this.csrf = null; }
};

/** 业务错误：带状态码与错误体，供视图区分 401/403/409/400 */
class ApiError extends Error {
  constructor(status, body, requestId) {
    super((body && body.message) || ('HTTP ' + status));
    this.status = status;
    this.body = body || {};
    this.error = (body && body.error) || 'ERROR';
    // RequestIdFilter produces a new 32-digit hex value, never a client-supplied identifier.
    this.requestId = /^[a-f0-9]{32}$/i.test(requestId) ? requestId : '';
  }
}

function api(method, path, body, asBlob = false) {
  return Enterprise.request(Enterprise.scope(app.firstElementChild), method, path, body, asBlob);
}

// Keep the explanation first. Only display a reference the user can quote to support.
function errorReference(error, fallback = '') {
  const code = typeof error?.error === 'string' && error.error !== 'ERROR' &&
    /^[A-Z][A-Z0-9_]{1,63}$/.test(error.error) ? error.error : '';
  const status = Number.isInteger(error?.status) && error.status >= 400 && error.status <= 599
    ? 'HTTP ' + error.status : '';
  const request = error instanceof ApiError && error.requestId ? '请求号 ' + error.requestId : '';
  const label = [code || status || fallback, request].filter(Boolean).join(' · ');
  return label ? `<span class="err-code error-reference">${esc(label)}</span>` : '';
}

/* ---------------- 工具 ---------------- */

// A backgrounded tab can sleep across midnight. Sample the school clock on each weekly submission.
async function checkSchoolStart(request, first) {
  let clock;
  try {
    clock = await request('GET', '/api/schedule/clock');
  } catch {
    return '未能核对学校时间，尚未提交。请重试。';
  }
  const day = clock?.today, time = clock?.localTime;
  if (typeof day !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(day)
      || !Number.isFinite(Date.parse(day + 'T00:00:00Z'))
      || new Date(day + 'T00:00:00Z').toISOString().slice(0,10) !== day
      || typeof time !== 'string' || !/^(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:\.\d{1,9})?)?$/.test(time)) {
    return '未能核对学校时间，尚未提交。请重试。';
  }
  return first.date < day || (first.date === day && first.start.slice(0,5) <= time.slice(0,5))
    ? '首周时段已开始，请重新选择时间。' : '';
}

function esc(s) {
  if (s === null || s === undefined) return '';
  return String(s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

/** 分数显示：null 单独处理；学生侧固定一位小数（0 → 0.0，BR08） */
function fmtScore(v, oneDecimal) {
  if (v === null || v === undefined) return null;
  const n = Number(v);
  return oneDecimal ? n.toFixed(1) : String(n);
}

/** 识别色：同一实体在不同位置必须同色（按 id 稳定取模） */
function badgeClass(id) {
  let sum = 0;
  for (let i = 0; i < (id || '').length; i++) sum += id.charCodeAt(i);
  return 'c' + ((sum % 6) + 1);
}

function initialOf(name) {
  return name ? name.trim().slice(0, 1) : '?';
}

/** 短标签：优先给出可辨识的「专业首字 + 序号」，如 2026计算机应用1班 → 计1 */
function shortLabel(name) {
  if (!name) return '?';
  const s = String(name).trim();
  const m = s.match(/(\d+)\s*班/);
  if (m) {
    const head = s.replace(/^\d{4}/, '').trim();
    const ch = head.charAt(0);
    return (ch ? ch : '') + m[1];
  }
  return s.slice(0, 1);
}

function toast(msg, bad, background = false, kind = '') {
  const host = document.getElementById('toast-host');
  const current = host.firstElementChild;
  if (background && current) {
    // Keep the user's write receipt visible for its full lifetime. A session
    // reset removes the element along with any queued background notice.
    if (bad || !current.nextNotice?.bad) current.nextNotice = {msg, bad, kind};
    return;
  }
  const el = document.createElement('div');
  el.className = 'toast' + (bad ? ' bad' : '');
  if (kind) el.dataset.noticeKind = kind;
  el.textContent = msg;
  if (current?.nextNotice) el.nextNotice = current.nextNotice;
  host.replaceChildren(el);
  setTimeout(() => {
    if (!el.isConnected) return;
    dismissToast(el);
  }, 2600);
}

function dismissToast(el) {
  el.remove();
  const next = el.nextNotice;
  if (next) toast(next.msg, next.bad, false, next.kind);
}

// Carry a still-visible or queued background update into the destination's live region.
function moveNoticeInline(kind, status) {
  const current = document.querySelector('#toast-host .toast');
  if (!status || !current) return;
  if (current.nextNotice?.kind === kind) {
    status.textContent = current.nextNotice.msg;
    delete current.nextNotice;
  }
  if (current.dataset.noticeKind === kind) {
    if (!status.textContent) status.textContent = current.textContent;
    dismissToast(current);
  }
}

function nowText() {
  const d = new Date();
  const p = n => String(n).padStart(2, '0');
  return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate())
    + ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
}

// Course links and history entries keep their original fragment identifiers.
// The two classroom landing pages also work as standalone, reloadable URLs.
const homePaths = Object.freeze({
  TEACHER: '/teacher/dashboard', STUDENT: '/student/grades', ADMIN: '/campus/home'
});
function isClassroomPath(path) {
  return path === homePaths.TEACHER || path === homePaths.STUDENT;
}
function routeHash() {
  return location.hash || (isClassroomPath(location.pathname) ? '#' + location.pathname : '');
}

/** 路由跳转 */
function go(hash, state) {
  if (state) Store.routeState = state;
  if (routeHash() === hash) render();
  else location.hash = hash;
}
