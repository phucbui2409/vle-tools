/**
 * Single-step VLE Direct Login controller for web/login.html.
 * Khong can dang ky: dang nhap truc tiep bang tai khoan VLE HCMUE (hoac Cookie VLE)
 * va tu dong lien ket phien VLE + dong bo My Courses ngay sau khi dang nhap.
 */

import { apiPost, setAccessToken } from "./core/api.js";
import { enforceRouteGuard } from "./core/auth.js";

const tabAccount = document.getElementById("tab-vle-account");
const tabCookie = document.getElementById("tab-vle-cookie");
const loginForm = document.getElementById("login-form");
const cookieForm = document.getElementById("cookie-login-form");
const alertBox = document.getElementById("auth-alert");
const capsHint = document.getElementById("caps-warning");

function showAlert(message, type = "error") {
  if (!alertBox) return;
  alertBox.textContent = message;
  alertBox.classList.remove(
    "hidden",
    "bg-red-50",
    "text-red-700",
    "border-red-200",
    "bg-emerald-50",
    "text-emerald-700",
    "border-emerald-200",
    "bg-blue-50",
    "text-blue-700",
    "border-blue-200"
  );
  if (type === "success") {
    alertBox.classList.add("bg-emerald-50", "text-emerald-700", "border-emerald-200");
  } else if (type === "info") {
    alertBox.classList.add("bg-blue-50", "text-blue-700", "border-blue-200");
  } else {
    alertBox.classList.add("bg-red-50", "text-red-700", "border-red-200");
  }
}

function hideAlert() {
  if (alertBox) alertBox.classList.add("hidden");
}

function switchTab(mode) {
  hideAlert();
  const isAccount = mode === "account";
  loginForm?.classList.toggle("hidden", !isAccount);
  cookieForm?.classList.toggle("hidden", isAccount);

  tabAccount?.setAttribute("aria-selected", String(isAccount));
  tabCookie?.setAttribute("aria-selected", String(!isAccount));

  if (isAccount) {
    tabAccount?.classList.add("bg-white", "text-blue-700", "shadow-sm");
    tabAccount?.classList.remove("text-slate-600");
    tabCookie?.classList.remove("bg-white", "text-blue-700", "shadow-sm");
    tabCookie?.classList.add("text-slate-600");
  } else {
    tabCookie?.classList.add("bg-white", "text-blue-700", "shadow-sm");
    tabCookie?.classList.remove("text-slate-600");
    tabAccount?.classList.remove("bg-white", "text-blue-700", "shadow-sm");
    tabAccount?.classList.add("text-slate-600");
  }
}

function bindPasswordToggles() {
  document.querySelectorAll("[data-toggle-password]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("data-toggle-password");
      const input = document.getElementById(targetId);
      if (!input) return;
      const showing = input.type === "text";
      input.type = showing ? "password" : "text";
      btn.textContent = showing ? "Hiện" : "Ẩn";
    });
  });

  document.querySelectorAll('input[type="password"]').forEach((input) => {
    input.addEventListener("keyup", (e) => {
      if (!capsHint || typeof e.getModifierState !== "function") return;
      capsHint.classList.toggle("hidden", !e.getModifierState("CapsLock"));
    });
  });
}

async function init() {
  const existingUser = await enforceRouteGuard({ requireAuth: false });
  if (existingUser) {
    window.location.replace(existingUser.vai_tro === "admin" ? "/admin.html" : "/index.html");
    return;
  }

  tabAccount?.addEventListener("click", () => switchTab("account"));
  tabCookie?.addEventListener("click", () => switchTab("cookie"));
  bindPasswordToggles();

  loginForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    hideAlert();
    const submitBtn = document.getElementById("btn-vle-login-submit");
    const username = document.getElementById("login-username").value.trim();
    const passwordInput = document.getElementById("login-password");
    const password = passwordInput.value;
    const autoSync = Boolean(document.getElementById("login-auto-sync")?.checked);

    if (!username || !password) {
      showAlert("Vui lòng nhập đầy đủ tài khoản và mật khẩu VLE.");
      return;
    }

    submitBtn.disabled = true;
    const origText = submitBtn.textContent;
    submitBtn.textContent = "Đang xác thực & liên kết VLE...";
    showAlert("Đang kết nối bảo mật tới vle.hcmue.edu.vn...", "info");

    try {
      const res = await apiPost(
        "/api/v1/auth/vle-login",
        {
          ten_dang_nhap: username,
          mat_khau: password,
          auto_sync_courses: autoSync,
        },
        { skipAuthRedirect: true, timeoutMs: 30000 }
      );
      passwordInput.value = "";
      setAccessToken(res.access_token);
      window.location.replace(res.user?.vai_tro === "admin" ? "/admin.html" : "/index.html");
    } catch (err) {
      passwordInput.value = "";
      showAlert(err.message || "Đăng nhập VLE thất bại.");
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = origText;
    }
  });

  cookieForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    hideAlert();
    const submitBtn = document.getElementById("btn-cookie-login-submit");
    const cookieIn = document.getElementById("cookie-login-input");
    const identIn = document.getElementById("cookie-login-username");
    const verifyLive = Boolean(document.getElementById("cookie-verify-live")?.checked);

    if (!cookieIn.value.trim()) {
      showAlert("Vui lòng dán chuỗi Cookie VLE.");
      return;
    }

    submitBtn.disabled = true;
    const origText = submitBtn.textContent;
    submitBtn.textContent = "Đang xác thực Cookie VLE...";

    try {
      const res = await apiPost(
        "/api/v1/auth/vle-cookie-login",
        {
          cookie_input: cookieIn.value.trim(),
          ten_tai_khoan: identIn.value.trim() || null,
          verify_live: verifyLive,
          auto_sync_courses: true,
        },
        { skipAuthRedirect: true, timeoutMs: 30000 }
      );
      cookieIn.value = "";
      setAccessToken(res.access_token);
      window.location.replace("/index.html");
    } catch (err) {
      showAlert(err.message || "Đăng nhập bằng Cookie VLE thất bại.");
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = origText;
    }
  });
}

init();
