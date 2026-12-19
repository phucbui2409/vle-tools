/**
 * Shared TopNavBar (Figma 5:94) & Change Password modal — 100% DOM-safe (khong dung innerHTML).
 */

import { apiGet, apiPost } from "../core/api.js";
import { enforceRouteGuard, logoutUser } from "../core/auth.js";

const NAV_ITEMS = [
  { key: "dashboard", label: "Khóa học", href: "/index.html" },
  { key: "documents", label: "Tài liệu đã tạo", href: "/documents.html" },
  { key: "profiles", label: "Hồ sơ mẫu", href: "/profiles.html" },
  { key: "stats", label: "Thống kê", href: "/stats.html" },
];

function createEl(tag, className = "", text = null) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== null) el.textContent = String(text);
  return el;
}

function getInitials(name) {
  const clean = String(name || "U").trim();
  if (!clean) return "U";
  const parts = clean.split(/\s+/);
  return parts[parts.length - 1].charAt(0).toUpperCase();
}

function buildBrandLogo() {
  const brand = createEl("a", "flex items-center gap-[10px] no-underline shrink-0");
  brand.href = "/index.html";

  const logoMark = document.createElement("img");
  logoMark.src = "/assets/brand/logo-pb.svg";
  logoMark.alt = "Logo PB — VLE-Tool";
  logoMark.width = 36;
  logoMark.height = 36;
  logoMark.className = "block h-[36px] w-[36px] shrink-0 rounded-[9px] drop-shadow-[0_2px_6px_rgba(15,23,42,0.14)]";

  const labelWrap = createEl("span", "flex items-center gap-[6px]");
  const title = createEl(
    "span",
    "text-[18px] leading-[26px] font-semibold tracking-[-0.2px] text-[#0f172a]",
    "VLE-Tool"
  );
  const pill = createEl(
    "span",
    "inline-flex items-center justify-center rounded-[6px] bg-[#dbeafe] px-[7px] py-[2px] text-[12px] leading-[16px] font-semibold text-[#2563eb]",
    "HCMUE"
  );
  labelWrap.append(title, pill);
  brand.append(logoMark, labelWrap);
  return brand;
}

