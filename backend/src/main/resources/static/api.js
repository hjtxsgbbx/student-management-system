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
