/**
 * Single-step VLE Direct Login controller for web/login.html.
 * Khong can dang ky, khong can nap cookie: dang nhap truc tiep bang tai khoan VLE HCMUE
 * va tu dong lien ket phien VLE + dong bo My Courses ngay sau khi dang nhap.
 */

import { apiPost, setAccessToken } from "./core/api.js";
import { enforceRouteGuard } from "./core/auth.js";

const loginForm = document.getElementById("login-form");
const alertBox = document.getElementById("auth-alert");
const capsHint = document.getElementById("caps-warning");
const mascotEl = document.getElementById("vle-mascot");

function setMascotState(state) {
  if (mascotEl) mascotEl.setAttribute("data-mascot-state", state);
}

function syncMascotEyes() {
  const passInp = document.getElementById("login-password");
  const isShown = passInp && passInp.type === "text";
  setMascotState(isShown ? "idle" : "peek");
}

function bindMascotInteractions() {
  if (!mascotEl) return;
  syncMascotEyes();

  const pupilGroups = mascotEl.querySelectorAll(".vle-pupils");
  const MAX_OFFSET = 4;

  document.addEventListener("mousemove", (e) => {
    const rect = mascotEl.getBoundingClientRect();
    if (rect.width === 0 || rect.height === 0) return;

    const eyeCenterX = rect.left + rect.width * 0.5;
    const eyeCenterY = rect.top + rect.height * 0.46;
    const dx = e.clientX - eyeCenterX;
    const dy = e.clientY - eyeCenterY;
    const dist = Math.hypot(dx, dy) || 1;
    const scale = Math.min(MAX_OFFSET, dist / 28) / dist;
    const tx = (dx * scale).toFixed(2);
    const ty = (dy * scale).toFixed(2);

    pupilGroups.forEach((g) => {
      g.style.transform = `translate(${tx}px, ${ty}px)`;
    });
  });

  document.addEventListener("mouseleave", () => {
    pupilGroups.forEach((g) => {
      g.style.transform = "translate(0px, 0px)";
    });
  });
}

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

function bindPasswordToggles() {
  document.querySelectorAll("[data-toggle-password]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("data-toggle-password");
      const input = document.getElementById(targetId);
      if (!input) return;
      const showing = input.type === "text";
      input.type = showing ? "password" : "text";
      btn.textContent = showing ? "Hiện" : "Ẩn";
      if (targetId === "login-password") {
        syncMascotEyes();
      }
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

  bindPasswordToggles();
  bindMascotInteractions();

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
    setMascotState("loading");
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
      syncMascotEyes();
      showAlert(err.message || "Đăng nhập VLE thất bại.");
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = origText;
    }
  });
}

init();
