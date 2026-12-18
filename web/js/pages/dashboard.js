/**
 * Dashboard Page Controller (Day 35 - Part 1: VLE Session Connect Modal + TTL Timer + My Courses).
 * 100% DOM-safe (khong dung innerHTML voi du lieu dong tu API).
 */

import { apiDelete, apiGet, apiPost } from "../core/api.js";
import { initAppShell } from "./layout.js";

const state = {
  vleConnected: false,
  vleExpiresIn: 0,
  ttlIntervalId: null,
  courses: [],
  scans: [],
  searchQuery: "",
};

const SCAN_STATUS_LABELS = {
  cho_xu_ly: { text: "Đang chờ", cls: "bg-slate-100 text-slate-700" },
  dang_quet: { text: "Đang quét mục lục", cls: "bg-blue-100 text-blue-700" },
  dang_trich_xuat: { text: "Đang trích xuất", cls: "bg-indigo-100 text-indigo-700" },
  dang_tom_tat: { text: "Đang tóm tắt", cls: "bg-violet-100 text-violet-700" },
  hoan_tat: { text: "Hoàn tất", cls: "bg-emerald-100 text-emerald-700" },
  that_bai: { text: "Thất bại", cls: "bg-red-100 text-red-700" },
  da_huy: { text: "Đã hủy", cls: "bg-amber-100 text-amber-800" },
};

function el(tag, className = "", text = null) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== null) node.textContent = String(text);
  return node;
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
    success: "border-emerald-200 bg-emerald-50 text-emerald-800",
    error: "border-red-200 bg-red-50 text-red-800",
    warning: "border-amber-200 bg-amber-50 text-amber-800",
    info: "border-blue-200 bg-blue-50 text-blue-800",
  };
  banner.className = `rounded-xl border px-4 py-3 text-sm font-medium ${styles[type] || styles.info}`;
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
      "vle-badge-connected inline-flex items-center gap-2 rounded-full px-3.5 py-1.5 text-xs font-semibold";
    dot.className = "h-2 w-2 rounded-full bg-emerald-500";
    text.textContent = "Đã kết nối VLE";
    ttlEl.textContent = `(${formatDurationMMSS(state.vleExpiresIn)})`;
    ttlEl.classList.remove("hidden");
    disconnectBtn.classList.remove("hidden");
    connectBtn.textContent = "Đổi phiên VLE";
  } else {
    pill.className =
      "vle-badge-disconnected inline-flex items-center gap-2 rounded-full px-3.5 py-1.5 text-xs font-semibold";
    dot.className = "h-2 w-2 rounded-full bg-orange-500";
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

  subtitle.textContent = `Tổng ${state.courses.length} khóa học đã đồng bộ${
    q ? ` (đang lọc còn ${filtered.length})` : ""
  }`;

  grid.textContent = "";
  if (filtered.length === 0) {
    empty.classList.remove("hidden");
    return;
  }
  empty.classList.add("hidden");

  for (const course of filtered) {
    const latestScan = getLatestScanByCourse(course.id);
    const card = el(
      "article",
      "flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-4 shadow-sm transition hover:border-blue-300 hover:shadow-md"
    );
    card.dataset.courseId = String(course.id);

    const top = el("div", "space-y-2");
    const badgesRow = el("div", "flex flex-wrap items-center justify-between gap-2");
    const codeBadge = el(
      "span",
      "rounded-md bg-blue-50 px-2 py-0.5 font-mono text-xs font-semibold text-blue-700",
      course.ma_khoa_hoc || `VLE #${course.vle_course_id}`
    );
    badgesRow.appendChild(codeBadge);

    if (course.hoc_ky) {
      badgesRow.appendChild(
        el("span", "rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600", course.hoc_ky)
      );
    }

    const title = el("h3", "line-clamp-2 text-sm font-bold text-slate-900", course.ten_khoa_hoc);
    const meta = el("div", "space-y-1 text-xs text-slate-500");
    if (course.giang_vien) {
      meta.appendChild(el("p", "", `Giảng viên: ${course.giang_vien}`));
    }
    meta.appendChild(el("p", "", `Quét gần nhất: ${formatDateTimeVN(course.lan_quet_cuoi)}`));

    if (latestScan) {
      const info = SCAN_STATUS_LABELS[latestScan.trang_thai] || {
        text: latestScan.trang_thai,
        cls: "bg-slate-100 text-slate-700",
      };
      const statusRow = el("div", "flex items-center gap-2 pt-1");
      statusRow.appendChild(
        el("span", `rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${info.cls}`, info.text)
      );
      if (latestScan.tien_do_phan_tram > 0 && latestScan.tien_do_phan_tram < 100) {
        statusRow.appendChild(
          el("span", "text-[11px] font-mono text-slate-500", `${latestScan.tien_do_phan_tram}%`)
        );
      }
      meta.appendChild(statusRow);
    }

    top.append(badgesRow, title, meta);

    const actions = el("div", "mt-4 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3");
    const scanBtn = el(
      "button",
      "flex-1 rounded-lg bg-blue-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-800",
      "Xem mục lục & Quét"
    );
    scanBtn.type = "button";
    scanBtn.addEventListener("click", () => {
      // Su kien mo Modal TOC (Day 36 se gan handler lang nghe; fallback thong bao nhe)
      const dispatched = window.dispatchEvent(
        new CustomEvent("vle:open-toc-modal", { detail: { course } })
      );
      if (dispatched && !window.__vleTocModalReady) {
        showBanner(
          `Đã chọn khóa học "${course.ten_khoa_hoc}". Hãy kết nối VLE để xem trước cây mục lục & quét.`,
          "info"
        );
      }
    });
    actions.appendChild(scanBtn);

    if (latestScan && latestScan.latest_markdown_id) {
      const viewLink = el(
        "a",
        "rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-700 hover:bg-emerald-100",
        "Xem .md"
      );
      viewLink.href = `/viewer.html?id=${latestScan.latest_markdown_id}`;
      actions.appendChild(viewLink);
    }

    const delBtn = el(
      "button",
      "rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs text-slate-500 hover:border-red-200 hover:bg-red-50 hover:text-red-700",
      "Xóa"
    );
    delBtn.type = "button";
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
    actions.appendChild(delBtn);

    card.append(top, actions);
    grid.appendChild(card);
  }
}

