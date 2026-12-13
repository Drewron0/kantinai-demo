"use strict";

const state = {
  appData: null,
  activeInputMode: "sample",
  selectedSampleId: "NOTA-01",
  uploadedImageBase64: null,
  uploadedFileName: "",
  selectedPathId: "hemat_modal",
  selectedFolId: null,
  planTimer: null,
};

const formatRp = (num) => "Rp" + Math.round(Number(num) || 0).toLocaleString("id-ID");

const formatNum = (num, digits = 1) =>
  Number(num || 0).toLocaleString("id-ID", {
    minimumFractionDigits: 0,
    maximumFractionDigits: digits,
  });

async function apiGet(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

async function apiPost(url, payload) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

function initTabs() {
  const buttons = document.querySelectorAll(".nav-pill");
  const panels = document.querySelectorAll(".tab-panel");
  buttons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.tab;
      buttons.forEach((b) => {
        const active = b.dataset.tab === target;
        b.classList.toggle("is-active", active);
        b.setAttribute("aria-selected", active ? "true" : "false");
      });
      panels.forEach((p) => {
        const active = p.id === `tab-${target}`;
        p.hidden = !active;
        p.classList.toggle("is-active", active);
      });
      if (target === "analytics" && state.appData) {
        drawCalendarChart(state.appData.analytics.monthly_calendar_overview);
      }
    });
  });
}

function initInputModes() {
  const modeBtns = document.querySelectorAll("[data-input-mode]");
  const panes = {
    sample: document.getElementById("inputModeSample"),
    text: document.getElementById("inputModeText"),
    image: document.getElementById("inputModeImage"),
  };
  modeBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      const mode = btn.dataset.inputMode;
      state.activeInputMode = mode;
      modeBtns.forEach((b) => b.classList.toggle("is-active", b.dataset.inputMode === mode));
      Object.entries(panes).forEach(([k, el]) => {
        el.hidden = k !== mode;
      });
    });
  });

  document.getElementById("sampleSelect").addEventListener("change", (e) => {
    state.selectedSampleId = e.target.value;
    renderSelectedSampleSlip();
  });

  document.getElementById("togglePngPreviewBtn").addEventListener("click", () => {
    const box = document.getElementById("pngPreviewBox");
    box.hidden = !box.hidden;
    document.getElementById("togglePngPreviewBtn").textContent = box.hidden ? "Lihat Foto" : "Tutup Foto";
  });

  document.getElementById("imageFileInput").addEventListener("change", (e) => {
    const file = e.target.files[0];
    if (!file) return;
    state.uploadedFileName = file.name;
    const reader = new FileReader();
    reader.onload = () => {
      state.uploadedImageBase64 = reader.result;
      document.getElementById("uploadFileStatus").textContent = `${file.name} (${Math.round(file.size / 1024)} KB) siap`;
    };
    reader.readAsDataURL(file);
  });

  document.getElementById("btnScanReceipt").addEventListener("click", () => handleScanSubmit(false));
  document.getElementById("btnTestDuplicate").addEventListener("click", () => handleScanSubmit(true));
  document.getElementById("btnResetDemo").addEventListener("click", handleResetSession);
}

function renderSampleDropdown() {
  const sel = document.getElementById("sampleSelect");
  sel.innerHTML = "";
  state.appData.samples.forEach((s) => {
    const opt = document.createElement("option");
    opt.value = s.id;
    opt.textContent = `${s.id} - ${s.merchant}`;
    sel.appendChild(opt);
  });
  sel.value = state.selectedSampleId;
  renderSelectedSampleSlip();
}

