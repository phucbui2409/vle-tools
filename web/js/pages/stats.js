/**
 * Scan History & Chart.js Analytics Page (UC11 - Day 41).
 * 100% DOM-safe (khong dung innerHTML).
 */

import { apiGet } from "../core/api.js";
import { initAppShell } from "./layout.js";

const STATUS_META = {
  cho_xu_ly: { label: "Đang chờ", cls: "bg-slate-100 text-slate-700" },
  dang_quet: { label: "Đang quét", cls: "bg-blue-100 text-blue-700" },
  dang_trich_xuat: { label: "Trích xuất", cls: "bg-indigo-100 text-indigo-700" },
  dang_tom_tat: { label: "Tóm tắt", cls: "bg-violet-100 text-violet-700" },
  hoan_tat: { label: "Hoàn tất", cls: "bg-emerald-100 text-emerald-700" },
  that_bai: { label: "Thất bại", cls: "bg-red-100 text-red-700" },
  da_huy: { label: "Đã hủy", cls: "bg-amber-100 text-amber-800" },
};

const ACTION_LABELS = {
  tom_tat: "Tóm tắt (SUMMARIZE)",
  danh_dau_bai_thi: "Kỳ thi (ACTION_ONLY)",
  danh_dau_nop_bai: "Nộp bài (ACTION_ONLY)",
  danh_dau_thao_luan: "Thảo luận (ACTION_ONLY)",
  bo_qua: "Bỏ qua (SKIP)",
};

const state = {
  scans: [],
  selectedScanId: null,
  statusFilter: "",
  charts: {
    types: null,
    actions: null,
    compression: null,
  },
};

function el(tag, className = "", text = null) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== null) node.textContent = String(text);
  return node;
}

function showBanner(msg, type = "info") {
  const b = document.getElementById("stats-banner");
  if (!b) return;
  const cls = {
    error: "border-red-200 bg-red-50 text-red-800",
    info: "border-blue-200 bg-blue-50 text-blue-800",
  };
  b.className = `rounded-xl border px-4 py-3 text-sm font-medium ${cls[type] || cls.info}`;
  b.textContent = msg;
  b.classList.remove("hidden");
}

function destroyChart(key) {
  if (state.charts[key]) {
    state.charts[key].destroy();
    state.charts[key] = null;
  }
}

