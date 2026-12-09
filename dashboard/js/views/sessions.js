import { api } from '../api.js';
import { h, every, fmtDate, statusBadge, toast, emptyState, errorBox } from '../dom.js';

export async function sessionsView(root, { query }) {
  const [athletes, stations, modules] = await Promise.all([api.athletes(), api.stations(), api.modules()]);
  const alias = new Map(athletes.map((a) => [a.id, a.alias]));
  const moduleName = new Map(modules.map((m) => [m.id, m.name]));

  const fAthlete = h('select', { id: 'flt-athlete', 'aria-label': 'Filtrar por atleta' },
    h('option', { value: '' }, 'Todos los atletas'),
    athletes.map((a) => h('option', { value: a.id }, a.alias)));
  const fStatus = h('select', { id: 'flt-status', 'aria-label': 'Filtrar por estado' },
    [['', 'Todos los estados'], ['created', 'Creadas'], ['running', 'Grabando'], ['closed', 'Cerradas']]
      .map(([v, t]) => h('option', { value: v }, t)));
  fAthlete.value = query.get('atleta') || '';

  const tableBox = h('div', {});
  const formSlot = h('div', {});
  const errorSlot = h('div', {});

  async function act(fn, okMsg) {
    try {
      await fn();
      toast(okMsg, 'ok');
      await load();
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  async function load() {
    try {
      let sessions = await api.sessions(fAthlete.value);
      if (fStatus.value) sessions = sessions.filter((s) => s.status === fStatus.value);
      errorSlot.replaceChildren();
      tableBox.replaceChildren(sessions.length
        ? h('div', { class: 'table-wrap' }, h('table', {},
          h('thead', {}, h('tr', {}, ['Inicio', 'Atleta', 'Estación', 'Módulo', 'Protocolo', 'Estado', ''].map((t) => h('th', {}, t)))),
          h('tbody', {}, sessions.map((s) => h('tr', {},
            h('td', {}, fmtDate(s.started_at)),
            h('td', {}, h('a', { href: `#/sesiones/${s.id}` }, alias.get(s.athlete_id) || 'Atleta')),
            h('td', {}, s.station_id),
            h('td', {}, moduleName.get(s.module_id) || s.module_id),
            h('td', {}, s.protocol_id || '—'),
            h('td', {}, statusBadge(s.status)),
            h('td', { class: 'right nowrap' },
              s.status === 'created'
                ? h('button', { class: 'btn btn-sm btn-primary', type: 'button',
                  onclick: () => act(() => api.startSession(s.id), 'Sesión iniciada') }, 'Iniciar') : null,
              s.status === 'running'
                ? h('button', { class: 'btn btn-sm btn-danger', type: 'button',
                  onclick: () => act(() => api.stopSession(s.id), 'Sesión parada') }, 'Parar') : null,
              ' ', h('a', { class: 'btn btn-sm', href: `#/sesiones/${s.id}` }, 'Abrir')))))))
        : emptyState('No hay sesiones con esos filtros.'));
    } catch (err) {
      errorSlot.replaceChildren(errorBox(err));
    }
  }

  function openForm() {
    if (!athletes.length || !stations.length || !modules.length) {
      formSlot.replaceChildren(h('div', { class: 'alert alert-warn' },
        !athletes.length ? 'Antes de crear una sesión hace falta al menos un atleta. ' : '',
        !stations.length ? 'No hay estaciones registradas todavía.' : ''));
      return;
    }
    const a = h('select', { id: 's-athlete', required: true }, athletes.map((x) => h('option', { value: x.id }, x.alias)));
    if (fAthlete.value) a.value = fAthlete.value;
    const st = h('select', { id: 's-station', required: true }, stations.map((x) => h('option', { value: x.id }, x.name || x.id)));
    const m = h('select', { id: 's-module', required: true }, modules.map((x) => h('option', { value: x.id }, x.name)));
    const p = h('select', { id: 's-protocol' });
    const notes = h('textarea', { id: 's-notes', rows: 2 });
    const msg = h('div', {});
    const save = h('button', { class: 'btn btn-primary', type: 'submit' }, 'Crear sesión');

    const fillProtocols = () => {
      const mod = modules.find((x) => x.id === m.value);
      p.replaceChildren(h('option', { value: '' }, 'Sin protocolo'),
        ...(mod?.protocols || []).map((x) => h('option', { value: x.id }, x.name || x.id)));
    };
    m.addEventListener('change', fillProtocols);
    fillProtocols();
    const field = (label, id, el) => h('div', { class: 'field' }, h('label', { for: id }, label), el);

    formSlot.replaceChildren(h('form', {
      class: 'card form',
      onsubmit: async (e) => {
        e.preventDefault();
        msg.replaceChildren();
        save.disabled = true;
        try {
          const s = await api.createSession({
            athlete_id: a.value, station_id: st.value, module_id: m.value,
            protocol_id: p.value || null, notes: notes.value.trim() || null,
          });
          toast('Sesión creada', 'ok');
          location.hash = `#/sesiones/${s.id}`;
        } catch (err) {
          msg.append(errorBox(err));
          save.disabled = false;
        }
      },
    },
    h('h2', {}, 'Nueva sesión'),
    h('div', { class: 'grid grid-2' },
      field('Atleta', 's-athlete', a), field('Estación', 's-station', st),
      field('Módulo', 's-module', m), field('Protocolo', 's-protocol', p)),
    field('Notas', 's-notes', notes),
    h('p', { class: 'hint' }, 'Se crea parada. Podrás iniciarla y pararla desde la propia sesión.'),
    msg,
    h('div', { class: 'actions' }, save,
      h('button', { class: 'btn', type: 'button', onclick: () => formSlot.replaceChildren() }, 'Cancelar'))));
  }

  root.append(
    h('div', { class: 'toolbar' }, fAthlete, fStatus, h('span', { class: 'grow' }),
      h('button', { class: 'btn btn-primary', type: 'button', onclick: openForm }, 'Nueva sesión')),
    errorSlot, formSlot, h('section', { class: 'card' }, tableBox));
  fAthlete.addEventListener('change', load);
  fStatus.addEventListener('change', load);
  if (query.get('nueva')) openForm();
  return every(load, 5000);
}