function renderRecentScans() {
  const container = document.getElementById("recent-scans-list");
  if (!container) return;
  container.textContent = "";

  const recent = state.scans.slice(0, 6);
  if (recent.length === 0) {
    container.appendChild(
      el("p", "py-4 text-xs text-slate-500", "Chưa có phiên quét nào được thực hiện.")
    );
    return;
  }

  for (const scan of recent) {
    const row = el("div", "flex flex-wrap items-center justify-between gap-3 py-2.5");
    const left = el("div", "min-w-0");
    left.appendChild(el("p", "truncate font-semibold text-slate-800", scan.ten_khoa_hoc || `Khóa học #${scan.khoa_hoc_id}`));
    left.appendChild(
      el(
        "p",
        "text-xs text-slate-500",
        `Phiên #${scan.id} · ${scan.che_do_tom_tat} · ${formatDateTimeVN(scan.created_at)}`
      )
    );

    const right = el("div", "flex items-center gap-2");
    const info = SCAN_STATUS_LABELS[scan.trang_thai] || {
      text: scan.trang_thai,
      cls: "bg-slate-100 text-slate-700",
    };
    right.appendChild(
      el("span", `rounded-full px-2.5 py-0.5 text-xs font-semibold ${info.cls}`, `${info.text} (${scan.tien_do_phan_tram}%)`)
    );
    if (scan.latest_markdown_id) {
      const openBtn = el(
        "a",
        "rounded-lg border border-blue-200 bg-blue-50 px-2.5 py-1 text-xs font-semibold text-blue-700 hover:bg-blue-100",
        "Mở kết quả"
      );
      openBtn.href = `/viewer.html?id=${scan.latest_markdown_id}`;
      right.appendChild(openBtn);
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
  const cancelCookie = document.getElementById("btn-cancel-cookie");
  const cancelEphemeral = document.getElementById("btn-cancel-ephemeral");
  const tabCookie = document.getElementById("tab-vle-cookie");
  const tabEphemeral = document.getElementById("tab-vle-ephemeral");
  const formCookie = document.getElementById("form-vle-cookie");
  const formEphemeral = document.getElementById("form-vle-ephemeral");
  const errBox = document.getElementById("vle-modal-error");
  const disconnectBtn = document.getElementById("btn-disconnect-vle");

  if (!modal || !openBtn || !formCookie || !formEphemeral) return;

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

  const switchTab = (mode) => {
    setModalError("");
    if (mode === "cookie") {
      tabCookie.className = "rounded-lg bg-white px-3 py-2 text-blue-700 shadow-sm";
      tabEphemeral.className = "rounded-lg px-3 py-2 text-slate-600 hover:text-slate-900";
      formCookie.classList.remove("hidden");
      formEphemeral.classList.add("hidden");
    } else {
      tabEphemeral.className = "rounded-lg bg-white px-3 py-2 text-blue-700 shadow-sm";
      tabCookie.className = "rounded-lg px-3 py-2 text-slate-600 hover:text-slate-900";
      formEphemeral.classList.remove("hidden");
      formCookie.classList.add("hidden");
    }
  };

  openBtn.addEventListener("click", openModal);
  closeBtn?.addEventListener("click", closeModal);
  cancelCookie?.addEventListener("click", closeModal);
  cancelEphemeral?.addEventListener("click", closeModal);
  modal.addEventListener("click", (e) => {
    if (e.target === modal) closeModal();
  });

  tabCookie?.addEventListener("click", () => switchTab("cookie"));
  tabEphemeral?.addEventListener("click", () => switchTab("ephemeral"));

  formCookie.addEventListener("submit", async (e) => {
    e.preventDefault();
    const submitBtn = document.getElementById("btn-submit-cookie");
    const cookieInput = document.getElementById("vle-cookie-input");
    const verifyLive = document.getElementById("vle-verify-live");
    setModalError("");
    submitBtn.disabled = true;
    try {
      const res = await apiPost("/api/v1/vle/connect", {
        mode: "cookie",
        cookie_input: cookieInput.value.trim(),
        verify_live: Boolean(verifyLive.checked),
      });
      state.vleConnected = Boolean(res.connected);
      state.vleExpiresIn = Number(res.expires_in_seconds || 1800);
      startTtlCountdown();
      cookieInput.value = "";
      closeModal();
      showBanner(res.message || "Đã kết nối phiên VLE thành công!", "success");
    } catch (err) {
      setModalError(err.message || "Không thể kết nối phiên VLE bằng Cookie.");
    } finally {
      submitBtn.disabled = false;
    }
  });

  formEphemeral.addEventListener("submit", async (e) => {
    e.preventDefault();
    const submitBtn = document.getElementById("btn-submit-ephemeral");
    const userIn = document.getElementById("vle-username-input");
    const passIn = document.getElementById("vle-password-input");
    setModalError("");
    submitBtn.disabled = true;
    try {
      const res = await apiPost(
        "/api/v1/vle/connect",
        {
          mode: "ephemeral_login",
          vle_username: userIn.value.trim(),
          vle_password: passIn.value,
        },
        { timeoutMs: 35000 }
      );
      passIn.value = "";
      state.vleConnected = Boolean(res.connected);
      state.vleExpiresIn = Number(res.expires_in_seconds || 1800);
      startTtlCountdown();
      closeModal();
      showBanner(res.message || "Đã đăng nhập tạm phiên VLE thành công!", "success");
    } catch (err) {
      passIn.value = "";
      setModalError(err.message || "Đăng nhập tạm VLE thất bại.");
    } finally {
      submitBtn.disabled = false;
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
      const res = await apiPost("/api/v1/courses/sync", {}, { timeoutMs: 30000 });
      showBanner(`Đồng bộ thành công ${res.synced_count ?? 0} khóa học từ My Courses!`, "success");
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

async function bootDashboard() {
  const user = await initAppShell("dashboard");
  if (!user) return;

  wireVleModal();
  wireToolbar();
  await Promise.all([refreshVleStatus(), refreshDashboardData()]);
}

bootDashboard();