function renderCharts(stats) {
  document.getElementById("kpi-total-resources").textContent = String(stats.tong_so_tai_nguyen || 0);
  document.getElementById("kpi-compression").textContent =
    stats.tong_so_tu_goc > 0 ? `${(Number(stats.ty_le_nen || 0) * 100).toFixed(1)}%` : "—";
  document.getElementById("kpi-coverage").textContent = `${Number(stats.do_phu_nguon_phan_tram || 0).toFixed(1)}%`;
  document.getElementById("stats-selected-label").textContent =
    `Đang xem thống kê Phiên #${stats.scan_id} — ${stats.ten_khoa_hoc} (${stats.tong_so_chuong} chương, ${stats.so_phien_ban_markdown} phiên bản Markdown)`;

  if (!window.Chart) return;

  // 1) Bar Chart: Phan bo loai hoc lieu
  destroyChart("types");
  const typeEntries = Object.entries(stats.theo_loai_tai_nguyen || {});
  const typeCtx = document.getElementById("chart-resource-types")?.getContext("2d");
  if (typeCtx) {
    state.charts.types = new window.Chart(typeCtx, {
      type: "bar",
      data: {
        labels: typeEntries.length ? typeEntries.map(([k]) => k.toUpperCase()) : ["Chưa có dữ liệu"],
        datasets: [
          {
            label: "Số lượng tài nguyên",
            data: typeEntries.length ? typeEntries.map(([, v]) => v) : [0],
            backgroundColor: "#2563eb",
            borderRadius: 6,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
      },
    });
  }

  // 2) Doughnut Chart: Bo loc 3 nhom hanh dong
  destroyChart("actions");
  const actEntries = Object.entries(stats.theo_hanh_dong_xu_ly || {});
  const actCtx = document.getElementById("chart-action-groups")?.getContext("2d");
  if (actCtx) {
    const colors = ["#10b981", "#f59e0b", "#f97316", "#0ea5e9", "#94a3b8"];
    state.charts.actions = new window.Chart(actCtx, {
      type: "doughnut",
      data: {
        labels: actEntries.length ? actEntries.map(([k]) => ACTION_LABELS[k] || k) : ["Chưa có dữ liệu"],
        datasets: [
          {
            data: actEntries.length ? actEntries.map(([, v]) => v) : [1],
            backgroundColor: actEntries.length ? actEntries.map((_, i) => colors[i % colors.length]) : ["#e2e8f0"],
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { position: "bottom", labels: { boxWidth: 12, font: { size: 11 } } } },
      },
    });
  }

  // 3) Bar Chart: So sanh so tu goc vs ban tom tat Markdown
  destroyChart("compression");
  const compCtx = document.getElementById("chart-compression")?.getContext("2d");
  if (compCtx) {
    state.charts.compression = new window.Chart(compCtx, {
      type: "bar",
      data: {
        labels: ["Văn bản gốc", "Bản tóm tắt .md"],
        datasets: [
          {
            label: "Số từ",
            data: [Number(stats.tong_so_tu_goc || 0), Number(stats.tong_so_tu_md || 0)],
            backgroundColor: ["#64748b", "#4f46e5"],
            borderRadius: 6,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
      },
    });
  }
}

async function selectScanForStats(scanId) {
  state.selectedScanId = scanId;
  renderTable();
  try {
    const stats = await apiGet(`/api/v1/scans/${scanId}/stats`);
    renderCharts(stats);
  } catch (err) {
    showBanner(`Không thể tải thống kê phiên #${scanId}: ${err.message}`, "error");
  }
}

function renderTable() {
  const tbody = document.getElementById("scans-history-tbody");
  const countEl = document.getElementById("stats-table-count");
  if (!tbody) return;

  tbody.textContent = "";
  const filtered = state.statusFilter
    ? state.scans.filter((s) => s.trang_thai === state.statusFilter)
    : state.scans;

  if (countEl) countEl.textContent = `${filtered.length} phiên`;
  document.getElementById("kpi-total-scans").textContent = String(state.scans.length);

  if (filtered.length === 0) {
    const tr = document.createElement("tr");
    const td = el("td", "px-3 py-6 text-center text-xs text-slate-500", "Không có phiên quét nào phù hợp bộ lọc.");
    td.colSpan = 6;
    tr.appendChild(td);
    tbody.appendChild(tr);
    return;
  }

  for (const s of filtered) {
    const isSel = s.id === state.selectedScanId;
    const tr = el("tr", `cursor-pointer transition ${isSel ? "bg-blue-50/70" : "hover:bg-slate-50"}`);
    tr.addEventListener("click", () => selectScanForStats(s.id));

    tr.appendChild(el("td", "px-3 py-2.5 font-mono text-xs font-bold text-slate-700", `#${s.id}`));
    tr.appendChild(el("td", "px-3 py-2.5 font-semibold text-slate-900", s.ten_khoa_hoc || `Khóa học #${s.khoa_hoc_id}`));
    tr.appendChild(el("td", "px-3 py-2.5 font-mono text-xs text-slate-600", s.che_do_tom_tat));

    const stTd = el("td", "px-3 py-2.5");
    const meta = STATUS_META[s.trang_thai] || { label: s.trang_thai, cls: "bg-slate-100 text-slate-700" };
    stTd.appendChild(
      el("span", `rounded-full px-2.5 py-0.5 text-xs font-semibold ${meta.cls}`, `${meta.label} (${s.tien_do_phan_tram}%)`)
    );
    tr.appendChild(stTd);

    const dt = s.created_at ? new Date(s.created_at).toLocaleString("vi-VN") : "—";
    tr.appendChild(el("td", "px-3 py-2.5 text-xs text-slate-500", dt));

    const actTd = el("td", "px-3 py-2.5 text-right space-x-2");
    const chartBtn = el(
      "button",
      "rounded-lg border border-blue-200 bg-blue-50 px-2.5 py-1 text-xs font-semibold text-blue-700 hover:bg-blue-100",
      "Xem biểu đồ"
    );
    chartBtn.type = "button";
    chartBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      selectScanForStats(s.id);
    });
    actTd.appendChild(chartBtn);

    if (s.latest_markdown_id) {
      const mdLink = el(
        "a",
        "rounded-lg bg-emerald-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-emerald-700",
        "Xem .md"
      );
      mdLink.href = `/viewer.html?id=${s.latest_markdown_id}`;
      mdLink.addEventListener("click", (e) => e.stopPropagation());
      actTd.appendChild(mdLink);
    }

    tr.appendChild(actTd);
    tbody.appendChild(tr);
  }
}

async function bootStats() {
  const user = await initAppShell("stats");
  if (!user) return;

  document.getElementById("stats-status-filter")?.addEventListener("change", (e) => {
    state.statusFilter = e.target.value || "";
    renderTable();
  });

  try {
    const scans = await apiGet("/api/v1/scans?limit=100");
    state.scans = Array.isArray(scans) ? scans : [];
    renderTable();
    const preferred = state.scans.find((s) => s.trang_thai === "hoan_tat") || state.scans[0];
    if (preferred) {
      await selectScanForStats(preferred.id);
    }
  } catch (err) {
    showBanner(`Không thể tải lịch sử phiên quét: ${err.message}`, "error");
  }
}

bootStats();
