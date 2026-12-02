const main = document.querySelector('#main');
const nav = document.querySelector('#navigation');
const logout = document.querySelector('#logout');
const dialog = document.querySelector('#dialog');
const toast = document.querySelector('#toast');

let session;
let tab = 'users';
let toastTimer;
let page = 1;
let filters = {search: '', active: '', certificate: ''};
let selectedUser = '';
let selectedPath = '';
let selectedType = 'folder';
let draft = new Map();

function el(tag, props = {}, ...children) {
  const element = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith('on')) element.addEventListener(key.slice(2), value);
    else if (key === 'class') element.className = value;
    else if (key.startsWith('aria-')) element.setAttribute(key, value);
    else element[key] = value;
  }
  element.append(...children.flat().filter(value => value != null));
  return element;
}

function notify(message, error = false) {
  clearTimeout(toastTimer);
  toast.textContent = message;
  toast.classList.toggle('error', error);
  toast.hidden = false;
  toastTimer = setTimeout(() => { toast.hidden = true; }, error ? 8500 : 4500);
}

async function api(path, method = 'GET', body, raw = false) {
  const response = await fetch('/api/v1' + path, {
    method,
    headers: {
      ...(body === undefined ? {} : {'Content-Type': 'application/json'}),
      ...(session?.csrf && method !== 'GET' ? {'X-CSRF-Token': session.csrf} : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: 'no-store',
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.detail || `HTTP ${response.status}`);
  }
  return raw ? response : response.status === 204 ? null : response.json();
}

function action(label, callback, options = {}) {
  const button = el('button', {type: 'button', class: options.class || '', disabled: options.disabled || false}, label);
  button.onclick = async () => {
    button.disabled = true;
    try { await callback(); }
    catch (error) { notify(error.message, true); }
    finally { button.disabled = options.disabled || false; }
  };
  return button;
}

function field(title, control) {
  return el('label', {}, title, control);
}

function input(name, attrs = {}) {
  return el('input', {name, ...attrs});
}

function select(name, values, current = '') {
  const control = el('select', {name});
  for (const [value, label] of values) control.add(el('option', {value}, label));
  control.value = current;
  return control;
}

function form(fields, label, callback, cancel = false) {
  const submit = el('button', {type: 'submit'}, label);
  const component = el('form', {class: 'stack'}, fields, el('div', {class: 'toolbar'}, submit,
    cancel ? action('Отмена', () => dialog.close(), {class: 'secondary'}) : null));
  component.onsubmit = async event => {
    event.preventDefault();
    submit.disabled = true;
    try { await callback(Object.fromEntries(new FormData(component))); }
    catch (error) { notify(error.message, true); }
    finally { submit.disabled = false; }
  };
  return component;
}

function modal(title, ...children) {
  dialog.replaceChildren(el('h2', {}, title), ...children);
  if (!dialog.open) dialog.showModal();
}

function confirm(title, detail, callback) {
  modal(title, el('p', {}, detail), el('div', {class: 'toolbar'},
    action('Подтвердить', async () => { await callback(); dialog.close(); }, {class: 'danger'}),
    action('Отмена', () => dialog.close(), {class: 'secondary'})));
}

function table(headers, rows, empty) {
  if (!rows.length) return el('p', {class: 'muted'}, empty);
  return el('div', {class: 'table'}, el('table', {},
    el('thead', {}, el('tr', {}, headers.map(title => el('th', {scope: 'col'}, title)))),
    el('tbody', {}, rows.map(row => el('tr', {}, row.map(value => el('td', {}, value)))))));
}

const certificateLabels = {
  none: 'Нет сертификата', active: 'Активен', suspended: 'Приостановлен', revoked: 'Отозван', expired: 'Истёк',
};
const date = value => value ? new Date(value * 1000).toLocaleString('ru-RU') : '—';
const jobLabels = {queued: 'В очереди', running: 'Выполняется', done: 'Готово', failed: 'Ошибка'};
const size = value => value >= 2 ** 30 ? `${(value / 2 ** 30).toFixed(1)} ГиБ` : `${(value / 2 ** 20).toFixed(1)} МиБ`;

function login() {
  nav.hidden = true;
  logout.hidden = true;
  main.replaceChildren(el('section', {class: 'card auth'}, el('h1', {}, 'Вход'),
    form([
      field('Логин', input('u', {required: true, autocomplete: 'username'})),
      field('Пароль', input('p', {required: true, type: 'password', autocomplete: 'current-password'})),
      field('Код TOTP или код восстановления', input('code', {autocomplete: 'one-time-code'})),
    ], 'Войти', async values => {
      session = await api('/auth/login', 'POST', values);
      await route();
    })));
}

async function enroll() {
  const setup = await api('/auth/2fa/setup', 'POST', {});
  logout.hidden = false;
  nav.hidden = true;
  const image = el('img', {class: 'qr', alt: 'QR-код для приложения-аутентификатора',
    src: `data:image/svg+xml;charset=utf-8,${encodeURIComponent(setup.qr_svg)}`});
  main.replaceChildren(el('section', {class: 'card auth'}, el('h1', {}, 'Настройка 2FA'),
    el('p', {}, 'Отсканируйте QR-код в приложении-аутентификаторе или введите ключ вручную.'),
    image, el('p', {class: 'path'}, setup.secret),
    form([field('Код из приложения', input('code', {required: true, inputMode: 'numeric',
      pattern: '[0-9]{6}', autocomplete: 'one-time-code'}))], 'Подтвердить', async values => {
      const result = await api('/auth/2fa/confirm', 'POST', values);
      session = result;
      main.replaceChildren(el('section', {class: 'card auth'}, el('h1', {}, 'Коды восстановления'),
        el('p', {}, 'Сохраните эти одноразовые коды в безопасном месте.'),
        el('ul', {class: 'codes'}, result.recovery_codes.map(code => el('li', {}, code))),
        action('Продолжить', route)));
    })));
}

async function downloadCertificate(user) {
  const response = await api(`/users/${user.id}/certificates/issue`, 'POST', {}, true);
  const blob = URL.createObjectURL(await response.blob());
  const filename = response.headers.get('Content-Disposition')?.match(/filename="([^"]+)"/)?.[1];
  const link = el('a', {href: blob, download: filename || 'netstorage.zip'});
  link.click();
  setTimeout(() => URL.revokeObjectURL(blob), 1500);
  await renderUsers();
  const password = response.headers.get('X-PKCS12-Password');
  if (password) modal('Пароль для admin.p12', el('p', {class: 'path'}, password),
    action('Закрыть', () => dialog.close()));
  else notify('Сертификат выпущен. ZIP доступен при выпуске.');
}

function userForm(user) {
  const edit = Boolean(user);
  modal(edit ? 'Редактировать пользователя' : 'Новый пользователь', form([
    field('Логин', input('username', {required: true, value: user?.username || '', pattern: '[a-z][a-z0-9_\\-]{0,30}'})),
    field(edit ? 'Новый пароль' : 'Пароль', input('password', {
      type: 'password', required: !edit, minLength: 15, maxLength: 128, autocomplete: 'new-password',
    })),
  ], 'Сохранить', async values => {
    if (!values.password) delete values.password;
    await api(edit ? `/users/${user.id}` : '/users', edit ? 'PATCH' : 'POST', values);
    dialog.close();
    if (edit && user.id === session.id && (values.username !== user.username || values.password)) {
      session = null;
      login();
    } else await renderUsers();
  }, true));
}

async function renderUsers() {
  const query = new URLSearchParams({page: String(page)});
  for (const [key, value] of Object.entries(filters)) if (value) query.set(key, value);
  const result = await api(`/users?${query}`);
  if (tab !== 'users') return;
  const search = input('search', {placeholder: 'Логин', value: filters.search, 'aria-label': 'Поиск по логину'});
  const active = select('active', [['', 'Все статусы'], ['true', 'Активные'], ['false', 'Заблокированные']], filters.active);
  const cert = select('certificate', [['', 'Все сертификаты'], ...Object.entries(certificateLabels)], filters.certificate);
  const controls = el('form', {class: 'toolbar'}, search, active, cert, el('button', {type: 'submit'}, 'Найти'),
    action('Создать пользователя', () => userForm(null), {class: 'secondary'}));
  controls.onsubmit = event => {
    event.preventDefault();
    filters = Object.fromEntries(new FormData(controls));
    page = 1;
    renderUsers().catch(error => notify(error.message, true));
  };
  const rows = result.items.map(user => {
    const certificate = user.certificate_status || 'none';
    const protectedUser = user.role === 'admin';
    const actions = [action('Изменить', () => userForm(user), {class: 'secondary'})];
    if (certificate === 'active' || certificate === 'suspended') {
      actions.push(action('Отозвать', () => confirm('Отозвать сертификат?', protectedUser
        ? 'Вход в панель потребует выпуска нового сертификата с сервера.'
        : user.username, async () => {
        await api(`/certificates/${user.certificate_id}/revoke`, 'POST', {});
        if (protectedUser) { session = null; login(); }
        else await renderUsers();
      }), {class: 'secondary'}));
    } else if (user.is_active) actions.push(action('Выпустить ZIP', () => downloadCertificate(user)));
    if (!protectedUser) {
      actions.push(action(user.is_active ? 'Блокировать' : 'Разблокировать', async () => {
        await api(`/users/${user.id}`, 'PATCH', {is_active: !user.is_active});
        await renderUsers();
      }, {class: 'secondary'}));
      actions.push(action('Удалить', () => confirm('Удалить пользователя?',
        `Учётная запись ${user.username} будет удалена, личная папка будет архивирована.`, async () => {
          await api(`/users/${user.id}`, 'DELETE');
          await renderUsers();
        }), {class: 'danger'}));
    }
    const display = certificateLabels[certificate] + (user.certificate_expires_at ? ` · ${date(user.certificate_expires_at)}` : '');
    return [user.username, protectedUser ? 'Администратор' : 'Пользователь', user.is_active ? 'Активен' : 'Заблокирован',
      display, el('div', {class: 'toolbar'}, actions)];
  });
  main.replaceChildren(el('h1', {}, 'Пользователи'), el('section', {class: 'card'}, controls,
    table(['Логин', 'Роль', 'Статус', 'Сертификат', 'Действия'], rows, 'Пользователи не найдены'),
    result.has_more || page > 1 ? el('div', {class: 'toolbar'},
      action('Назад', async () => { page--; await renderUsers(); }, {disabled: page === 1, class: 'secondary'}),
      action('Далее', async () => { page++; await renderUsers(); }, {disabled: !result.has_more, class: 'secondary'})) : null));
}

function waitJob(identifier, meter) {
  let progress = -1;
  return (async () => {
    while (true) {
      const job = await api(`/jobs/${identifier}?wait=12&progress=${progress}`);
      progress = job.progress;
      meter.textContent = `${jobLabels[job.status]} · ${progress}%`;
      if (job.status === 'done') return;
      if (job.status === 'failed') throw new Error(job.error || 'Операция завершилась ошибкой.');
    }
  })();
}

function treeNode(item, parent, tree, details) {
  const path = parent && item.name ? `${parent}/${item.name}` : item.name;
  const branch = el('ul', {hidden: true});
  const folder = item.type === 'folder';
  const chosen = action(path ? item.name : 'storage', async () => {
    selectedPath = path;
    selectedType = item.type;
    tree.querySelector('[aria-current]')?.removeAttribute('aria-current');
    chosen.setAttribute('aria-current', 'true');
    await details();
  });
  if (path === selectedPath) chosen.setAttribute('aria-current', 'true');
  const expand = async () => {
    if (!branch.hidden) {
      branch.hidden = true;
      toggle.textContent = '▸';
    } else {
      const children = await api(`/fs/tree?path=${encodeURIComponent(path)}`);
      branch.replaceChildren(...children.map(child => treeNode(child, path, tree, details).node));
      branch.hidden = false;
      toggle.textContent = '▾';
    }
    toggle.setAttribute('aria-expanded', String(!branch.hidden));
  };
  const toggle = folder ? action('▸', expand, {class: 'toggle'}) : null;
  toggle?.setAttribute('aria-label', `Показать содержимое ${item.name || 'storage'}`);
  toggle?.setAttribute('aria-expanded', 'false');
  if (folder && !item.has_children && path) toggle.disabled = true;
  return {node: el('li', {}, toggle, chosen, branch), expand};
}

function queueGrant(id, path, access) {
  draft.set(JSON.stringify([id, path]), {user_id: id, path, access});
}

async function refreshFiles(path = '') {
  selectedPath = path;
  selectedType = 'folder';
  if (tab === 'files') await renderFiles();
}

async function renderFiles() {
  const accounts = [];
  for (let number = 1; ; number++) {
    const result = await api(`/users?active=true&page=${number}`);
    accounts.push(...result.items.filter(user => user.role === 'user'));
    if (!result.has_more) break;
  }
  if (!accounts.some(user => String(user.id) === selectedUser)) selectedUser = String(accounts[0]?.id || '');
  if (tab !== 'files') return;
  const details = el('div');
  const hierarchy = el('div', {class: 'tree'});
  const meter = el('p', {class: 'muted', role: 'status'});
  const right = el('section', {class: 'card'});
  const picker = select('user', accounts.map(user => [String(user.id), user.username]), selectedUser);
  picker.setAttribute('aria-label', 'Пользователь для грантов');
  const controls = el('div', {class: 'toolbar'},
    action('Новая папка', () => modal('Новая папка', form([field('Имя', input('name', {required: true}))], 'Создать', async values => {
      const outcome = await api('/fs/mkdir', 'POST', {parent: selectedPath, name: values.name});
      dialog.close();
      await refreshFiles(outcome.path);
    }, true)), {class: 'secondary'}),
    action('Переименовать', () => modal('Переименование', form([field('Имя', input('name', {
      required: true, value: selectedPath.split('/').at(-1),
    }))], 'Сохранить', async values => {
      const outcome = await api('/fs/rename', 'POST', {path: selectedPath, name: values.name});
      dialog.close();
      if (outcome.job_id) await waitJob(outcome.job_id, meter);
      await refreshFiles();
    }, true)), {class: 'secondary'}),
    action('Удалить', () => confirm('Удалить объект?', selectedPath, async () => {
      const outcome = await api('/fs/delete', 'POST', {path: selectedPath});
      if (outcome.job_id) await waitJob(outcome.job_id, meter);
      await refreshFiles();
    }), {class: 'danger'}));
  const [newDir, rename, remove] = controls.children;
  async function showDetails() {
    const path = selectedPath;
    newDir.hidden = selectedType !== 'folder';
    rename.hidden = remove.hidden = !path;
    const permissions = await api(`/fs/permissions?path=${encodeURIComponent(path)}`);
    if (selectedPath !== path) return;
    details.replaceChildren(el('h3', {class: 'path'}, path || '/'), table(
      ['Субъект', 'Доступ', 'Наследование'], permissions.aces.map(entry => [
        entry.username, aceLabel(entry), entry.flags & 16 ? 'Унаследовано' : entry.flags & 3 ? 'Передаётся потомкам' : 'Этот объект',
      ]), 'Записей нет'));
    await showGrants();
  }
  async function showGrants() {
    const id = Number(selectedUser);
    const grants = id ? await api(`/fs/grants?user=${id}`) : {items: [], drift: []};
    const draftRows = [...draft.values()].map(item => [
      accounts.find(user => user.id === item.user_id)?.username || String(item.user_id),
      item.path, item.access === null ? 'Отозвать' : item.access === 'rw' ? 'Чтение и запись' : 'Чтение',
      action('Убрать', () => {
        draft.delete(JSON.stringify([item.user_id, item.path]));
        return showGrants();
      }, {class: 'secondary'}),
    ]);
    right.replaceChildren(el('h2', {}, 'Гранты пользователя'), el('div', {class: 'toolbar'}, picker,
      action('Добавить грант', () => {
        const path = selectedPath;
        const choices = [['ro', 'Чтение'], ...(selectedType === 'folder' ? [['rw', 'Чтение и запись']] : []),
          ['none', 'Нет доступа']];
        modal('Изменить доступ', el('p', {class: 'path'}, path), form([field('Доступ', select('access', choices, 'ro'))],
          'В черновик', async values => {
            queueGrant(id, path, values.access === 'none' ? null : values.access);
            dialog.close();
            await showGrants();
          }, true));
      }, {disabled: !id || !selectedPath})),
      table(['Путь', 'Доступ', 'Потомки', ''], grants.items.map(grant => [
        grant.path, grant.access === 'ro' ? 'Чтение' : 'Чтение и запись', grant.propagated_count,
        action('Отозвать', () => { queueGrant(id, grant.path, null); return showGrants(); }, {class: 'secondary'}),
      ]), 'Явных грантов нет'),
      grants.drift.length ? el('p', {class: 'alert'}, `Проверьте ACL: ${grants.drift.join(', ')}`) : null,
      el('h3', {}, 'Черновик'),
      table(['Пользователь', 'Путь', 'Изменение', ''], draftRows, 'Изменений нет'),
      el('div', {class: 'toolbar'},
        action('Применить и сохранить', async () => {
          const pending = [...draft.values()];
          const changes = pending.filter(item => item.access);
          const deletes = pending.filter(item => !item.access).map(({path, user_id}) => ({path, user_id}));
          const result = await api('/fs/permissions/apply', 'POST', {changes, deletes});
          await waitJob(result.job_id, meter);
          draft.clear();
          await showDetails();
        }, {disabled: !draft.size}),
        action('Сверить ACL', async () => {
          const result = await api('/fs/reconcile', 'POST', {});
          await waitJob(result.job_id, meter);
          await showDetails();
        }, {class: 'secondary'})), meter);
  }
  picker.onchange = () => { selectedUser = picker.value; showGrants().catch(error => notify(error.message, true)); };
  const root = treeNode({name: '', type: 'folder', has_children: true}, '', hierarchy, showDetails);
  hierarchy.append(el('ul', {}, root.node));
  main.replaceChildren(el('h1', {}, 'Файлы и права'), el('div', {class: 'cols'},
    el('section', {class: 'card'}, el('h2', {}, 'Дерево'), controls, hierarchy, details), right));
  await Promise.all([root.expand(), showDetails()]);
}

function aceLabel(entry) {
  const mask = Number(entry.mask);
  const mode = mask & 0x40000 ? 'Управление правами' : mask & 6 ? 'Чтение и запись'
    : mask & 1 ? 'Чтение' : mask & 0x20000 ? 'Чтение прав' : entry.mask;
  return entry.type === 1 ? `Запрет · ${mode}` : mode;
}

async function renderSystem() {
  const [state, logs] = await Promise.all([api('/system/status'), api('/audit?limit=50')]);
  if (tab !== 'system') return;
  const disks = Object.entries(state.disks).map(([name, disk]) => disk ?
    [name === 'system' ? 'Система' : 'Хранилище', size(disk.free), size(disk.total),
      el('span', {class: disk.percent >= 90 ? 'alert' : ''}, `${disk.percent}%`),
      el('progress', {value: disk.percent, max: 100, 'aria-label': 'Заполнение диска'})] :
    [name, 'Недоступен', '—', '—', '—']);
  const certificates = [...Object.entries(state.pki).map(([type, value]) => [type, value]),
    ...state.expiring.map(cert => [cert.username, cert.expires_at])];
  const section = (heading, ...content) => el('section', {class: 'card'}, el('h2', {}, heading), content);
  main.replaceChildren(el('h1', {}, 'Система'), el('div', {class: 'toolbar'}, action('Обновить', renderSystem)),
    el('div', {class: 'cols'}, section('Диски', table(['Том', 'Свободно', 'Всего', 'Занято', ''], disks, 'Нет данных')),
      section('Сервисы', table(['Сервис', 'Состояние', 'Время работы'], Object.entries(state.services).map(([name, service]) => [
        name, service.status === 'ok' ? 'Работает' : 'Недоступен', `${service.uptime} с`,
      ]), 'Нет данных'))),
    section('Сертификаты', table(['Сертификат', 'Действителен до'], certificates.map(([name, expires]) =>
      [name, el('span', {class: expires * 1000 - Date.now() <= 30 * 86400000 ? 'alert' : ''}, date(expires))]), 'Нет данных')),
    section('Сессии SMB', table(['Пользователь', 'Клиент', 'Протокол'], state.sessions.map(item =>
      [item.username || '—', item.remote_machine || item.hostname || '—', item.session_dialect || '—']), 'Активных сессий нет')),
    section('Задания', table(['Задание', 'Тип', 'Статус', 'Ход', 'Ошибка'], state.jobs.map(job =>
      [String(job.id), job.type, jobLabels[job.status], `${job.progress}%`, job.error || '—']), 'Заданий нет')),
    section('Журнал', table(['Время', 'Пользователь', 'Действие', 'Объект', 'IP'], logs.map(entry =>
      [date(entry.created_at), entry.actor, entry.action, entry.target, entry.ip]), 'Записей нет')));
}

async function route() {
  if (!session) return login();
  if (!session.totp_enabled) return enroll();
  nav.hidden = logout.hidden = false;
  for (const button of nav.children) {
    if (button.dataset.tab === tab) button.setAttribute('aria-current', 'page');
    else button.removeAttribute('aria-current');
  }
  await {users: renderUsers, files: renderFiles, system: renderSystem}[tab]();
}

nav.addEventListener('click', event => {
  if (!event.target.dataset.tab || event.target.dataset.tab === tab) return;
  tab = event.target.dataset.tab;
  route().catch(error => notify(error.message, true));
});
logout.addEventListener('click', async () => {
  try {
    await api('/auth/logout', 'POST');
    session = null;
    draft.clear();
    login();
  } catch (error) {
    notify(error.message, true);
  }
});
api('/auth/me').then(identity => { session = identity; return route(); }).catch(() => login());
