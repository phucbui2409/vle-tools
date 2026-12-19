/**
 * Markdown Viewer Page Controller — aligned with Figma Screen 06.
 * Defense-in-Depth:
 *   1. Marked.js -> DOMPurify strict allowlist (chan <script>, <iframe>, onerror/onload, javascript:, data:image/svg+xml)
 *   2. Offline DOM-safe fallback (100% createElement/textContent) neu CDN khong kha dung
 *   3. Authenticated blob loader cho /api/v1/assets/{id} (gui Bearer JWT trong header, khong lo token tren URL)
 */

import { apiGet, apiPost, apiPut, getAccessToken } from "../core/api.js";
import { subscribeScanProgress } from "../core/sse.js";
import { initAppShell } from "./layout.js";

export const viewerState = {
  currentDoc: null,
  availableDocs: [],
  blobUrls: [],
  splitMode: false,
  isDirty: false,
};

function el(tag, className = "", text = null) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== null) node.textContent = String(text);
  return node;
}

export function showViewerBanner(message, type = "info") {
  const box = document.getElementById("viewer-banner");
  if (!box) return;
  const styles = {
    success: "border-[#a7f3d0] bg-[#ecfdf5] text-[#047857]",
    error: "border-[#fecaca] bg-[#fef2f2] text-[#dc2626]",
    warning: "border-[#fde68a] bg-[#fffbeb] text-[#b45309]",
    info: "border-[#bfdbfe] bg-[#eff6ff] text-[#1d4ed8]",
  };
  box.className = `rounded-[12px] border px-4 py-3 text-[14px] font-medium ${styles[type] || styles.info}`;
  box.textContent = message;
  box.classList.remove("hidden");
}

function revokeBlobUrls() {
  for (const url of viewerState.blobUrls) {
    URL.revokeObjectURL(url);
  }
  viewerState.blobUrls = [];
}

function stripYamlFrontmatter(md) {
  const text = String(md || "");
  if (text.startsWith("---\n")) {
    const end = text.indexOf("\n---\n", 4);
    if (end !== -1) return text.slice(end + 5);
  }
  return text;
}

function isSafeImageSrc(src) {
  const s = String(src || "").trim();
  const low = s.toLowerCase();
  if (low.startsWith("data:image/svg")) return false;
  return (
    s.startsWith("/api/v1/assets/") ||
    low.startsWith("data:image/png;base64,") ||
    low.startsWith("data:image/jpeg;base64,") ||
    low.startsWith("data:image/jpg;base64,") ||
    low.startsWith("data:image/webp;base64,") ||
    low.startsWith("https://") ||
    low.startsWith("http://")
  );
}

function isSafeLinkHref(href) {
  const h = String(href || "").trim();
  const low = h.toLowerCase();
  return h.startsWith("#") || low.startsWith("https://") || low.startsWith("http://");
}

function renderSafeFallbackDom(markdownBody, container) {
  container.textContent = "";
  const lines = markdownBody.replace(/\r\n/g, "\n").split("\n");
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();
    if (!trimmed) {
      i += 1;
      continue;
    }

    if (trimmed.startsWith("```")) {
      const lang = trimmed.slice(3).trim();
      const buf = [];
      i += 1;
      while (i < lines.length && !lines[i].trim().startsWith("```")) {
        buf.push(lines[i]);
        i += 1;
      }
      i += 1;
      const pre = document.createElement("pre");
      const code = document.createElement("code");
      if (lang) code.className = `language-${lang}`;
      code.textContent = buf.join("\n");
      pre.appendChild(code);
      container.appendChild(pre);
      continue;
    }

    const hm = /^(#{1,6})\s+(.+)$/.exec(trimmed);
    if (hm) {
      const h = document.createElement(`h${hm[1].length}`);
      h.textContent = hm[2].trim();
      container.appendChild(h);
      i += 1;
      continue;
    }

    const im = /^!\[([^\]]*)\]\(([^)]+)\)$/.exec(trimmed);
    if (im && isSafeImageSrc(im[2])) {
      const img = document.createElement("img");
      img.alt = im[1];
      img.src = im[2].trim();
      container.appendChild(img);
      i += 1;
      continue;
    }

    if (/^[-*]\s+/.test(trimmed)) {
      const ul = document.createElement("ul");
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
        const itemText = lines[i].trim().replace(/^[-*]\s+/, "");
        const li = document.createElement("li");
        const cbMatch = /^\[([ xX])\]\s+(.+)$/.exec(itemText);
        if (cbMatch) {
          const cb = document.createElement("input");
          cb.type = "checkbox";
          cb.disabled = true;
          cb.checked = cbMatch[1].toLowerCase() === "x";
          li.append(cb, document.createTextNode(cbMatch[2]));
        } else {
          li.textContent = itemText;
        }
        ul.appendChild(li);
        i += 1;
      }
      container.appendChild(ul);
      continue;
    }

    const p = document.createElement("p");
    p.textContent = trimmed;
    container.appendChild(p);
    i += 1;
  }
}

