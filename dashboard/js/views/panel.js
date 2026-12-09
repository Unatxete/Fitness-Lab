import { api } from '../api.js';
import { h, every, isOnline, relTime, fmtDate, statusBadge, badge, num, emptyState, errorBox } from '../dom.js';

const stat = (label, value, hint, kind = '') =>
  h('div', { class: `stat ${kind}` }, h('span', { class: 'stat-label' }, label),
    h('span', { class: 'stat-value' }, value), hint ? h('span', { class: 'stat-hint' }, hint) : null);

export function panelView(root) {
  const stats = h('section', { class: 'stats', 'aria-label': 'Resumen' });
  const stationsBox = h('div', {});
  const sessionsBox = h('div', {});
  const errorSlot = h('div', {});

  root.append(
    errorSlot, stats,
    h('div', { class: 'grid grid-2' },
      h('section', { class: 'card' },
        h('div', { class: 'card-head' }, h('h2', {}, 'Estaciones'), h('a', { href: '#/estaciones' }, 'Ver todas')),
        stationsBox),
      h('section', { class: 'card' },
        h('div', { class: 'card-head' }, h('h2', {}, 'Últimas sesiones'),
          h('a', { class: 'btn btn-primary btn-sm', href: '#/sesiones?nueva=1' }, 'Nueva sesión')),
        sessionsBox)));

  return every(async () => {
    try {
      const [stations, athletes, sessions] = await Promise.all([api.stations(), api.athletes(), api.sessions()]);
      errorSlot.replaceChildren();
      const online = stations.filter(isOnline).length;
      const running = sessions.filter((s) => s.status === 'running').length;
      const alias = new Map(athletes.map((a) => [a.id, a.alias]));

      stats.replaceChildren(
        stat('Estaciones en línea', `${online} / ${stations.length}`, online ? 'listas para grabar' : 'ninguna conectada',
          online ? 'ok' : stations.length ? 'warn' : ''),
        stat('Grabando ahora', String(running), running ? 'sesiones en curso' : 'ninguna en curso', running ? 'live' : ''),
        stat('Atletas', String(athletes.length), `${athletes.filter((a) => !a.consent_at).length} sin consentimiento`),
        stat('Sesiones', String(sessions.length), `${sessions.filter((s) => s.status === 'closed').length} cerradas`));

      stationsBox.replaceChildren(stations.length
        ? h('ul', { class: 'list' }, stations.map((s) => h('li', {},
          h('span', { class: `dot ${isOnline(s) ? 'dot-ok' : 'dot-off'}`, 'aria-hidden': 'true' }),
          h('span', { class: 'grow' }, h('strong', {}, s.name || s.id), h('span', { class: 'muted' }, ` · ${s.profile || 'sin perfil'}`)),
          isOnline(s) ? badge(`reloj ${num(s.clock_offset_ms, 1)} ms`, Math.abs(s.clock_offset_ms ?? 99) <= 5 ? 'ok' : 'warn')
            : badge('sin conexión'),
          h('span', { class: 'muted small' }, relTime(s.last_seen)))))
        : emptyState('Aún no hay estaciones. Da de alta una Raspberry Pi con add_station.sh.'));

      sessionsBox.replaceChildren(sessions.length
        ? h('ul', { class: 'list' }, sessions.slice(0, 6).map((s) => h('li', {},
          h('span', { class: 'grow' },
            h('a', { href: `#/sesiones/${s.id}` }, alias.get(s.athlete_id) || 'Atleta'),
            h('span', { class: 'muted' }, ` · ${s.module_id}`)),
          statusBadge(s.status),
          h('span', { class: 'muted small' }, fmtDate(s.started_at)))))
        : emptyState('Todavía no hay sesiones.'));
    } catch (err) {
      errorSlot.replaceChildren(errorBox(err));
    }
  }, 5000);
}
