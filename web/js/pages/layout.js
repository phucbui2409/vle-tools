/**
 * Shared App Header / Navigation Shell & Change Password modal (DOM-safe, chong XSS).
 */

import { apiPost } from "../core/api.js";
import { enforceRouteGuard, logoutUser } from "../core/auth.js";

const NAV_ITEMS = [
  { key: "dashboard", label: "Khóa học", href: "/index.html" },
  { key: "viewer", label: "Trình xem Markdown", href: "/viewer.html" },
  { key: "profiles", label: "Hồ sơ mẫu", href: "/profiles.html" },
  { key: "stats", label: "Thống kê", href: "/stats.html" },
];

function createEl(tag, className = "", text = null) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== null) el.textContent = text;
  return el;
}

function buildChangePasswordModal() {
  const backdrop = createEl(
    "div",
    "fixed inset-0 z-50 hidden items-center justify-center bg-slate-900/50 p-4"
  );
  backdrop.id = "vle-change-pw-modal";

  const card = createEl("div", "w-full max-w-md rounded-xl bg-white p-6 shadow-xl");
  const title = createEl("h2", "text-lg font-semibold text-slate-900", "Đổi mật khẩu tài khoản");
  const msg = createEl("p", "mt-2 hidden rounded-lg border px-3 py-2 text-sm");

  const form = createEl("form", "mt-4 space-y-3");

  const oldLabel = createEl("label", "block text-sm font-medium text-slate-700", "Mật khẩu hiện tại");
  const oldInput = createEl(
    "input",
    "mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-600 focus:outline-none"
  );
  oldInput.type = "password";
  oldInput.required = true;
  oldLabel.appendChild(oldInput);

  const newLabel = createEl("label", "block text-sm font-medium text-slate-700", "Mật khẩu mới (tối thiểu 8 ký tự)");
  const newInput = createEl(
    "input",
    "mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-600 focus:outline-none"
  );
  newInput.type = "password";
  newInput.minLength = 8;
  newInput.required = true;
  newLabel.appendChild(newInput);

  const actions = createEl("div", "mt-5 flex justify-end gap-2");
  const cancelBtn = createEl(
    "button",
    "rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50",
    "Hủy"
  );
  cancelBtn.type = "button";
  const saveBtn = createEl(
    "button",
    "rounded-lg bg-blue-700 px-4 py-2 text-sm font-medium text-white hover:bg-blue-800",
    "Lưu mật khẩu"
  );
  saveBtn.type = "submit";

  actions.append(cancelBtn, saveBtn);
  form.append(oldLabel, newLabel, actions);
  card.append(title, msg, form);
  backdrop.appendChild(card);

  const closeModal = () => {
    backdrop.classList.add("hidden");
    backdrop.classList.remove("flex");
    msg.classList.add("hidden");
    form.reset();
  };

  cancelBtn.addEventListener("click", closeModal);
  backdrop.addEventListener("click", (e) => {
    if (e.target === backdrop) closeModal();
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    saveBtn.disabled = true;
    msg.classList.add("hidden");
    try {
      await apiPost("/api/v1/auth/change-password", {
        mat_khau_cu: oldInput.value,
        mat_khau_moi: newInput.value,
      });
      msg.textContent = "Đổi mật khẩu thành công.";
      msg.className = "mt-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-700";
      form.reset();
      window.setTimeout(closeModal, 900);
    } catch (err) {
      msg.textContent = err.message || "Không thể đổi mật khẩu.";
      msg.className = "mt-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700";
    } finally {
      saveBtn.disabled = false;
    }
  });

  document.body.appendChild(backdrop);
  return () => {
    backdrop.classList.remove("hidden");
    backdrop.classList.add("flex");
  };
}

export async function initAppShell(activePage, { requireAdmin = false } = {}) {
  const user = await enforceRouteGuard({ requireAuth: true, requireAdmin });
  if (!user) return null;

  const headerHost = document.getElementById("app-header");
  if (!headerHost) return user;

  headerHost.textContent = "";
  const header = createEl("header", "vle-shell-header");
  const inner = createEl(
    "div",
    "mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3"
  );

  // Brand
  const brand = createEl("a", "flex items-center gap-2 text-base font-bold text-slate-900 no-underline");
  brand.href = "/index.html";
  const badge = createEl(
    "span",
    "inline-flex h-8 w-8 items-center justify-center rounded-lg bg-blue-700 text-xs font-bold text-white",
    "VT"
  );
  const brandText = createEl("span", "", "VLE-Tool");
  brand.append(badge, brandText);

  // Nav links
  const nav = createEl("nav", "flex flex-wrap items-center gap-1");
  const items = [...NAV_ITEMS];
  if (user.vai_tro === "admin") {
    items.push({ key: "admin", label: "Quản trị", href: "/admin.html" });
  }
  for (const item of items) {
    const a = createEl(
      "a",
      `vle-nav-link${item.key === activePage ? " active" : ""}`,
      item.label
    );
    a.href = item.href;
    nav.appendChild(a);
  }

  // Right user controls
  const right = createEl("div", "flex items-center gap-2");
  const userTag = createEl(
    "span",
    "rounded-full bg-slate-100 px-3 py-1 text-xs font-medium text-slate-700",
    `${user.ho_ten} (${user.vai_tro})`
  );
  right.appendChild(userTag);

  if (user.vai_tro === "admin") {
    const openPwModal = buildChangePasswordModal();
    const pwBtn = createEl(
      "button",
      "rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50",
      "Đổi MK"
    );
    pwBtn.type = "button";
    pwBtn.addEventListener("click", openPwModal);
    right.appendChild(pwBtn);
  }

  const logoutBtn = createEl(
    "button",
    "rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800",
    "Đăng xuất"
  );
  logoutBtn.type = "button";
  logoutBtn.addEventListener("click", () => logoutUser());

  right.appendChild(logoutBtn);
  inner.append(brand, nav, right);
  header.appendChild(inner);
  headerHost.appendChild(header);

  return user;
}