function enforceStrictDomSanitization(container) {
  const forbiddenTags = container.querySelectorAll("script, iframe, object, embed, style, svg[onload]");
  for (const node of forbiddenTags) node.remove();

  const allNodes = container.querySelectorAll("*");
  for (const node of allNodes) {
    for (const attr of Array.from(node.attributes)) {
      if (attr.name.toLowerCase().startsWith("on")) {
        node.removeAttribute(attr.name);
      }
    }
    if (node.tagName === "A") {
      const href = node.getAttribute("href") || "";
      if (!isSafeLinkHref(href)) {
        node.removeAttribute("href");
      } else if (href.startsWith("http")) {
        node.setAttribute("target", "_blank");
        node.setAttribute("rel", "noopener noreferrer");
      }
    }
    if (node.tagName === "INPUT") {
      node.setAttribute("type", "checkbox");
      node.setAttribute("disabled", "disabled");
      node.className = "vle-md-checkbox";
    }
    if (node.tagName === "IMG") {
      const src = node.getAttribute("src") || "";
      if (!isSafeImageSrc(src)) {
        node.remove();
      }
    }
  }
}

async function hydrateAuthenticatedAssets(container) {
  revokeBlobUrls();
  const token = getAccessToken();
  const imgs = Array.from(container.querySelectorAll("img"));
  const tasks = imgs.map(async (img) => {
    const rawSrc = img.getAttribute("src") || "";
    if (!rawSrc.startsWith("/api/v1/assets/")) return;
    try {
      const resp = await window.fetch(rawSrc, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!resp.ok) {
        img.alt = `${img.alt || "Infographic"} (Không thể tải ảnh: HTTP ${resp.status})`;
        return;
      }
      const blob = await resp.blob();
      const objUrl = URL.createObjectURL(blob);
      viewerState.blobUrls.push(objUrl);
      img.dataset.originalAssetUrl = rawSrc;
      img.src = objUrl;
    } catch {
      img.alt = `${img.alt || "Infographic"} (Lỗi kết nối tải ảnh)`;
    }
  });
  await Promise.all(tasks);
}

function buildQuickToc(container) {
  const nav = document.getElementById("viewer-toc-nav");
  if (!nav) return;
  nav.textContent = "";

  const headings = Array.from(container.querySelectorAll("h2, h3"));
  if (headings.length === 0) {
    nav.appendChild(el("p", "px-2 py-1 text-[12px] text-[#94a3b8]", "Không có mục lục."));
    return;
  }

  headings.forEach((h, idx) => {
    if (!h.id) h.id = `vle-sec-${idx + 1}`;
    const isH3 = h.tagName === "H3";
    const link = el(
      "a",
      `block truncate rounded-[6px] px-[10px] py-[7px] transition ${
        idx === 0
          ? "bg-[#eff6ff] font-medium text-[#1d4ed8]"
          : "text-[#475569] hover:bg-[#f8fafc] hover:text-[#0f172a]"
      } ${isH3 ? "pl-5 text-[12px]" : "text-[13px]"}`,
      h.textContent || ""
    );
    link.href = `#${h.id}`;
    link.addEventListener("click", () => {
      for (const a of nav.querySelectorAll("a")) {
        a.classList.remove("bg-[#eff6ff]", "text-[#1d4ed8]", "font-medium");
        a.classList.add("text-[#475569]");
      }
      link.classList.remove("text-[#475569]");
      link.classList.add("bg-[#eff6ff]", "text-[#1d4ed8]", "font-medium");
    });
    nav.appendChild(link);
  });
}

