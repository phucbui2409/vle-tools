/**
 * Dashboard Page Controller — aligned with Figma Screens 02, 03, 04 & 05.
 * 100% DOM-safe (khong dung innerHTML voi du lieu dong tu API).
 */

import { apiDelete, apiGet, apiPost } from "../core/api.js";
import { subscribeScanProgress } from "../core/sse.js";
import { initAppShell } from "./layout.js";

const state = {
  vleConnected: false,
  vleExpiresIn: 0,
  ttlIntervalId: null,
  courses: [],
  scans: [],
  profiles: [],
  searchQuery: "",
  activeTracker: {
    scanId: null,
    courseTitle: "",
    courseCode: "",
    subscription: null,
    logs: [],
    lastEvent: null,
  },
  tocModal: {
    course: null,
    sections: [],
    selectedOrders: new Set(),
    expandedOrders: new Set(),
    actionOverrides: {},
  },
};

const ACTIVE_SCAN_STATUSES = new Set([
  "cho_xu_ly",
  "dang_quet",
  "dang_trich_xuat",
  "dang_tom_tat",
]);

const PIPELINE_PHASES = [
  { key: "crawl_filter", step: 1, label: "Quét mục lục", minPct: 5, donePct: 28 },
  { key: "extract", step: 2, label: "Đọc & OCR", minPct: 28, donePct: 62 },
  { key: "summarize", step: 3, label: "Tóm tắt AI", minPct: 62, donePct: 90 },
  { key: "compile_verify", step: 4, label: "Tạo tệp .md", minPct: 90, donePct: 100 },
];

const ACTION_BADGES = {
  tom_tat: { label: "Tóm tắt", cls: "bg-[#ecfdf5] text-[#047857] border-[#a7f3d0]", group: "EXTRACT_AND_SUMMARIZE" },
  danh_dau_bai_thi: { label: "Bài thi", cls: "bg-[#fffbeb] text-[#b45309] border-[#fde68a]", group: "ACTION_ONLY" },
  danh_dau_nop_bai: { label: "Nộp bài", cls: "bg-orange-50 text-orange-800 border-orange-200", group: "ACTION_ONLY" },
  danh_dau_thao_luan: { label: "Thảo luận", cls: "bg-sky-50 text-sky-800 border-sky-200", group: "ACTION_ONLY" },
  bo_qua: { label: "Bỏ qua", cls: "bg-[#f1f5f9] text-[#475569] border-[#e2e8f0]", group: "SKIP" },
};

const ACTION_OVERRIDE_OPTIONS = [
  { value: "tom_tat", label: "Tóm tắt nội dung" },
  { value: "danh_dau_bai_thi", label: "Đánh dấu: Bài thi" },
  { value: "danh_dau_nop_bai", label: "Đánh dấu: Nộp bài" },
  { value: "danh_dau_thao_luan", label: "Đánh dấu: Thảo luận" },
  { value: "bo_qua", label: "Bỏ qua (SKIP)" },
];

const SCAN_STATUS_LABELS = {
  cho_xu_ly: { text: "Đang chờ", cls: "bg-[#f1f5f9] text-[#475569] border-[#e2e8f0]" },
  dang_quet: { text: "Đang quét", cls: "bg-[#eff6ff] text-[#1d4ed8] border-[#bfdbfe]" },
  dang_trich_xuat: { text: "Đọc & OCR", cls: "bg-[#eff6ff] text-[#1d4ed8] border-[#bfdbfe]" },
  dang_tom_tat: { text: "Đang tóm tắt", cls: "bg-[#eff6ff] text-[#1d4ed8] border-[#bfdbfe]" },
  hoan_tat: { text: "Hoàn tất", cls: "bg-[#ecfdf5] text-[#047857] border-[#a7f3d0]" },
  that_bai: { text: "Thất bại", cls: "bg-[#fef2f2] text-[#dc2626] border-[#fecaca]" },
  da_huy: { text: "Đã hủy", cls: "bg-[#fffbeb] text-[#b45309] border-[#fde68a]" },
};

function el(tag, className = "", text = null) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== null) node.textContent = String(text);
  return node;
}

function imgIcon(src, size = 16, className = "") {
  const img = document.createElement("img");
  img.src = src;
  img.alt = "";
  img.width = size;
  img.height = size;
  img.className = className || `h-[${size}px] w-[${size}px] shrink-0`;
  return img;
}

function formatDurationMMSS(totalSec) {
  const s = Math.max(0, Math.floor(totalSec));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
}

function formatDateTimeVN(isoStr) {
  if (!isoStr) return "Chưa quét";
  try {
    return new Date(isoStr).toLocaleString("vi-VN");
  } catch {
    return isoStr;
  }
}

export function showBanner(message, type = "info") {
  const banner = document.getElementById("dashboard-banner");
  if (!banner) return;
  const styles = {
    success: "border-[#a7f3d0] bg-[#ecfdf5] text-[#047857]",
    error: "border-[#fecaca] bg-[#fef2f2] text-[#dc2626]",
    warning: "border-[#fde68a] bg-[#fffbeb] text-[#b45309]",
    info: "border-[#bfdbfe] bg-[#eff6ff] text-[#1d4ed8]",
  };
  banner.className = `rounded-[12px] border px-4 py-3 text-[14px] font-medium ${styles[type] || styles.info}`;
  banner.textContent = message;
  banner.classList.remove("hidden");
}

function renderVleStatus() {
  const pill = document.getElementById("vle-status-pill");
  const dot = document.getElementById("vle-status-dot");
  const text = document.getElementById("vle-status-text");
  const ttlEl = document.getElementById("vle-ttl-timer");
  const disconnectBtn = document.getElementById("btn-disconnect-vle");
  const connectBtn = document.getElementById("btn-open-vle-modal");

  if (!pill || !dot || !text || !ttlEl || !disconnectBtn || !connectBtn) return;

  if (state.vleConnected && state.vleExpiresIn > 0) {
    pill.className =
      "vle-badge-connected inline-flex items-center gap-[6px] rounded-full px-[10px] py-[4px] text-[12px] leading-[16px] font-medium whitespace-nowrap";
    dot.className = "h-[7px] w-[7px] rounded-full bg-[#059669] shrink-0";
    text.textContent = "Đã kết nối VLE";
    ttlEl.textContent = `· ${formatDurationMMSS(state.vleExpiresIn)}`;
    ttlEl.classList.remove("hidden");
    disconnectBtn.classList.remove("hidden");
    connectBtn.textContent = "Đổi phiên";
  } else {
    pill.className =
      "vle-badge-disconnected inline-flex items-center gap-[6px] rounded-full px-[10px] py-[4px] text-[12px] leading-[16px] font-medium whitespace-nowrap";
    dot.className = "h-[7px] w-[7px] rounded-full bg-amber-500 shrink-0";
    text.textContent = "Chưa kết nối VLE";
    ttlEl.textContent = "";
    ttlEl.classList.add("hidden");
    disconnectBtn.classList.add("hidden");
    connectBtn.textContent = "Kết nối VLE";
  }
}

