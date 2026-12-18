/**
 * Summarization Profiles Management Page (UC10 - Day 40).
 * 100% DOM-safe (khong dung innerHTML).
 */

import { apiDelete, apiGet, apiPost, apiPut } from "../core/api.js";
import { initAppShell } from "./layout.js";

const STYLE_LABELS = {
  chi_tiet: "Ôn thi chi tiết",
  de_cuong: "Đề cương phân cấp",
  qa_flashcard: "Q&A / Flashcard",
  cornell: "Ghi chú Cornell",
};

const DETAIL_LABELS = {
  ngan: "Ngắn gọn",
  trung_binh: "Trung bình",
  day_du: "Đầy đủ",
};

const state = {
  user: null,
  profiles: [],
  editingId: null,
};

function el(tag, className = "", text = null) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== null) node.textContent = String(text);
  return node;
}

function showBanner(msg, type = "info") {
  const b = document.getElementById("profiles-banner");
  if (!b) return;
  const cls = {
    success: "border-emerald-200 bg-emerald-50 text-emerald-800",
    error: "border-red-200 bg-red-50 text-red-800",
    info: "border-blue-200 bg-blue-50 text-blue-800",
  };
  b.className = `rounded-xl border px-4 py-3 text-sm font-medium ${cls[type] || cls.info}`;
  b.textContent = msg;
  b.classList.remove("hidden");
}

function openProfileModal(profile = null, { cloneMode = false } = {}) {
  const modal = document.getElementById("profile-modal");
  const titleEl = document.getElementById("profile-modal-title");
  const errEl = document.getElementById("profile-modal-error");
  if (!modal) return;

  errEl?.classList.add("hidden");
  state.editingId = profile && !cloneMode ? profile.id : null;

  if (titleEl) {
    titleEl.textContent = state.editingId
      ? "Chỉnh sửa hồ sơ tóm tắt"
      : cloneMode
      ? "Nhân bản thành hồ sơ cá nhân"
      : "Tạo hồ sơ tóm tắt mới";
  }

  document.getElementById("prof-name").value = profile
    ? cloneMode
      ? `${profile.ten_cau_hinh} (Bản sao)`
      : profile.ten_cau_hinh
    : "";
  document.getElementById("prof-style").value = profile ? profile.phong_cach : "chi_tiet";
  document.getElementById("prof-detail").value = profile ? profile.do_chi_tiet : "day_du";
  document.getElementById("prof-lang").value = profile ? profile.ngon_ngu_dau_ra : "vi";
  document.getElementById("prof-prompt").value = profile ? profile.template_prompt : "";
  document.getElementById("prof-default").checked = profile && !cloneMode ? Boolean(profile.mac_dinh) : false;

  modal.classList.remove("hidden");
  modal.classList.add("flex");
}

function closeProfileModal() {
  const modal = document.getElementById("profile-modal");
  if (!modal) return;
  modal.classList.add("hidden");
  modal.classList.remove("flex");
  state.editingId = null;
}

function buildProfileCard(p) {
  const canEdit = !p.is_system || (state.user && state.user.vai_tro === "admin");
  const card = el(
    "article",
    `flex flex-col justify-between rounded-xl border p-4 shadow-sm ${
      p.mac_dinh ? "border-blue-400 bg-blue-50/30" : "border-slate-200 bg-white"
    }`
  );

  const top = el("div", "space-y-2");
  const header = el("div", "flex flex-wrap items-center justify-between gap-2");
  const titleWrap = el("div", "flex flex-wrap items-center gap-2");
  titleWrap.appendChild(el("h3", "text-sm font-bold text-slate-900", p.ten_cau_hinh));
  if (p.is_system) {
    titleWrap.appendChild(
      el("span", "rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-semibold text-slate-600", "Mẫu hệ thống")
    );
  }
  if (p.mac_dinh) {
    titleWrap.appendChild(
      el("span", "rounded-full bg-blue-100 px-2 py-0.5 text-[10px] font-semibold text-blue-700", "★ Mặc định")
    );
  }
  header.appendChild(titleWrap);

  const tags = el("div", "flex flex-wrap gap-1.5 text-[11px]");
  tags.append(
    el("span", "rounded bg-indigo-50 px-2 py-0.5 font-semibold text-indigo-700", STYLE_LABELS[p.phong_cach] || p.phong_cach),
    el("span", "rounded bg-emerald-50 px-2 py-0.5 font-medium text-emerald-700", DETAIL_LABELS[p.do_chi_tiet] || p.do_chi_tiet),
    el("span", "rounded bg-slate-100 px-2 py-0.5 font-mono uppercase text-slate-600", p.ngon_ngu_dau_ra)
  );

  const promptEl = el("p", "line-clamp-3 rounded-lg bg-slate-50 p-2.5 text-xs text-slate-600", p.template_prompt);
  top.append(header, tags, promptEl);

  const actions = el("div", "mt-4 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3");
  if (p.is_system) {
    const cloneBtn = el(
      "button",
      "rounded-lg border border-blue-200 bg-blue-50 px-3 py-1.5 text-xs font-semibold text-blue-700 hover:bg-blue-100",
      "Nhân bản tùy chỉnh"
    );
    cloneBtn.type = "button";
    cloneBtn.addEventListener("click", () => openProfileModal(p, { cloneMode: true }));
    actions.appendChild(cloneBtn);
  }

  if (canEdit) {
    if (!p.is_system && !p.mac_dinh) {
      const defBtn = el(
        "button",
        "rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-700 hover:bg-emerald-100",
        "Đặt mặc định"
      );
      defBtn.type = "button";
      defBtn.addEventListener("click", async () => {
        try {
          await apiPut(`/api/v1/profiles/${p.id}`, { mac_dinh: true });
          showBanner(`Đã đặt "${p.ten_cau_hinh}" làm hồ sơ mặc định.`, "success");
          await refreshProfiles();
        } catch (err) {
          showBanner(`Lỗi đặt mặc định: ${err.message}`, "error");
        }
      });
      actions.appendChild(defBtn);
    }

    const editBtn = el(
      "button",
      "rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50",
      "Chỉnh sửa"
    );
    editBtn.type = "button";
    editBtn.addEventListener("click", () => openProfileModal(p));
    actions.appendChild(editBtn);

    const delBtn = el(
      "button",
      "rounded-lg border border-red-200 bg-red-50 px-3 py-1.5 text-xs font-semibold text-red-700 hover:bg-red-100",
      "Xóa"
    );
    delBtn.type = "button";
    delBtn.addEventListener("click", async () => {
      if (!window.confirm(`Xóa hồ sơ "${p.ten_cau_hinh}"?`)) return;
      try {
        await apiDelete(`/api/v1/profiles/${p.id}`);
        showBanner(`Đã xóa hồ sơ "${p.ten_cau_hinh}".`, "success");
        await refreshProfiles();
      } catch (err) {
        showBanner(`Không thể xóa hồ sơ: ${err.message}`, "error");
      }
    });
    actions.appendChild(delBtn);
  }

  card.append(top, actions);
  return card;
}