function renderSelectedSampleSlip() {
  const sample = state.appData.samples.find((s) => s.id === state.selectedSampleId) || state.appData.samples[0];
  if (!sample) return;

  document.getElementById("slipMerchant").textContent = sample.merchant;
  document.getElementById("slipDate").textContent = sample.date;
  document.getElementById("downloadReceiptPng").href = sample.preview_url;
  document.getElementById("downloadReceiptPng").setAttribute("download", `${sample.id}.png`);
  document.getElementById("samplePngImg").src = sample.preview_url;

  const container = document.getElementById("slipLines");
  container.innerHTML = "";
  let total = 0;
  sample.lines.forEach((line) => {
    total += Number(line.line_total);
    const row = document.createElement("div");
    row.className = "slip-line" + (line.ocr_confidence < 0.85 ? " is-low-conf" : "");
    row.innerHTML = `<span>${line.raw_text}</span><span>${formatRp(line.line_total)}</span>`;
    container.appendChild(row);
  });
  document.getElementById("slipTotal").textContent = formatRp(total);
}

async function handleScanSubmit(forceDuplicateDemo) {
  const banner = document.getElementById("scanFeedbackBanner");
  banner.hidden = true;

  let payload;
  if (state.activeInputMode === "sample") {
    payload = { mode: "sample", sample_id: state.selectedSampleId };
  } else if (state.activeInputMode === "text") {
    payload = {
      mode: "text",
      merchant: document.getElementById("manualMerchant").value,
      date: document.getElementById("manualDate").value,
      raw_text: document.getElementById("manualRawText").value,
    };
  } else {
    if (!state.uploadedImageBase64) {
      banner.className = "status-toast is-blocked";
      banner.textContent = "Pilih berkas gambar terlebih dahulu.";
      banner.hidden = false;
      return;
    }
    payload = {
      mode: "image",
      filename: state.uploadedFileName,
      image_base64: state.uploadedImageBase64,
      use_vision_api: document.getElementById("useVisionApiCheck").checked,
    };
  }

  try {
    let result = await apiPost("/api/scan", payload);
    if (forceDuplicateDemo && result.accepted) {
      result = await apiPost("/api/scan", payload);
    }

    if (!result.accepted) {
      banner.className = "status-toast is-blocked";
      banner.innerHTML = `<strong>Ditolak (${result.duplicate_guard.reason}):</strong> Nota ganda terdeteksi oleh dHash/checksum.`;
      banner.hidden = false;
      return;
    }

    const scanRes = result.scan_result;
    banner.className = "status-toast is-success";
    banner.innerHTML = `<strong>${scanRes.receipt.receipt_id} diterima</strong> | dHash: <code>${scanRes.receipt.dhash_hex}</code>`;
    banner.hidden = false;

    renderScanResults(scanRes, result.fol_alerts);
    await refreshFullState();
  } catch (err) {
    banner.className = "status-toast is-blocked";
    banner.textContent = `Gagal: ${err.message}`;
    banner.hidden = false;
  }
}