async function enhanceMathCodeAndMermaid(container) {
  if (window.hljs) {
    const codeBlocks = container.querySelectorAll("pre code:not(.language-mermaid)");
    for (const block of codeBlocks) {
      try {
        window.hljs.highlightElement(block);
      } catch {
        // Bo qua neu ngon ngu khong nhan dien duoc
      }
    }
  }

  if (typeof window.renderMathInElement === "function") {
    try {
      window.renderMathInElement(container, {
        delimiters: [
          { left: "$$", right: "$$", display: true },
          { left: "$", right: "$", display: false },
          { left: "\\[", right: "\\]", display: true },
          { left: "\\(", right: "\\)", display: false },
        ],
        throwOnError: false,
      });
    } catch {
      // Khong chan luong preview neu cong thuc dac biet
    }
  }

  const mermaidBlocks = Array.from(container.querySelectorAll("pre code.language-mermaid"));
  if (mermaidBlocks.length > 0 && window.mermaid) {
    try {
      window.mermaid.initialize({
        startOnLoad: false,
        securityLevel: "strict",
        theme: "default",
        htmlLabels: false,
        flowchart: { htmlLabels: false },
      });
      for (let i = 0; i < mermaidBlocks.length; i += 1) {
        const codeEl = mermaidBlocks[i];
        const pre = codeEl.parentElement;
        const graphDef = codeEl.textContent || "";
        const wrap = el("div", "vle-mermaid-box");
        try {
          const { svg } = await window.mermaid.render(`vle-mmd-${Date.now()}-${i}`, graphDef);
          if (window.DOMPurify) {
            const cleanSvg = window.DOMPurify.sanitize(svg, {
              USE_PROFILES: { svg: true, svgFilters: true },
              FORBID_TAGS: ["script", "foreignObject"],
              FORBID_ATTR: ["onload", "onerror", "onclick"],
            });
            const tpl = document.createElement("template");
            tpl.innerHTML = cleanSvg;
            wrap.appendChild(tpl.content);
          } else {
            wrap.textContent = graphDef;
          }
        } catch {
          const fallbackPre = el("pre", "text-left text-xs", graphDef);
          wrap.appendChild(fallbackPre);
        }
        pre?.replaceWith(wrap);
      }
    } catch {
      // Giu nguyen khoi code mermaid neu loi khoi tao
    }
  }
}

