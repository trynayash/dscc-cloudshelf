/* CloudShelf front end. Plain JavaScript, no libraries. The page also works without it. */
(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const csrf = ($('meta[name="csrf-token"]') || {}).content || "";
  const withToken = (headers = {}) => (csrf ? { "X-CSRF-Token": csrf, ...headers } : headers);

  const sizeText = (n) => {
    const units = ["B", "KB", "MB", "GB"];
    let i = 0;
    while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; }
    return (i ? n.toFixed(1) : Math.round(n)) + " " + units[i];
  };

  // ---- toasts ----------------------------------------------------------------
  const toasts = $("#toasts");
  function dismiss(el, ms) {
    setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 300); }, ms);
  }
  function toast(message, kind = "ok") {
    if (!toasts) return;
    const el = document.createElement("div");
    el.className = "toast toast-" + kind;
    el.setAttribute("role", "status");
    el.textContent = message;
    toasts.appendChild(el);
    dismiss(el, kind === "error" ? 7000 : 4000);
  }
  document.querySelectorAll(".toast").forEach((el) => dismiss(el, el.classList.contains("toast-error") ? 7000 : 4000));

  async function api(path, options = {}) {
    const res = await fetch(path, { ...options, headers: withToken(options.headers) });
    let data = null;
    try { data = await res.json(); } catch (_) { /* not JSON */ }
    if (!res.ok) throw new Error((data && data.message) || res.statusText || "Request failed");
    return data;
  }

  function copyText(text, input) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text);
    input.select();
    document.execCommand("copy");
    return Promise.resolve();
  }

  // ---- Files page ------------------------------------------------------------
  const rows = $("#rows");
  if (rows) {
    const form = $("#filters");
    const q = $("#q");
    const drop = $("#drop");
    const picker = $("#picker");
    const queue = $("#queue");
    const maxBytes = Number(drop.dataset.maxBytes);

    async function refresh() {
      const params = new URLSearchParams(new FormData(form));
      const data = await api("/ui/files?" + params);
      rows.innerHTML = data.rows;
      $("#strip").innerHTML = data.strip;
      $("#count").textContent = data.count + " of " + data.total + " files";
      const shown = new URLSearchParams();
      for (const [k, v] of params) if (v && !(k === "sort" && v === "newest")) shown.set(k, v);
      history.replaceState(null, "", shown.toString() ? "?" + shown : location.pathname);
    }
    const safeRefresh = () => refresh().catch((e) => toast(e.message, "error"));

    let timer;
    q.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(safeRefresh, 200); });
    form.addEventListener("change", safeRefresh);
    form.addEventListener("submit", (e) => { e.preventDefault(); safeRefresh(); });
    document.addEventListener("keydown", (e) => {
      const tag = (e.target.tagName || "").toLowerCase();
      if (e.key === "/" && !["input", "textarea", "select"].includes(tag) && !e.target.isContentEditable) {
        e.preventDefault();
        q.focus();
      }
    });

    // -- uploads --
    function sendFile(file, extra, onProgress) {
      return new Promise((resolve) => {
        const body = new FormData();
        body.append("file", file);
        for (const [k, v] of Object.entries(extra || {})) body.append(k, v);
        const xhr = new XMLHttpRequest();
        xhr.open("POST", "/api/upload");
        if (csrf) xhr.setRequestHeader("X-CSRF-Token", csrf);
        xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress(e.loaded / e.total); };
        xhr.onload = () => {
          let data = {};
          try { data = JSON.parse(xhr.responseText); } catch (_) { /* ignore */ }
          resolve((data.results && data.results[0]) ||
                  { ok: false, message: data.message || "Upload failed (" + xhr.status + ")" });
        };
        xhr.onerror = () => resolve({ ok: false, message: "Network error. Is the server still running?" });
        xhr.send(body);
      });
    }

    async function uploadAll(files, extra) {
      for (const file of files) {
        const li = document.createElement("li");
        li.innerHTML = '<span class="q-name"></span><span class="q-bar"><span></span></span><span class="q-state">Waiting</span>';
        $(".q-name", li).textContent = file.name + "  (" + sizeText(file.size) + ")";
        queue.appendChild(li);
        const bar = $(".q-bar span", li);
        const state = $(".q-state", li);
        const fail = (message) => { li.className = "err"; state.textContent = message; toast(message, "error"); };

        if (file.size > maxBytes) { fail("Too large, the limit is " + sizeText(maxBytes)); continue; }
        state.textContent = "Uploading";
        const result = await sendFile(file, extra, (p) => { bar.style.width = Math.round(p * 100) + "%"; });
        if (result.ok) {
          bar.style.width = "100%";
          li.className = "ok";
          state.textContent = "Stored";
          toast("Uploaded “" + result.file.title + "”.");
          await safeRefresh();
          setTimeout(() => li.remove(), 4000);
        } else {
          fail(result.message);
        }
      }
    }

    $("#choose").addEventListener("click", () => picker.click());
    picker.addEventListener("change", () => { uploadAll([...picker.files]); picker.value = ""; });

    const hasFiles = (e) => e.dataTransfer && [...e.dataTransfer.types].includes("Files");
    ["dragenter", "dragover"].forEach((t) => window.addEventListener(t, (e) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      drop.classList.toggle("over", drop.contains(e.target));
    }));
    window.addEventListener("dragleave", (e) => { if (!e.relatedTarget) drop.classList.remove("over"); });
    window.addEventListener("drop", (e) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      drop.classList.remove("over");
      if (drop.contains(e.target)) uploadAll([...e.dataTransfer.files]);
    });

    const detailed = $("#uploadForm");
    detailed.addEventListener("submit", (e) => {
      const file = $('input[type="file"]', detailed).files[0];
      if (!file) return;
      e.preventDefault();
      const extra = { title: detailed.elements.title.value, note: detailed.elements.note.value };
      uploadAll([file], extra).then(() => detailed.reset());
    });

    // -- row actions --
    const dlgConfirm = $("#dlgConfirm");
    const dlgEdit = $("#dlgEdit");
    const dlgShare = $("#dlgShare");
    const dlgPreview = $("#dlgPreview");
    let current = null;                      // the row an open dialog belongs to

    rows.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-act]");
      if (!btn) return;
      const row = btn.closest(".row");
      current = { id: row.dataset.id, ...row.dataset };
      ({ delete: askDelete, edit: openEdit, share: openShare, preview: openPreview })[btn.dataset.act](current);
    });

    function askDelete(f) {
      $("#confirmText").textContent = "“" + f.title + "” will be removed from storage and the database. This cannot be undone.";
      dlgConfirm.returnValue = "";
      dlgConfirm.showModal();
    }
    dlgConfirm.addEventListener("close", async () => {
      if (dlgConfirm.returnValue !== "ok" || !current) return;
      try {
        await api("/api/files/" + current.id, { method: "DELETE" });
        toast("Deleted “" + current.title + "”.");
        await refresh();
      } catch (err) { toast(err.message, "error"); }
    });

    function openEdit(f) {
      $("#editTitle").value = f.title;
      $("#editNote").value = f.note;
      dlgEdit.returnValue = "";
      dlgEdit.showModal();
    }
    dlgEdit.addEventListener("close", async () => {
      if (dlgEdit.returnValue !== "ok" || !current) return;
      try {
        await api("/api/files/" + current.id, {
          method: "PATCH", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ title: $("#editTitle").value, note: $("#editNote").value }),
        });
        toast("Saved.");
        await refresh();
      } catch (err) { toast(err.message, "error"); }
    });

    function showShare(url, expiresTs) {
      const active = Boolean(url);
      $("#shareNew").hidden = active;
      $("#shareActive").hidden = !active;
      $("#shareCreate").hidden = active;
      $("#shareRevoke").hidden = !active;
      if (active) {
        $("#shareUrl").value = url;
        $("#shareExpiry").textContent = "Expires " + new Date(expiresTs * 1000).toLocaleString() + ".";
      }
    }
    function openShare(f) {
      $("#shareName").textContent = f.title;
      showShare(f.share, Number(f.expires));
      dlgShare.showModal();
    }
    $("#shareCreate").addEventListener("click", async () => {
      try {
        const f = await api("/api/files/" + current.id + "/share", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ hours: Number($("#shareHours").value) }),
        });
        showShare(f.share_url, f.share_expires_ts);
        await refresh();
      } catch (err) { toast(err.message, "error"); }
    });
    $("#shareRevoke").addEventListener("click", async () => {
      try {
        await api("/api/files/" + current.id + "/share", { method: "DELETE" });
        showShare(null);
        toast("Link revoked.");
        await refresh();
      } catch (err) { toast(err.message, "error"); }
    });
    $("#shareCopy").addEventListener("click", () => {
      copyText($("#shareUrl").value, $("#shareUrl")).then(() => toast("Link copied."));
    });
    $("#shareClose").addEventListener("click", () => dlgShare.close());

    async function openPreview(f) {
      const body = $("#previewBody");
      $("#previewHead").textContent = f.title;
      body.replaceChildren();
      const src = "/files/" + f.id + "/preview";
      if (f.preview === "image") {
        const img = document.createElement("img");
        img.src = src; img.alt = f.title;
        body.appendChild(img);
      } else if (f.preview === "pdf") {
        const frame = document.createElement("iframe");
        frame.src = src; frame.title = f.title;
        body.appendChild(frame);
      } else {
        const pre = document.createElement("pre");
        pre.textContent = "Loading…";
        body.appendChild(pre);
        try { pre.textContent = await (await fetch(src)).text(); } catch (_) { pre.textContent = "Could not load the file."; }
      }
      dlgPreview.showModal();
    }
    $("#previewClose").addEventListener("click", () => dlgPreview.close());
    dlgPreview.addEventListener("close", () => $("#previewBody").replaceChildren());

    // close a dialog when its backdrop is clicked
    document.querySelectorAll("dialog").forEach((d) => d.addEventListener("click", (e) => {
      if (e.target === d) d.close();
    }));
  }

  // ---- System page: service check --------------------------------------------
  const runCheck = $("#runCheck");
  if (runCheck) {
    runCheck.addEventListener("click", async () => {
      const out = $("#checkOut");
      runCheck.disabled = true;
      out.textContent = "Running…";
      try {
        const res = await fetch("/api/selftest", { method: "POST", headers: withToken() });
        const data = await res.json();
        const table = document.createElement("table");
        table.className = "checks";
        for (const c of data.checks) {
          const tr = table.insertRow();
          const name = tr.insertCell();
          const mark = document.createElement("span");
          mark.className = c.ok ? "pass" : "fail";
          mark.textContent = c.ok ? "PASS" : "FAIL";
          name.append(mark, c.name + (c.detail ? " (" + c.detail + ")" : ""));
          tr.insertCell().textContent = c.ms + " ms";
        }
        const sum = document.createElement("p");
        sum.className = "check-sum";
        sum.textContent = data.ok ? "All checks passed in " + data.total_ms + " ms." : "A check failed.";
        out.replaceChildren(table, sum);
      } catch (err) {
        out.textContent = "The check could not run: " + err.message;
      } finally {
        runCheck.disabled = false;
      }
    });
  }
})();
