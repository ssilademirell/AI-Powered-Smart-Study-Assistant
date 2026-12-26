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
  document.querySelectorAll('[data-exit]').forEach(link => link.addEventListener('click', async event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey) return;
    const target = event.currentTarget.href;
    event.preventDefault();
    await pending;
    if ($('#saving').dataset.failed && !confirm('Some answers could not be saved. Leave anyway?')) return;
    location.assign(target);
  }));
  draft.addEventListener('change', () => {
    const body = new FormData(draft);
    $('#saving').textContent = 'Saving…';
    pending = pending.then(async () => {
      const response = await fetch(draft.dataset.draft, {
        method: 'POST',
        body
      });
      if (response.status !== 204) throw Error();
      delete $('#saving').dataset.failed;
      $('#saving').textContent = 'Saved';
    }).catch(() => {
      $('#saving').dataset.failed = '1';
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
  if (form.matches('[data-upload]') && $('[data-upload-course]')) {
    form.action = '/courses/' + $('[data-upload-course]').value + '/materials';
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


// Keep the main study actions on the same material.
const quizSource = $('[data-quiz] select[name=material_id]');
function syncTools() {
  if (!quizSource) return;
  const selected = quizSource.selectedOptions[0];
  const bar = $('.tool-bar');
  const home = $('a',bar);
  home.href = '/courses/' + selected.dataset.course + '/materials';
  home.textContent = '← ' + selected.dataset.name;
  bar.querySelectorAll('[data-tool]').forEach(link => {
    link.href = link.href.replace(/(material_id=|materials\/|assistant\/)\d+/, (_, prefix) => prefix + selected.value);
  });
}
quizSource?.addEventListener('change',syncTools);
syncTools();
document.querySelectorAll('[data-deck] select, [data-deck] input[name=scope]').forEach(field =>
  field.addEventListener('change', () => field.form.requestSubmit()));
// Flip a flashcard between its question and answer.
document.addEventListener('click', event => {
  const control = event.target.closest('[data-flip]');
  if (control) control.closest('.flip').classList.toggle('is-flipped');
});

document.querySelectorAll('.picker').forEach(picker => {
  function showPreview() {
    $('.preview',picker).textContent = $('input:checked',picker).dataset.preview;
  }
  picker.addEventListener('change',showPreview);
  showPreview();
});
const uploadChoice = $('.upload-choice');
if (uploadChoice) {
  uploadChoice.hidden = false;
  function showUpload(kind) {
    $('#pdfUploadForm').hidden = kind !== 'pdf';
    $('#textNoteForm').hidden = kind !== 'note';
    uploadChoice.querySelectorAll('button').forEach(button => {
      button.setAttribute('aria-pressed', String(button.dataset.kind === kind));
    });
  }
  showUpload('pdf');
  uploadChoice.addEventListener('click',event => {
    const button = event.target.closest('[data-kind]');
    if (button) showUpload(button.dataset.kind);
  });
}

const finder = $('#finder');
let searchTimer;
let searchRequest;
async function findMaterials() {
  const results = $('#matches');
  searchRequest?.abort();
  searchRequest = new AbortController();
  const value = $('input',finder).value.trim();
  try {
    const res = await fetch('/find-materials?q=' + encodeURIComponent(value), {signal: searchRequest.signal});
    if (!res.ok || res.redirected) throw Error();
    const html = await res.text();
    if ($('input',finder).value.trim() === value) results.innerHTML=html;
  } catch (err) {
    if (err.name !== 'AbortError') results.textContent = 'Could not load your materials. Refresh to try again.';
  }
}
function openDialog(dialog) {
  if (dialog.open) return;
  dialog.showModal();
  if (dialog === finder) {
    $('input',finder).select();
    $('#matches').textContent='Loading…';
    findMaterials();
  }
}
document.querySelectorAll('[data-open]').forEach(button => {
  button.addEventListener('click',() => openDialog(document.getElementById(button.dataset.open)));
});
document.querySelectorAll('dialog').forEach(dialog => {
  $('[data-close]',dialog).addEventListener('click',() => dialog.close());
  dialog.addEventListener('click',e => {
    if (e.target !== dialog) return;
    const r = dialog.getBoundingClientRect();
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) dialog.close();
  });
});
if (finder) {
  $('input',finder).addEventListener('input',() => {
    searchRequest?.abort();
    $('#matches').textContent='Searching…';
    clearTimeout(searchTimer);
    searchTimer = setTimeout(findMaterials,140);
  });
  document.addEventListener('keydown',e => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k' && !$('dialog[open]')) {
      e.preventDefault();
      openDialog(finder);
    }
  });
}
const passage = $('#passage');
let passageRequest;
document.querySelectorAll('[data-context]').forEach(link => {
  link.addEventListener('click',async event => {
    if (!passage || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    passageRequest?.abort();
    passageRequest = new AbortController();
    const body = $('p',passage);
    const title = $('h2',passage);
    $('a',passage).href = link.href;
    title.textContent = 'Source';
    body.textContent = 'Finding the passage…';
    openDialog(passage);
    try {
      const response = await fetch(link.dataset.context+'?context=1',{signal: passageRequest.signal});
      if (!response.ok || response.redirected) throw Error();
      const data = await response.json();
      title.textContent = data.filename + (data.page ? ' · Page '+data.page : '');
      const highlight = document.createElement('mark');
      highlight.textContent = data.quote;
      body.replaceChildren(data.before+' ',highlight,' '+data.after);
    } catch (err) {
      if (err.name !== 'AbortError') body.textContent = 'Open the full source to check the passage.';
    }
  });
});