function startTtlCountdown() {
  if (state.ttlIntervalId) {
    window.clearInterval(state.ttlIntervalId);
    state.ttlIntervalId = null;
  }
  if (!state.vleConnected || state.vleExpiresIn <= 0) {
    renderVleStatus();
    return;
  }
  renderVleStatus();
  state.ttlIntervalId = window.setInterval(() => {
    state.vleExpiresIn -= 1;
    if (state.vleExpiresIn <= 0) {
      state.vleConnected = false;
      state.vleExpiresIn = 0;
      window.clearInterval(state.ttlIntervalId);
      state.ttlIntervalId = null;
    }
    renderVleStatus();
  }, 1000);
}

async function refreshVleStatus() {
  try {
    const res = await apiGet("/api/v1/vle/status");
    state.vleConnected = Boolean(res.connected);
    state.vleExpiresIn = Number(res.expires_in_seconds || 0);
    startTtlCountdown();
  } catch (err) {
    showBanner(`Không thể kiểm tra trạng thái VLE: ${err.message}`, "warning");
  }
}

function getLatestScanByCourse(courseId) {
  return state.scans.find((s) => s.khoa_hoc_id === courseId) || null;
}

function openCourseScanConfig(course) {
  window.dispatchEvent(new CustomEvent("vle:open-toc-modal", { detail: { course } }));
}

function renderCourses() {
  const grid = document.getElementById("courses-grid");
  const empty = document.getElementById("courses-empty");
  const subtitle = document.getElementById("courses-subtitle");
  if (!grid || !empty || !subtitle) return;

  const q = state.searchQuery.trim().toLowerCase();
  const filtered = state.courses.filter((c) => {
    if (!q) return true;
    return [c.ten_khoa_hoc, c.ma_khoa_hoc, c.giang_vien, c.hoc_ky]
      .filter(Boolean)
      .some((v) => String(v).toLowerCase().includes(q));
  });

  subtitle.textContent =
    state.courses.length > 0
      ? `${state.courses.length} học phần đã đồng bộ từ vle.hcmue.edu.vn${
          q ? ` (đang lọc còn ${filtered.length})` : ""
        } · Bấm chọn 1 môn để quét và tạo tài liệu ôn tập`
      : "Chưa có học phần nào · Bấm Đồng bộ từ VLE để tải danh sách khóa học của bạn";

  grid.textContent = "";
  if (filtered.length === 0) {
    empty.classList.remove("hidden");
    return;
  }
  empty.classList.add("hidden");

  for (const course of filtered) {
    const latestScan = getLatestScanByCourse(course.id);
    const hasMd = Boolean(latestScan && latestScan.latest_markdown_id);
    const isRunning = Boolean(latestScan && ACTIVE_SCAN_STATUSES.has(latestScan.trang_thai));

    // Figma CourseCard (5:119)
    const card = el("article", "vle-course-card group flex flex-col justify-between gap-[14px] p-[20px]");
    card.dataset.courseId = String(course.id);

    // 1. Meta Row (Code Pill + Semester + subtle delete action)
    const metaRow = el("div", "flex items-center justify-between gap-2");
    const codePill = el(
      "span",
      "rounded-[6px] bg-[#f1f5f9] px-[8px] py-[3px] font-mono text-[12px] leading-[16px] font-medium text-[#0f172a]",
      course.ma_khoa_hoc || `VLE#${course.vle_course_id}`
    );

    const metaRight = el("div", "flex items-center gap-2");
    metaRight.appendChild(
      el(
        "span",
        "text-[12px] leading-[18px] text-[#94a3b8]",
        course.hoc_ky || (course.lan_quet_cuoi ? formatDateTimeVN(course.lan_quet_cuoi) : "vle.hcmue.edu.vn")
      )
    );

    const delBtn = el(
      "button",
      "rounded-[6px] p-1 text-[#94a3b8] opacity-60 transition hover:bg-[#fef2f2] hover:text-[#dc2626] group-hover:opacity-100",
      "×"
    );
    delBtn.type = "button";
    delBtn.title = "Xóa khóa học khỏi danh sách";
    delBtn.setAttribute("aria-label", `Xóa khóa học ${course.ten_khoa_hoc}`);
    delBtn.addEventListener("click", async () => {
      if (!window.confirm(`Xóa khóa học "${course.ten_khoa_hoc}" khỏi danh sách?`)) return;
      try {
        await apiDelete(`/api/v1/courses/${course.id}`);
        showBanner(`Đã xóa khóa học "${course.ten_khoa_hoc}".`, "success");
        await refreshDashboardData();
      } catch (err) {
        showBanner(`Không thể xóa khóa học: ${err.message}`, "error");
      }
    });
    metaRight.appendChild(delBtn);
    metaRow.append(codePill, metaRight);

    // 2. Body (Title + Instructor)
    const body = el("div", "space-y-[4px]");
    body.appendChild(el("h3", "vle-card-title line-clamp-2", course.ten_khoa_hoc));
    body.appendChild(
      el(
        "p",
        "truncate text-[12px] leading-[18px] text-[#475569]",
        course.giang_vien ? `GV: ${course.giang_vien}` : "Giảng viên: Đang cập nhật"
      )
    );

    // 3. Divider
    const divider = el("div", "h-px w-full bg-[#e2e8f0]");

    // 4. Footer (Status Badge + Primary/Secondary Action matching Figma 5:128)
    const footer = el("div", "flex items-center justify-between gap-2");

    let statusBadge;
    if (isRunning) {
      statusBadge = el(
        "span",
        "inline-flex items-center gap-[6px] whitespace-nowrap rounded-full border border-[#bfdbfe] bg-[#eff6ff] px-[9px] py-[4px] text-[12px] leading-[16px] font-medium text-[#1d4ed8]"
      );
      statusBadge.append(
        el("span", "h-[7px] w-[7px] rounded-full bg-[#2563eb]"),
        el("span", "", `Đang quét · ${latestScan.tien_do_phan_tram || 0}%`)
      );
    } else if (hasMd) {
      statusBadge = el(
        "span",
        "inline-flex items-center gap-[6px] whitespace-nowrap rounded-full border border-[#a7f3d0] bg-[#ecfdf5] px-[9px] py-[4px] text-[12px] leading-[16px] font-medium text-[#047857]"
      );
      statusBadge.append(
        imgIcon("/assets/figma/status-dot-success.svg", 7, "h-[7px] w-[7px] shrink-0"),
        el("span", "", "Đã có bản .md")
      );
    } else {
      statusBadge = el(
        "span",
        "vle-badge-neutral inline-flex items-center gap-[6px] whitespace-nowrap rounded-full px-[9px] py-[4px] text-[12px] leading-[16px] font-medium",
        "Chưa quét"
      );
    }

    const actionsWrap = el("div", "flex shrink-0 items-center gap-1.5");
    if (isRunning) {
      const trackBtn = el("button", "vle-btn-secondary-sm whitespace-nowrap", "Xem tiến độ");
      trackBtn.type = "button";
      trackBtn.addEventListener("click", () => {
        startLiveScanTracker(latestScan.id, course.ten_khoa_hoc, course.ma_khoa_hoc || "");
      });
      actionsWrap.appendChild(trackBtn);
    } else if (hasMd) {
      const rescanBtn = el(
        "button",
        "whitespace-nowrap rounded-[6px] px-[7px] py-[6px] text-[12px] leading-[16px] font-medium text-[#475569] hover:bg-[#f1f5f9] hover:text-[#0f172a]",
        "Quét lại"
      );
      rescanBtn.type = "button";
      rescanBtn.addEventListener("click", () => openCourseScanConfig(course));

      const viewLink = el("a", "vle-btn-secondary-sm whitespace-nowrap", "Xem tài liệu");
      viewLink.href = `/viewer.html?id=${latestScan.latest_markdown_id}`;
      actionsWrap.append(rescanBtn, viewLink);
    } else {
      const scanBtn = el("button", "vle-btn-primary-sm whitespace-nowrap", "Quét & Tóm tắt");
      scanBtn.type = "button";
      scanBtn.addEventListener("click", () => openCourseScanConfig(course));
      actionsWrap.appendChild(scanBtn);
    }

    footer.append(statusBadge, actionsWrap);
    card.append(metaRow, body, divider, footer);
    grid.appendChild(card);
  }
}