function buildChangePasswordModal() {
  const backdrop = createEl(
    "div",
    "fixed inset-0 z-50 hidden items-center justify-center bg-slate-900/50 p-4 backdrop-blur-[2px]"
  );
  backdrop.id = "vle-change-pw-modal";

  const card = createEl("div", "vle-modal-card w-full max-w-md p-6");
  const title = createEl("h2", "vle-section-heading", "Đổi mật khẩu tài khoản");
  const msg = createEl("p", "mt-2 hidden rounded-lg border px-3 py-2 text-sm");

  const form = createEl("form", "mt-4 space-y-3");

  const oldLabel = createEl("label", "block text-[12px] font-semibold text-[#0f172a]", "Mật khẩu hiện tại");
  const oldInput = createEl("input", "vle-input mt-1.5");
  oldInput.type = "password";
  oldInput.required = true;
  oldLabel.appendChild(oldInput);

  const newLabel = createEl(
    "label",
    "block text-[12px] font-semibold text-[#0f172a]",
    "Mật khẩu mới (tối thiểu 8 ký tự)"
  );
  const newInput = createEl("input", "vle-input mt-1.5");
  newInput.type = "password";
  newInput.minLength = 8;
  newInput.required = true;
  newLabel.appendChild(newInput);

  const actions = createEl("div", "mt-5 flex justify-end gap-2");
  const cancelBtn = createEl("button", "vle-btn-secondary", "Hủy");
  cancelBtn.type = "button";
  const saveBtn = createEl("button", "vle-btn-primary", "Lưu mật khẩu");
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

function buildNavVleStatusWidget({ isDashboard }) {
  const wrap = createEl("div", "flex items-center gap-2");

  const pill = createEl(
    "div",
    "vle-badge-disconnected inline-flex items-center gap-[6px] rounded-full px-[10px] py-[4px] text-[12px] leading-[16px] font-medium whitespace-nowrap"
  );
  pill.id = isDashboard ? "vle-status-pill" : "nav-vle-status-pill";

  const dot = createEl("span", "h-[7px] w-[7px] rounded-full bg-amber-500 shrink-0");
  dot.id = isDashboard ? "vle-status-dot" : "nav-vle-status-dot";

  const text = createEl("span", "", "Chưa kết nối VLE");
  text.id = isDashboard ? "vle-status-text" : "nav-vle-status-text";

  const ttl = createEl("span", "hidden font-mono text-[11px] font-medium");
  ttl.id = isDashboard ? "vle-ttl-timer" : "nav-vle-ttl-timer";

  pill.append(dot, text, ttl);
  wrap.appendChild(pill);

  if (isDashboard) {
    const connectBtn = createEl(
      "button",
      "rounded-[6px] border border-[#cbd5e1] bg-white px-[10px] py-[5px] text-[12px] leading-[16px] font-semibold text-[#0f172a] hover:bg-[#f8fafc] whitespace-nowrap",
      "Kết nối VLE"
    );
    connectBtn.id = "btn-open-vle-modal";
    connectBtn.type = "button";

    const disconnectBtn = createEl(
      "button",
      "hidden rounded-[6px] border border-[#fecaca] bg-[#fef2f2] px-[10px] py-[5px] text-[12px] leading-[16px] font-medium text-[#dc2626] hover:bg-[#fee2e2] whitespace-nowrap",
      "Ngắt kết nối"
    );
    disconnectBtn.id = "btn-disconnect-vle";
    disconnectBtn.type = "button";

    wrap.append(connectBtn, disconnectBtn);
  } else {
    // Non-dashboard pages fetch VLE session status passively for the Figma green indicator pill
    apiGet("/api/v1/vle/status")
      .then((res) => {
        if (res && res.connected && Number(res.expires_in_seconds || 0) > 0) {
          const mins = Math.max(1, Math.ceil(Number(res.expires_in_seconds) / 60));
          pill.className =
            "vle-badge-connected inline-flex items-center gap-[6px] rounded-full px-[10px] py-[4px] text-[12px] leading-[16px] font-medium whitespace-nowrap";
          dot.className = "h-[7px] w-[7px] rounded-full bg-[#059669] shrink-0";
          text.textContent = `Đã kết nối VLE · ${mins}p`;
        }
      })
      .catch(() => {
        // Ignore passive status errors on secondary pages
      });
  }

  return wrap;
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
    "mx-auto flex min-h-[64px] w-full max-w-[1240px] flex-wrap items-center justify-between gap-x-3 gap-y-2 px-4 py-2 xl:flex-nowrap xl:px-0"
  );

  // Left: BrandLogo + Nav Links
  const left = createEl("div", "flex min-w-0 flex-wrap items-center gap-3 xl:flex-nowrap xl:gap-5");
  left.appendChild(buildBrandLogo());

  const nav = createEl("nav", "flex flex-wrap items-center gap-[2px] xl:flex-nowrap");
  nav.setAttribute("aria-label", "Điều hướng chính");
  const items = [...NAV_ITEMS];
  if (user.vai_tro === "admin") {
    items.push({ key: "admin", label: "Quản trị", href: "/admin.html" });
  }
  for (const item of items) {
    const isActive = item.key === activePage || (activePage === "viewer" && item.key === "documents");
    const a = createEl("a", `vle-nav-link${isActive ? " active" : ""}`, item.label);
    a.href = item.href;
    nav.appendChild(a);
  }
  left.appendChild(nav);

  // Right: VLE status badge + User Chip (Figma 5:115) + Logout
  const right = createEl("div", "flex flex-wrap items-center gap-[6px] xl:flex-nowrap shrink-0");
  right.appendChild(buildNavVleStatusWidget({ isDashboard: activePage === "dashboard" }));

  const userChip = createEl(
    "div",
    "inline-flex items-center gap-[6px] rounded-full bg-[#f1f5f9] py-[4px] pl-[5px] pr-[10px] shrink-0"
  );
  const avatar = createEl(
    "span",
    "inline-flex h-[24px] w-[24px] items-center justify-center rounded-full bg-[#2563eb] text-[11px] leading-[16px] font-semibold text-white shrink-0",
    getInitials(user.ho_ten || user.ten_dang_nhap)
  );
  const userName = createEl(
    "span",
    "max-w-[96px] truncate text-[12px] leading-[16px] font-semibold text-[#0f172a] 2xl:max-w-[120px]",
    user.ho_ten || user.ten_dang_nhap
  );
  userChip.title = `${user.ho_ten} (${user.vai_tro})`;
  userChip.append(avatar, userName);
  right.appendChild(userChip);

  if (user.vai_tro === "admin") {
    const openPwModal = buildChangePasswordModal();
    const pwBtn = createEl(
      "button",
      "rounded-[6px] border border-[#e2e8f0] bg-white px-[10px] py-[5px] text-[12px] font-medium text-[#475569] hover:bg-[#f8fafc] hover:text-[#0f172a]",
      "Đổi MK"
    );
    pwBtn.type = "button";
    pwBtn.addEventListener("click", openPwModal);
    right.appendChild(pwBtn);
  }

  const logoutBtn = createEl(
    "button",
    "rounded-[6px] border border-[#e2e8f0] bg-white px-[10px] py-[5px] text-[12px] font-medium text-[#475569] hover:border-[#cbd5e1] hover:bg-[#f8fafc] hover:text-[#0f172a]",
    "Đăng xuất"
  );
  logoutBtn.type = "button";
  logoutBtn.addEventListener("click", () => logoutUser());
  right.appendChild(logoutBtn);

  inner.append(left, right);
  header.appendChild(inner);
  headerHost.appendChild(header);

  return user;
}
