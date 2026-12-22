const $ = (selector, root = document) => root.querySelector(selector);
const nav = $('#sidebar');

function menu(open) {
  nav.classList.toggle('open', open);
  $('#menu').setAttribute('aria-expanded', String(open));
  $('#scrim').hidden = !open;
  (open ? $('a', nav) : $('#menu')).focus();
}
$('#menu')?.addEventListener('click', () => menu(true));
$('#scrim')?.addEventListener('click', () => menu(false));
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && nav?.classList.contains('open')) menu(false);
});
$('.theme')?.addEventListener('click', () => {
  const html = document.documentElement;
  html.dataset.theme = html.dataset.theme === 'dark' ? 'light' : 'dark';
  try {
    localStorage.setItem('study-theme', html.dataset.theme);
  } catch {}
});

function reveal() {
  const target = document.getElementById(location.hash.slice(1));
  if (target?.tagName === 'DETAILS') target.open = true;
}
reveal();
window.addEventListener('hashchange', reveal);
document.querySelectorAll('[data-epoch]').forEach(el => {
  el.textContent = new Date(Number(el.dataset.epoch) * 1000).toLocaleString();
});

const draft = $('[data-draft]');
let pending = Promise.resolve();
if (draft) {
  document.querySelector('[data-exit]')?.addEventListener('click', async event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey) return;
    const target = event.currentTarget.href;
    event.preventDefault();
    await pending;
    location.assign(target);
  });
  draft.addEventListener('change', () => {
    const body = new FormData(draft);
    $('#saving').textContent = 'Saving…';
    pending = pending.then(async () => {
      const response = await fetch(draft.dataset.draft, {
        method: 'POST',
        body
      });
      if (response.status !== 204) throw Error();
      $('#saving').textContent = 'Saved';
    }).catch(() => {
      $('#saving').textContent = 'Unable to save. Stay on this page.';
    });
  });
}
document.addEventListener('submit', async event => {
  const form = event.target;
  const message = form.dataset.confirm || (form.hasAttribute('data-remove') && 'Delete this topic?');
  if (message && !confirm(message)) {
    event.preventDefault();
    return;
  }
  if (form.dataset.go) {
    event.preventDefault();
    location.assign(form.dataset.go + form.elements.material_id.value + (form.dataset.tail || ''));
    return;
  }
  if (form.hasAttribute('data-rate')) {
    event.preventDefault();
    const body = new FormData(form, event.submitter);
    const status = $('[role=status]', form);
    form.querySelectorAll('button').forEach(el => el.disabled = true);
    try {
      const response = await fetch(form.action, {
        method: 'POST',
        body
      });
      const result = await response.json();
      if (!result.success) throw Error();
      status.textContent = 'Next review · ' + result.due_at + ' UTC';
      location.reload();
    } catch {
      status.textContent = 'Could not save this review. Please try again.';
      form.querySelectorAll('button').forEach(el => el.disabled = false);
    }
    return;
  }
  const files = Array.from($('input[type=file]', form)?.files || []);
  if (files.length > 5 || files.some(file => file.size > 10 * 1024 * 1024)) {
    event.preventDefault();
    alert('Choose up to five PDFs, each under 10 MB.');
    return;
  }
  if (form.method === 'post' && event.submitter) {
    if (form.dataset.busy) {
      event.preventDefault();
      return;
    }
    form.dataset.busy = 'true';
    event.submitter.textContent = 'Working…';
    event.submitter.setAttribute('aria-busy', 'true');
  }
});
window.addEventListener('pageshow', e => {
  if (e.persisted && $('[data-busy]')) location.reload();
});
const countdown = $('[data-deadline]'),
  timer = $('[data-timer]');

function clock(seconds) {
  return Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0');
}
if (countdown) {
  const tick = () => {
    const seconds = Math.ceil(Number(countdown.dataset.deadline) - Date.now() / 1000);
    countdown.textContent = clock(Math.max(0, seconds));
    if (seconds <= 0) location.reload();
  };
  tick();
  setInterval(tick, 1000);
}
if (timer) {
  const key = 'focus-clock-' + timer.dataset.run;
  let left = Number(timer.dataset.timer),
    until = 0;
  try {
    const saved = JSON.parse(sessionStorage.getItem(key));
    if (saved) {
      left = saved.left;
      until = saved.until;
    }
  } catch {}

  function refresh() {
    if (until) left = Math.max(0, Math.ceil((until - Date.now()) / 1000));
    timer.textContent = left ? (until ? 'Pause ' : 'Start timer · ') + clock(left) : 'Time is up';
    timer.disabled = !left;
  }
  timer.addEventListener('click', () => {
    refresh();
    until = until ? 0 : Date.now() + left * 1000;
    try {
      sessionStorage.setItem(key, JSON.stringify({
        until,
        left
      }));
    } catch {}
    refresh();
  });
  refresh();
  setInterval(refresh, 500);
}

document.querySelectorAll('[data-sources]').forEach(panel => {
  const select = panel.closest('form').querySelector('select[name=material_id]');
  const choices = Array.from(panel.querySelectorAll('input'));
  function syncSources() {
    const primary = select?.selectedOptions[0];
    let total = 0;
    for (const box of choices) {
      const exclude = primary && (box.value === primary.value || box.dataset.course !== primary.dataset.course);
      box.parentElement.hidden = !!exclude;
      if (exclude) box.checked = false;
      else total++;
    }
    const count = choices.filter(box => box.checked).length;
    panel.hidden = !total;
    for (const box of choices) {
      box.disabled = box.parentElement.hidden || (count >= 4 && !box.checked);
    }
    panel.querySelector('summary').textContent = count ? (count + 1) + ' materials selected' : 'Include other materials';
  }
  select?.addEventListener('change', syncSources);
  panel.addEventListener('change', syncSources);
  syncSources();
});

document.addEventListener('keydown', event => {
  if (!event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || event.repeat ||
      !/^[1-4]$/.test(event.key) || event.target.matches('textarea,select,[contenteditable=true],input:not([type=radio])')) return;
  const choices = document.querySelectorAll('[data-step=question] input[type=radio]');
  const choice = choices[Number(event.key) - 1];
  if (choice) {
    event.preventDefault();
    choice.focus();
    choice.click();
  }
});
