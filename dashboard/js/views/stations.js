import { api } from '../api.js';
import { h, every, isOnline, relTime, badge, num, emptyState, errorBox } from '../dom.js';

export function stationsView(root) {
  const grid = h('div', { class: 'grid grid-3' });
  const errorSlot = h('div', {});
  root.append(
    h('p', { class: 'muted' }, 'Cada estación es una Raspberry Pi con su cámara y sensores. Se actualiza sola cada 5 s.'),
    errorSlot, grid);

  return every(async () => {
    try {
      const stations = await api.stations();
      errorSlot.replaceChildren();
      grid.replaceChildren(...(stations.length
        ? stations.map((s) => {
          const on = isOnline(s);
          const off = s.clock_offset_ms;
          return h('article', { class: `card station ${on ? 'is-on' : 'is-off'}` },
            h('div', { class: 'card-head' },
              h('h2', {}, s.name || s.id),
              badge(on ? 'En línea' : 'Sin conexión', on ? 'ok' : 'neutral')),
            h('dl', { class: 'kv' },
              h('dt', {}, 'Identificador'), h('dd', {}, s.id),
              h('dt', {}, 'Equipo'), h('dd', {}, s.hostname || '—'),
              h('dt', {}, 'Perfil de captura'), h('dd', {}, s.profile || '—'),
              h('dt', {}, 'Desfase de reloj'),
              h('dd', {}, off == null ? '—' : badge(`${num(off, 2)} ms`, Math.abs(off) <= 5 ? 'ok' : 'warn')),
              h('dt', {}, 'Último latido'), h('dd', {}, relTime(s.last_seen))));
        })
        : [h('div', { class: 'card' }, emptyState('No hay estaciones registradas todavía.'))]));
    } catch (err) {
      errorSlot.replaceChildren(errorBox(err));
    }
  }, 5000);
}