function renderScanResults(scanRes, folAlerts) {
  document.getElementById("scanEmptyState").hidden = true;
  document.getElementById("scanActiveView").hidden = false;

  const ks = scanRes.kantin_sehat;
  document.getElementById("ksScoreVal").textContent = `${ks.spend_based_score}%`;
  document.getElementById("scanTotalVal").textContent = formatRp(scanRes.receipt.total_rp);

  const pills = [];
  if (folAlerts && folAlerts.hygiene_alert) {
    pills.push({ cls: "pill-danger", text: `Higiene Minyak: ${folAlerts.oil_ratio} L/kg (< 0.22)` });
  }
  scanRes.anomalies.shrinkflation_alerts.forEach((a) => {
    pills.push({ cls: "pill-danger", text: `Shrinkflation: ${a.item_name} (${a.expected_gram}g -> ${a.observed_gram}g)` });
  });
  scanRes.anomalies.price_alerts.forEach((a) => {
    pills.push({ cls: "pill-warn", text: `Harga Naik: ${a.item_name} (Z=${a.z_score})` });
  });
  scanRes.anomalies.vendor_comparisons.forEach((v) => {
    pills.push({ cls: "pill-info", text: `Hemat ${formatRp(v.potential_savings_rp)} di ${v.alt_vendor}` });
  });
  if (scanRes.low_confidence_count > 0) {
    pills.push({ cls: "pill-warn", text: `${scanRes.low_confidence_count} token OCR perlu cek` });
  }

  document.getElementById("scanAlertCountVal").textContent = `${pills.length} temuan`;

  const alertsGrid = document.getElementById("scanAlertsGrid");
  alertsGrid.innerHTML = "";
  if (pills.length > 0) {
    alertsGrid.hidden = false;
    pills.forEach((p) => {
      const span = document.createElement("span");
      span.className = `alert-pill ${p.cls}`;
      span.textContent = p.text;
      alertsGrid.appendChild(span);
    });
  } else {
    alertsGrid.hidden = true;
  }

  const tbody = document.getElementById("scanItemsTbody");
  tbody.innerHTML = "";
  scanRes.items.forEach((it) => {
    const tr = document.createElement("tr");
    const nutBadge = it.nutrition === "Pangan Pokok Bergizi" ? "b-green" : "b-red";
    const confTag = it.needs_review ? ` | OCR ${Math.round(it.ocr_confidence * 100)}%` : "";
    tr.innerHTML = `
      <td><strong>${it.expanded_name}</strong><br><span class="sub-line"><code>${it.raw_text}</code></span></td>
      <td>${formatNum(it.qty_std)} ${it.unit_std}</td>
      <td><strong>${formatRp(it.unit_cost_rp)}/${it.unit_std}</strong><br><span class="sub-line">${formatRp(it.line_total_rp)}</span></td>
      <td>
        <span class="badge b-blue">${it.category}</span>
        <span class="badge ${nutBadge}">${it.nutrition === "Pangan Pokok Bergizi" ? "Bergizi" : "Ultra-Proses"}</span>
        <span class="sub-line">${confTag}</span>
      </td>
    `;
    tbody.appendChild(tr);
  });
}

function renderLedgerHistory() {
  const count = state.appData.ledger.scanned_count;
  document.getElementById("ledgerCounterPill").textContent = `${count} nota`;
}

/* =========================================================
   TAB 2: ANALITIK (3 Kartu + Grafik + Tabel)
   ========================================================= */
