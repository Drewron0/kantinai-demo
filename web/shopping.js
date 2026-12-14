"use strict";
const el = id => document.getElementById(id);
const paths = {
  scan: "M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5M3 12h18",
  arrow: "M4 12h16m-6-6 6 6-6 6",
  NASI_AYAM: "M2 11h20c-2 12-18 12-20 0ZM5 11a7 7 0 0 1 14 0M8 21h8M10 7h1m3 1h1",
  NASI_KUNING: "M2 16h20l-4 4H6ZM5 16 11 4h2l6 12M9 9h6",
  RISOL: "M4 14 14 4q6-2 6 5L9 20q-7 1-5-6ZM4 14q6 0 5 6M14 4q5 0 6 5",
  BUAH: "M3 8h18l-3 13H6ZM8 8V4h5v4M15 8l4-6M5 13h14",
  RTI_GND: "M5 20V11C0 9 3 4 7 4h10c4 0 7 5 2 7v9Z M9 9h.1m5 4h.1M9 16h.1",
  SSU_UHT: "M6 21V8l3-5h7l3 5v13ZM6 8h13M13 21V8l3-5M9 3v-1h7v1",
  BENG_WFR: "M4 6h16v12H4zM4 10h16M4 14h16M9 6v4m6 4v4",
  AQUA_600: "M9 3h6v4l2 4v9H7v-9l2-4ZM9 6h6M7 12h10M7 17h10",
  TEH_GLS: "M4 7h16M6 7l2 14h8l2-14M13 7l2-5h4M7 12h10",
  check: "m4 12 5 5L20 6",
};
const glyph = key => `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[key]}"/></svg>`;
el("goScan").insertAdjacentHTML("afterbegin", glyph("scan"));
el("constraints").querySelector("button").innerHTML = glyph("arrow");
const openTab = tab => document.querySelector(`[data-tab="${tab}"]`).click();
el("goScan").onclick = () => openTab("scan");
el("review").onclick = () => { openTab("shopping"); window.scrollTo(0, 0); };
document.querySelector(".brand").onclick = e => { e.preventDefault(); openTab("shopping"); };
let requestId = 0;
function clearAnswer() {
  sessionStorage.removeItem("kantinAnswer");
}
el("constraints").onsubmit = e => { e.preventDefault(); shopping(); };
el("horizon").onchange = () => el("constraints").requestSubmit();

async function shopping(choice) {
  const id = ++requestId;
  const budget = Number(el("cash").value);
  const days = Number(el("horizon").value);
  const ledger = state.appData.ledger.receipts;
  const signature = JSON.stringify([new Date().toDateString(), ledger.map(r => r.receipt.metadata_checksum)]);
  const saved = JSON.parse(sessionStorage.getItem("kantinAnswer") || "null");
  let answer = choice?.answer;
  try {
    let plan = await apiPost("/api/shopping", {budget, days, ...choice});
    if (id !== requestId) return;
    // A change of budget or horizon doesn't invalidate an observation about the last order.
    if (!choice && saved?.signature === signature && plan.question) {
      answer = saved.key === plan.question ? saved.answer : null;
      if (answer !== null) {
        plan = await apiPost("/api/shopping", {budget, days, key: saved.key, answer});
      }
    }
    if (id !== requestId) return;
    if (choice) sessionStorage.setItem("kantinAnswer", JSON.stringify({signature, ...choice}));
    const item = plan.rows.find(r => r.key === plan.question);
    const count = plan.rows.filter(r => r.scans).length;
    el("source").textContent = count === plan.rows.length ? "Semua produk memakai nota" : count ? `${count} dari ${plan.rows.length} produk memakai nota · Sisanya data demo`
      : ledger.length ? "Belum ada produk yang cocok · Data demo" : `Data demo · ${plan.rows.length} produk`;
    const card = el("prompt");
    if (item && answer === undefined) {
      card.innerHTML = `<small>Opsional · ${item.scans ? "Nota terakhir" : "Contoh"}</small>
        <h2>Bagaimana stok ${item.name.toLowerCase()} terakhir?</h2>
        <div class="answers">${plan.answers.map((label,i) =>
          `<button data-index="${i}">${label}</button>`).join("")}</div>
        <button class="skip">Lewati</button>
        <details><summary>Mengapa ditanya?</summary>Jawaban bisa mengubah jumlah belanja. Skor manfaat ${formatNum(plan.value, 0)} melewati ambang ${formatNum(plan.threshold, 0)}. Skor mencakup risiko stok kurang dan makanan tersisa.</details>`;
      card.querySelectorAll("button").forEach(b => b.onclick = () =>
        shopping({key:item.key, answer:b.dataset.index === undefined ? null : Number(b.dataset.index)}));
    } else {
      card.innerHTML = `${glyph("check")}<h2>${!item ? "Daftar siap" : answer === null ? "Dilewati" : item.name}</h2>
        <p>${!item ? "Tidak perlu konfirmasi stok." : answer === null ? "Estimasi awal tetap dipakai." : plan.answers[answer]}</p>
        ${item ? '<button class="skip">Ubah jawaban</button>' : ""}`;
      if (item) card.querySelector("button").onclick = () => { clearAnswer(); shopping(); };
    }
    const moves = plan.rows.filter(r => r.qty !== r.reference)
      .map(r => `${r.name} ${r.reference} → ${r.qty} pcs`);
    el("basket").innerHTML = `<div class="bill"><div>Estimasi belanja<h2>${formatRp(plan.total)}</h2></div>
        <span>Sisa anggaran<br><strong>${formatRp(budget-plan.total)}</strong></span></div>
      <meter aria-label="Anggaran terpakai" max="${budget || 1}" value="${plan.total}"></meter>
      ${plan.rows.map(r => `<div class="entry">
          <i>${glyph(r.key)}</i><div><b>${r.name}</b><small>${r.daily ? "Harian · " : ""}${formatRp(r.price)}/pcs · ${r.scans ? "Nota" : "Demo"}</small></div>
          <div>${r.qty !== r.before ? `<s>${r.before/r.pack}</s> → ` : ""}<b>${r.qty/r.pack}</b>
          <small>${r.pack === 1 ? "pcs" : "pak × " + r.pack}</small></div>
          <strong>${formatRp(r.qty*r.price)}</strong></div>`).join("")}
      <details><summary>Dasar estimasi</summary>
        <p>${moves.length ? "Penyesuaian dari rencana awal · " + moves.join(" · ") : "Jumlah belanja awal dipertahankan."}</p>
        <p>Penyesuaian harus menjaga tiga perkiraan sekaligus — kekurangan produk segar, sisa makanan, dan kerugian.</p>
        <p>Produk harian hanya untuk besok, tanpa membawa sisa kemarin. Produk lain untuk ${days} hari buka. Harga dari nota terbaru jika tersedia. Laju belanja memakai riwayat demo dan maksimal tiga selang kulakan. Sisa produk nonharian diperkirakan dari jawaban dan jumlah pembelian terakhir.</p>
        ${plan.rows.map(r => `<p>${r.name} · ${r.supply} pcs ${r.scans ? "di nota terakhir" : "(demo)"}</p>`).join("")}
      </details>`;
    el("cash").oninput = () => {
      card.querySelectorAll("button").forEach(b => b.disabled = true);
      el("basket").style.opacity = ".55";
    };
    el("basket").style.opacity = "";
  } catch (e) {
    if (id === requestId) el("prompt").textContent = e.message;
  }
}