function renderRecentScans() {
  const container = document.getElementById("recent-scans-list");
  const card = document.getElementById("recent-scans-card");
  if (!container) return;
  container.textContent = "";

  const recent = state.scans.slice(0, 5);
  if (recent.length === 0) {
    if (card) card.classList.add("hidden");
    return;
  }
  if (card) card.classList.remove("hidden");

  for (const scan of recent) {
    const row = el("div", "flex flex-wrap items-center justify-between gap-3 py-3");
    const left = el("div", "min-w-0");
    left.appendChild(
      el("p", "truncate text-[14px] font-semibold text-[#0f172a]", scan.ten_khoa_hoc || `Khóa học #${scan.khoa_hoc_id}`)
    );
    left.appendChild(
      el(
        "p",
        "mt-0.5 text-[12px] text-[#475569]",
        `Phiên #${scan.id} · ${scan.che_do_tom_tat} · ${formatDateTimeVN(scan.created_at)}`
      )
    );

    const right = el("div", "flex items-center gap-2");
    const info = SCAN_STATUS_LABELS[scan.trang_thai] || {
      text: scan.trang_thai,
      cls: "bg-[#f1f5f9] text-[#475569] border-[#e2e8f0]",
    };
    right.appendChild(
      el(
        "span",
        `rounded-full border px-[10px] py-[3px] text-[12px] font-medium ${info.cls}`,
        `${info.text} · ${scan.tien_do_phan_tram}%`
      )
    );
    if (scan.latest_markdown_id) {
      const openBtn = el("a", "vle-btn-secondary-sm", "Mở tài liệu");
      openBtn.href = `/viewer.html?id=${scan.latest_markdown_id}`;
      right.appendChild(openBtn);
    } else if (ACTIVE_SCAN_STATUSES.has(scan.trang_thai)) {
      const trackBtn = el("button", "vle-btn-primary-sm", "Theo dõi");
      trackBtn.type = "button";
      trackBtn.addEventListener("click", () => {
        startLiveScanTracker(scan.id, scan.ten_khoa_hoc || `Khóa học #${scan.khoa_hoc_id}`);
      });
      right.appendChild(trackBtn);
    }

    row.append(left, right);
    container.appendChild(row);
  }
}

export async function refreshDashboardData() {
  try {
    const [courses, scans] = await Promise.all([
      apiGet("/api/v1/courses"),
      apiGet("/api/v1/scans?limit=30"),
    ]);
    state.courses = Array.isArray(courses) ? courses : [];
    state.scans = Array.isArray(scans) ? scans : [];
    renderCourses();
    renderRecentScans();
  } catch (err) {
    showBanner(`Không thể tải dữ liệu bảng điều khiển: ${err.message}`, "error");
  }
}

function wireVleModal() {
  const modal = document.getElementById("vle-connect-modal");
  const openBtn = document.getElementById("btn-open-vle-modal");
  const closeBtn = document.getElementById("btn-close-vle-modal");
  const cancelEphemeral = document.getElementById("btn-cancel-ephemeral");
  const formEphemeral = document.getElementById("form-vle-ephemeral");
  const errBox = document.getElementById("vle-modal-error");
  const disconnectBtn = document.getElementById("btn-disconnect-vle");

  if (!modal || !openBtn || !formEphemeral) return;

  const setModalError = (msg) => {
    if (!msg) {
      errBox.classList.add("hidden");
      errBox.textContent = "";
    } else {
      errBox.textContent = msg;
      errBox.classList.remove("hidden");
    }
  };

  const openModal = () => {
    setModalError("");
    modal.classList.remove("hidden");
    modal.classList.add("flex");
  };

  const closeModal = () => {
    modal.classList.add("hidden");
    modal.classList.remove("flex");
    setModalError("");
    formEphemeral.reset();
  };

  openBtn.addEventListener("click", openModal);
  closeBtn?.addEventListener("click", closeModal);
  cancelEphemeral?.addEventListener("click", closeModal);
  modal.addEventListener("click", (e) => {
    if (e.target === modal) closeModal();
  });

  formEphemeral.addEventListener("submit", async (e) => {
    e.preventDefault();
    const submitBtn = document.getElementById("btn-submit-ephemeral");
    const userIn = document.getElementById("vle-username-input");
    const passIn = document.getElementById("vle-password-input");
    setModalError("");
    submitBtn.disabled = true;
    const origLabel = submitBtn.textContent;
    submitBtn.textContent = "Đang xác thực...";
    try {
      const res = await apiPost(
        "/api/v1/vle/connect",
        {
          mode: "ephemeral_login",
          vle_username: userIn.value.trim(),
          vle_password: passIn.value,
        },
        { timeoutMs: 35000, skipAuthRedirect: true }
      );
      passIn.value = "";
      state.vleConnected = Boolean(res.connected);
      state.vleExpiresIn = Number(res.expires_in_seconds || 1800);
      startTtlCountdown();
      closeModal();
      showBanner(res.message || "Đã kết nối phiên VLE HCMUE thành công!", "success");
    } catch (err) {
      passIn.value = "";
      setModalError(err.message || "Đăng nhập tạm VLE thất bại.");
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = origLabel;
    }
  });

  disconnectBtn?.addEventListener("click", async () => {
    try {
      await apiDelete("/api/v1/vle/session");
      state.vleConnected = false;
      state.vleExpiresIn = 0;
      startTtlCountdown();
      showBanner("Đã ngắt kết nối và xóa sạch phiên VLE khỏi bộ nhớ Redis.", "info");
    } catch (err) {
      showBanner(`Không thể ngắt kết nối VLE: ${err.message}`, "error");
    }
  });
}

