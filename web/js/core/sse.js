/**
 * Core Server-Sent Events (SSE) client for realtime scan progress tracking.
 * Tu dong truyen JWT qua query ?token= (vi EventSource chuan khong ho tro custom headers)
 * va tu dong dong ket noi sach khi nhan su kien ket thuc (hoan_tat / that_bai / da_huy).
 */

import { getAccessToken } from "./api.js";

const TERMINAL_STATUSES = new Set(["hoan_tat", "that_bai", "da_huy"]);

export function subscribeScanProgress(scanId, handlers = {}) {
  const { onProgress = null, onDone = null, onError = null } = handlers;
  const token = getAccessToken();
  const url = `/api/v1/scans/${encodeURIComponent(scanId)}/events?token=${encodeURIComponent(token)}`;

  const source = new window.EventSource(url);
  let closed = false;

  const close = () => {
    if (!closed) {
      closed = true;
      source.close();
    }
  };

  const parsePayload = (raw) => {
    try {
      return JSON.parse(raw);
    } catch {
      return { scan_id: scanId, message: String(raw || "") };
    }
  };

  source.addEventListener("progress", (ev) => {
    if (closed) return;
    const data = parsePayload(ev.data);
    if (typeof onProgress === "function") onProgress(data);
    if (data && TERMINAL_STATUSES.has(data.status)) {
      close();
      if (typeof onDone === "function") onDone(data);
    }
  });

  source.addEventListener("done", (ev) => {
    if (closed) return;
    const data = parsePayload(ev.data);
    close();
    if (typeof onDone === "function") onDone(data);
  });

  source.onerror = (err) => {
    if (closed) return;
    if (typeof onError === "function") onError(err);
  };

  return { close, source };
}