function showExperiment() {
  const cases = state.appData.experiment.results;
  const select = el("scenario");
  select.replaceChildren(...Object.keys(cases).map(name => new Option(name, name)));
  const modes = el("comparisonMode").querySelectorAll("button");
  modes.forEach((button, index) => button.onclick = () => {
    modes.forEach((b, j) => b.setAttribute("aria-pressed", String(index === j)));
    select.onchange();
  });
  select.onchange = () => {
    const {questions, fixed, comparisons, cycles} = state.appData.experiment;
    const [old, , periodic, service, previous] = comparisons[select.value];
    const adaptive = cases[select.value][2];
    const rows = modes[0].getAttribute("aria-pressed") === "true"
      ? [{...old, name:"Awal"}, {...previous, name:"Sebelumnya"}, {...adaptive, name:"Kini"}]
      : cases[select.value];
    const metrics = [
      ["Kurang · segar", r => formatNum(r.fresh_short, 2) + "%"],
      ["Rugi (Rp)", r => formatNum(r.loss, 0)],
      ["Sisa (pcs)", r => formatNum(r.waste, 2)],
      ["Terpenuhi", r => formatNum(r.fill, 2) + "%"],
      ["Stok kurang", r => formatNum(r.short, 2) + "%"],
      ["Kurang · tahan lama", r => formatNum(r.durable_short, 2) + "%"],
      ["Tanya / " + cycles + " sesi", r => Math.round(r.asked * cycles)],
    ];
    el("comparison").innerHTML = `<table><thead><tr><th>Metrik</th>
      ${rows.map(r => `<th>${r.name}</th>`).join("")}</tr></thead><tbody>
      ${metrics.map(([label, value]) => `<tr><th>${label}</th>
        ${rows.map(r => `<td>${value(r)}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
    el("policyDetail").textContent = `Roti berkala dengan jumlah pertanyaan setara · ${formatRp(periodic.loss)}/siklus, sisa ${formatNum(periodic.waste, 2)} unit dan stok kurang segar ${formatNum(periodic.fresh_short, 2)}%. Versi fokus stok · ${formatNum(service.fresh_short, 2)}% stok kurang segar dan ${formatNum(service.waste, 2)} unit sisa.`;
    const best = [...fixed[select.value]].sort((a,b) => a.loss - b.loss)[0];
    const picks = Object.entries(questions[select.value]).filter(([, n]) => n)
      .map(([label, n]) => label + " " + n + "×").join(" · ");
    el("breadOnly").textContent = picks + ". Strategi tetap termurah dari sembilan produk memakai " +
      best.name.toLowerCase() + " (" + formatRp(best.loss) + "/siklus).";
  };
  select.onchange();
}
