/**
 * Generated Markdown Documents Page (Figma Screen 07 · Tài liệu đã tạo).
 * 100% DOM-safe (khong dung innerHTML).
 */

import { apiGet, getAccessToken } from "../core/api.js";
import { initAppShell } from "./layout.js";

const MODE_LABELS = {
  TEXTRANK_OFFLINE: "TextRank Offline",
  HYBRID: "Hybrid AI",
  LLM_MAP_REDUCE: "AI Map–Reduce",
};

const state = {
  docs: [],
  query: "",
};

function el(tag, className = "", text = null) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== null) node.textContent = String(text);
  return node;
}

function showBanner(message, type = "info") {
  const box = document.getElementById("docs-banner");
  if (!box) return;
  const styles = {
    success: "border-[#a7f3d0] bg-[#ecfdf5] text-[#047857]",
    error: "border-[#fecaca] bg-[#fef2f2] text-[#dc2626]",
    info: "border-[#bfdbfe] bg-[#eff6ff] text-[#1d4ed8]",
  };
  box.className = `rounded-[12px] border px-4 py-3 text-[14px] font-medium ${styles[type] || styles.info}`;
  box.textContent = message;
  box.classList.remove("hidden");
}

function formatDateVN(isoStr) {
  if (!isoStr) return "—";
  try {
    return new Date(isoStr).toLocaleString("vi-VN");
  } catch {
    return isoStr;
  }
}

async function downloadDocument(markdownId, filenameHint, format) {
  try {
    const token = getAccessToken();
    const url = `/api/v1/markdown/${markdownId}/download?format=${encodeURIComponent(format)}`;
    const resp = await window.fetch(url, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const blob = await resp.blob();
    const objUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = objUrl;
    const base = filenameHint || `vle_summary_${markdownId}.md`;
    a.download = format === "zip" ? base.replace(/\.md$/i, ".zip") : base;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(objUrl), 3000);
    showBanner(`Đã tải xuống ${a.download}.`, "success");
  } catch (err) {
    showBanner(`Tải xuống thất bại: ${err.message}`, "error");
  }
}

function renderDocsList() {
  const host = document.getElementById("docs-list");
  const empty = document.getElementById("docs-empty");
  const subtitle = document.getElementById("docs-subtitle");
  if (!host || !empty || !subtitle) return;

  const q = state.query.trim().toLowerCase();
  const filtered = state.docs.filter((d) => {
    if (!q) return true;
    return [d.ten_khoa_hoc, d.che_do_tom_tat, `markdown_${d.latest_markdown_id}.md`]
      .filter(Boolean)
      .some((v) => String(v).toLowerCase().includes(q));
  });

  subtitle.textContent = `${state.docs.length} tệp Markdown sẵn sàng mở xem hoặc tải lại bất cứ lúc nào — không cần kết nối lại VLE`;

  host.textContent = "";
  if (filtered.length === 0) {
    empty.classList.remove("hidden");
    return;
  }
  empty.classList.add("hidden");

  for (const item of filtered) {
    const mdId = item.latest_markdown_id;
    const fileSlug = `${String(item.ten_khoa_hoc || "course")
      .replace(/[^a-zA-Z0-9]+/g, "_")
      .replace(/^_|_$/g, "")
      .slice(0, 28) || "summary"}_md${mdId}.md`;

    // Figma DocListRow (5:141)
    const row = el(
      "article",
      "vle-course-card flex flex-col justify-between gap-4 px-[20px] py-[16px] sm:flex-row sm:items-center"
    );

    const left = el("div", "flex min-w-0 items-center gap-[14px]");
    const iconBox = el(
      "div",
      "flex h-[42px] w-[42px] shrink-0 items-center justify-center rounded-[10px] border border-[#bfdbfe] bg-[#eff6ff] font-mono text-[12px] font-semibold text-[#2563eb]",
      ".md"
    );

    const info = el("div", "min-w-0 space-y-1");
    const titleRow = el("div", "flex flex-wrap items-center gap-2");
    titleRow.appendChild(
      el("h2", "vle-card-title truncate", item.ten_khoa_hoc || `Khóa học #${item.khoa_hoc_id}`)
    );
    titleRow.appendChild(
      el(
        "span",
        "rounded-[6px] bg-[#f1f5f9] px-[8px] py-[2px] font-mono text-[11px] font-medium text-[#475569]",
        `#${mdId} · Phiên #${item.id}`
      )
    );
    titleRow.appendChild(
      el(
        "span",
        "rounded-full border border-[#a7f3d0] bg-[#ecfdf5] px-[9px] py-[2px] text-[11px] font-medium text-[#047857]",
        MODE_LABELS[item.che_do_tom_tat] || item.che_do_tom_tat
      )
    );

    info.append(
      titleRow,
      el("p", "text-[12px] text-[#475569]", `Cập nhật lúc ${formatDateVN(item.updated_at || item.created_at)}`)
    );
    left.append(iconBox, info);

    const right = el("div", "flex shrink-0 flex-wrap items-center gap-[8px]");
    const viewBtn = el("a", "vle-btn-primary-sm h-[34px] px-[14px]", "Mở xem");
    viewBtn.href = `/viewer.html?id=${mdId}`;

    const dlMdBtn = el("button", "vle-btn-secondary-sm h-[34px] px-[12px]", "Tải .md");
    dlMdBtn.type = "button";
    dlMdBtn.addEventListener("click", () => downloadDocument(mdId, fileSlug, "md_base64"));

    const dlZipBtn = el("button", "vle-btn-secondary-sm h-[34px] px-[12px]", "Xuất .zip");
    dlZipBtn.type = "button";
    dlZipBtn.addEventListener("click", () => downloadDocument(mdId, fileSlug, "zip"));

    right.append(viewBtn, dlMdBtn, dlZipBtn);
    row.append(left, right);
    host.appendChild(row);
  }
}

async function bootDocuments() {
  const user = await initAppShell("documents");
  if (!user) return;

  document.getElementById("docs-search-input")?.addEventListener("input", (e) => {
    state.query = e.target.value || "";
    renderDocsList();
  });

  try {
    const scans = await apiGet("/api/v1/scans?limit=100");
    state.docs = (Array.isArray(scans) ? scans : []).filter((s) => Boolean(s.latest_markdown_id));
    renderDocsList();
  } catch (err) {
    showBanner(`Không thể tải danh sách tài liệu đã tạo: ${err.message}`, "error");
  }
}

bootDocuments();