function wireToolbar() {
  const syncBtn = document.getElementById("btn-sync-courses");
  const searchInput = document.getElementById("course-search-input");

  searchInput?.addEventListener("input", (e) => {
    state.searchQuery = e.target.value || "";
    renderCourses();
  });

  syncBtn?.addEventListener("click", async () => {
    if (!state.vleConnected) {
      showBanner("Vui lòng kết nối phiên VLE trước khi đồng bộ My Courses.", "warning");
      document.getElementById("btn-open-vle-modal")?.click();
      return;
    }
    syncBtn.disabled = true;
    const origText = syncBtn.textContent;
    syncBtn.textContent = "Đang đồng bộ...";
    try {
      const res = await apiPost("/api/v1/courses/sync", {}, { timeoutMs: 30000, skipAuthRedirect: true });
      showBanner(`Đồng bộ thành công ${res.synced_count ?? 0} khóa học từ vle.hcmue.edu.vn!`, "success");
      await refreshDashboardData();
    } catch (err) {
      showBanner(`Đồng bộ My Courses thất bại: ${err.message}`, "error");
      if (err.status === 401) {
        await refreshVleStatus();
      }
    } finally {
      syncBtn.disabled = false;
      syncBtn.textContent = origText;
    }
  });
}

function getEffectiveAction(res) {
  const key = res.nguon_url || res.vle_resource_id;
  return state.tocModal.actionOverrides[key] || res.hanh_dong_xu_ly;
}

function renderTocGroupCounts() {
  const host = document.getElementById("toc-group-summary");
  const footer = document.getElementById("toc-selected-footer");
  const selectAllBtn = document.getElementById("btn-toc-select-all");
  if (!host) return;
  host.textContent = "";

  const totalSec = state.tocModal.sections.length;
  const selSec = state.tocModal.selectedOrders.size;
  const counts = { EXTRACT_AND_SUMMARIZE: 0, ACTION_ONLY: 0, SKIP: 0 };
  let selectedResources = 0;

  for (const sec of state.tocModal.sections) {
    if (!state.tocModal.selectedOrders.has(sec.thu_tu)) continue;
    for (const r of sec.tai_nguyens || []) {
      const act = getEffectiveAction(r);
      const grp = (ACTION_BADGES[act] && ACTION_BADGES[act].group) || "EXTRACT_AND_SUMMARIZE";
      counts[grp] = (counts[grp] || 0) + 1;
      if (grp !== "SKIP") selectedResources += 1;
    }
  }

  if (selectAllBtn) {
    selectAllBtn.textContent = totalSec > 0 ? `Chọn tất cả (${selSec}/${totalSec})` : "Chọn tất cả";
  }
  if (footer) {
    footer.textContent =
      totalSec > 0
        ? `Đã chọn: ${selSec} chương · ${selectedResources} tài liệu`
        : "Tự động quét toàn bộ chương mục hợp lệ";
  }

  host.append(
    el("span", "rounded-full border border-[#a7f3d0] bg-[#ecfdf5] px-[10px] py-[3px] text-[#047857]", `Tóm tắt: ${counts.EXTRACT_AND_SUMMARIZE}`),
    el("span", "rounded-full border border-[#fde68a] bg-[#fffbeb] px-[10px] py-[3px] text-[#b45309]", `Hành động: ${counts.ACTION_ONLY}`),
    el("span", "rounded-full border border-[#e2e8f0] bg-[#f1f5f9] px-[10px] py-[3px] text-[#475569]", `Bỏ qua: ${counts.SKIP}`)
  );
}

