/**
 * Login & Registration controller for web/login.html (UC01).
 */

import { apiPost, setAccessToken } from "./core/api.js";
import { enforceRouteGuard } from "./core/auth.js";

const tabLogin = document.getElementById("tab-login");
const tabRegister = document.getElementById("tab-register");
const loginForm = document.getElementById("login-form");
const registerForm = document.getElementById("register-form");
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
    "border-emerald-200"
  );
  if (type === "success") {
    alertBox.classList.add("bg-emerald-50", "text-emerald-700", "border-emerald-200");
  } else {
    alertBox.classList.add("bg-red-50", "text-red-700", "border-red-200");
  }
}

function hideAlert() {
  if (alertBox) alertBox.classList.add("hidden");
}

function switchTab(mode) {
  hideAlert();
  const isLogin = mode === "login";
  loginForm.classList.toggle("hidden", !isLogin);
  registerForm.classList.toggle("hidden", isLogin);

  tabLogin.setAttribute("aria-selected", String(isLogin));
  tabRegister.setAttribute("aria-selected", String(!isLogin));

  if (isLogin) {
    tabLogin.classList.add("bg-white", "text-blue-700", "shadow-sm");
    tabLogin.classList.remove("text-slate-600");
    tabRegister.classList.remove("bg-white", "text-blue-700", "shadow-sm");
    tabRegister.classList.add("text-slate-600");
  } else {
    tabRegister.classList.add("bg-white", "text-blue-700", "shadow-sm");
    tabRegister.classList.remove("text-slate-600");
    tabLogin.classList.remove("bg-white", "text-blue-700", "shadow-sm");
    tabLogin.classList.add("text-slate-600");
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

  tabLogin?.addEventListener("click", () => switchTab("login"));
  tabRegister?.addEventListener("click", () => switchTab("register"));
  bindPasswordToggles();

  loginForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    hideAlert();
    const submitBtn = loginForm.querySelector('button[type="submit"]');
    const username = document.getElementById("login-username").value.trim();
    const password = document.getElementById("login-password").value;

    if (!username || !password) {
      showAlert("Vui lòng nhập đầy đủ tên đăng nhập và mật khẩu.");
      return;
    }

    submitBtn.disabled = true;
    try {
      const res = await apiPost(
        "/api/v1/auth/login",
        { ten_dang_nhap: username, mat_khau: password },
        { skipAuthRedirect: true }
      );
      setAccessToken(res.access_token);
      window.location.replace(res.user?.vai_tro === "admin" ? "/admin.html" : "/index.html");
    } catch (err) {
      showAlert(err.message || "Đăng nhập thất bại.");
    } finally {
      submitBtn.disabled = false;
    }
  });

  registerForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    hideAlert();
    const submitBtn = registerForm.querySelector('button[type="submit"]');
    const hoTen = document.getElementById("reg-fullname").value.trim();
    const username = document.getElementById("reg-username").value.trim();
    const email = document.getElementById("reg-email").value.trim();
    const password = document.getElementById("reg-password").value;

    if (password.length < 8) {
      showAlert("Mật khẩu cần tối thiểu 8 ký tự.");
      return;
    }

    submitBtn.disabled = true;
    try {
      await apiPost(
        "/api/v1/auth/register",
        {
          ho_ten: hoTen,
          ten_dang_nhap: username,
          email,
          mat_khau: password,
        },
        { skipAuthRedirect: true }
      );
      switchTab("login");
      document.getElementById("login-username").value = username;
      showAlert("Đăng ký thành công! Vui lòng đăng nhập để bắt đầu.", "success");
    } catch (err) {
      showAlert(err.message || "Không thể đăng ký tài khoản.");
    } finally {
      submitBtn.disabled = false;
    }
  });
}

init();
