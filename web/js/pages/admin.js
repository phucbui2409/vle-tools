/**
 * Admin Portal Controller (UC12-UC14 - Day 43):
 * 4 tabs: Users, System Config, ARQ Worker Queue & Audit Logs.
 * 100% DOM-safe (khong dung innerHTML) + requireAdmin route guard.
 */

import { apiFetch, apiGet, apiPost, apiPut } from "../core/api.js";
import { initAppShell } from "./layout.js";

const state = {
  currentAdmin: null,
  resetTargetUser: null,
};

function el(tag, className = "", text = null) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== null) node.textContent = String(text);
  return node;
}

function showBanner(msg, type = "info") {
  const box = document.getElementById("admin-banner");
  if (!box) return;
  const styles = {
    success: "border-emerald-200 bg-emerald-50 text-emerald-800",
    error: "border-red-200 bg-red-50 text-red-800",
    info: "border-blue-200 bg-blue-50 text-blue-800",
  };
  box.className = `rounded-xl border px-4 py-3 text-sm font-medium ${styles[type] || styles.info}`;
  box.textContent = msg;
  box.classList.remove("hidden");
}

function switchTab(tabKey) {
  const btns = document.querySelectorAll(".admin-tab-btn");
  const panels = document.querySelectorAll(".admin-tab-panel");
  for (const b of btns) {
    const active = b.dataset.adminTab === tabKey;
    b.className = active
      ? "admin-tab-btn rounded-[8px] bg-[#2563eb] px-4 py-2 text-white"
      : "admin-tab-btn rounded-[8px] bg-[#f1f5f9] px-4 py-2 text-[#475569] hover:bg-[#e2e8f0]";
  }
  for (const p of panels) {
    if (p.id === `panel-${tabKey}`) p.classList.remove("hidden");
    else p.classList.add("hidden");
  }

  if (tabKey === "users") loadUsers();
  else if (tabKey === "config") loadConfig();
  else if (tabKey === "queue") loadQueue();
  else if (tabKey === "audit") loadAuditLogs();
}

async function loadUsers() {
  const tbody = document.getElementById("admin-users-tbody");
  if (!tbody) return;
  const q = document.getElementById("admin-user-search")?.value.trim() || "";
  const role = document.getElementById("admin-user-role")?.value || "";
  const qs = new URLSearchParams();
  if (q) qs.set("search", q);
  if (role) qs.set("role", role);

  try {
    const users = await apiGet(`/api/v1/admin/users${qs.toString() ? `?${qs}` : ""}`);
    tbody.textContent = "";
    if (!Array.isArray(users) || users.length === 0) {
      const tr = document.createElement("tr");
      const td = el("td", "px-3 py-6 text-center text-xs text-slate-500", "Không tìm thấy người dùng nào.");
      td.colSpan = 6;
      tr.appendChild(td);
      tbody.appendChild(tr);
      return;
    }

    for (const u of users) {
      const tr = el("tr", "hover:bg-slate-50");
      tr.appendChild(el("td", "px-3 py-2.5 font-mono text-xs font-bold text-slate-900", u.ten_dang_nhap));

      const nameTd = el("td", "px-3 py-2.5");
      nameTd.appendChild(el("div", "font-medium text-slate-800", u.ho_ten));
      nameTd.appendChild(el("div", "text-xs text-slate-500", u.email));
      tr.appendChild(nameTd);

      const roleTd = el("td", "px-3 py-2.5");
      roleTd.appendChild(
        el(
          "span",
          `rounded-full px-2.5 py-0.5 text-xs font-semibold ${
            u.vai_tro === "admin" ? "bg-indigo-100 text-indigo-800" : "bg-slate-100 text-slate-700"
          }`,
          u.vai_tro === "admin" ? "Quản trị" : "Sinh viên"
        )
      );
      tr.appendChild(roleTd);

      tr.appendChild(
        el("td", "px-3 py-2.5 font-mono text-xs text-slate-600", `${u.course_count} khóa / ${u.scan_count} phiên`)
      );

      const stTd = el("td", "px-3 py-2.5");
      stTd.appendChild(
        el(
          "span",
          `rounded-full px-2.5 py-0.5 text-xs font-semibold ${
            u.dang_hoat_dong ? "bg-emerald-100 text-emerald-800" : "bg-red-100 text-red-700"
          }`,
          u.dang_hoat_dong ? "Hoạt động" : "Đã khóa"
        )
      );
      tr.appendChild(stTd);

      const actTd = el("td", "px-3 py-2.5 text-right space-x-2");
      const isSelf = state.currentAdmin && u.id === state.currentAdmin.id;
      if (!isSelf) {
        const toggleBtn = el(
          "button",
          `rounded-lg border px-2.5 py-1 text-xs font-semibold ${
            u.dang_hoat_dong
              ? "border-red-200 bg-red-50 text-red-700 hover:bg-red-100"
              : "border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-100"
          }`,
          u.dang_hoat_dong ? "Khóa" : "Mở khóa"
        );
        toggleBtn.type = "button";
        toggleBtn.addEventListener("click", async () => {
          try {
            await apiFetch(`/api/v1/admin/users/${u.id}/status`, {
              method: "PATCH",
              body: { dang_hoat_dong: !u.dang_hoat_dong },
            });
            showBanner(
              `${u.dang_hoat_dong ? "Đã khóa" : "Đã mở khóa"} tài khoản "${u.ten_dang_nhap}".`,
              "success"
            );
            await loadUsers();
          } catch (err) {
            showBanner(`Cập nhật trạng thái thất bại: ${err.message}`, "error");
          }
        });
        actTd.appendChild(toggleBtn);
      }

      const resetBtn = el(
        "button",
        "rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-50",
        "Cấp lại MK"
      );
      resetBtn.type = "button";
      resetBtn.addEventListener("click", () => {
        state.resetTargetUser = u;
        document.getElementById("reset-pw-title").textContent = `Cấp lại mật khẩu cho "${u.ten_dang_nhap}"`;
        document.getElementById("reset-pw-input").value = "";
        const modal = document.getElementById("reset-pw-modal");
        modal.classList.remove("hidden");
        modal.classList.add("flex");
      });
      actTd.appendChild(resetBtn);

      tr.appendChild(actTd);
      tbody.appendChild(tr);
    }
  } catch (err) {
    showBanner(`Không thể tải danh sách người dùng: ${err.message}`, "error");
  }
}

