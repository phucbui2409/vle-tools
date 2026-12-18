/**
 * Dashboard Page Controller (Day 35 - Part 1: VLE Session Connect Modal + TTL Timer + My Courses).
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
    subscription: null,
    logs: [],
    lastEvent: null,
  },
  tocModal: {
    course: null,
    sections: [],
    selectedOrders: new Set(),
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
  { key: "crawl_filter", label: "1. Quét & Lọc 3 nhóm", minPct: 5 },
  { key: "extract", label: "2. Trích xuất đa phương thức", minPct: 28 },
  { key: "summarize", label: "3. Tóm tắt kiến thức", minPct: 62 },
  { key: "compile_verify", label: "4. Biên dịch & Kiểm chứng", minPct: 90 },
];

const ACTION_BADGES = {
  tom_tat: { label: "Tóm tắt", cls: "bg-emerald-100 text-emerald-800 border-emerald-200", group: "EXTRACT_AND_SUMMARIZE" },
  danh_dau_bai_thi: { label: "📝 Bài thi", cls: "bg-amber-100 text-amber-900 border-amber-200", group: "ACTION_ONLY" },
  danh_dau_nop_bai: { label: "📤 Nộp bài", cls: "bg-orange-100 text-orange-900 border-orange-200", group: "ACTION_ONLY" },
  danh_dau_thao_luan: { label: "💬 Thảo luận", cls: "bg-sky-100 text-sky-900 border-sky-200", group: "ACTION_ONLY" },
  bo_qua: { label: "Bỏ qua", cls: "bg-slate-100 text-slate-600 border-slate-200", group: "SKIP" },
};

const ACTION_OVERRIDE_OPTIONS = [
  { value: "tom_tat", label: "Tóm tắt nội dung" },
  { value: "danh_dau_bai_thi", label: "Đánh dấu: Bài thi" },
  { value: "danh_dau_nop_bai", label: "Đánh dấu: Nộp bài" },
  { value: "danh_dau_thao_luan", label: "Đánh dấu: Thảo luận" },
  { value: "bo_qua", label: "Bỏ qua (SKIP)" },
];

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
    } else if (ACTIVE_SCAN_STATUSES.has(scan.trang_thai)) {
      const trackBtn = el(
        "button",
        "rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1 text-xs font-semibold text-indigo-700 hover:bg-indigo-100",
        "Theo dõi"
      );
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

function getEffectiveAction(res) {
  const key = res.nguon_url || res.vle_resource_id;
  return state.tocModal.actionOverrides[key] || res.hanh_dong_xu_ly;
}

function renderTocGroupCounts() {
  const host = document.getElementById("toc-group-summary");
  if (!host) return;
  host.textContent = "";

  const counts = { EXTRACT_AND_SUMMARIZE: 0, ACTION_ONLY: 0, SKIP: 0 };
  for (const sec of state.tocModal.sections) {
    if (!state.tocModal.selectedOrders.has(sec.thu_tu)) continue;
    for (const r of sec.tai_nguyens || []) {
      const act = getEffectiveAction(r);
      const grp = (ACTION_BADGES[act] && ACTION_BADGES[act].group) || "EXTRACT_AND_SUMMARIZE";
      counts[grp] = (counts[grp] || 0) + 1;
    }
  }

  host.append(
    el("span", "rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-emerald-800", `Tóm tắt: ${counts.EXTRACT_AND_SUMMARIZE}`),
    el("span", "rounded-full border border-amber-200 bg-amber-50 px-2.5 py-1 text-amber-900", `Hành động: ${counts.ACTION_ONLY}`),
    el("span", "rounded-full border border-slate-200 bg-slate-100 px-2.5 py-1 text-slate-600", `Bỏ qua: ${counts.SKIP}`)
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
        "rounded-xl border border-dashed border-slate-300 bg-slate-50 p-5 text-center text-xs text-slate-500",
        "Chưa có mục lục xem trước. Bạn vẫn có thể bấm Bắt đầu quét & Tóm tắt để Worker tự quét toàn khóa học."
      )
    );
    return;
  }

  for (const sec of state.tocModal.sections) {
    const secCard = el("div", "rounded-xl border border-slate-200 bg-white");
    const secHeader = el("div", "flex items-center justify-between gap-2 border-b border-slate-100 bg-slate-50 px-3.5 py-2.5");

    const checkLabel = el("label", "flex cursor-pointer items-center gap-2 text-sm font-bold text-slate-800");
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.className = "rounded border-slate-300 text-blue-700";
    cb.checked = state.tocModal.selectedOrders.has(sec.thu_tu);
    cb.addEventListener("change", () => {
      if (cb.checked) state.tocModal.selectedOrders.add(sec.thu_tu);
      else state.tocModal.selectedOrders.delete(sec.thu_tu);
      renderTocGroupCounts();
    });
    checkLabel.append(cb, el("span", "", sec.tieu_de));

    secHeader.append(
      checkLabel,
      el("span", "text-[11px] font-medium text-slate-500", `${(sec.tai_nguyens || []).length} mục`)
    );
    secCard.appendChild(secHeader);

    const list = el("div", "divide-y divide-slate-100");
    for (const res of sec.tai_nguyens || []) {
      const effectiveAct = getEffectiveAction(res);
      const badge = ACTION_BADGES[effectiveAct] || ACTION_BADGES.tom_tat;
      const overrideKey = res.nguon_url || res.vle_resource_id;

      const row = el("div", "flex flex-col gap-2 px-3.5 py-2.5 sm:flex-row sm:items-center sm:justify-between");
      const info = el("div", "min-w-0 flex-1 space-y-0.5");

      const topLine = el("div", "flex flex-wrap items-center gap-1.5");
      topLine.appendChild(
        el("span", `rounded-md border px-2 py-0.5 text-[10px] font-semibold ${badge.cls}`, badge.label)
      );
      topLine.appendChild(
        el("span", "rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600", res.loai_tai_nguyen)
      );
      topLine.appendChild(el("span", "truncate text-xs font-semibold text-slate-800", res.tieu_de));
      info.appendChild(topLine);

      const subParts = [];
      if (res.ly_do) subParts.push(res.ly_do);
      if (res.deadline_luc) subParts.push(`Hạn: ${formatDateTimeVN(res.deadline_luc)}`);
      if (subParts.length > 0) {
        info.appendChild(el("p", "text-[11px] text-slate-500", subParts.join(" · ")));
      }

      const selectWrap = el("div", "shrink-0");
      const sel = el(
        "select",
        "rounded-lg border border-slate-300 bg-white px-2 py-1 text-xs text-slate-700 focus:border-blue-600 focus:outline-none"
      );
      sel.ariaLabel = `Ghi đè nhãn cho ${res.tieu_de}`;
      for (const opt of ACTION_OVERRIDE_OPTIONS) {
        // Bat bien an toan: khong cho ghi de ky thi thanh tom_tat sau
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
      selectWrap.appendChild(sel);

      row.append(info, selectWrap);
      list.appendChild(row);
    }

    secCard.appendChild(list);
    host.appendChild(secCard);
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
  state.tocModal.actionOverrides = {};
  renderTocSections();

  try {
    const res = await apiGet(
      `/api/v1/courses/${course.id}/toc?bo_qua_mac_dinh=${boQua ? "true" : "false"}`,
      { timeoutMs: 25000 }
    );
    state.tocModal.sections = Array.isArray(res.sections) ? res.sections : [];
    state.tocModal.selectedOrders = new Set(state.tocModal.sections.map((s) => s.thu_tu));
    renderTocSections();
  } catch (err) {
    alertBox.textContent = `Không tải được cây mục lục trực tiếp từ VLE (${err.message}). Nếu đã kết nối phiên VLE mới, hãy thử lại.`;
    alertBox.className = "rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800";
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

  if (!modal || !form) return;
  window.__vleTocModalReady = true;

  const syncProviderState = () => {
    const isOffline = modeSel.value === "TEXTRANK_OFFLINE";
    provSel.disabled = isOffline;
    if (isOffline) provSel.value = "none";
    else if (provSel.value === "none") provSel.value = "gemini";
  };
  modeSel?.addEventListener("change", syncProviderState);
  syncProviderState();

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
    const subEl = document.getElementById("toc-modal-subtitle");
    if (titleEl) titleEl.textContent = `Cây chương mục — ${course.ten_khoa_hoc}`;
    if (subEl) subEl.textContent = `${course.ma_khoa_hoc || ""} · Kiểm tra nhãn 3 nhóm & cấu hình tóm tắt trước khi chạy.`;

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
      window.dispatchEvent(new CustomEvent("vle:scan-started", { detail: { scan: createdScan } }));
      await refreshDashboardData();
    } catch (err) {
      const alertBox = document.getElementById("toc-alert");
      if (alertBox) {
        alertBox.textContent = `Không thể tạo phiên quét: ${err.message}`;
        alertBox.className = "rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700";
        alertBox.classList.remove("hidden");
      }
    } finally {
      submitBtn.disabled = false;
    }
  });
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
    cls: "bg-slate-100 text-slate-700",
  };

  // Header row
  const header = el("div", "flex flex-wrap items-center justify-between gap-3");
  const titleWrap = el("div", "");
  titleWrap.appendChild(
    el("h2", "text-base font-bold text-slate-900", `Tiến độ phiên quét #${tracker.scanId} — ${tracker.courseTitle}`)
  );
  titleWrap.appendChild(el("p", "mt-0.5 text-xs text-slate-600", ev.message || ""));

  const controls = el("div", "flex flex-wrap items-center gap-2");
  controls.appendChild(
    el("span", `rounded-full px-3 py-1 text-xs font-semibold ${statusMeta.cls}`, `${statusMeta.text} · ${pct}%`)
  );

  if (isRunning) {
    const cancelBtn = el(
      "button",
      "rounded-lg border border-red-300 bg-red-50 px-3 py-1.5 text-xs font-semibold text-red-700 hover:bg-red-100",
      "Hủy phiên quét"
    );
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
    const resultLink = el(
      "a",
      "rounded-lg bg-emerald-600 px-3.5 py-1.5 text-xs font-semibold text-white shadow-sm hover:bg-emerald-700",
      "Mở kết quả Markdown"
    );
    resultLink.id = "btn-open-scan-result";
    resultLink.href = `/viewer.html?id=${mdId}`;
    controls.appendChild(resultLink);
  }

  if (!isRunning) {
    const dismissBtn = el(
      "button",
      "rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs text-slate-500 hover:bg-slate-100",
      "Ẩn"
    );
    dismissBtn.type = "button";
    dismissBtn.addEventListener("click", () => {
      stopLiveScanTracker();
      state.activeTracker.scanId = null;
      renderActiveScanTracker();
    });
    controls.appendChild(dismissBtn);
  }

  header.append(titleWrap, controls);

  // Progress bar
  const barWrap = el("div", "mt-4 h-3 w-full overflow-hidden rounded-full bg-slate-100");
  const barColor =
    ev.status === "that_bai"
      ? "bg-red-500"
      : ev.status === "da_huy"
      ? "bg-amber-500"
      : ev.status === "hoan_tat"
      ? "bg-emerald-600"
      : "bg-blue-600";
  const barFill = el("div", `h-full transition-all duration-300 ${barColor}`);
  barFill.id = "active-scan-progress-bar";
  barFill.style.width = `${pct}%`;
  barWrap.appendChild(barFill);

  // 4-phase pills
  const phasesRow = el("div", "mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4");
  for (const ph of PIPELINE_PHASES) {
    const reached = pct >= ph.minPct || ev.status === "hoan_tat";
    const phBox = el(
      "div",
      `rounded-lg border px-2.5 py-1.5 text-xs font-medium ${
        reached
          ? "border-blue-200 bg-blue-50 text-blue-800"
          : "border-slate-200 bg-slate-50 text-slate-400"
      }`,
      ph.label
    );
    phasesRow.appendChild(phBox);
  }

  // Live resource log box
  const logBox = el(
    "div",
    "mt-3 max-h-40 space-y-1 overflow-y-auto rounded-lg border border-slate-200 bg-slate-900 p-3 font-mono text-[11px] text-slate-100"
  );
  logBox.id = "active-scan-logs";
  for (const line of tracker.logs.slice(-40)) {
    logBox.appendChild(el("div", "", line));
  }

  host.append(header, barWrap, phasesRow, logBox);
  logBox.scrollTop = logBox.scrollHeight;
}

function stopLiveScanTracker() {
  if (state.activeTracker.subscription) {
    state.activeTracker.subscription.close();
    state.activeTracker.subscription = null;
  }
}

export function startLiveScanTracker(scanId, courseTitle = "") {
  stopLiveScanTracker();
  state.activeTracker = {
    scanId,
    courseTitle: courseTitle || `Phiên #${scanId}`,
    subscription: null,
    logs: [`[${new Date().toLocaleTimeString("vi-VN")}] Đang kết nối SSE cho phiên #${scanId}...`],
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
    const ts = new Date().toLocaleTimeString("vi-VN");
    const pct = Number(data.percent ?? 0);
    const msg = data.message || data.status || "";
    const line = `[${ts}] (${pct}%) ${msg}`;
    if (state.activeTracker.logs[state.activeTracker.logs.length - 1] !== line) {
      state.activeTracker.logs.push(line);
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
      // Neu hoan tat ma chua kem markdown_id trong detail, lay them tu GET /scans/{id}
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
      // EventSource se tu dong reconnect neu mang gian doan tam thoi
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
    if (scan) startLiveScanTracker(scan.id, scan.ten_khoa_hoc);
  });

  await Promise.all([refreshVleStatus(), refreshDashboardData()]);

  // Tu dong bat lai thanh theo doi neu nguoi dung co phien dang chay
  const running = state.scans.find((s) => ACTIVE_SCAN_STATUSES.has(s.trang_thai));
  if (running) {
    startLiveScanTracker(running.id, running.ten_khoa_hoc);
  }
}

bootDashboard();
