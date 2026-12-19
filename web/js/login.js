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
const mascotBubble = document.getElementById("mascot-bubble");

const MASCOT_IDLE_MSG = "Chào bạn! Cùng ôn thi nhé ✨";
const MASCOT_CHEER_MSGS = [
  "Chúc bạn ôn thi điểm cao nhé! ✨",
  "Sẵn sàng quét bài giảng VLE rồi! 📘",
  "Cố lên nha sinh viên HCMUE! 💙",
];
let mascotCheerIdx = 0;

function setMascotState(state, message) {
  if (mascotEl) mascotEl.setAttribute("data-mascot-state", state);
  if (mascotBubble && message) mascotBubble.textContent = message;
}

function triggerMascotHop() {
  if (!mascotEl) return;
  mascotEl.classList.remove("is-hopping");
  void mascotEl.offsetWidth;
  mascotEl.classList.add("is-hopping");
  const msg = MASCOT_CHEER_MSGS[mascotCheerIdx % MASCOT_CHEER_MSGS.length];
  mascotCheerIdx += 1;
  setMascotState("happy", msg);
  window.setTimeout(() => {
    mascotEl.classList.remove("is-hopping");
    if (mascotEl.getAttribute("data-mascot-state") === "happy") {
      setMascotState("idle", MASCOT_IDLE_MSG);
    }
  }, 1100);
}

function bindMascotInteractions() {
  const userInp = document.getElementById("login-username");
  const passInp = document.getElementById("login-password");

  userInp?.addEventListener("focus", () => {
    setMascotState("focus", "Nhập tài khoản VLE để bắt đầu nhé!");
  });

  passInp?.addEventListener("focus", () => {
    if (passInp.type === "text") {
      setMascotState("peek", "Nhớ kiểm tra kỹ mật khẩu nhé 👀");
    } else {
      setMascotState("shy", "Yên tâm, mình không nhìn mật khẩu đâu 🙈");
    }
  });

  const resetIfBlurred = () => {
    window.setTimeout(() => {
      const active = document.activeElement;
      if (active !== userInp && active !== passInp && !active?.hasAttribute?.("data-toggle-password")) {
        setMascotState("idle", MASCOT_IDLE_MSG);
      }
    }, 60);
  };
  userInp?.addEventListener("blur", resetIfBlurred);
  passInp?.addEventListener("blur", resetIfBlurred);

  mascotEl?.addEventListener("click", triggerMascotHop);
  mascotEl?.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      triggerMascotHop();
    }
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
        if (showing) {
          setMascotState("shy", "Yên tâm, mình không nhìn mật khẩu đâu 🙈");
        } else {
          setMascotState("peek", "Nhớ kiểm tra kỹ mật khẩu nhé 👀");
        }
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
    setMascotState("loading", "Đang kết nối tới VLE HCMUE...");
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
      setMascotState("idle", "Thử kiểm tra lại tài khoản nhé!");
      showAlert(err.message || "Đăng nhập VLE thất bại.");
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = origText;
    }
  });
}

init();