function renderProfiles() {
  const sysGrid = document.getElementById("system-profiles-grid");
  const myGrid = document.getElementById("personal-profiles-grid");
  const myEmpty = document.getElementById("personal-profiles-empty");
  const myCount = document.getElementById("personal-profiles-count");
  if (!sysGrid || !myGrid) return;

  sysGrid.textContent = "";
  myGrid.textContent = "";

  const sysList = state.profiles.filter((p) => p.is_system);
  const myList = state.profiles.filter((p) => !p.is_system);

  for (const p of sysList) sysGrid.appendChild(buildProfileCard(p));
  if (myCount) myCount.textContent = `${myList.length} hồ sơ cá nhân`;

  if (myList.length === 0) {
    myEmpty?.classList.remove("hidden");
  } else {
    myEmpty?.classList.add("hidden");
    for (const p of myList) myGrid.appendChild(buildProfileCard(p));
  }
}

async function refreshProfiles() {
  try {
    const data = await apiGet("/api/v1/profiles");
    state.profiles = Array.isArray(data) ? data : [];
    renderProfiles();
  } catch (err) {
    showBanner(`Không thể tải danh sách hồ sơ mẫu: ${err.message}`, "error");
  }
}

function wireModal() {
  document.getElementById("btn-new-profile")?.addEventListener("click", () => openProfileModal());
  document.getElementById("btn-close-profile-modal")?.addEventListener("click", closeProfileModal);
  document.getElementById("btn-cancel-profile-modal")?.addEventListener("click", closeProfileModal);
  document.getElementById("profile-modal")?.addEventListener("click", (e) => {
    if (e.target.id === "profile-modal") closeProfileModal();
  });

  document.getElementById("form-profile")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const saveBtn = document.getElementById("btn-save-profile");
    const errEl = document.getElementById("profile-modal-error");
    errEl?.classList.add("hidden");
    saveBtn.disabled = true;

    const payload = {
      ten_cau_hinh: document.getElementById("prof-name").value.trim(),
      phong_cach: document.getElementById("prof-style").value,
      do_chi_tiet: document.getElementById("prof-detail").value,
      ngon_ngu_dau_ra: document.getElementById("prof-lang").value,
      template_prompt: document.getElementById("prof-prompt").value.trim(),
      mac_dinh: Boolean(document.getElementById("prof-default").checked),
    };

    try {
      if (state.editingId) {
        await apiPut(`/api/v1/profiles/${state.editingId}`, payload);
        showBanner(`Đã cập nhật hồ sơ "${payload.ten_cau_hinh}".`, "success");
      } else {
        await apiPost("/api/v1/profiles", payload);
        showBanner(`Đã tạo hồ sơ mới "${payload.ten_cau_hinh}".`, "success");
      }
      closeProfileModal();
      await refreshProfiles();
    } catch (err) {
      if (errEl) {
        errEl.textContent = err.message || "Không thể lưu hồ sơ.";
        errEl.classList.remove("hidden");
      }
    } finally {
      saveBtn.disabled = false;
    }
  });
}

async function bootProfiles() {
  state.user = await initAppShell("profiles");
  if (!state.user) return;
  wireModal();
  await refreshProfiles();
}

bootProfiles();