async function loadConfig() {
  try {
    const cfg = await apiGet("/api/v1/admin/config");
    document.getElementById("cfg-rps").value = String(cfg.vle_rate_limit_rps);
    document.getElementById("cfg-burst").value = String(cfg.vle_rate_limit_burst);
    document.getElementById("cfg-ttl").value = String(cfg.vle_session_ttl_seconds);
    document.getElementById("cfg-max-mb").value = String(cfg.max_file_size_mb);
    document.getElementById("cfg-max-vid").value = String(cfg.max_video_duration_min);
    document.getElementById("cfg-llm").value = cfg.default_llm_provider;
    document.getElementById("cfg-pdf").value = cfg.default_pdf_engine;
    document.getElementById("cfg-embed").value = cfg.default_infographic_embed;
    document.getElementById("cfg-asr").value = cfg.asr_engine;
    document.getElementById("cfg-ocr").value = cfg.ocr_engine;
  } catch (err) {
    showBanner(`Không thể tải cấu hình hệ thống: ${err.message}`, "error");
  }
}

async function loadQueue() {
  const kpiGrid = document.getElementById("queue-kpi-grid");
  const activeList = document.getElementById("queue-active-list");
  if (!kpiGrid || !activeList) return;
  try {
    const q = await apiGet("/api/v1/admin/queue");
    kpiGrid.textContent = "";
    const cards = [
      { label: "Kết nối Redis", value: q.redis_connected ? "Hoạt động" : "Mất kết nối", color: q.redis_connected ? "text-emerald-700" : "text-red-700" },
      { label: "Job chờ (arq:queue)", value: String(q.arq_queued_jobs ?? 0), color: "text-blue-700" },
      { label: "Job đang chạy", value: String(q.arq_in_progress_keys ?? 0), color: "text-indigo-700" },
      { label: "Phiên VLE đang mở", value: String(q.active_vle_sessions ?? 0), color: "text-slate-900" },
    ];
    for (const c of cards) {
      const box = el("div", "rounded-xl border border-slate-200 bg-slate-50 p-3.5");
      box.append(
        el("div", "text-xs text-slate-500", c.label),
        el("div", `mt-1 font-mono text-xl font-extrabold ${c.color}`, c.value)
      );
      kpiGrid.appendChild(box);
    }

    activeList.textContent = "";
    const scans = q.active_scans || [];
    if (scans.length === 0) {
      activeList.appendChild(el("p", "py-4 text-xs text-slate-500", "Hiện không có phiên quét nào đang chạy."));
      return;
    }
    for (const s of scans) {
      const row = el("div", "flex flex-wrap items-center justify-between gap-2 py-2.5");
      const left = el("div", "");
      left.append(
        el("div", "font-semibold text-slate-900", `#${s.scan_id} — ${s.ten_khoa_hoc}`),
        el("div", "text-xs text-slate-500", `Tài khoản: ${s.nguoi_dung} · Chế độ: ${s.che_do_tom_tat}`)
      );
      row.append(
        left,
        el("span", "rounded-full bg-blue-100 px-2.5 py-0.5 text-xs font-semibold text-blue-700", `${s.trang_thai} (${s.tien_do_phan_tram}%)`)
      );
      activeList.appendChild(row);
    }
  } catch (err) {
    showBanner(`Không thể tải trạng thái hàng đợi Worker: ${err.message}`, "error");
  }
}

