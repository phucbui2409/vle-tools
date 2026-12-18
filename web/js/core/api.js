/**
 * Core HTTP API wrapper for VLE-Tool.
 * - Tu dong gan Header Authorization: Bearer <JWT>
 * - Kiem soat timeout bang AbortController
 * - Tu dong xoa phien & chuyen huong ve /login.html khi nhan 401
 */

const TOKEN_STORAGE_KEY = "vle_tool_access_token";

export function getAccessToken() {
  return window.localStorage.getItem(TOKEN_STORAGE_KEY) || "";
}

export function setAccessToken(token) {
  if (token) {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
  }
}

export function clearAccessToken() {
  window.localStorage.removeItem(TOKEN_STORAGE_KEY);
}

export class ApiError extends Error {
  constructor(message, status, payload = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.payload = payload;
  }
}

export async function apiFetch(path, options = {}) {
  const {
    method = "GET",
    body = null,
    headers = {},
    timeoutMs = 15000,
    skipAuthRedirect = false,
  } = options;

  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);

  const reqHeaders = new Headers(headers);
  const token = getAccessToken();
  if (token && !reqHeaders.has("Authorization")) {
    reqHeaders.set("Authorization", `Bearer ${token}`);
  }

  let fetchBody = body;
  if (body !== null && !(body instanceof FormData) && typeof body === "object") {
    if (!reqHeaders.has("Content-Type")) {
      reqHeaders.set("Content-Type", "application/json");
    }
    fetchBody = JSON.stringify(body);
  }

  try {
    const response = await window.fetch(path, {
      method,
      headers: reqHeaders,
      body: fetchBody,
      signal: controller.signal,
    });

    const contentType = response.headers.get("Content-Type") || "";
    const isJson = contentType.includes("application/json");
    const data = isJson ? await response.json().catch(() => null) : await response.text();

    if (response.status === 401 && !skipAuthRedirect) {
      clearAccessToken();
      if (!window.location.pathname.endsWith("/login.html")) {
        window.location.replace("/login.html");
      }
    }

    if (!response.ok) {
      const detail =
        (data && typeof data === "object" && (data.detail || data.message)) ||
        `Yêu cầu thất bại (${response.status})`;
      throw new ApiError(
        typeof detail === "string" ? detail : JSON.stringify(detail),
        response.status,
        data
      );
    }

    return data;
  } catch (err) {
    if (err && err.name === "AbortError") {
      throw new ApiError("Kết nối quá thời gian chờ. Vui lòng thử lại.", 408);
    }
    throw err;
  } finally {
    window.clearTimeout(timer);
  }
}

export const apiGet = (path, opts = {}) => apiFetch(path, { ...opts, method: "GET" });
export const apiPost = (path, body, opts = {}) =>
  apiFetch(path, { ...opts, method: "POST", body });
export const apiPut = (path, body, opts = {}) =>
  apiFetch(path, { ...opts, method: "PUT", body });
export const apiDelete = (path, opts = {}) => apiFetch(path, { ...opts, method: "DELETE" });
