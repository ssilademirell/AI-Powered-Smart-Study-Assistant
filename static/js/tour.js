// GEÇİCİ KILAVUZ (ekip toplantısı için). Toplantıdan sonra bu dosya ve base.html'deki <script src="/static/js/tour.js"> satırı silinecek.
// İlk girişte ana ekranda kendiliğinden başlar. Tekrar başlatmak: sağ alttaki "Kılavuz" düğmesi veya adrese ?tur=1.
(function () {
  const ST = "study-guide-pos", SEEN = "study-guide-seen";

  // Her sayfa: path (gidilecek adres), match (bu sayfa mı), steps.
  // Her adım: sel (CSS seçici, virgülle alternatif), has (öğenin metninde geçmesi gereken yazı), t (başlık), d (açıklama).
  // Öğe bulunamazsa baloncuk ekranın ortasında gösterilir.
  const PAGES = [
    { path: "/dashboard", match: p => p === "/dashboard", steps: [
      { t: "Smart Study Assistant'a hoş geldin 👋", d: "Bu kılavuz uygulamanın tüm işlevlerini sırayla gösterir. <b>İleri</b> ile devam et, istediğin an <b>Kapat</b>. Sayfa bitince kılavuz seni bir sonraki sayfaya kendisi götürür." },
      { sel: "#sidebar nav", t: "Ana menü", d: "Ana ekran, derslerim, çalışma planı, hata defteri ve ilerleme burada. <b>Study tools</b> altında yapay zekâ asistanı, özetler, quizler, flashcard'lar, konu takibi ve sınav hazırlığı var." },
      { sel: ".panel.feature", t: "Bugünün odağı", d: "Uygulama ne çalışman gerektiğini söyler ve <b>nedenini</b> gösterir: kaçırılan sorular, yaklaşan sınav, zamanı gelen kartlar." },
      { sel: ".picker", t: "Odak oturumu", d: "Ne kadar vaktin var? <b>5 / 15 / 30 / 60 dk</b> seç. Uygulama kaçırılan soruları, kartları, okumayı ve hatırlama çalışmasını bu süreye sığdırır. İlerleme her adımda kaydedilir, kaldığın yerden devam edersin." },
      { sel: ".panel.agenda", t: "Plan ve sınav geri sayımı", d: "Sıradaki çalışma görevi, geciken işler ve sınava kaç gün kaldığı. Görevi buradan tamamlandı olarak işaretleyebilirsin." },
      { sel: ".panel.recents", t: "Son materyaller", d: "En son çalıştığın notlar ve PDF'ler; tek tıkla geri dönersin." },
      { sel: ".panel.queue", t: "Tekrar kuyruğu", d: "Tekrar edilmesi gereken hatalar ve zamanı gelen flashcard'lar ders ders listelenir. <b>Review My Mistakes</b> ile hataları yeniden çözersin." },
      { sel: ".find-button", t: "Hızlı arama (Ctrl + K)", d: "Her sayfadan ders adı, kodu veya dosya başlığıyla arama. Sonuçtan tek tıkla soru sor, özet, quiz veya flashcard'a geç." },
      { sel: ".btn.add", t: "Materyal ekle", d: "Herhangi bir derse PDF yükle veya yazılı not ekle." },
      { sel: ".theme", t: "Açık / koyu tema", d: "Tema tercihi tarayıcıda hatırlanır." },
    ]},
    { path: "/courses", match: p => p === "/courses", steps: [
      { sel: "#add", t: "Ders oluştur", d: "Dersin adı, kodu ve sınav tarihi girilir. Sınav tarihi plan ve geri sayım için kullanılır." },
      { sel: ".columns .panel", t: "Ders kartı", d: "Her dersin özeti: materyal sayısı, sınav tarihi. Demo hesabında <b>Database Systems</b> ve <b>Web Programming</b> var." },
      { sel: "a.btn[href*='/materials']", t: "Materyallere git", d: "Dersin notları ve PDF'leri burada açılır." },
    ]},
    { path: "/courses/1/materials", match: p => /^\/courses\/\d+\/materials/.test(p), steps: [
      { sel: "#add", t: "PDF veya not ekle", d: "PDF'in metnini <b>PyMuPDF</b> çıkarır; alıntıların hangi sayfada olduğu da buradan bulunur. Geçersiz PDF veya boş not açık bir mesajla reddedilir." },
      { sel: ".material-search", t: "Materyal içinde ara", d: "Dersin materyalleri arasında başlığa göre filtreleme." },
      { sel: "article.entry", t: "Materyal ve işlemleri", d: "Her materyalden tek tıkla: <b>soru sor</b>, <b>özet</b>, <b>quiz</b>, <b>flashcard</b>." },
      { sel: "form[action='/quizzes']", t: "Dersten hızlı quiz", d: "Dersin materyallerinden doğrudan quiz başlatma." },
    ]},
    { path: "/assistant/1", match: p => p.startsWith("/assistant"), steps: [
      { sel: "select[name=scope]", t: "Cevap modu", d: "<b>Notes first</b>: önce notlardan cevaplar, notta yoksa genel bilgiyle açıklar. <b>Notes only</b>: sadece notlardan; eşleşen pasaj yoksa \"doğrulayamadım\" der." },
      { sel: "select[name=language]", t: "Cevap dili", d: "Türkçe veya İngilizce cevap." },
      { sel: "[data-sources]", t: "Kaynak seçimi", d: "Aynı dersten en fazla <b>5 materyal</b> birlikte kullanılabilir." },
      { sel: ".bubble", has: "From your materials", t: "Notlardan gelen cevap", d: "<b>From your materials</b> etiketi: cevap senin notundan geliyor ve nottaki cümle birebir alıntılanıyor." },
      { sel: "a", has: "Open source", t: "Kaynağı aç", d: "Notun veya PDF'in ilgili yerini açar; PDF'te doğru sayfaya gider." },
      { sel: ".bubble", has: "General knowledge", t: "Genel bilgi cevabı", d: "Notta olmayan bir konu sorulursa cevap <b>General knowledge</b> etiketiyle ayrı gösterilir. Neyin dersten, neyin dışarıdan geldiği hep belli." },
      { sel: "textarea, input[name=question]", t: "Soru sor", d: "Sorunu yaz, gönder. Yapay zekâ <b>Google Gemini</b>; yoğunlukta otomatik olarak yedek modele geçer." },
    ]},
    { path: "/materials/1/summary", match: p => p.endsWith("/summary"), steps: [
      { sel: "select[name=format]", t: "Özet formatı", d: "Aynı materyalden <b>6 farklı formatta</b> özet: kısa özet, maddeler, kavramlar, sınav tekrarı gibi." },
      { sel: "section[id^='summary-']", t: "Kaydedilen özet", d: "Üretilen özetler saklanır; <b>Summaries</b> sayfasından tekrar açılır." },
    ]},
    { path: "/quizzes", match: p => p === "/quizzes", steps: [
      { sel: "form[data-quiz]", t: "Quiz oluştur", d: "Materyalden <b>5–20 soru</b>. <b>Adaptive</b> mod zorluğu ayarlar ve kaçırılan konulara öncelik verir. İsteğe bağlı seviye kontrolü." },
      { sel: "a.row[href^='/quizzes/']", t: "Geçmiş quizler", d: "Çözülen quizler ve puanları. Puanı model değil <b>Python</b> hesaplar, sonuç tutarlıdır." },
    ]},
    { path: "/quizzes/1/result", match: p => /^\/quizzes\/\d+\/result$/.test(p), steps: [
      { sel: ".count", t: "Quiz sonucu", d: "Demo hesabında Quiz 1: <b>%80 (4/5)</b>." },
      { sel: "button, a.btn", has: "missed question", t: "Kaçırılanları tekrar et", d: "Yanlış yapılan sorular odaklı bir tekrar olarak yeniden sorulur." },
      { sel: ".option", t: "Soru soru inceleme", d: "Her sorunun doğru cevabı, senin cevabın ve açıklaması." },
      { sel: "a", has: "Open source", t: "Açıklayan cümle", d: "Cevabın dayandığı cümle kaynağında açılır." },
    ]},
    { path: "/mistakes", match: p => p.startsWith("/mistakes"), steps: [
      { sel: "main .panel", t: "Hata defteri", d: "Tüm kaçırılan sorular ders ders, kaynağıyla birlikte burada." },
      { sel: "button", has: "Retry", t: "Hataları yeniden çöz", d: "Aynı fikir <b>yeni bir senaryoyla</b> sorulur (Try a new scenario). Doğru yapılınca hata kapanır; tekrar yanlış yapılırsa yeniden açılır. İlk puan değişmez, son sonuç güncellenir (4/5 → 5/5)." },
    ]},
    { path: "/flashcards", match: p => p.startsWith("/flashcards"), steps: [
      { sel: "form[data-deck]", t: "Deste seç", d: "Ders veya materyale göre flashcard destesi." },
      { sel: "details.entry", t: "Kart", d: "Önce soruyu gör, sonra cevabı aç." },
      { sel: "button[name=rating]", t: "Aralıklı tekrar", d: "Ne kadar iyi bildiğini işaretle; uygulama <b>bir sonraki tekrar tarihini</b> hesaplar. Zamanı gelen kartlar ana ekrana ve odak oturumuna düşer." },
    ]},
    { path: "/study-tracker", match: p => p.startsWith("/study-tracker"), steps: [
      { sel: "main .panel", t: "Konu takibi", d: "Dersin konularını ekle, bitirdiklerini işaretle." },
    ]},
    { path: "/study-planner", match: p => p.startsWith("/study-planner"), steps: [
      { sel: "details.panel", t: "Çalışma planı oluştur", d: "Ders ve hedef seçilir, plan görevlere bölünür." },
      { sel: "#availability", t: "Haftalık müsaitlik", d: "Hangi gün kaç dakika çalışabileceğini gir; planlayıcı bitmemiş işleri <b>sınav tarihlerine göre</b> günlere yerleştirir. Geciken işler için yeniden planlama." },
    ]},
    { path: "/exams", match: p => p.startsWith("/exams"), steps: [
      { sel: "main .panel", t: "Sınav hazırlığı", d: "Kendi quiz sorularından <b>süreli veya süresiz deneme sınavı</b>. Henüz test edilmemiş ve tekrar edilmesi gereken konular da burada." },
    ]},
    { path: "/progress", match: p => p.startsWith("/progress"), steps: [
      { sel: ".metrics, main .panel", t: "İlerleme", d: "Ders ve konu bazında doğruluk; zayıf konular açıkça görünür. Hata düzeltilince son sonuç burada güncellenir." },
      { t: "Kılavuz bitti 🎉", d: "Uygulamanın tüm işlevlerini gördün. Kılavuzu tekrar açmak için sağ alttaki <b>Kılavuz</b> düğmesine bas." },
    ]},
  ];

  const params = new URLSearchParams(location.search);
  const here = location.pathname;
  const pageIdx = PAGES.findIndex(p => p.match(here));
  const load = () => { try { return JSON.parse(localStorage.getItem(ST)); } catch { return null; } };
  const save = v => v ? localStorage.setItem(ST, JSON.stringify(v)) : localStorage.removeItem(ST);

  if (params.get("tur") === "1") save({ p: Math.max(pageIdx, 0), s: 0 });
  if (params.get("tur") === "0") save(null);
  if (!localStorage.getItem(SEEN) && here === "/dashboard" && !load()) save({ p: 0, s: 0 });

  const css = document.createElement("style");
  css.textContent = `
    #gdHole{position:absolute;z-index:9998;border-radius:12px;pointer-events:none;
      box-shadow:0 0 0 4px #3d5afe,0 0 0 9999px rgba(10,15,30,.55);transition:all .25s}
    #gdDim{position:fixed;inset:0;z-index:9998;background:rgba(10,15,30,.55)}
    #gdBox{position:absolute;z-index:9999;width:min(360px,calc(100vw - 24px));background:#fff;color:#1b2236;
      border-radius:14px;box-shadow:0 16px 40px rgba(0,0,0,.35);padding:14px 16px;
      font:14px/1.5 system-ui,"Segoe UI",sans-serif;transition:top .25s,left .25s}
    #gdBox h3{margin:0 0 6px;font-size:16px;color:#1b2236}
    #gdBox p{margin:0 0 12px;color:#39425a}
    #gdBox .gd-top{font-size:11px;letter-spacing:.06em;color:#7a86a6;margin-bottom:4px}
    #gdBox .gd-nav{display:flex;gap:8px;align-items:center}
    #gdBox .gd-nav .gd-sp{flex:1}
    #gdBox button,#gdStart{font:inherit;font-size:13px;border:0;border-radius:8px;padding:7px 12px;cursor:pointer}
    #gdBox .gd-next{background:#3d5afe;color:#fff}
    #gdBox .gd-prev{background:#eef1f8;color:#1b2236}
    #gdBox .gd-off{background:transparent;color:#7a86a6;padding:7px 4px}
    #gdStart{position:fixed;right:16px;bottom:16px;z-index:9997;background:#3d5afe;color:#fff;
      box-shadow:0 6px 18px rgba(61,90,254,.4)}
  `;
  document.head.appendChild(css);

  const startBtn = document.createElement("button");
  startBtn.id = "gdStart";
  startBtn.type = "button";
  startBtn.textContent = "❔ Kılavuz";
  startBtn.onclick = () => { save({ p: 0, s: 0 }); location.href = PAGES[0].path; };
  if (document.getElementById("sidebar")) document.body.appendChild(startBtn);

  const pos = load();
  if (!pos) return;
  if (pageIdx !== pos.p) {
    // Kılavuz başka bir sayfada kaldıysa o sayfaya dön.
    if (PAGES[pos.p]) location.href = PAGES[pos.p].path;
    return;
  }

  const page = PAGES[pageIdx];
  let step = Math.min(pos.s, page.steps.length - 1);
  const total = PAGES.reduce((n, p) => n + p.steps.length, 0);
  const before = PAGES.slice(0, pageIdx).reduce((n, p) => n + p.steps.length, 0);

  const find = st => {
    if (!st.sel) return null;
    const list = [...document.querySelectorAll(st.sel)].filter(el =>
      el.getClientRects().length && (!st.has || el.textContent.includes(st.has)));
    if (st.has) list.sort((a, b) => a.textContent.length - b.textContent.length);
    return list[0] || null;
  };

  const hole = document.createElement("div"); hole.id = "gdHole";
  const dim = document.createElement("div"); dim.id = "gdDim";
  const box = document.createElement("div"); box.id = "gdBox";
  box.setAttribute("role", "dialog"); box.setAttribute("aria-label", "Uygulama kılavuzu");
  document.body.append(hole, dim, box);

  const end = () => { localStorage.setItem(SEEN, "1"); save(null); hole.remove(); dim.remove(); box.remove(); };

  const go = delta => {
    let s = step + delta, p = pageIdx;
    if (s >= page.steps.length) { p++; s = 0; }
    if (s < 0) { p--; s = p >= 0 ? PAGES[p].steps.length - 1 : 0; }
    if (p >= PAGES.length) return end();
    if (p < 0) return;
    if (p !== pageIdx) { save({ p, s }); location.href = PAGES[p].path; return; }
    step = s; save({ p, s }); render();
  };

  function render() {
    const st = page.steps[step];
    const n = before + step + 1;
    const last = n === total;
    const lastOnPage = step === page.steps.length - 1;
    box.innerHTML = `
      <div class="gd-top">KILAVUZ · ${n} / ${total}</div>
      <h3>${st.t}</h3><p>${st.d}</p>
      <div class="gd-nav">
        <button class="gd-off" type="button">Kapat</button><span class="gd-sp"></span>
        ${n > 1 ? '<button class="gd-prev" type="button">← Geri</button>' : ""}
        <button class="gd-next" type="button">${last ? "Bitir ✓" : lastOnPage ? "Sonraki sayfa →" : "İleri →"}</button>
      </div>`;
    box.querySelector(".gd-off").onclick = end;
    box.querySelector(".gd-next").onclick = () => go(1);
    const pb = box.querySelector(".gd-prev"); if (pb) pb.onclick = () => go(-1);

    const el = find(st);
    if (!el) {
      hole.style.display = "none"; dim.style.display = "block";
      box.style.position = "fixed";
      box.style.left = `calc(50% - ${box.offsetWidth / 2}px)`;
      box.style.top = `calc(50% - ${box.offsetHeight / 2}px)`;
      return;
    }
    dim.style.display = "none"; hole.style.display = "block"; box.style.position = "absolute";
    el.scrollIntoView({ block: "center", behavior: "instant" });
    const r = el.getBoundingClientRect(), pad = 6, sx = scrollX, sy = scrollY;
    // Çok büyük öğelerde vurguyu ekranın görünen kısmıyla sınırla.
    const top = Math.max(r.top, 8), bottom = Math.min(r.bottom, innerHeight - 8);
    Object.assign(hole.style, { left: r.left + sx - pad + "px", top: top + sy - pad + "px",
      width: r.width + pad * 2 + "px", height: bottom - top + pad * 2 + "px" });
    const bw = box.offsetWidth, bh = box.offsetHeight, gap = 14;
    let bx = Math.min(Math.max(r.left, 12), innerWidth - bw - 12);
    let by;
    if (bottom + gap + bh < innerHeight) by = bottom + gap;
    else if (top - gap - bh > 0) by = top - gap - bh;
    else { // yanına koy
      by = Math.min(Math.max(top, 12), innerHeight - bh - 12);
      bx = r.right + gap + bw < innerWidth ? r.right + gap : Math.max(12, r.left - gap - bw);
    }
    box.style.left = bx + sx + "px"; box.style.top = by + sy + "px";
  }

  addEventListener("resize", render);
  addEventListener("keydown", e => {
    if (!document.body.contains(box)) return;
    if (e.key === "ArrowRight") go(1);
    else if (e.key === "ArrowLeft") go(-1);
    else if (e.key === "Escape") end();
  });
  // Sayfa tam yerleşsin diye kısa bekle.
  setTimeout(render, 150);
})();