async function loadAuditLogs() {
  const tbody = document.getElementById("admin-audit-tbody");
  if (!tbody) return;
  const q = document.getElementById("audit-search-q")?.value.trim() || "";
  const qs = new URLSearchParams({ limit: "100" });
  if (q) qs.set("q", q);

  try {
    const logs = await apiGet(`/api/v1/admin/audit-logs?${qs}`);
    tbody.textContent = "";
    if (!Array.isArray(logs) || logs.length === 0) {
      const tr = document.createElement("tr");
      const td = el("td", "px-3 py-6 text-center text-xs text-slate-500", "Không có bản ghi nhật ký nào.");
      td.colSpan = 5;
      tr.appendChild(td);
      tbody.appendChild(tr);
      return;
    }
    for (const log of logs) {
      const tr = el("tr", "hover:bg-slate-50");
      const dt = log.created_at ? new Date(log.created_at).toLocaleString("vi-VN") : "—";
      tr.append(
        el("td", "whitespace-nowrap px-3 py-2 text-slate-500", dt),
        el("td", "px-3 py-2 font-mono font-semibold text-slate-800", `${log.actor_username} (${log.actor_role})`),
        el("td", "px-3 py-2 font-mono text-blue-700", log.action),
        el("td", "px-3 py-2 text-slate-600", `${log.target_entity}${log.target_id ? ` #${log.target_id}` : ""}`),
        el("td", "px-3 py-2 text-slate-700", log.summary)
      );
      tbody.appendChild(tr);
    }
  } catch (err) {
    showBanner(`Không thể tải nhật ký kiểm toán: ${err.message}`, "error");
  }
}

function wireEvents() {
  for (const btn of document.querySelectorAll(".admin-tab-btn")) {
    btn.addEventListener("click", () => switchTab(btn.dataset.adminTab));
  }

  document.getElementById("btn-refresh-users")?.addEventListener("click", loadUsers);
  document.getElementById("admin-user-role")?.addEventListener("change", loadUsers);
  document.getElementById("admin-user-search")?.addEventListener("keydown", (e) => {
    if (e.key === "Enter") loadUsers();
  });

  document.getElementById("btn-refresh-queue")?.addEventListener("click", loadQueue);
  document.getElementById("btn-refresh-audit")?.addEventListener("click", loadAuditLogs);
  document.getElementById("audit-search-q")?.addEventListener("keydown", (e) => {
    if (e.key === "Enter") loadAuditLogs();
  });

  document.getElementById("form-admin-config")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const saveBtn = document.getElementById("btn-save-config");
    saveBtn.disabled = true;
    try {
      await apiPut("/api/v1/admin/config", {
        vle_rate_limit_rps: Number(document.getElementById("cfg-rps").value),
        vle_rate_limit_burst: Number(document.getElementById("cfg-burst").value),
        vle_session_ttl_seconds: Number(document.getElementById("cfg-ttl").value),
        max_file_size_mb: Number(document.getElementById("cfg-max-mb").value),
        max_video_duration_min: Number(document.getElementById("cfg-max-vid").value),
        default_llm_provider: document.getElementById("cfg-llm").value,
        default_pdf_engine: document.getElementById("cfg-pdf").value,
        default_infographic_embed: document.getElementById("cfg-embed").value,
        asr_engine: document.getElementById("cfg-asr").value,
        ocr_engine: document.getElementById("cfg-ocr").value,
      });
      showBanner("Đã lưu cấu hình hệ thống mới thành công!", "success");
    } catch (err) {
      showBanner(`Lưu cấu hình thất bại: ${err.message}`, "error");
    } finally {
      saveBtn.disabled = false;
    }
  });

  const resetModal = document.getElementById("reset-pw-modal");
  const closeResetModal = () => {
    resetModal?.classList.add("hidden");
    resetModal?.classList.remove("flex");
    state.resetTargetUser = null;
  };
  document.getElementById("btn-cancel-reset-pw")?.addEventListener("click", closeResetModal);
  resetModal?.addEventListener("click", (e) => {
    if (e.target === resetModal) closeResetModal();
  });
  document.getElementById("form-reset-pw")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.resetTargetUser) return;
    const newPw = document.getElementById("reset-pw-input").value;
    try {
      const res = await apiPost(`/api/v1/admin/users/${state.resetTargetUser.id}/reset-password`, {
        mat_khau_moi: newPw,
      });
      showBanner(res.message || "Đã cấp lại mật khẩu thành công!", "success");
      closeResetModal();
    } catch (err) {
      showBanner(`Cấp lại mật khẩu thất bại: ${err.message}`, "error");
    }
  });
}

async function bootAdminPortal() {
  state.currentAdmin = await initAppShell("admin", { requireAdmin: true });
  if (!state.currentAdmin) return;
  wireEvents();
  switchTab("users");
}

bootAdminPortal();