export async function renderSafeMarkdownPreview(rawMarkdown) {
  const preview = document.getElementById("markdown-preview");
  if (!preview) return;

  const body = stripYamlFrontmatter(rawMarkdown);
  if (window.marked && window.DOMPurify) {
    window.marked.setOptions({ gfm: true, breaks: false });
    const dirtyHtml = window.marked.parse(body);
    const cleanHtml = window.DOMPurify.sanitize(dirtyHtml, {
      FORBID_TAGS: ["script", "iframe", "object", "embed", "style", "form"],
      FORBID_ATTR: ["onerror", "onload", "onclick", "onmouseover", "onfocus", "onblur"],
      ALLOWED_URI_REGEXP:
        /^(?:(?:https?|mailto):|\/api\/v1\/assets\/|#|data:image\/(?:png|jpeg|jpg|webp);base64,)/i,
    });
    const parser = new window.DOMParser();
    const doc = parser.parseFromString(cleanHtml, "text/html");
    preview.textContent = "";
    for (const child of Array.from(doc.body.childNodes)) {
      preview.appendChild(document.importNode(child, true));
    }
  } else {
    renderSafeFallbackDom(body, preview);
  }

  enforceStrictDomSanitization(preview);
  buildQuickToc(preview);
  await hydrateAuthenticatedAssets(preview);
  await enhanceMathCodeAndMermaid(preview);
}

function renderMetadata(doc) {
  const titleEl = document.getElementById("viewer-doc-title");
  const verEl = document.getElementById("viewer-version-badge");
  const metaEl = document.getElementById("viewer-meta-line");
  const paperHeader = document.getElementById("viewer-paper-header");
  const paperWords = document.getElementById("viewer-paper-words-pill");
  const paperCode = document.getElementById("viewer-paper-code");
  const metricsBar = document.getElementById("viewer-metrics-bar");
  const emptyState = document.getElementById("viewer-empty-state");

  if (!doc) {
    if (titleEl) titleEl.textContent = "Trình xem tài liệu Markdown";
    if (metaEl) metaEl.textContent = "";
    verEl?.classList.add("hidden");
    paperHeader?.classList.add("hidden");
    metricsBar?.classList.add("hidden");
    emptyState?.classList.remove("hidden");
    return;
  }

  emptyState?.classList.add("hidden");
  paperHeader?.classList.remove("hidden");

  if (titleEl) titleEl.textContent = `${doc.ten_khoa_hoc || doc.ten_file}`;
  if (verEl) {
    verEl.textContent = `${doc.ten_file} (v${doc.phien_ban})`;
    verEl.classList.remove("hidden");
  }
  if (paperCode) {
    paperCode.textContent = `Độ phủ ${Number(doc.do_phu_nguon_phan_tram || 0).toFixed(0)}%`;
  }
  if (paperWords) {
    paperWords.textContent = `${Number(doc.tong_so_tu_md || 0).toLocaleString("vi-VN")} từ · Nén ${(Number(doc.ty_le_nen || 0) * 100).toFixed(1)}%`;
  }
  if (metaEl) {
    const dt = doc.created_at ? new Date(doc.created_at).toLocaleDateString("vi-VN") : "";
    metaEl.textContent = `Cập nhật ${dt} · Nguồn: vle.hcmue.edu.vn`;
  }

  if (metricsBar) {
    metricsBar.classList.remove("hidden");
    document.getElementById("metric-words").textContent = `${doc.tong_so_tu_goc} → ${doc.tong_so_tu_md}`;
    document.getElementById("metric-compression").textContent = `${(Number(doc.ty_le_nen || 0) * 100).toFixed(1)}%`;
    document.getElementById("metric-coverage").textContent = `${Number(doc.do_phu_nguon_phan_tram || 0).toFixed(1)}%`;
    document.getElementById("metric-sha256").textContent = String(doc.checksum_sha256 || "").slice(0, 14) + "…";
  }
}

export async function loadMarkdownById(markdownId) {
  try {
    const doc = await apiGet(`/api/v1/markdown/${markdownId}`);
    viewerState.currentDoc = doc;
    viewerState.isDirty = false;
    renderMetadata(doc);

    const textarea = document.getElementById("markdown-editor-textarea");
    if (textarea) textarea.value = doc.noi_dung_md || "";

    await renderSafeMarkdownPreview(doc.noi_dung_preview_md || doc.noi_dung_md || "");

    const sel = document.getElementById("viewer-doc-selector");
    if (sel) sel.value = String(doc.id);

    window.dispatchEvent(new CustomEvent("vle:markdown-loaded", { detail: { doc } }));
  } catch (err) {
    showViewerBanner(`Không thể tải tài liệu Markdown #${markdownId}: ${err.message}`, "error");
  }
}

async function populateDocSelectorAndResolveInitialId() {
  const params = new URLSearchParams(window.location.search);
  const queryId = params.get("id");
  const selector = document.getElementById("viewer-doc-selector");

  try {
    const scans = await apiGet("/api/v1/scans?limit=50");
    const completed = (Array.isArray(scans) ? scans : []).filter((s) => s.latest_markdown_id);
    viewerState.availableDocs = completed;

    if (selector) {
      selector.textContent = "";
      const ph = document.createElement("option");
      ph.value = "";
      ph.textContent = completed.length
        ? `Chọn tài liệu (${completed.length} bản gần đây)...`
        : "Chưa có tài liệu nào";
      selector.appendChild(ph);

      for (const s of completed) {
        const opt = document.createElement("option");
        opt.value = String(s.latest_markdown_id);
        opt.textContent = `#${s.latest_markdown_id} — ${s.ten_khoa_hoc}`;
        selector.appendChild(opt);
      }

      selector.addEventListener("change", () => {
        if (selector.value) {
          const nextUrl = `/viewer.html?id=${encodeURIComponent(selector.value)}`;
          window.history.replaceState({}, "", nextUrl);
          loadMarkdownById(Number(selector.value));
        }
      });
    }

    if (queryId && /^\d+$/.test(queryId)) {
      await loadMarkdownById(Number(queryId));
    } else if (completed.length > 0) {
      await loadMarkdownById(Number(completed[0].latest_markdown_id));
    } else {
      renderMetadata(null);
    }
  } catch (err) {
    showViewerBanner(`Không thể tải danh sách tài liệu: ${err.message}`, "error");
  }
}

function applySplitModeLayout() {
  const toc = document.getElementById("viewer-toc-sidebar");
  const editorPane = document.getElementById("viewer-editor-pane");
  const previewPane = document.getElementById("viewer-preview-pane");
  const previewBtn = document.getElementById("btn-mode-preview");
  const editBtn = document.getElementById("btn-toggle-split");
  const saveBtn = document.getElementById("btn-save-markdown");

  if (!toc || !editorPane || !previewPane) return;
  if (viewerState.splitMode) {
    toc.classList.add("hidden");
    editorPane.classList.remove("hidden");
    editorPane.className = "vle-card p-5 lg:col-span-6";
    previewPane.className = "vle-card px-[24px] py-[28px] sm:px-[36px] lg:col-span-6";
    if (previewBtn) {
      previewBtn.className = "rounded-[6px] px-[14px] py-[5px] text-[12px] font-medium text-[#475569] hover:text-[#0f172a]";
    }
    if (editBtn) {
      editBtn.className = "rounded-[6px] bg-white px-[14px] py-[5px] text-[12px] font-semibold text-[#0f172a] shadow-sm";
    }
    saveBtn?.classList.remove("hidden");
  } else {
    toc.classList.remove("hidden");
    editorPane.classList.add("hidden");
    previewPane.className = "vle-card px-[24px] py-[28px] sm:px-[44px] sm:py-[36px] lg:col-span-9";
    if (previewBtn) {
      previewBtn.className = "rounded-[6px] bg-white px-[14px] py-[5px] text-[12px] font-semibold text-[#0f172a] shadow-sm";
    }
    if (editBtn) {
      editBtn.className = "rounded-[6px] px-[14px] py-[5px] text-[12px] font-medium text-[#475569] hover:text-[#0f172a]";
    }
    if (!viewerState.isDirty) saveBtn?.classList.add("hidden");
  }
}

function buildEditorPreviewMarkdown(rawEditedText) {
  let text = String(rawEditedText || "");
  const assets = (viewerState.currentDoc && viewerState.currentDoc.infographics) || [];
  for (const a of assets) {
    text = text.replaceAll(`](${a.relative_zip_path})`, `](${a.api_url})`);
  }
  return text;
}

async function triggerAuthenticatedDownload(format) {
  const doc = viewerState.currentDoc;
  if (!doc) {
    showViewerBanner("Chưa có tài liệu Markdown nào để tải xuống.", "warning");
    return;
  }
  try {
    const token = getAccessToken();
    const url = `/api/v1/markdown/${doc.id}/download?format=${encodeURIComponent(format)}`;
    const resp = await window.fetch(url, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const blob = await resp.blob();
    const objUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = objUrl;
    const baseName = doc.ten_file || `markdown_${doc.id}.md`;
    a.download = format === "zip" ? baseName.replace(/\.md$/i, ".zip") : baseName;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(objUrl), 3000);
    showViewerBanner(
      format === "zip"
        ? `Đã xuất gói ZIP (${a.download}) gồm .md và ảnh Infographic gốc lossless.`
        : `Đã tải tệp Markdown độc lập (${a.download}) có nhúng sẵn ảnh Base64.`,
      "success"
    );
  } catch (err) {
    showViewerBanner(`Tải xuống thất bại: ${err.message}`, "error");
  }
}

function wireEditorAndExportControls() {
  const previewBtn = document.getElementById("btn-mode-preview");
  const toggleBtn = document.getElementById("btn-toggle-split");
  const saveBtn = document.getElementById("btn-save-markdown");
  const copyBtn = document.getElementById("btn-copy-md");
  const dlMdBtn = document.getElementById("btn-download-md-b64");
  const dlZipBtn = document.getElementById("btn-download-zip");
  const textarea = document.getElementById("markdown-editor-textarea");
  const dirtyBadge = document.getElementById("editor-dirty-badge");

  previewBtn?.addEventListener("click", () => {
    viewerState.splitMode = false;
    applySplitModeLayout();
  });

  toggleBtn?.addEventListener("click", () => {
    viewerState.splitMode = !viewerState.splitMode;
    applySplitModeLayout();
  });

  let debounceTimer = null;
  textarea?.addEventListener("input", () => {
    viewerState.isDirty = true;
    dirtyBadge?.classList.remove("hidden");
    saveBtn?.classList.remove("hidden");
    if (debounceTimer) window.clearTimeout(debounceTimer);
    debounceTimer = window.setTimeout(() => {
      renderSafeMarkdownPreview(buildEditorPreviewMarkdown(textarea.value));
    }, 250);
  });

  saveBtn?.addEventListener("click", async () => {
    const doc = viewerState.currentDoc;
    if (!doc || !textarea) return;
    saveBtn.disabled = true;
    try {
      const updated = await apiPut(`/api/v1/markdown/${doc.id}`, {
        noi_dung_md: textarea.value,
      });
      viewerState.currentDoc = updated;
      viewerState.isDirty = false;
      dirtyBadge?.classList.add("hidden");
      renderMetadata(updated);
      await renderSafeMarkdownPreview(updated.noi_dung_preview_md || updated.noi_dung_md || "");
      showViewerBanner("Đã lưu chỉnh sửa Markdown & cập nhật checksum SHA-256 thành công!", "success");
    } catch (err) {
      showViewerBanner(`Lưu thay đổi thất bại: ${err.message}`, "error");
    } finally {
      saveBtn.disabled = false;
    }
  });

  copyBtn?.addEventListener("click", async () => {
    const text = textarea?.value || viewerState.currentDoc?.noi_dung_md || "";
    if (!text) return;
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
      } else {
        const tmp = document.createElement("textarea");
        tmp.value = text;
        document.body.appendChild(tmp);
        tmp.select();
        document.execCommand("copy");
        tmp.remove();
      }
      showViewerBanner("Đã sao chép toàn bộ nội dung Markdown vào Clipboard.", "success");
    } catch (err) {
      showViewerBanner(`Không thể sao chép vào Clipboard: ${err.message}`, "warning");
    }
  });

  dlMdBtn?.addEventListener("click", () => triggerAuthenticatedDownload("md_base64"));
  dlZipBtn?.addEventListener("click", () => triggerAuthenticatedDownload("zip"));
}

