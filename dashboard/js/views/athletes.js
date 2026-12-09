import { api } from '../api.js';
import { h, badge, num, toast, emptyState, errorBox, fmtDate } from '../dom.js';

export async function athletesView(root) {
  const tableBox = h('div', {});
  const formSlot = h('div', {});
  const errorSlot = h('div', {});

  async function load() {
    try {
      const athletes = await api.athletes();
      errorSlot.replaceChildren();
      tableBox.replaceChildren(athletes.length
        ? h('div', { class: 'table-wrap' }, h('table', {},
          h('thead', {}, h('tr', {}, ['Alias', 'Sexo', 'Altura', 'Masa', 'Consentimiento', 'Notas', ''].map((t) => h('th', {}, t)))),
          h('tbody', {}, athletes.map((a) => h('tr', {},
            h('td', {}, h('strong', {}, a.alias)),
            h('td', {}, a.sex || '—'),
            h('td', {}, a.height_cm ? `${num(a.height_cm, 1)} cm` : '—'),
            h('td', {}, a.mass_kg ? `${num(a.mass_kg, 1)} kg` : '—'),
            h('td', {}, a.consent_at ? badge(`Firmado ${fmtDate(a.consent_at)}`, 'ok') : badge('Pendiente', 'warn')),
            h('td', { class: 'clip' }, a.notes || ''),
            h('td', { class: 'right' }, h('a', { class: 'btn btn-sm', href: `#/sesiones?atleta=${a.id}` }, 'Sesiones')))))))
        : emptyState('Todavía no hay atletas. Crea el primero con «Nuevo atleta».'));
    } catch (err) {
      errorSlot.replaceChildren(errorBox(err));
    }
  }

  function openForm() {
    const f = {
      alias: h('input', { id: 'f-alias', required: true, maxlength: 80, autocomplete: 'off' }),
      sex: h('select', { id: 'f-sex' }, [['', '—'], ['M', 'Masculino'], ['F', 'Femenino'], ['X', 'Otro']]
        .map(([v, t]) => h('option', { value: v }, t))),
      height: h('input', { id: 'f-height', type: 'number', min: 50, max: 259, step: '0.1', inputmode: 'decimal' }),
      mass: h('input', { id: 'f-mass', type: 'number', min: 20, max: 399, step: '0.1', inputmode: 'decimal' }),
      notes: h('textarea', { id: 'f-notes', rows: 2 }),
      consent: h('input', { id: 'f-consent', type: 'checkbox' }),
    };
    const msg = h('div', {});
    const save = h('button', { class: 'btn btn-primary', type: 'submit' }, 'Guardar atleta');
    const field = (label, id, el, hint) => h('div', { class: 'field' }, h('label', { for: id }, label), el,
      hint ? h('span', { class: 'hint' }, hint) : null);

    formSlot.replaceChildren(h('form', {
      class: 'card form',
      onsubmit: async (e) => {
        e.preventDefault();
        msg.replaceChildren();
        save.disabled = true;
        const body = { alias: f.alias.value.trim() };
        if (f.sex.value) body.sex = f.sex.value;
        if (f.height.value) body.height_cm = Number(f.height.value);
        if (f.mass.value) body.mass_kg = Number(f.mass.value);
        if (f.notes.value.trim()) body.notes = f.notes.value.trim();
        if (f.consent.checked) body.consent_at = new Date().toISOString();
        try {
          await api.createAthlete(body);
          toast(`Atleta «${body.alias}» creado`, 'ok');
          formSlot.replaceChildren();
          await load();
        } catch (err) {
          msg.append(errorBox(err));
        } finally {
          save.disabled = false;
        }
      },
    },
    h('h2', {}, 'Nuevo atleta'),
    h('div', { class: 'grid grid-2' },
      field('Alias *', 'f-alias', f.alias, 'Usa un alias, no el nombre real (minimización de datos).'),
      field('Sexo', 'f-sex', f.sex),
      field('Altura (cm)', 'f-height', f.height),
      field('Masa (kg)', 'f-mass', f.mass)),
    field('Notas', 'f-notes', f.notes),
    h('label', { class: 'check', for: 'f-consent' }, f.consent,
      h('span', {}, 'El atleta ha firmado el consentimiento informado (RGPD) para grabar vídeo y guardar sus datos.')),
    msg,
    h('div', { class: 'actions' }, save,
      h('button', { class: 'btn', type: 'button', onclick: () => formSlot.replaceChildren() }, 'Cancelar'))));
    f.alias.focus();
  }

  root.append(
    h('div', { class: 'toolbar' },
      h('p', { class: 'muted grow' }, 'Personas que realizan las sesiones. Sin consentimiento firmado no deberías grabarlas.'),
      h('button', { class: 'btn btn-primary', type: 'button', onclick: openForm }, 'Nuevo atleta')),
    errorSlot, formSlot, h('section', { class: 'card' }, tableBox));
  await load();
}
