import { api, setKey, clearKey } from '../api.js';
import { h, errorBox } from '../dom.js';

export function loginView(onDone) {
  const input = h('input', {
    id: 'key', type: 'password', autocomplete: 'current-password', required: true,
    placeholder: 'Clave de acceso', 'aria-describedby': 'key-help',
  });
  const msg = h('div', { 'aria-live': 'polite' });
  const btn = h('button', { class: 'btn btn-primary btn-block', type: 'submit' }, 'Entrar');

  const form = h('form', {
    class: 'stack',
    onsubmit: async (e) => {
      e.preventDefault();
      msg.replaceChildren();
      btn.disabled = true;
      setKey(input.value.trim());
      try {
        await api.modules();
        onDone();
      } catch (err) {
        clearKey();
        msg.append(errorBox(err));
        input.select();
      } finally {
        btn.disabled = false;
      }
    },
  },
  h('label', { for: 'key' }, 'Clave de acceso'),
  input,
  h('p', { id: 'key-help', class: 'hint' },
    'Es el valor de API_KEY del fichero .env del servidor. Se guarda solo mientras la pestaña esté abierta.'),
  msg, btn);

  return h('div', { class: 'login-wrap' },
    h('div', { class: 'card login' },
      h('div', { class: 'brand brand-lg' }, h('span', { class: 'brand-mark', 'aria-hidden': 'true' }), 'Fitness Lab'),
      h('p', { class: 'muted' }, 'Laboratorio deportivo · plataforma de gestión'),
      form));
}