function renderTocSections() {
  const host = document.getElementById("toc-sections-list");
  if (!host) return;
  host.textContent = "";
  renderTocGroupCounts();

  if (state.tocModal.sections.length === 0) {
    host.appendChild(
      el(
        "p",
        "rounded-[10px] border border-dashed border-[#cbd5e1] bg-[#f8fafc] p-6 text-center text-[13px] text-[#475569]",
        "Chưa có mục lục xem trước. Bạn vẫn có thể bấm Bắt đầu quét & Tóm tắt để hệ thống tự động quét toàn khóa học."
      )
    );
    return;
  }

  for (const sec of state.tocModal.sections) {
    const isChecked = state.tocModal.selectedOrders.has(sec.thu_tu);
    const isExpanded = state.tocModal.expandedOrders.has(sec.thu_tu);
    const items = sec.tai_nguyens || [];

    // Figma ChapterRow (5:134)
    const secCard = el(
      "div",
      `overflow-hidden rounded-[10px] border transition ${
        isChecked ? "border-[#bfdbfe] bg-white" : "border-[#e2e8f0] bg-[#f8fafc]/60"
      }`
    );

    const secHeader = el("div", "flex items-center justify-between gap-3 px-[14px] py-[11px]");
    const checkLabel = el("label", "flex min-w-0 flex-1 cursor-pointer items-center gap-[10px]");
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.className = "h-[16px] w-[16px] shrink-0 rounded-[4px] accent-[#2563eb]";
    cb.checked = isChecked;
    cb.addEventListener("change", () => {
      if (cb.checked) state.tocModal.selectedOrders.add(sec.thu_tu);
      else state.tocModal.selectedOrders.delete(sec.thu_tu);
      renderTocSections();
    });
    checkLabel.append(
      cb,
      el("span", "truncate text-[14px] font-medium text-[#0f172a]", sec.tieu_de)
    );

    const rightTools = el("div", "flex shrink-0 items-center gap-2");
    rightTools.appendChild(
      el(
        "span",
        "rounded-full bg-[#f1f5f9] px-[9px] py-[2px] text-[12px] font-medium text-[#475569]",
        `${items.length} tài liệu`
      )
    );
    if (items.length > 0) {
      const expandBtn = el(
        "button",
        "rounded-[6px] px-2 py-1 text-[11px] font-semibold text-[#2563eb] hover:bg-[#eff6ff]",
        isExpanded ? "Thu gọn" : "Chi tiết"
      );
      expandBtn.type = "button";
      expandBtn.addEventListener("click", () => {
        if (state.tocModal.expandedOrders.has(sec.thu_tu)) {
          state.tocModal.expandedOrders.delete(sec.thu_tu);
        } else {
          state.tocModal.expandedOrders.add(sec.thu_tu);
        }
        renderTocSections();
      });
      rightTools.appendChild(expandBtn);
    }

    secHeader.append(checkLabel, rightTools);
    secCard.appendChild(secHeader);

    if (isExpanded && items.length > 0) {
      const list = el("div", "divide-y divide-[#f1f5f9] border-t border-[#e2e8f0] bg-[#f8fafc]/60");
      for (const res of items) {
        const effectiveAct = getEffectiveAction(res);
        const badge = ACTION_BADGES[effectiveAct] || ACTION_BADGES.tom_tat;
        const overrideKey = res.nguon_url || res.vle_resource_id;

        const row = el("div", "flex flex-col gap-2 px-[14px] py-[10px] sm:flex-row sm:items-center sm:justify-between");
        const info = el("div", "min-w-0 flex-1 space-y-0.5");

        const topLine = el("div", "flex flex-wrap items-center gap-1.5");
        topLine.appendChild(
          el("span", `rounded-full border px-2 py-0.5 text-[11px] font-medium ${badge.cls}`, badge.label)
        );
        topLine.appendChild(
          el("span", "rounded bg-[#e2e8f0]/70 px-1.5 py-0.5 font-mono text-[10px] text-[#475569]", res.loai_tai_nguyen)
        );
        topLine.appendChild(el("span", "truncate text-[12px] font-semibold text-[#0f172a]", res.tieu_de));
        info.appendChild(topLine);

        const subParts = [];
        if (res.ly_do) subParts.push(res.ly_do);
        if (res.deadline_luc) subParts.push(`Hạn: ${formatDateTimeVN(res.deadline_luc)}`);
        if (subParts.length > 0) {
          info.appendChild(el("p", "text-[11px] text-[#64748b]", subParts.join(" · ")));
        }

        const sel = el(
          "select",
          "shrink-0 rounded-[6px] border border-[#cbd5e1] bg-white px-2 py-1 text-[12px] text-[#0f172a] focus:border-[#2563eb] focus:outline-none"
        );
        sel.setAttribute("aria-label", `Ghi đè nhãn cho ${res.tieu_de}`);
        for (const opt of ACTION_OVERRIDE_OPTIONS) {
          if (res.loai_tai_nguyen === "exam" && opt.value === "tom_tat") continue;
          const o = document.createElement("option");
          o.value = opt.value;
          o.textContent = opt.label;
          if (opt.value === effectiveAct) o.selected = true;
          sel.appendChild(o);
        }
        sel.addEventListener("change", () => {
          if (sel.value === res.hanh_dong_xu_ly) {
            delete state.tocModal.actionOverrides[overrideKey];
          } else {
            state.tocModal.actionOverrides[overrideKey] = sel.value;
          }
          renderTocSections();
        });

        row.append(info, sel);
        list.appendChild(row);
      }
      secCard.appendChild(list);
    }

    host.appendChild(secCard);
  }
}

function syncStylePillsFromProfileSelect() {
  const select = document.getElementById("scan-profile-select");
  const pills = document.querySelectorAll("[data-style-pill]");
  if (!select) return;

  const chosenProfile = state.profiles.find((p) => String(p.id) === select.value);
  const activeStyle = chosenProfile ? chosenProfile.phong_cach : "chi_tiet";
  for (const btn of pills) {
    const active = btn.dataset.stylePill === activeStyle;
    btn.className = active
      ? "rounded-[8px] border border-[#2563eb] bg-[#eff6ff] px-2 py-[8px] text-[12px] font-semibold text-[#1d4ed8]"
      : "rounded-[8px] border border-[#e2e8f0] bg-white px-2 py-[8px] text-[12px] font-medium text-[#475569] hover:bg-[#f8fafc]";
  }
}

async function populateProfilesDropdown() {
  const select = document.getElementById("scan-profile-select");
  if (!select) return;
  try {
    const profiles = await apiGet("/api/v1/profiles");
    state.profiles = Array.isArray(profiles) ? profiles : [];
    select.textContent = "";
    const defOpt = document.createElement("option");
    defOpt.value = "";
    defOpt.textContent = "Mặc định hệ thống (Ôn thi chi tiết)";
    select.appendChild(defOpt);
    for (const p of state.profiles) {
      const o = document.createElement("option");
      o.value = String(p.id);
      o.textContent = `${p.ten_cau_hinh}${p.is_system ? " [Mẫu]" : ""}${p.mac_dinh ? " ★" : ""}`;
      if (p.mac_dinh && !p.is_system) o.selected = true;
      select.appendChild(o);
    }
    syncStylePillsFromProfileSelect();
  } catch {
    // Khong chan luong neu loi nhe khi tai profiles
  }
}

async function loadCourseTocIntoModal(course) {
  const loading = document.getElementById("toc-loading");
  const alertBox = document.getElementById("toc-alert");
  const skipCheckbox = document.getElementById("scan-skip-default");
  const boQua = skipCheckbox ? Boolean(skipCheckbox.checked) : true;

  alertBox.classList.add("hidden");
  loading.classList.remove("hidden");
  state.tocModal.sections = [];
  state.tocModal.selectedOrders = new Set();
  state.tocModal.expandedOrders = new Set();
  state.tocModal.actionOverrides = {};
  renderTocSections();

  try {
    const res = await apiGet(
      `/api/v1/courses/${course.id}/toc?bo_qua_mac_dinh=${boQua ? "true" : "false"}`,
      { timeoutMs: 25000, skipAuthRedirect: true }
    );
    state.tocModal.sections = Array.isArray(res.sections) ? res.sections : [];
    state.tocModal.selectedOrders = new Set(state.tocModal.sections.map((s) => s.thu_tu));
    renderTocSections();
  } catch (err) {
    alertBox.textContent =
      err && err.status === 401
        ? "Phiên VLE HCMUE chưa kết nối hoặc đã hết hạn. Hãy bấm Kết nối VLE ở thanh trên cùng để xem trước cây chương mục trực tiếp."
        : `Không tải được cây mục lục trực tiếp từ VLE (${err.message}). Nếu đã kết nối phiên VLE mới, hãy thử lại.`;
    alertBox.className = "mt-3 rounded-[8px] border border-[#fde68a] bg-[#fffbeb] px-3.5 py-2.5 text-[12px] text-[#b45309]";
    alertBox.classList.remove("hidden");
  } finally {
    loading.classList.add("hidden");
  }
}

