// Helpers de DOM. Todo el contenido dinámico entra por textContent (nunca innerHTML):
// los datos vienen de la API y no se deben interpretar como HTML.

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
    else if (v === true) el.setAttribute(k, '');
    else el.setAttribute(k, String(v));
  }
  for (const c of children.flat(Infinity)) {
    if (c == null || c === false) continue;
    el.append(c.nodeType ? c : document.createTextNode(String(c)));
  }
  return el;
}

export const clear = (el) => el.replaceChildren();

// Las fechas del servidor pueden venir sin zona horaria (son UTC).
export function parseDate(iso) {
  if (!iso) return null;
  return new Date(/(Z|[+-]\d\d:?\d\d)$/.test(iso) ? iso : `${iso}Z`);
}

export function fmtDate(iso) {
  const d = parseDate(iso);
  if (!d || Number.isNaN(d.getTime())) return '—';
  return d.toLocaleString('es-ES', { dateStyle: 'short', timeStyle: 'medium' });
}

export function relTime(iso) {
  const d = parseDate(iso);
  if (!d || Number.isNaN(d.getTime())) return 'nunca';
  const s = Math.max(0, Math.round((Date.now() - d.getTime()) / 1000));
  if (s < 5) return 'ahora mismo';
  if (s < 60) return `hace ${s} s`;
  if (s < 3600) return `hace ${Math.round(s / 60)} min`;
  if (s < 86400) return `hace ${Math.round(s / 3600)} h`;
  return fmtDate(iso);
}

// Una estación está en línea si su último latido es de hace menos de 30 s (igual que lab_check.sh).
export const isOnline = (station) => {
  const d = parseDate(station.last_seen);
  return !!d && Date.now() - d.getTime() < 30_000;
};

export const num = (v, digits = 2) =>
  typeof v === 'number' && Number.isFinite(v) ? v.toLocaleString('es-ES', { maximumFractionDigits: digits }) : '—';

export function badge(text, kind = 'neutral') {
  return h('span', { class: `badge badge-${kind}` }, text);
}

export const SESSION_STATUS = {
  created: ['Creada', 'neutral'],
  running: ['Grabando', 'live'],
  closed: ['Cerrada', 'ok'],
};
export function statusBadge(status) {
  const [label, kind] = SESSION_STATUS[status] || [status, 'neutral'];
  return badge(label, kind);
}

// Ejecuta fn ya y luego cada ms milisegundos. Devuelve la función que lo para.
export function every(fn, ms) {
  let alive = true;
  const run = async () => {
    if (!alive) return;
    try {
      await fn();
    } catch (err) {
      console.error(err);
    }
  };
  run();
  const id = setInterval(run, ms);
  return () => {
    alive = false;
    clearInterval(id);
  };
}

export function toast(message, kind = 'info') {
  let box = document.getElementById('toasts');
  if (!box) {
    box = h('div', { id: 'toasts', role: 'status', 'aria-live': 'polite' });
    document.body.append(box);
  }
  const t = h('div', { class: `toast toast-${kind}` }, message);
  box.append(t);
  setTimeout(() => t.remove(), kind === 'error' ? 7000 : 3500);
}

export function errorBox(err) {
  return h('div', { class: 'alert alert-error', role: 'alert' }, err?.message || String(err));
}

export function emptyState(text) {
  return h('p', { class: 'empty' }, text);
}
