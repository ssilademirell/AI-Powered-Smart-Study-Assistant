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
  const file = $('input[type=file]', form)?.files[0];
  if (file && file.size > 10 * 1024 * 1024) {
    event.preventDefault();
    alert('Choose a PDF under 10 MB.');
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