function wireTocScanModal() {
  const modal = document.getElementById("toc-scan-modal");
  const closeBtn = document.getElementById("btn-close-toc-modal");
  const cancelBtn = document.getElementById("btn-cancel-toc-modal");
  const selectAllBtn = document.getElementById("btn-toc-select-all");
  const deselectAllBtn = document.getElementById("btn-toc-deselect-all");
  const form = document.getElementById("form-start-scan");
  const modeSel = document.getElementById("scan-mode-select");
  const provSel = document.getElementById("scan-provider-select");
  const skipCb = document.getElementById("scan-skip-default");
  const aiSub = document.getElementById("scan-ai-suboptions");
  const profSel = document.getElementById("scan-profile-select");

  if (!modal || !form) return;
  window.__vleTocModalReady = true;

  const updateEngineCardsVisual = (choice) => {
    const cards = document.querySelectorAll("[data-engine-card]");
    for (const c of cards) {
      const isSelected = c.dataset.engineCard === choice;
      c.className = isSelected
        ? "flex cursor-pointer items-start gap-[12px] rounded-[10px] border-2 border-[#2563eb] bg-[#eff6ff]/60 p-[14px] transition"
        : "flex cursor-pointer items-start gap-[12px] rounded-[10px] border border-[#e2e8f0] bg-white p-[14px] transition hover:border-[#cbd5e1]";
      const radio = c.querySelector('input[type="radio"]');
      if (radio) radio.checked = isSelected;
    }
    if (choice === "offline") {
      modeSel.value = "TEXTRANK_OFFLINE";
      provSel.value = "none";
      provSel.disabled = true;
      aiSub?.classList.add("hidden");
    } else {
      if (modeSel.value === "TEXTRANK_OFFLINE") modeSel.value = "HYBRID";
      provSel.disabled = false;
      if (provSel.value === "none") provSel.value = "gemini";
      aiSub?.classList.remove("hidden");
    }
  };

  for (const radio of document.querySelectorAll('input[name="figma_engine_choice"]')) {
    radio.addEventListener("change", () => updateEngineCardsVisual(radio.value));
  }
  updateEngineCardsVisual("offline");

  modeSel?.addEventListener("change", () => {
    const isOffline = modeSel.value === "TEXTRANK_OFFLINE";
    provSel.disabled = isOffline;
    if (isOffline) {
      provSel.value = "none";
      updateEngineCardsVisual("offline");
    } else if (provSel.value === "none") {
      provSel.value = "gemini";
    }
  });

  // Wire Style Picker Pills -> Profile select
  for (const pill of document.querySelectorAll("[data-style-pill]")) {
    pill.addEventListener("click", () => {
      const targetStyle = pill.dataset.stylePill;
      const match =
        state.profiles.find((p) => p.phong_cach === targetStyle && !p.is_system) ||
        state.profiles.find((p) => p.phong_cach === targetStyle);
      if (profSel) {
        profSel.value = match ? String(match.id) : "";
      }
      for (const b of document.querySelectorAll("[data-style-pill]")) {
        const active = b === pill;
        b.className = active
          ? "rounded-[8px] border border-[#2563eb] bg-[#eff6ff] px-2 py-[8px] text-[12px] font-semibold text-[#1d4ed8]"
          : "rounded-[8px] border border-[#e2e8f0] bg-white px-2 py-[8px] text-[12px] font-medium text-[#475569] hover:bg-[#f8fafc]";
      }
    });
  }
  profSel?.addEventListener("change", syncStylePillsFromProfileSelect);

  const closeModal = () => {
    modal.classList.add("hidden");
    modal.classList.remove("flex");
  };
  closeBtn?.addEventListener("click", closeModal);
  cancelBtn?.addEventListener("click", closeModal);
  modal.addEventListener("click", (e) => {
    if (e.target === modal) closeModal();
  });

  selectAllBtn?.addEventListener("click", () => {
    state.tocModal.selectedOrders = new Set(state.tocModal.sections.map((s) => s.thu_tu));
    renderTocSections();
  });
  deselectAllBtn?.addEventListener("click", () => {
    state.tocModal.selectedOrders = new Set();
    renderTocSections();
  });
  skipCb?.addEventListener("change", () => {
    if (state.tocModal.course) loadCourseTocIntoModal(state.tocModal.course);
  });

  window.addEventListener("vle:open-toc-modal", async (ev) => {
    const course = ev.detail && ev.detail.course;
    if (!course) return;
    state.tocModal.course = course;
    const titleEl = document.getElementById("toc-modal-title");
    const badgeEl = document.getElementById("toc-course-badge");
    const subEl = document.getElementById("toc-modal-subtitle");
    if (titleEl) titleEl.textContent = course.ten_khoa_hoc;
    if (badgeEl) {
      const parts = [course.ma_khoa_hoc, course.hoc_ky].filter(Boolean);
      badgeEl.textContent = parts.join(" · ") || `VLE #${course.vle_course_id}`;
    }
    if (subEl) subEl.textContent = course.giang_vien ? `GV: ${course.giang_vien}` : "";

    modal.classList.remove("hidden");
    modal.classList.add("flex");
    await Promise.all([populateProfilesDropdown(), loadCourseTocIntoModal(course)]);
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const course = state.tocModal.course;
    if (!course) return;
    const submitBtn = document.getElementById("btn-start-scan-submit");
    submitBtn.disabled = true;

    const selectedOrders =
      state.tocModal.sections.length > 0 ? Array.from(state.tocModal.selectedOrders) : null;
    const profileVal = document.getElementById("scan-profile-select")?.value;
    const modelVal = document.getElementById("scan-model-input")?.value.trim();

    const payload = {
      khoa_hoc_id: course.id,
      cau_hinh_id: profileVal ? Number(profileVal) : null,
      che_do_tom_tat: modeSel.value,
      nha_cung_cap_llm: modeSel.value === "TEXTRANK_OFFLINE" ? "none" : provSel.value,
      ten_model_llm: modelVal || null,
      pdf_engine: document.getElementById("scan-pdf-engine").value,
      che_do_nhung_anh: document.getElementById("scan-embed-mode").value,
      bo_qua_mac_dinh: Boolean(document.getElementById("scan-skip-default").checked),
      bao_gom_ocr: Boolean(document.getElementById("scan-enable-ocr").checked),
      phan_tich_video_voice: Boolean(document.getElementById("scan-enable-media").checked),
      selected_chapter_orders: selectedOrders,
      action_overrides:
        Object.keys(state.tocModal.actionOverrides).length > 0
          ? { ...state.tocModal.actionOverrides }
          : null,
    };

    try {
      const createdScan = await apiPost("/api/v1/scans", payload);
      closeModal();
      showBanner(`Đã khởi tạo phiên quét #${createdScan.id} cho "${course.ten_khoa_hoc}".`, "success");
      window.dispatchEvent(
        new CustomEvent("vle:scan-started", {
          detail: { scan: createdScan, courseCode: course.ma_khoa_hoc || "" },
        })
      );
      await refreshDashboardData();
    } catch (err) {
      const alertBox = document.getElementById("toc-alert");
      if (alertBox) {
        alertBox.textContent = `Không thể tạo phiên quét: ${err.message}`;
        alertBox.className = "mt-3 rounded-[8px] border border-[#fecaca] bg-[#fef2f2] px-3.5 py-2.5 text-[12px] text-[#dc2626]";
        alertBox.classList.remove("hidden");
      }
    } finally {
      submitBtn.disabled = false;
    }
  });
}

