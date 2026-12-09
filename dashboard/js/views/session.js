import { api, ApiError } from '../api.js';
import { h, every, fmtDate, statusBadge, badge, num, toast, emptyState, errorBox } from '../dom.js';

const MAX_FEED = 60;

// Resume un mensaje en directo de la Pi: campos numéricos redondeados, sin los de cabecera.
function summarize(msg) {
  const skip = new Set(['schema', 'session_id', 'ts_ns', 'provisional']);
  const parts = Object.entries(msg)
    .filter(([k, v]) => !skip.has(k) && (typeof v === 'number' || typeof v === 'string' || typeof v === 'boolean'))
    .map(([k, v]) => `${k}: ${typeof v === 'number' ? num(v, 3) : v}`);
  return parts.length ? parts.join(' · ') : JSON.stringify(msg);
}

function kvList(obj) {
  const rows = [];
  for (const [k, v] of Object.entries(obj || {})) {
    if (v && typeof v === 'object') {
      for (const [k2, v2] of Object.entries(v)) rows.push([`${k} · ${k2}`, typeof v2 === 'number' ? num(v2, 2) : String(v2)]);
    } else {
      rows.push([k, typeof v === 'number' ? num(v, 2) : String(v)]);
    }
  }
  return rows.length
    ? h('dl', { class: 'kv' }, rows.map(([k, v]) => [h('dt', {}, k), h('dd', {}, v)]))
    : emptyState('Sin datos de ambiente (se resumen al cerrar la sesión).');
}

