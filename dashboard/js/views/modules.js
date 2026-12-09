import { api } from '../api.js';
import { h, badge, emptyState } from '../dom.js';

const LEVEL = { rep: 'repetición', trial: 'serie', session: 'sesión' };
const BETTER = { higher: 'más es mejor', lower: 'menos es mejor', none: '—' };

export async function modulesView(root) {
  const modules = await api.modules();
  root.append(
    h('p', { class: 'muted' }, 'Cada módulo aporta la lógica de una disciplina. Añadir uno nuevo no toca el núcleo.'),
    modules.length
      ? h('div', { class: 'grid grid-2 align-start' }, modules.map((m) => h('article', { class: 'card' },
        h('div', { class: 'card-head' }, h('h2', {}, m.name), badge(`v${m.version}`)),
        h('dl', { class: 'kv' },
          h('dt', {}, 'Identificador'), h('dd', {}, m.id),
          h('dt', {}, 'Perfil de captura'), h('dd', {}, m.edge_profile || '—'),
          h('dt', {}, 'Sensores'), h('dd', {}, (m.requires?.sensors || []).join(', ') || '—'),
          h('dt', {}, 'GPU'), h('dd', {}, m.requires?.gpu ? 'Sí' : 'No')),
        h('h3', {}, 'Protocolos'),
        (m.protocols || []).length
          ? h('ul', { class: 'chips' }, m.protocols.map((p) => h('li', {}, p.name || p.id)))
          : emptyState('Sin protocolos.'),
        h('h3', {}, 'Métricas'),
        (m.metrics || []).length
          ? h('div', { class: 'table-wrap' }, h('table', { class: 'compact' },
            h('thead', {}, h('tr', {}, ['Métrica', 'Unidad', 'Nivel', 'Mejor'].map((t) => h('th', {}, t)))),
            h('tbody', {}, m.metrics.map((x) => h('tr', {},
              h('td', {}, x.name), h('td', {}, x.unit || '—'), h('td', {}, LEVEL[x.level] || x.level),
              h('td', {}, BETTER[x.better] || x.better))))))
          : emptyState('Sin métricas.'))))
      : h('div', { class: 'card' }, emptyState('No hay módulos cargados.')));
}