function getCurrentStepNumber(pct, status) {
  if (status === "hoan_tat" || pct >= 90) return 4;
  if (pct >= 62) return 3;
  if (pct >= 28) return 2;
  return 1;
}

function renderActiveScanTracker() {
  const host = document.getElementById("active-scan-section");
  if (!host) return;
  const tracker = state.activeTracker;
  if (!tracker.scanId) {
    host.classList.add("hidden");
    host.textContent = "";
    return;
  }

  host.classList.remove("hidden");
  host.textContent = "";

  const ev = tracker.lastEvent || {
    status: "cho_xu_ly",
    percent: 0,
    phase: "snapshot",
    message: "Đang kết nối luồng tiến độ thời gian thực...",
  };
  const pct = Math.max(0, Math.min(100, Number(ev.percent || 0)));
  const isRunning = ACTIVE_SCAN_STATUSES.has(ev.status);
  const statusMeta = SCAN_STATUS_LABELS[ev.status] || {
    text: ev.status,
    cls: "bg-[#f1f5f9] text-[#475569] border-[#e2e8f0]",
  };
  const currentStep = getCurrentStepNumber(pct, ev.status);

  // Figma 05 · Progress Card (7:412)
  const card = el("div", "vle-card mx-auto max-w-[740px] space-y-[22px] rounded-[16px] p-[28px] sm:p-[32px]");

  // Top meta row (Badge + Course code)
  const topRow = el("div", "flex flex-wrap items-center justify-between gap-2");
  const badge = el(
    "span",
    `inline-flex items-center gap-[6px] rounded-full border px-[10px] py-[4px] text-[12px] font-medium ${statusMeta.cls}`
  );
  const bDot = el(
    "span",
    `h-[7px] w-[7px] rounded-full ${
      ev.status === "hoan_tat"
        ? "bg-[#059669]"
        : ev.status === "that_bai"
        ? "bg-[#dc2626]"
        : "vle-anim-live-dot bg-[#2563eb]"
    }`
  );
  badge.append(bDot, el("span", "", isRunning ? `Đang xử lý · ${statusMeta.text}` : statusMeta.text));
  topRow.append(
    badge,
    el(
      "span",
      "font-mono text-[12px] font-medium text-[#64748b]",
      `${tracker.courseCode ? `${tracker.courseCode} · ` : ""}Phiên #${tracker.scanId}`
    )
  );

  // Headline block (7:418)
  const headBlock = el("div", "space-y-[6px]");
  headBlock.appendChild(
    el(
      "h2",
      "vle-page-title",
      ev.status === "hoan_tat"
        ? `Hoàn tất tóm tắt: ${tracker.courseTitle}`
        : `Đang quét & tóm tắt: ${tracker.courseTitle}`
    )
  );
  headBlock.appendChild(
    el(
      "p",
      "text-[14px] leading-[22px] text-[#475569]",
      "Hệ thống tự động trích xuất tài liệu và tổng hợp tệp Markdown. Bạn có thể mở xem kết quả ngay khi hoàn tất."
    )
  );

  // Progress bar block (7:421)
  const progBlock = el("div", "space-y-[10px]");
  const progHeader = el("div", "flex items-center justify-between gap-3");
  progHeader.appendChild(
    el(
      "span",
      "truncate text-[14px] font-medium text-[#0f172a]",
      `Bước ${currentStep}/4 · ${ev.message || statusMeta.text}`
    )
  );
  progHeader.appendChild(
    el(
      "span",
      `shrink-0 text-[20px] font-bold leading-[26px] ${
        ev.status === "hoan_tat" ? "text-[#059669]" : ev.status === "that_bai" ? "text-[#dc2626]" : "text-[#2563eb]"
      }`,
      `${pct}%`
    )
  );

  const track = el("div", "h-[10px] w-full overflow-hidden rounded-full bg-[#f1f5f9]");
  const barColor =
    ev.status === "that_bai"
      ? "bg-[#dc2626]"
      : ev.status === "da_huy"
      ? "bg-amber-500"
      : ev.status === "hoan_tat"
      ? "bg-[#059669]"
      : "bg-[#2563eb]";
  const fill = el("div", `h-full rounded-full transition-all duration-300 ${barColor}`);
  fill.id = "active-scan-progress-bar";
  fill.style.width = `${pct}%`;
  track.appendChild(fill);
  progBlock.append(progHeader, track);

  // 4 Stages Row (Figma 7:427)
  const stagesRow = el("div", "grid grid-cols-2 gap-[12px] sm:grid-cols-4");
  for (const ph of PIPELINE_PHASES) {
    const isDone = ev.status === "hoan_tat" || pct >= ph.donePct;
    const isCurrent = !isDone && isRunning && currentStep === ph.step;

    const pillCls = isDone
      ? "border-[#a7f3d0] bg-[#ecfdf5] text-[#047857]"
      : isCurrent
      ? "border-[#93c5fd] bg-[#eff6ff] text-[#1d4ed8]"
      : "border-[#e2e8f0] bg-[#f8fafc] text-[#94a3b8]";

    const phBox = el("div", `flex items-center gap-[8px] rounded-[8px] border px-[12px] py-[10px] text-[12px] font-medium ${pillCls}`);
    const circleCls = isDone
      ? "bg-[#059669] text-white"
      : isCurrent
      ? "bg-[#2563eb] text-white"
      : "bg-[#e2e8f0] text-[#64748b]";
    const circle = el("span", `flex h-[20px] w-[20px] shrink-0 items-center justify-center rounded-full text-[11px] font-semibold ${circleCls}`);
    if (isDone) {
      circle.appendChild(imgIcon("/assets/figma/icon-check.svg", 10, "h-[10px] w-[10px]"));
    } else {
      circle.textContent = String(ph.step);
    }
    phBox.append(circle, el("span", "truncate", ph.label));
    stagesRow.appendChild(phBox);
  }

  // Live Activity Log (Figma 7:446 — Clean light card!)
  const logBox = el(
    "div",
    "max-h-[152px] space-y-[8px] overflow-y-auto rounded-[10px] border border-[#e2e8f0] bg-[#f8fafc] px-[18px] py-[14px] text-[12px]"
  );
  logBox.id = "active-scan-logs";
  const recentLogs = tracker.logs.slice(-40);
  recentLogs.forEach((entry, idx) => {
    const isLatestRunning = isRunning && idx === recentLogs.length - 1;
    const row = el("div", "flex items-start gap-[10px] leading-[18px]");
    row.appendChild(el("span", "shrink-0 font-mono text-[12px] text-[#94a3b8]", entry.time));
    row.appendChild(
      el(
        "span",
        `shrink-0 font-bold ${isLatestRunning ? "text-[#2563eb]" : "text-[#059669]"}`,
        isLatestRunning ? "●" : "✓"
      )
    );
    row.appendChild(
      el(
        "span",
        isLatestRunning ? "font-medium text-[#0f172a]" : "text-[#475569]",
        entry.text
      )
    );
    logBox.appendChild(row);
  });

  // Footer Row (Figma 7:463)
  const footerRow = el("div", "flex flex-wrap items-center justify-between gap-3 pt-1");
  footerRow.appendChild(
    el(
      "span",
      "text-[12px] text-[#64748b]",
      isRunning ? "Cập nhật trực tiếp (SSE)" : "Luồng SSE đã hoàn tất"
    )
  );

  const controls = el("div", "flex flex-wrap items-center gap-2");
  if (isRunning) {
    const cancelBtn = el("button", "vle-btn-danger", "Hủy phiên quét");
    cancelBtn.id = "btn-cancel-active-scan";
    cancelBtn.type = "button";
    cancelBtn.addEventListener("click", async () => {
      cancelBtn.disabled = true;
      try {
        await apiPost(`/api/v1/scans/${tracker.scanId}/cancel`, {});
        showBanner(`Đã gửi yêu cầu hủy phiên quét #${tracker.scanId}.`, "warning");
      } catch (err) {
        showBanner(`Không thể hủy phiên quét: ${err.message}`, "error");
        cancelBtn.disabled = false;
      }
    });
    controls.appendChild(cancelBtn);
  }

  const mdId = ev.detail && ev.detail.markdown_id;
  if (ev.status === "hoan_tat" && mdId) {
    const resultLink = el("a", "vle-btn-primary bg-[#059669] hover:bg-[#047857]", "Mở kết quả Markdown");
    resultLink.id = "btn-open-scan-result";
    resultLink.href = `/viewer.html?id=${mdId}`;
    controls.appendChild(resultLink);
  }

  if (!isRunning) {
    const dismissBtn = el("button", "vle-btn-secondary", "Đóng thẻ tiến độ");
    dismissBtn.type = "button";
    dismissBtn.addEventListener("click", () => {
      stopLiveScanTracker();
      state.activeTracker.scanId = null;
      renderActiveScanTracker();
    });
    controls.appendChild(dismissBtn);
  }

  footerRow.appendChild(controls);
  card.append(topRow, headBlock, progBlock, stagesRow, logBox, footerRow);
  host.appendChild(card);
  logBox.scrollTop = logBox.scrollHeight;
}