function renderAnalyticsTab() {
  const an = state.appData.analytics;
  const kpiGrid = document.getElementById("stapleKpiGrid");
  kpiGrid.innerHTML = "";

  const beras = an.staple_monthly_summary.find((s) => s.sku_id === "BRS_PNDN");
  const telur = an.staple_monthly_summary.find((s) => s.sku_id === "TLR_AYM");
  const minyak = an.staple_monthly_summary.find((s) => s.sku_id === "MNYK_GRG");

  const riceSvg = `<svg viewBox="0 0 24 24" fill="none" width="22" height="22"><path d="M4 12h16c0 4.4-3.6 8-8 8s-8-3.6-8-8z" stroke="currentColor" stroke-width="1.8"/><path d="M6.5 12C7 8.5 9.3 7 12 7s5 1.5 5.5 5" stroke="currentColor" stroke-width="1.8"/></svg>`;
  const eggSvg = `<svg viewBox="0 0 24 24" fill="none" width="22" height="22"><path d="M12 4c-3.5 0-6 5.2-6 9.5A6 6 0 0 0 18 13.5C18 9.2 15.5 4 12 4z" stroke="currentColor" stroke-width="1.8"/></svg>`;
  const oilSvg = `<svg viewBox="0 0 24 24" fill="none" width="22" height="22"><path d="M9 3h6v3l2.5 3.5V19a2 2 0 0 1-2 2h-7a2 2 0 0 1-2-2V9.5L9 6V3z" stroke="currentColor" stroke-width="1.8"/></svg>`;

  const cards = [
    {
      label: "Beras / Bulan",
      val: `${formatNum(beras.predicted_next_qty)} kg`,
      sub: `95% PI: ${formatNum(beras.ci_95_range[0])} - ${formatNum(beras.ci_95_range[1])} kg`,
      cls: "tile-green",
      svg: riceSvg,
    },
    {
      label: "Telur / Bulan",
      val: `${formatNum(telur.predicted_next_qty)} kg`,
      sub: `+/- ${Math.round(telur.predicted_next_qty / 1.8)} rak (${formatNum(telur.ci_95_range[0])} - ${formatNum(telur.ci_95_range[1])} kg)`,
      cls: "tile-amber",
      svg: eggSvg,
    },
    {
      label: "Minyak / Bulan",
      val: `${formatNum(minyak.predicted_next_qty)} L`,
      sub: `95% PI: ${formatNum(minyak.ci_95_range[0])} - ${formatNum(minyak.ci_95_range[1])} liter`,
      cls: "tile-blue",
      svg: oilSvg,
    },
  ];

  cards.forEach((c) => {
    const div = document.createElement("div");
    div.className = "metric-tile big-staple";
    div.innerHTML = `
      <div class="staple-head">
        <div class="tile-icon ${c.cls}">${c.svg}</div>
        <span class="tile-label">${c.label}</span>
      </div>
      <strong>${c.val}</strong>
      <span class="tile-sub">${c.sub}</span>
    `;
    kpiGrid.appendChild(div);
  });

  const busy = an.busiest_month;
  const quiet = an.quietest_month;
  document.getElementById("busyQuietSummary").textContent =
    `Ramai: ${busy.month} (${busy.active_days} hr) | Sepi: ${quiet.month} (${quiet.active_days} hr) | Estimasi Kas Bln Depan: ${formatRp(an.next_month_context.predicted_cashflow_rp)}`;

  document.getElementById("hmmStateSummary").innerHTML = `
    <span class="badge b-green">${an.fast_moving.length} Terlaris</span>
    <span class="badge b-red">${an.slow_moving.length} Lambat Laku</span>
  `;

  const tbody = document.getElementById("skuAnalyticsTbody");
  tbody.innerHTML = "";
  an.sku_analyses.forEach((s) => {
    const stBadge = s.latest_state === "Fast-Moving" ? "b-green" : (s.latest_state === "Normal" ? "b-blue" : "b-red");
    const vCells = s.viterbi_path.map((st, idx) => `<span class="v-cell v-${st[0]}" title="Bln ${idx + 1}: ${st}">${st[0]}</span>`).join("");
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><strong>${s.name}</strong><br><span class="sub-line">${s.alt_vendor_name}</span></td>
      <td><span class="badge ${stBadge}">${s.latest_state}</span></td>
      <td><div class="viterbi-strip">${vCells}</div></td>
      <td><strong>${formatNum(s.predicted_next_qty)} ${s.unit}</strong><br><span class="sub-line">${formatNum(s.ci_95_range[0])} - ${formatNum(s.ci_95_range[1])}</span></td>
      <td>Stok ${Math.round(s.p_stockout * 100)}% | Basi ${Math.round(s.p_food_waste * 100)}%</td>
    `;
    tbody.appendChild(tr);
  });

  drawCalendarChart(an.monthly_calendar_overview);
}

function drawCalendarChart(months) {
  const canvas = document.getElementById("calendarChartCanvas");
  if (!canvas || !months || months.length === 0) return;
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  const padL = 48;
  const padR = 48;
  const padT = 18;
  const padB = 28;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;
  const maxSpend = Math.max(...months.map((m) => m.total_spend_rp / 1e6), 15);
  const maxDays = 25;

  ctx.strokeStyle = "#e6ece8";
  ctx.lineWidth = 1;
  ctx.font = "11px sans-serif";
  for (let i = 0; i <= 4; i++) {
    const y = padT + (plotH * i) / 4;
    ctx.beginPath();
    ctx.moveTo(padL, y);
    ctx.lineTo(w - padR, y);
    ctx.stroke();

    ctx.fillStyle = "#5a6a61";
    ctx.textAlign = "left";
    ctx.fillText(`${((maxSpend * (4 - i)) / 4).toFixed(0)} jt`, 4, y + 4);

    ctx.fillStyle = "#0e5a8a";
    ctx.textAlign = "right";
    ctx.fillText(`${Math.round((maxDays * (4 - i)) / 4)} hr`, w - 4, y + 4);
  }

  const slotW = plotW / months.length;
  const barW = Math.min(30, slotW * 0.52);
  months.forEach((m, idx) => {
    const barH = ((m.total_spend_rp / 1e6) / maxSpend) * plotH;
    const x = padL + idx * slotW + (slotW - barW) / 2;
    const y = padT + plotH - barH;
    ctx.fillStyle = m.calendar_phase === "Pra-Libur" ? "#b93815" : "#0f6248";
    ctx.fillRect(x, y, barW, barH);

    ctx.fillStyle = "#13221b";
    ctx.textAlign = "center";
    ctx.fillText(m.month, padL + idx * slotW + slotW / 2, h - 8);
  });

  ctx.strokeStyle = "#0e5a8a";
  ctx.lineWidth = 2.4;
  ctx.beginPath();
  months.forEach((m, idx) => {
    const x = padL + idx * slotW + slotW / 2;
    const y = padT + plotH - (m.active_days / maxDays) * plotH;
    if (idx === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.stroke();

  months.forEach((m, idx) => {
    const x = padL + idx * slotW + slotW / 2;
    const y = padT + plotH - (m.active_days / maxDays) * plotH;
    ctx.fillStyle = "#ffffff";
    ctx.beginPath();
    ctx.arc(x, y, 4, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = "#0e5a8a";
    ctx.lineWidth = 2;
    ctx.stroke();
  });
  ctx.textAlign = "left";
}

/* =========================================================
   TAB 3: RENCANA BELANJA (FOL + 3 JALUR BEAM SEARCH)
   ========================================================= */
function initPlannerControls() {
  const budgetSlider = document.getElementById("sliderBudget");
  const holidaySlider = document.getElementById("sliderHoliday");
  const activeSlider = document.getElementById("sliderActiveDays");
  let activePhase = "Aktif Tinggi";

  const updateLabels = () => {
    document.getElementById("budgetValueLabel").textContent = formatRp(budgetSlider.value);
    document.getElementById("holidayValueLabel").textContent = `${holidaySlider.value} hari`;
    document.getElementById("activeDaysValueLabel").textContent = `${activeSlider.value} hari`;
  };

  const schedulePlanFetch = () => {
    updateLabels();
    clearTimeout(state.planTimer);
    state.planTimer = setTimeout(async () => {
      const res = await apiPost("/api/plan", {
        budget_max_rp: Number(budgetSlider.value),
        days_to_holiday: Number(holidaySlider.value),
        active_days: Number(activeSlider.value),
        calendar_phase: activePhase,
      });
      state.appData.analytics = res.forecast;
      state.appData.planner = res.planner;
      renderAnalyticsTab();
      renderPlannerTab();
    }, 110);
  };

  [budgetSlider, holidaySlider, activeSlider].forEach((el) => {
    el.addEventListener("input", () => {
      activePhase = Number(holidaySlider.value) <= 10 ? "Pra-Libur" : "Aktif Tinggi";
      schedulePlanFetch();
    });
  });

  document.getElementById("presetPeakMonthBtn").addEventListener("click", () => {
    budgetSlider.value = 13500000;
    holidaySlider.value = 22;
    activeSlider.value = 22;
    activePhase = "Aktif Tinggi";
    schedulePlanFetch();
  });

  document.getElementById("presetPreHolidayBtn").addEventListener("click", () => {
    budgetSlider.value = 5500000;
    holidaySlider.value = 6;
    activeSlider.value = 8;
    activePhase = "Pra-Libur";
    schedulePlanFetch();
  });
}

function renderPlannerTab() {
  const pl = state.appData.planner;
  const p = pl.parameters;
  document.getElementById("presetPeakMonthBtn").classList.toggle("is-active", p.active_days_forecast >= 20 && p.calendar_phase === "Aktif Tinggi");
  document.getElementById("presetPreHolidayBtn").classList.toggle("is-active", p.days_to_holiday <= 10 && p.calendar_phase === "Pra-Libur");

  const folRow = document.getElementById("folPillsRow");
  const folDrawer = document.getElementById("folDetailDrawer");
  folRow.innerHTML = "";
  pl.fol_reasoning.rule_traces.forEach((r) => {
    const btn = document.createElement("button");
    btn.type = "button";
    const isWarn = r.triggered && (r.rule_id === "R2_PRA_LIBUR_BASI" || r.rule_id === "R5_HIGIENE_MINYAK");
    btn.className = "fol-pill-btn" + (isWarn ? " is-alert" : "");
    btn.textContent = `${r.rule_id.replace(/_/g, " ")}: ${r.status}`;
    btn.addEventListener("click", () => {
      if (state.selectedFolId === r.rule_id && !folDrawer.hidden) {
        folDrawer.hidden = true;
        state.selectedFolId = null;
      } else {
        state.selectedFolId = r.rule_id;
        folDrawer.hidden = false;
        folDrawer.innerHTML = `<code>${r.predicate}</code> - ${r.explanation}`;
      }
    });
    folRow.appendChild(btn);
  });

  const bundlesEl = document.getElementById("clearanceBundlesList");
  bundlesEl.innerHTML = "";
  pl.fol_reasoning.clearance_bundles.forEach((b) => {
    const chip = document.createElement("span");
    chip.className = "badge b-blue";
    chip.textContent = `Bundling -${b.discount_pct}%: ${b.slow_item} + ${b.fast_anchor}`;
    bundlesEl.appendChild(chip);
  });

  const base = pl.baseline;
  document.getElementById("baselineStrip").textContent =
    `Baseline Repeat-Last-Order: ${formatRp(base.total_cost_rp)} | Stok ${base.avg_stockout_risk_pct}% | Waste ${base.avg_waste_risk_pct}%`;

  const grid = document.getElementById("threePathsGrid");
  grid.innerHTML = "";
  const pathIcons = {
    hemat_modal: `<svg viewBox="0 0 24 24" fill="none" width="18" height="18"><circle cx="12" cy="12" r="8" stroke="currentColor" stroke-width="1.8"/><path d="M12 8v8M9.5 10.5c0-1 1-1.5 2.5-1.5s2.5.5 2.5 1.5-1 1.5-2.5 1.5-2.5.5-2.5 1.5 1 1.5 2.5 1.5 2.5-.5 2.5-1.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>`,
    anti_kosong: `<svg viewBox="0 0 24 24" fill="none" width="18" height="18"><path d="M4 17l5-5 4 3 7-8" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
    minim_limbah_sehat: `<svg viewBox="0 0 24 24" fill="none" width="18" height="18"><path d="M12 20c4.5-2.5 7-6.5 7-11-3.5 0-5.8 1.4-7 3.5C10.8 10.4 8.5 9 5 9c0 4.5 2.5 8.5 7 11z" stroke="currentColor" stroke-width="1.8"/></svg>`,
  };

  pl.paths.forEach((path) => {
    const m = path.metrics;
    const cmp = path.comparison_vs_baseline;
    const card = document.createElement("div");
    card.className = "path-card" + (path.strategy_id === state.selectedPathId ? " is-selected" : "");
    card.innerHTML = `
      <div class="path-head">
        <h3>${path.title.replace(/^Jalur \d+:\s*/, "")}</h3>
        <div class="tile-icon tile-green" style="width:30px;height:30px;">${pathIcons[path.strategy_id] || ""}</div>
      </div>
      <div class="path-stats">
        <div><span>Belanja</span><strong>${formatRp(m.total_cost_rp)}</strong></div>
        <div><span>Limbah</span><strong>${m.avg_waste_risk_pct}% (-${Math.abs(cmp.waste_reduction_pct)}%)</strong></div>
        <div><span>Sehat</span><strong>${m.kantin_sehat_pct}%</strong></div>
      </div>
      <button type="button" class="${path.strategy_id === state.selectedPathId ? "btn-solid" : "btn-ghost"} compact-btn">
        ${path.strategy_id === state.selectedPathId ? "Dipilih" : "Pilih Jalur"}
      </button>
    `;
    card.addEventListener("click", () => {
      state.selectedPathId = path.strategy_id;
      renderPlannerTab();
    });
    grid.appendChild(card);
  });

  renderSelectedPathItems();
}

function renderSelectedPathItems() {
  const pl = state.appData.planner;
  const selected = pl.paths.find((p) => p.strategy_id === state.selectedPathId) || pl.paths[0];
  if (!selected) return;

  document.getElementById("selectedPathTitle").textContent = `Daftar Belanja - ${selected.title} (${selected.latency_ms} ms)`;
  const tbody = document.getElementById("selectedPathTbody");
  tbody.innerHTML = "";
  selected.items.forEach((it) => {
    const tr = document.createElement("tr");
    const folBadge = it.fol_capped ? '<span class="badge b-red">Cap <= 0.5x</span>' : '<span class="badge b-green">Aman</span>';
    tr.innerHTML = `
      <td><strong>${it.name}</strong></td>
      <td>${it.multiplier}x</td>
      <td><strong>${formatNum(it.recommended_qty)} ${it.unit}</strong></td>
      <td>${it.vendor_choice}</td>
      <td>${formatRp(it.line_cost_rp)}</td>
      <td>${folBadge}</td>
    `;
    tbody.appendChild(tr);
  });
}

/* =========================================================
   TAB 4: UJI MODEL & BENCHMARK
   ========================================================= */
function initBenchmarkControls() {
  document.getElementById("cvTargetSelect").addEventListener("change", renderBenchmarksTab);
  document.getElementById("toggleCodeMapBtn").addEventListener("click", () => {
    const d = document.getElementById("codeMapDrawer");
    d.hidden = !d.hidden;
    document.getElementById("toggleCodeMapBtn").textContent = d.hidden ? "Lihat Peta Modul" : "Tutup Peta Modul";
  });
}

function renderBenchmarksTab() {
  const b = state.appData.benchmarks;
  const cv = b.classification_5fold_cv;
  const ts = b.forecast_baselines.models;

  const headGrid = document.getElementById("benchHeadlineGrid");
  headGrid.innerHTML = `
    <div class="metric-tile">
      <div class="tile-icon tile-green"><svg viewBox="0 0 24 24" fill="none" width="20" height="20"><path d="M5 13l4 4L19 7" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg></div>
      <div><span class="tile-label">Naive Bayes Macro-F1 (${cv.dataset_size} baris)</span><strong>${cv.overall["TF-IDF + Naive Bayes"].avg_macro_f1}%</strong><span class="tile-sub">vs Keyword ${cv.overall["Keyword Baseline"].avg_macro_f1}%</span></div>
    </div>
    <div class="metric-tile">
      <div class="tile-icon tile-blue"><svg viewBox="0 0 24 24" fill="none" width="20" height="20"><path d="M4 18l5-6 4 3 7-9" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg></div>
      <div><span class="tile-label">HMM Forecaster MAPE</span><strong>${ts["HMM + Calendar Forecaster"].mape_pct}%</strong><span class="tile-sub">vs SQL SUM ${ts["SQL SUM Mean Baseline"].mape_pct}%</span></div>
    </div>
    <div class="metric-tile">
      <div class="tile-icon tile-amber"><svg viewBox="0 0 24 24" fill="none" width="20" height="20"><circle cx="12" cy="12" r="8" stroke="currentColor" stroke-width="2"/><path d="M12 8v4l3 2" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg></div>
      <div><span class="tile-label">Beam Search (B = 16)</span><strong>${b.planner_preholiday_scenario.paths[0].latency_ms} ms</strong><span class="tile-sub">Tekan waste pra-libur hingga ${b.planner_preholiday_scenario.paths[2].comparison_vs_baseline.waste_reduction_pct}%</span></div>
    </div>
  `;

  const target = document.getElementById("cvTargetSelect").value;
  const targetData = cv.per_target[target];
  const cvBody = document.getElementById("cvMetricsTbody");
  cvBody.innerHTML = "";
  Object.entries(targetData).forEach(([modelName, m]) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><strong>${modelName}</strong></td>
      <td>${m.accuracy}%</td>
      <td>${m.macro_precision}%</td>
      <td>${m.macro_recall}%</td>
      <td><strong>${m.macro_f1}%</strong></td>
    `;
    cvBody.appendChild(tr);
  });

  const nb = targetData["TF-IDF + Naive Bayes"];
  const nLbl = nb.labels.length;
  const cmBox = document.getElementById("confusionMatrixBox");
  let gridHtml = `<div class="cm-grid" style="grid-template-columns: 120px repeat(${nLbl}, 84px)">`;
  gridHtml += `<div class="cm-cell"><strong>Aktual \\ Pred</strong></div>`;
  nb.labels.forEach((lbl) => { gridHtml += `<div class="cm-cell"><strong>${lbl}</strong></div>`; });
  nb.labels.forEach((lbl, rIdx) => {
    gridHtml += `<div class="cm-cell" style="text-align:left"><strong>${lbl}</strong></div>`;
    nb.confusion_matrix[rIdx].forEach((val, cIdx) => {
      gridHtml += `<div class="cm-cell ${rIdx === cIdx ? "cm-diag" : ""}">${val}</div>`;
    });
  });
  gridHtml += `</div>`;
  cmBox.innerHTML = `<span class="sub-line">Confusion Matrix 5-Fold (TF-IDF + Naive Bayes)</span><br>${gridHtml}`;

  const tsBody = document.getElementById("tsMetricsTbody");
  tsBody.innerHTML = "";
  Object.entries(ts).forEach(([name, m]) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><strong>${name}</strong></td>
      <td>${m.rmse}</td>
      <td>${m.mae}</td>
      <td>${m.mape_pct}%</td>
      <td>${m.ci_95_coverage_pct > 0 ? m.ci_95_coverage_pct + "%" : "-"}</td>
    `;
    tsBody.appendChild(tr);
  });

  const plBody = document.getElementById("plannerBenchTbody");
  plBody.innerHTML = "";
  const appendPlannerRows = (prefix, scenario) => {
    scenario.paths.forEach((p) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td><strong>${prefix}</strong> - ${p.title.replace(/^Jalur \d+:\s*/, "")}</td>
        <td>${p.comparison_vs_baseline.savings_pct}%</td>
        <td>${p.comparison_vs_baseline.waste_reduction_pct}%</td>
        <td>${p.metrics.kantin_sehat_pct}%</td>
        <td>${p.latency_ms} ms</td>
      `;
      plBody.appendChild(tr);
    });
  };
  appendPlannerRows("Pra-Libur", b.planner_preholiday_scenario);
  appendPlannerRows("Penuh", b.planner_peak_scenario);
}

async function handleResetSession() {
  await apiPost("/api/reset", {});
  document.getElementById("scanFeedbackBanner").hidden = true;
  document.getElementById("scanActiveView").hidden = true;
  document.getElementById("scanEmptyState").hidden = false;
  await refreshFullState();
}

async function refreshFullState() {
  state.appData = await apiGet("/api/state");
  document.getElementById("visionApiStatusLabel").textContent = state.appData.gemini_api_configured
    ? "Gemini Vision API siap"
    : "Simulasi OCR lokal aktif";
  renderSampleDropdown();
  renderLedgerHistory();
  renderAnalyticsTab();
  renderPlannerTab();
  renderBenchmarksTab();
}

window.addEventListener("DOMContentLoaded", async () => {
  initTabs();
  initInputModes();
  initPlannerControls();
  initBenchmarkControls();
  await refreshFullState();
});