export async function sessionView(root, { params }) {
  const id = params[0];
  const [session0, athletes, modules] = await Promise.all([api.session(id), api.athletes(), api.modules()]);
  const alias = new Map(athletes.map((a) => [a.id, a.alias]));
  const mod = modules.find((m) => m.id === session0.module_id);

  let session = session0;
  let ws = null;
  let videoUrl = null;
  let autoConnected = false;

  const head = h('section', { class: 'card' });
  const liveBox = h('section', { class: 'card' });
  const mediaBox = h('section', { class: 'card' });
  const reportBox = h('section', { class: 'card' });
  const feed = h('ol', { class: 'feed', 'aria-label': 'Mensajes en directo' });
  const liveState = h('span', {});
  const player = h('div', { class: 'player' });

  async function act(fn, okMsg) {
    try {
      session = await fn();
      toast(okMsg, 'ok');
      renderHead();
      renderLive();
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  function renderHead() {
    head.replaceChildren(
      h('div', { class: 'card-head' },
        h('div', {}, h('h2', {}, `${alias.get(session.athlete_id) || 'Atleta'} · ${mod?.name || session.module_id}`),
          h('p', { class: 'muted small' }, `Sesión ${session.id}`)),
        h('div', { class: 'actions' },
          statusBadge(session.status),
          session.status === 'created'
            ? h('button', { class: 'btn btn-primary', type: 'button',
              onclick: () => act(() => api.startSession(id), 'Grabación iniciada') }, 'Iniciar grabación') : null,
          session.status === 'running'
            ? h('button', { class: 'btn btn-danger', type: 'button',
              onclick: () => act(() => api.stopSession(id), 'Grabación parada') }, 'Parar') : null)),
      h('div', { class: 'grid grid-2' },
        h('dl', { class: 'kv' },
          h('dt', {}, 'Estación'), h('dd', {}, session.station_id),
          h('dt', {}, 'Protocolo'), h('dd', {}, session.protocol_id || '—'),
          h('dt', {}, 'Inicio'), h('dd', {}, fmtDate(session.started_at)),
          h('dt', {}, 'Fin'), h('dd', {}, fmtDate(session.ended_at)),
          h('dt', {}, 'Notas'), h('dd', {}, session.notes || '—')),
        h('div', {}, h('h3', {}, 'Ambiente de la sala'), kvList(session.env_summary))));
  }

  function renderLive() {
    liveState.replaceChildren(badge(ws ? 'Conectado' : 'Desconectado', ws ? 'ok' : 'neutral'));
    liveBox.replaceChildren(
      h('div', { class: 'card-head' }, h('h2', {}, 'En directo'),
        h('div', { class: 'actions' }, liveState,
          h('button', { class: 'btn btn-sm', type: 'button', onclick: ws ? disconnect : connect },
            ws ? 'Desconectar' : 'Conectar'))),
      h('p', { class: 'hint' }, 'Resultados provisionales calculados en la Pi (velocidad de cada repetición, etc.). '
        + 'Los definitivos los calcula el servidor después.'),
      feed.children.length ? feed : emptyState('Esperando datos de la estación…'));
  }

  async function connect() {
    if (ws) return;
    try {
      const { ticket } = await api.wsTicket(id);
      const proto = location.protocol === 'https:' ? 'wss' : 'ws';
      const sock = new WebSocket(`${proto}://${location.host}/ws/live/${id}?ticket=${encodeURIComponent(ticket)}`);
      ws = sock;
      sock.onopen = renderLive;
      sock.onmessage = (ev) => {
        let msg;
        try { msg = JSON.parse(ev.data); } catch { return; }
        feed.prepend(h('li', {}, h('time', {}, new Date().toLocaleTimeString('es-ES')), ' ', summarize(msg)));
        while (feed.children.length > MAX_FEED) feed.lastChild.remove();
        if (feed.children.length === 1) renderLive();
      };
      sock.onclose = () => {
        if (ws === sock) ws = null;
        renderLive();
      };
    } catch (err) {
      ws = null;
      toast(err.message, 'error');
      renderLive();
    }
  }

  function disconnect() {
    const s = ws;
    ws = null;
    s?.close();
    renderLive();
  }

  async function play(asset, btn) {
    btn.disabled = true;
    player.replaceChildren(h('p', { class: 'muted' }, 'Preparando el vídeo…'));
    try {
      const blob = await api.playback(asset.id);
      if (videoUrl) URL.revokeObjectURL(videoUrl);
      videoUrl = URL.createObjectURL(blob);
      player.replaceChildren(h('video', { src: videoUrl, controls: true, autoplay: true, muted: true, playsinline: true }));
    } catch (err) {
      player.replaceChildren(errorBox(err));
    } finally {
      btn.disabled = false;
    }
  }

  async function refreshMedia() {
    const media = await api.media(id);
    const raw = media.filter((m) => m.kind === 'raw_video')
      .sort((a, b) => (a.meta?.segment_index ?? 0) - (b.meta?.segment_index ?? 0));
    mediaBox.replaceChildren(
      h('div', { class: 'card-head' }, h('h2', {}, 'Vídeo grabado'), h('span', { class: 'muted small' }, `${raw.length} segmento(s)`)),
      raw.length
        ? h('div', { class: 'table-wrap' }, h('table', {},
          h('thead', {}, h('tr', {}, ['Segmento', 'fps nominales', 'Subido', ''].map((t) => h('th', {}, t)))),
          h('tbody', {}, raw.map((m) => {
            const b = h('button', { class: 'btn btn-sm', type: 'button' }, 'Reproducir');
            b.addEventListener('click', () => play(m, b));
            return h('tr', {}, h('td', {}, String((m.meta?.segment_index ?? 0) + 1)), h('td', {}, num(m.fps_nominal, 0)),
              h('td', {}, fmtDate(m.created_at)), h('td', { class: 'right' }, b));
          }))))
        : emptyState('Aún no hay vídeo. Aparece aquí según la Pi sube los segmentos.'),
      player);

    try {
      const r = await api.ptsReport(id);
      const good = typeof r.dropped_pct === 'number' && r.dropped_pct < 1;
      reportBox.replaceChildren(
        h('div', { class: 'card-head' }, h('h2', {}, 'Calidad de la captura'),
          r.error ? badge('No evaluable', 'warn') : badge(good ? 'Correcta' : 'Revisar', good ? 'ok' : 'warn')),
        r.error ? errorBox(new Error(r.error)) : h('div', { class: 'stats stats-sm' },
          tile('Fotogramas', num(r.frames, 0)), tile('fps reales', num(r.real_fps, 2)),
          tile('Perdidos', `${num(r.dropped_pct, 3)} %`, good ? 'ok' : 'warn'),
          tile('Hueco máximo', `${num(r.max_gap_ms, 2)} ms`)),
        h('p', { class: 'hint' }, 'Se calcula con las marcas de tiempo reales de cada fotograma. Objetivo: menos de 1 % perdido.'));
    } catch (err) {
      if (!(err instanceof ApiError) || ![404, 422].includes(err.status)) throw err;
      reportBox.replaceChildren(h('div', { class: 'card-head' }, h('h2', {}, 'Calidad de la captura')),
        emptyState('Sin datos todavía.'));
    }
  }

  const tile = (label, value, kind = '') => h('div', { class: `stat ${kind}` },
    h('span', { class: 'stat-label' }, label), h('span', { class: 'stat-value' }, value));

  root.append(h('p', {}, h('a', { href: '#/sesiones' }, '← Todas las sesiones')), head, liveBox,
    h('div', { class: 'grid grid-2 align-start' }, mediaBox, reportBox));
  renderHead();
  renderLive();

  const stop = every(async () => {
    session = await api.session(id);
    renderHead();
    if (session.status === 'running' && !ws && !autoConnected) {
      autoConnected = true;
      connect();
    }
    await refreshMedia();
  }, 5000);

  return () => {
    stop();
    disconnect();
    if (videoUrl) URL.revokeObjectURL(videoUrl);
  };
}
