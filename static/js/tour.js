// GEÇİCİ KILAVUZ (ekip toplantısı / sunum provası için). İşimiz bitince bu dosya ve base.html'deki <script src="/static/js/tour.js"> satırı silinecek.
// Ekranı kilitlemez: kılavuz açıkken uygulamada her şey tıklanabilir. Sağ alttaki "Kılavuz" düğmesi kaldığı adımdan devam eder.
// Adres çubuğuna ?tur=1 yazmak kılavuzu baştan açar, ?tur=0 sıfırlar.
(function () {
  if (!document.getElementById("sidebar")) return; // giriş ekranında gösterme

  const ST = "study-guide-v2";

  // Canlı demo akışı (~4,5 dk), konuşma metnindeki sırayla.
  // page: adımın sayfası, match: bu sayfada mıyız, sel/has: vurgulanacak öğe, t: başlık, d: açıklama, act: yapılacak iş.
  const ON = {
    dash: { name: "Ana ekran", path: "/dashboard", match: p => p === "/dashboard" },
    asst: { name: "Asistan", path: "/assistant/1", match: p => p.startsWith("/assistant") },
    quiz: { name: "Quiz sonucu", path: "/quizzes/1/result", match: p => /^\/quizzes\/\d+\/result$/.test(p) },
    mist: { name: "Hata defteri", path: "/mistakes", match: p => p.startsWith("/mistakes") },
    prog: { name: "İlerleme", path: "/progress", match: p => p.startsWith("/progress") },
  };
  const STEPS = [
    { on: "dash", sel: ".panel.feature", t: "Bugünün odağı",
      d: "Uygulama ne çalışılacağını ve <b>nedenini</b> söylüyor: Review Transactions, kaçırılan sorular, yaklaşan sınav.",
      act: "Kartı göster." },
    { on: "dash", sel: ".picker", t: "15 dakikalık odak oturumu",
      d: "Süre seçilir, uygulama soruları, kartları ve okumayı bu süreye sığdırır. İlerleme kaydedilir.",
      act: "15 min → Start focus session → ilk soru → Save & exit." },
    { on: "dash", sel: "#sidebar nav", t: "Sol menü",
      d: "Dersler, planlayıcı, hata defteri ve ilerleme tek yerde.",
      act: "Menüyü kısaca göster." },
    { on: "asst", sel: ".bubble", has: "From your materials", t: "Notlardan gelen cevap",
      d: "<b>From your materials</b>: cevap kendi notumuzdan, nottaki cümle birebir alıntılanıyor.",
      act: "ROLLBACK cevabını göster.", miss: "Önce sor: <i>What does ROLLBACK do?</i>" },
    { on: "asst", sel: "a", has: "Open source", t: "Kaynağı aç",
      d: "Cevabın dayandığı yer notta veya PDF'in doğru sayfasında açılıyor.",
      act: "Open source'a bas." },
    { on: "asst", sel: ".bubble", has: "General knowledge", t: "Genel bilgi ayrı gösterilir",
      d: "Notta olmayan konu <b>General knowledge</b> etiketiyle geliyor; neyin dersten geldiği hep belli.",
      act: "Kilitleme sorusunu göster.", miss: "Önce sor: <i>How does locking work?</i>" },
    { on: "asst", sel: ".find-button", t: "Hızlı arama (Ctrl + K)",
      d: "Her sayfadan ders veya dosya bulunur, sonuçtan tek tıkla soru, özet veya quiz.",
      act: "Ctrl + K → \"Database\" yaz." },
    { on: "quiz", sel: ".count", t: "Quiz sonucu: %80",
      d: "Puanı model değil Python hesaplıyor. 5 sorudan 4'ü doğru.",
      act: "Sonucu göster." },
    { on: "quiz", sel: "button, a.btn", has: ["missed question", "focused review"], t: "Kaçırılan soru",
      d: "Yanlış yapılan soru doğru cevabı ve kaynağıyla hata defterine düşüyor.",
      act: "Review 1 missed question / Open focused review'a bas." },
    { on: "mist", sel: "button", has: "Retry", t: "Yeni senaryoyla tekrar",
      d: "Aynı fikir <b>yeni bir senaryoyla</b> soruluyor (Try a new scenario). Ezber değil, anlama.",
      act: "Open source → Try a new scenario." },
    { on: "prog", sel: ".metrics, main .panel", t: "İlerleme: 4/5 → 5/5",
      d: "İlk puan 4/5 kalıyor, son sonuç 5/5 oluyor ve sonraki tekrar planlanıyor.",
      act: "Sonra sunuma dön, slayt 14." },
  ];

  const load = () => { try { return JSON.parse(localStorage.getItem(ST)) || { i: 0, open: false }; } catch { return { i: 0, open: false }; } };
  const save = () => localStorage.setItem(ST, JSON.stringify(state));
  const state = load();
  const q = new URLSearchParams(location.search).get("tur");
  if (q === "1") { state.i = 0; state.open = true; state.min = false; save(); }
  if (q === "0") { state.i = 0; state.open = false; save(); }
  state.i = Math.min(Math.max(state.i | 0, 0), STEPS.length - 1);

  const css = document.createElement("style");
  css.textContent = `
    #gdRing{position:absolute;z-index:9990;pointer-events:none;border:3px dashed #f59e0b;border-radius:12px;
      background:rgba(245,158,11,.07);transition:all .2s;display:none}
    #gdRing span{position:absolute;top:-24px;left:-3px;background:#f59e0b;color:#2a1a00;font:700 11px/1 system-ui,"Segoe UI",sans-serif;
      letter-spacing:.06em;padding:5px 8px;border-radius:6px 6px 6px 0;white-space:nowrap}
    #gdPanel{position:fixed;right:16px;bottom:64px;z-index:9995;width:min(330px,calc(100vw - 32px));
      background:rgba(28,22,8,.86);backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px);
      color:#fff7e6;border:2px dashed #f59e0b;border-radius:14px;padding:12px 14px;
      font:13.5px/1.45 system-ui,"Segoe UI",sans-serif;box-shadow:0 10px 30px rgba(0,0,0,.3);
      opacity:.9;transition:opacity .15s}
    #gdPanel:hover{opacity:1}
    #gdPanel .gd-head{display:flex;align-items:center;gap:6px;margin-bottom:6px}
    #gdPanel .gd-tag{background:#f59e0b;color:#2a1a00;font-weight:700;font-size:11px;letter-spacing:.06em;padding:3px 7px;border-radius:6px}
    #gdPanel .gd-n{color:#fcd34d;font-size:12px}
    #gdPanel .gd-sp{flex:1}
    #gdPanel h3{margin:0 0 4px;font-size:15px;color:#fff}
    #gdPanel p{margin:0 0 6px;color:#fde9c4}
    #gdPanel .gd-act{background:rgba(245,158,11,.18);border-radius:8px;padding:6px 8px;margin:0 0 10px;color:#fff}
    #gdPanel .gd-miss{color:#fcd34d;font-size:12.5px;margin:0 0 8px}
    #gdPanel button,#gdStart{font:inherit;border:0;cursor:pointer;border-radius:8px}
    #gdPanel .gd-ic{background:transparent;color:#fcd34d;padding:2px 6px;font-size:15px}
    #gdPanel .gd-nav{display:flex;gap:6px;align-items:center}
    #gdPanel .gd-prev{background:rgba(255,255,255,.12);color:#fff;padding:6px 10px}
    #gdPanel .gd-next{background:#f59e0b;color:#2a1a00;font-weight:600;padding:6px 12px}
    #gdPanel .gd-bar{height:3px;background:rgba(255,255,255,.15);border-radius:2px;margin:0 0 10px;overflow:hidden}
    #gdPanel .gd-bar i{display:block;height:100%;background:#f59e0b}
    #gdPanel.min p,#gdPanel.min .gd-act,#gdPanel.min .gd-miss,#gdPanel.min .gd-bar{display:none}
    #gdPanel.min h3{margin:0 0 8px;font-size:13.5px}
    #gdStart{position:fixed;right:16px;bottom:16px;z-index:9995;background:rgba(28,22,8,.8);color:#fcd34d;
      border:2px dashed #f59e0b;padding:6px 12px;font-size:13px}
  `;
  document.head.appendChild(css);

  const ring = document.createElement("div"); ring.id = "gdRing"; ring.innerHTML = "<span>KILAVUZ</span>";
  const panel = document.createElement("aside"); panel.id = "gdPanel"; panel.setAttribute("aria-label", "Kılavuz");
  const startBtn = document.createElement("button"); startBtn.id = "gdStart"; startBtn.type = "button";
  document.body.append(ring, panel, startBtn);

  const here = location.pathname;
  let target = null;

  const find = st => {
    const list = [...document.querySelectorAll(st.sel)].filter(el =>
      el.getClientRects().length && !panel.contains(el) && (!st.has || [].concat(st.has).some(h => el.textContent.includes(h))));
    if (st.has) list.sort((a, b) => a.textContent.length - b.textContent.length);
    return list[0] || null;
  };

  function place() {
    if (!state.open || !target || !document.contains(target)) { ring.style.display = "none"; return; }
    const r = target.getBoundingClientRect(), pad = 5;
    const top = Math.max(r.top, 30), bottom = Math.min(r.bottom, innerHeight - 6);
    if (bottom <= top) { ring.style.display = "none"; return; }
    Object.assign(ring.style, { display: "block", left: r.left + scrollX - pad + "px", top: top + scrollY - pad + "px",
      width: r.width + pad * 2 + "px", height: bottom - top + pad * 2 + "px" });
  }

  function go(i) {
    if (i < 0) return;
    if (i >= STEPS.length) { state.i = 0; state.open = false; save(); return render(); } // bitti
    state.i = i; save();
    const pg = ON[STEPS[i].on];
    if (!pg.match(here)) { location.href = pg.path; return; }
    render(true);
  }

  function render(scroll) {
    startBtn.textContent = state.open ? "🧭 Kılavuzu gizle" : (state.i > 0 ? `🧭 Kılavuz (${state.i + 1}/${STEPS.length})` : "🧭 Kılavuz");
    panel.style.display = state.open ? "block" : "none";
    if (!state.open) { target = null; place(); return; }

    const st = STEPS[state.i], pg = ON[st.on], onPage = pg.match(here), n = state.i + 1, last = n === STEPS.length;
    target = onPage ? find(st) : null;
    panel.classList.toggle("min", !!state.min);
    panel.innerHTML = `
      <div class="gd-head"><span class="gd-tag">🧭 KILAVUZ</span><span class="gd-n">${n} / ${STEPS.length} · ${pg.name}</span>
        <span class="gd-sp"></span>
        <button class="gd-ic gd-rs" type="button" title="Baştan başla">↺</button>
        <button class="gd-ic gd-mn" type="button" title="${state.min ? "Büyüt" : "Küçült"}">${state.min ? "▢" : "–"}</button>
        <button class="gd-ic gd-x" type="button" title="Gizle (kaldığı yer saklanır)">×</button></div>
      <div class="gd-bar"><i style="width:${(n / STEPS.length) * 100}%"></i></div>
      <h3>${st.t}</h3>
      ${onPage ? `<p>${st.d}</p><div class="gd-act">🖱 ${st.act}</div>${!target && st.miss ? `<div class="gd-miss">${st.miss}</div>` : ""}`
               : `<p>Bu adım <b>${pg.name}</b> sayfasında.</p>`}
      <div class="gd-nav">
        ${n > 1 ? '<button class="gd-prev" type="button">← Geri</button>' : ""}<span class="gd-sp"></span>
        ${onPage ? `<button class="gd-next" type="button">${last ? "Bitir ✓" : "İleri →"}</button>`
                 : '<button class="gd-go gd-next" type="button">Oraya git →</button>'}
      </div>`;
    panel.querySelector(".gd-x").onclick = () => { state.open = false; save(); render(); };
    panel.querySelector(".gd-mn").onclick = () => { state.min = !state.min; save(); render(); };
    panel.querySelector(".gd-rs").onclick = () => go(0);
    const pv = panel.querySelector(".gd-prev"); if (pv) pv.onclick = () => go(state.i - 1);
    const gt = panel.querySelector(".gd-go");
    if (gt) gt.onclick = () => { location.href = pg.path; };
    else panel.querySelector(".gd-next").onclick = () => go(state.i + 1);

    if (scroll && target) {
      const r = target.getBoundingClientRect();
      if (r.top < 40 || r.bottom > innerHeight - 20) target.scrollIntoView({ block: "center", behavior: "smooth" });
    }
    place();
  }

  startBtn.onclick = () => { state.open = !state.open; save(); render(true); };
  addEventListener("scroll", place, { passive: true });
  addEventListener("resize", place);
  // Uygulama sayfada bir şey değiştirirse (cevap gelince, menü açılınca) vurguyu yeniden bul.
  setInterval(() => {
    if (!state.open) return;
    const st = STEPS[state.i];
    if (ON[st.on].match(here) && (!target || !document.contains(target))) {
      const t = find(st); if (t !== target) { render(); return; }
    }
    place();
  }, 800);
  addEventListener("keydown", e => {
    if (!state.open || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.target.closest("input, textarea, select, [contenteditable]")) return;
    if (e.key === "ArrowRight") go(state.i + 1);
    else if (e.key === "ArrowLeft") go(state.i - 1);
  });
  setTimeout(() => render(true), 150);
})();
