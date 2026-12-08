/* ============================================================
   前端原型 · API 客户端与工具
   设计稿接口和成绩册扩展共用错误体 {code,error,message,...}
   ============================================================ */

const TOKEN_KEY = 'sms.token';

const Store = {
  get token() { return localStorage.getItem(TOKEN_KEY); },
  setToken(t) {
    if (t) localStorage.setItem(TOKEN_KEY, t);
    else localStorage.removeItem(TOKEN_KEY);
  },
  me: null,
  reset() { Store.me = null; Store.setToken(null); }
};

/** 业务错误：带状态码与错误体，供视图区分 401/403/409/400 */
class ApiError extends Error {
  constructor(status, body) {
    super((body && body.message) || ('HTTP ' + status));
    this.status = status;
    this.body = body || {};
    this.error = (body && body.error) || 'ERROR';
  }
}

async function api(method, path, body, asBlob = false) {
  const headers = { 'Content-Type': 'application/json' };
  const token = Store.token;
  if (token) headers['Authorization'] = 'Bearer ' + token;

  const resp = await fetch(path, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body)
  });

  if (resp.ok && asBlob) return resp.blob();
  const text = await resp.text();
  let data = null;
  if (text) {
    try { data = JSON.parse(text); } catch (e) { data = { message: text }; }
  }

  if (!resp.ok) {
    if (resp.status === 401 && Store.token === token) {
      Store.reset();
      if (!location.hash.startsWith('#/login')) {
        go('#/login', { expired: true });
      }
    }
    throw new ApiError(resp.status, data);
  }
  return data;
}

/* ---------------- 工具 ---------------- */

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

function toast(msg, bad) {
  const host = document.getElementById('toast-host');
  const el = document.createElement('div');
  el.className = 'toast' + (bad ? ' bad' : '');
  el.textContent = msg;
  host.appendChild(el);
  setTimeout(() => el.remove(), 2600);
}

function nowText() {
  const d = new Date();
  const p = n => String(n).padStart(2, '0');
  return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate())
    + ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
}

/** 路由跳转 */
function go(hash, state) {
  if (state) Store.routeState = state;
  if (location.hash === hash) render();
  else location.hash = hash;
}

/* 图标（线性 SVG，stroke 1.8，圆头） */
const ICON = {
  dashboard: '<svg aria-hidden="true" focusable="false" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/></svg>',
  courses: '<svg aria-hidden="true" focusable="false" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5z"/><path d="M4 20.5V5.5"/></svg>',
  directory: '<svg aria-hidden="true" focusable="false" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7a2 2 0 0 1 2-2h4l2 2h6a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z"/></svg>',
  grades: '<svg aria-hidden="true" focusable="false" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19V5"/><path d="M8 19v-6"/><path d="M12 19V9"/><path d="M16 19v-4"/><path d="M20 19V7"/></svg>',
  users: '<svg aria-hidden="true" focusable="false" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><circle cx="9" cy="8" r="3.2"/><path d="M3 19c0-3 2.7-5 6-5s6 2 6 5"/><path d="M16 11a3 3 0 1 0 0-6"/><path d="M18 19c0-2.2-.8-3.9-2-5"/></svg>',
  clock: '<svg aria-hidden="true" focusable="false" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/></svg>',
  alert: '<svg aria-hidden="true" focusable="false" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3.8 2.8 20h18.4z"/><path d="M12 9v5"/><path d="M12 17.2v.1"/></svg>',
  search: '<svg aria-hidden="true" focusable="false" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><path d="m16.5 16.5 4 4"/></svg>',
  book: '<svg aria-hidden="true" focusable="false" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5z"/></svg>',
  check: '<svg aria-hidden="true" focusable="false" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="m4 12.5 5 5L20 6.5"/></svg>',
  lock: '<svg aria-hidden="true" focusable="false" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><rect x="4.5" y="10" width="15" height="10" rx="2.5"/><path d="M8 10V7.5a4 4 0 0 1 8 0V10"/></svg>',
  plus: '<svg aria-hidden="true" focusable="false" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M12 5v14"/><path d="M5 12h14"/></svg>',
  logout: '<svg aria-hidden="true" focusable="false" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M15 17l5-5-5-5"/><path d="M20 12H9"/><path d="M12 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h6"/></svg>'
};
