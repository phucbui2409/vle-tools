/**
 * Client-side JWT state & Route Guard for VLE-Tool.
 * Luon doc vai_tro truc tiep tu JWT payload & doi chieu /api/v1/auth/me (khong tin query URL).
 */

import { apiGet, apiPost, clearAccessToken, getAccessToken } from "./api.js";

export function decodeJwtPayload(token) {
  if (!token || typeof token !== "string") return null;
  const parts = token.split(".");
  if (parts.length !== 3) return null;
  try {
    const base64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
    const padded = base64 + "=".repeat((4 - (base64.length % 4)) % 4);
    const jsonStr = decodeURIComponent(
      Array.prototype.map
        .call(window.atob(padded), (c) => "%" + ("00" + c.charCodeAt(0).toString(16)).slice(-2))
        .join("")
    );
    return JSON.parse(jsonStr);
  } catch {
    return null;
  }
}

export function isTokenExpired(payload) {
  if (!payload || typeof payload.exp !== "number") return true;
  return Date.now() >= payload.exp * 1000;
}

export async function enforceRouteGuard({ requireAuth = true, requireAdmin = false } = {}) {
  const token = getAccessToken();
  const payload = decodeJwtPayload(token);

  if (!token || !payload || isTokenExpired(payload)) {
    clearAccessToken();
    if (requireAuth && !window.location.pathname.endsWith("/login.html")) {
      window.location.replace("/login.html");
    }
    return null;
  }

  try {
    const user = await apiGet("/api/v1/auth/me");
    if (requireAdmin && user.vai_tro !== "admin") {
      window.location.replace("/index.html");
      return null;
    }
    return user;
  } catch {
    clearAccessToken();
    if (requireAuth && !window.location.pathname.endsWith("/login.html")) {
      window.location.replace("/login.html");
    }
    return null;
  }
}

export async function logoutUser() {
  try {
    if (getAccessToken()) {
      await apiPost("/api/v1/auth/logout", {}, { skipAuthRedirect: true });
    }
  } catch {
    // Bo qua loi mang khi dang xuat; van xoa sach JWT cuc bo
  } finally {
    clearAccessToken();
    window.location.replace("/login.html");
  }
}