function wireResummarizeModal() {
  const modal = document.getElementById("resummarize-modal");
  const openBtn = document.getElementById("btn-open-resummarize");
  const closeBtn = document.getElementById("btn-close-resum-modal");
  const cancelBtn = document.getElementById("btn-cancel-resum-modal");
  const form = document.getElementById("form-resummarize");
  const errBox = document.getElementById("resum-modal-error");
  const modeSel = document.getElementById("resum-mode-select");
  const provSel = document.getElementById("resum-provider-select");
  const profSel = document.getElementById("resum-profile-select");

  if (!modal || !openBtn || !form) return;

  const syncProv = () => {
    const offline = modeSel.value === "TEXTRANK_OFFLINE";
    provSel.disabled = offline;
    if (offline) provSel.value = "none";
    else if (provSel.value === "none") provSel.value = "gemini";
  };
  modeSel?.addEventListener("change", syncProv);
  syncProv();

  const closeModal = () => {
    modal.classList.add("hidden");
    modal.classList.remove("flex");
    errBox?.classList.add("hidden");
  };

  openBtn.addEventListener("click", async () => {
    if (!viewerState.currentDoc) {
      showViewerBanner("Hãy mở một tài liệu Markdown trước khi tái tóm tắt.", "warning");
      return;
    }
    errBox?.classList.add("hidden");
    modal.classList.remove("hidden");
    modal.classList.add("flex");
    try {
      const profiles = await apiGet("/api/v1/profiles");
      if (profSel && Array.isArray(profiles)) {
        profSel.textContent = "";
        const keepOpt = document.createElement("option");
        keepOpt.value = "";
        keepOpt.textContent = "Giữ nguyên hồ sơ hiện tại";
        profSel.appendChild(keepOpt);
        for (const p of profiles) {
          const o = document.createElement("option");
          o.value = String(p.id);
          o.textContent = `${p.ten_cau_hinh}${p.is_system ? " [Mẫu]" : ""}`;
          profSel.appendChild(o);
        }
      }
    } catch {
      // Bo qua neu khong tai duoc profiles
    }
  });

  closeBtn?.addEventListener("click", closeModal);
  cancelBtn?.addEventListener("click", closeModal);
  modal.addEventListener("click", (e) => {
    if (e.target === modal) closeModal();
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const doc = viewerState.currentDoc;
    if (!doc) return;
    const submitBtn = document.getElementById("btn-submit-resummarize");
    submitBtn.disabled = true;
    errBox?.classList.add("hidden");

    const payload = {
      cau_hinh_id: profSel?.value ? Number(profSel.value) : null,
      che_do_tom_tat: modeSel.value,
      nha_cung_cap_llm: modeSel.value === "TEXTRANK_OFFLINE" ? "none" : provSel.value,
      che_do_nhung_anh: document.getElementById("resum-embed-select").value,
    };

    try {
      await apiPost(`/api/v1/scans/${doc.phien_quet_id}/resummarize`, payload);
      closeModal();
      showViewerBanner(
        `Đang tái tóm tắt phiên #${doc.phien_quet_id} từ dữ liệu sạch... Tự động tải bản mới khi xong.`,
        "info"
      );
      subscribeScanProgress(doc.phien_quet_id, {
        onProgress: (ev) => {
          showViewerBanner(`Đang tái tóm tắt (${ev.percent || 0}%): ${ev.message || ""}`, "info");
        },
        onDone: async (ev) => {
          if (ev.status === "hoan_tat") {
            const newMdId = ev.detail && ev.detail.markdown_id;
            if (newMdId) {
              window.history.replaceState({}, "", `/viewer.html?id=${newMdId}`);
              await loadMarkdownById(Number(newMdId));
              showViewerBanner("Hoàn tất tái tóm tắt! Đã nạp phiên bản Markdown mới.", "success");
            }
          } else {
            showViewerBanner(`Tái tóm tắt kết thúc với trạng thái: ${ev.status}`, "warning");
          }
        },
      });
    } catch (err) {
      if (errBox) {
        errBox.textContent = err.message || "Không thể yêu cầu tái tóm tắt.";
        errBox.classList.remove("hidden");
      }
    } finally {
      submitBtn.disabled = false;
    }
  });
}

async function bootViewer() {
  const user = await initAppShell("viewer");
  if (!user) return;
  wireEditorAndExportControls();
  wireResummarizeModal();
  await populateDocSelectorAndResolveInitialId();
}

bootViewer();