function stopLiveScanTracker() {
  if (state.activeTracker.subscription) {
    state.activeTracker.subscription.close();
    state.activeTracker.subscription = null;
  }
}

export function startLiveScanTracker(scanId, courseTitle = "", courseCode = "") {
  stopLiveScanTracker();
  const nowStr = new Date().toLocaleTimeString("vi-VN", { hour12: false });
  state.activeTracker = {
    scanId,
    courseTitle: courseTitle || `Phiên #${scanId}`,
    courseCode: courseCode || "",
    subscription: null,
    logs: [{ time: nowStr, text: `Đang kết nối luồng tiến độ trực tiếp cho phiên #${scanId}...` }],
    lastEvent: {
      scan_id: scanId,
      phase: "snapshot",
      status: "cho_xu_ly",
      percent: 0,
      message: "Đang chờ ARQ Worker tiếp nhận phiên quét...",
    },
  };
  renderActiveScanTracker();

  const appendLog = (data) => {
    const ts = new Date().toLocaleTimeString("vi-VN", { hour12: false });
    const pct = Number(data.percent ?? 0);
    const msg = data.message || data.status || "";
    const text = `(${pct}%) ${msg}`;
    const last = state.activeTracker.logs[state.activeTracker.logs.length - 1];
    if (!last || last.text !== text) {
      state.activeTracker.logs.push({ time: ts, text });
    }
  };

  state.activeTracker.subscription = subscribeScanProgress(scanId, {
    onProgress: (data) => {
      state.activeTracker.lastEvent = data;
      appendLog(data);
      renderActiveScanTracker();
    },
    onDone: async (data) => {
      state.activeTracker.lastEvent = data;
      appendLog(data);
      if (data.status === "hoan_tat" && !(data.detail && data.detail.markdown_id)) {
        try {
          const det = await apiGet(`/api/v1/scans/${scanId}`);
          if (det.latest_markdown_id) {
            state.activeTracker.lastEvent = {
              ...data,
              percent: 100,
              detail: { ...(data.detail || {}), markdown_id: det.latest_markdown_id },
            };
          }
        } catch {
          // Bo qua neu khong tai duoc chi tiet
        }
      }
      renderActiveScanTracker();
      await refreshDashboardData();
    },
    onError: () => {
      // EventSource tu dong reconnect
    },
  });
}

async function bootDashboard() {
  const user = await initAppShell("dashboard");
  if (!user) return;

  wireVleModal();
  wireToolbar();
  wireTocScanModal();
  window.addEventListener("vle:scan-started", (ev) => {
    const scan = ev.detail && ev.detail.scan;
    const courseCode = (ev.detail && ev.detail.courseCode) || "";
    if (scan) startLiveScanTracker(scan.id, scan.ten_khoa_hoc, courseCode);
  });

  await Promise.all([refreshVleStatus(), refreshDashboardData()]);

  const running = state.scans.find((s) => ACTIVE_SCAN_STATUSES.has(s.trang_thai));
  if (running) {
    const c = state.courses.find((x) => x.id === running.khoa_hoc_id);
    startLiveScanTracker(running.id, running.ten_khoa_hoc, (c && c.ma_khoa_hoc) || "");
  }
}

bootDashboard();
