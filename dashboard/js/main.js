import { api, clearKey, ApiError } from './api.js';
import { h, clear, errorBox } from './dom.js';
import { loginView } from './views/login.js';
import { panelView } from './views/panel.js';
import { athletesView } from './views/athletes.js';
import { stationsView } from './views/stations.js';
import { sessionsView } from './views/sessions.js';
import { sessionView } from './views/session.js';
import { modulesView } from './views/modules.js';

const NAV = [
  ['panel', '#/', 'Panel'],
  ['sesiones', '#/sesiones', 'Sesiones'],
  ['atletas', '#/atletas', 'Atletas'],
  ['estaciones', '#/estaciones', 'Estaciones'],
  ['modulos', '#/modulos', 'Módulos'],
];

const ROUTES = [
  { re: /^\/$/, nav: 'panel', title: 'Panel', view: panelView },
  { re: /^\/sesiones$/, nav: 'sesiones', title: 'Sesiones', view: sessionsView },
  { re: /^\/sesiones\/([0-9a-fA-F-]{36})$/, nav: 'sesiones', title: 'Sesión', view: sessionView },
  { re: /^\/atletas$/, nav: 'atletas', title: 'Atletas', view: athletesView },
  { re: /^\/estaciones$/, nav: 'estaciones', title: 'Estaciones', view: stationsView },
  { re: /^\/modulos$/, nav: 'modulos', title: 'Módulos', view: modulesView },
];

const app = document.getElementById('app');
let shell = null; // { nav, title, view }
let dispose = null;
let authed = false;

function buildShell() {
  const navEl = h('nav', { class: 'nav', 'aria-label': 'Principal' },
    NAV.map(([id, href, label]) => h('a', { href, 'data-nav': id }, label)));
  const title = h('h1', { id: 'page-title' }, '');
  const view = h('main', { id: 'view', tabindex: '-1' });
  const root = h('div', { class: 'shell' },
    h('aside', { class: 'sidebar' },
      h('a', { class: 'brand', href: '#/' }, h('span', { class: 'brand-mark', 'aria-hidden': 'true' }), 'Fitness Lab'),
      navEl,
      h('div', { class: 'sidebar-foot' },
        h('button', { class: 'btn btn-ghost btn-block', type: 'button', onclick: logout }, 'Salir'))),
    h('div', { class: 'content' },
      h('header', { class: 'topbar' }, title),
      view));
  clear(app);
  app.append(root);
  return { nav: navEl, title, view };
}

function logout() {
  clearKey();
  authed = false;
  shell = null;
  location.hash = '#/login';
}

async function ensureAccess() {
  if (authed) return true;
  try {
    await api.modules(); // comprueba la clave (o que el servidor no exija ninguna)
    authed = true;
    return true;
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) return false;
    throw err;
  }
}

async function render() {
  dispose?.();
  dispose = null;
  const [path, qs = ''] = (location.hash.slice(1) || '/').split('?');

  if (path === '/login') {
    shell = null;
    authed = false;
    clear(app);
    app.append(loginView(() => {
      authed = true;
      location.hash = '#/';
    }));
    return;
  }

  let ok;
  try {
    ok = await ensureAccess();
  } catch (err) {
    clear(app);
    app.append(h('div', { class: 'login-wrap' }, h('div', { class: 'card login' },
      h('h2', {}, 'Sin conexión'), errorBox(err),
      h('button', { class: 'btn', type: 'button', onclick: () => location.reload() }, 'Reintentar'))));
    return;
  }
  if (!ok) {
    location.hash = '#/login';
    return;
  }

  const route = ROUTES.find((r) => r.re.test(path));
  if (!shell) shell = buildShell();
  shell.nav.querySelectorAll('a').forEach((a) => {
    if (a.dataset.nav === route?.nav) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  });
  shell.title.textContent = route ? route.title : 'No encontrado';
  document.title = `${route ? route.title : 'No encontrado'} · Fitness Lab`;
  clear(shell.view);
  if (!route) {
    shell.view.append(h('div', { class: 'card' }, h('p', {}, 'Esa página no existe. '),
      h('a', { href: '#/' }, 'Volver al panel')));
    return;
  }
  const params = route.re.exec(path).slice(1);
  const query = new URLSearchParams(qs);
  try {
    dispose = (await route.view(shell.view, { params, query })) || null;
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) {
      logout();
      return;
    }
    shell.view.append(errorBox(err));
  }
}

window.addEventListener('hashchange', render);
render();
