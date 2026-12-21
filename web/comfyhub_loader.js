import { app } from "../../scripts/app.js";

let lastLoadedSlug = "";

function showToast(message, isError = false) {
  const el = document.createElement("div");
  el.textContent = message;
  Object.assign(el.style, {
    position: "fixed",
    bottom: "20px",
    right: "20px",
    zIndex: "99999",
    padding: "10px 14px",
    borderRadius: "10px",
    fontSize: "12px",
    fontWeight: "600",
    color: "#f4f4f5",
    background: isError ? "rgba(159, 18, 57, 0.94)" : "rgba(24, 24, 27, 0.94)",
    border: isError ? "1px solid rgba(251, 113, 133, 0.45)" : "1px solid rgba(255, 255, 255, 0.16)",
    boxShadow: "0 10px 30px rgba(0,0,0,0.45)",
    backdropFilter: "blur(8px)",
  });
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 3200);
}

async function saveCurrentToComfyHub() {
  const defaultName = lastLoadedSlug || `workflow_${Date.now()}`;
  const name = window.prompt("Save workflow to ComfyHub (name):", defaultName)?.trim();
  if (!name) return;

  try {
    const promptResult = await app.graphToPrompt();
    const res = await fetch("/comfyhub/save-workflow", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        slug: name,
        title: name.replace(/[-_]+/g, " "),
        apiWorkflow: promptResult?.output || null,
        uiWorkflow: promptResult?.workflow || app.graph?.serialize?.() || null,
      }),
    });
    const data = await res.json();
    if (!res.ok || !data?.ok) {
      throw new Error(data?.error || `HTTP ${res.status}`);
    }
    lastLoadedSlug = data.slug;
    showToast(`Saved to ComfyHub: ${data.slug}`);
  } catch (err) {
    showToast(`Save to ComfyHub failed: ${err?.message || err}`, true);
  }
}

function mountSaveButton() {
  if (document.getElementById("comfyhub-save-btn")) return;
  const btn = document.createElement("button");
  btn.id = "comfyhub-save-btn";
  btn.type = "button";
  btn.textContent = "Save to ComfyHub";
  btn.title = "Export both exact API workflow & editable canvas to workflows/ComfyHub/";
  Object.assign(btn.style, {
    padding: "4px 10px",
    borderRadius: "6px",
    fontSize: "12px",
    fontWeight: "600",
    cursor: "pointer",
    color: "#e4e4e7",
    background: "#27272a",
    border: "1px solid rgba(255,255,255,0.14)",
    marginLeft: "6px",
  });
  btn.addEventListener("mouseenter", () => {
    btn.style.background = "#3f3f46";
    btn.style.color = "#ffffff";
  });
  btn.addEventListener("mouseleave", () => {
    btn.style.background = "#27272a";
    btn.style.color = "#e4e4e7";
  });
  btn.addEventListener("click", () => void saveCurrentToComfyHub());

  const group = app.menu?.settingsGroup?.element;
  if (group && group.parentElement) {
    group.parentElement.insertBefore(btn, group);
    return;
  }

  Object.assign(btn.style, {
    position: "fixed",
    bottom: "14px",
    left: "14px",
    zIndex: "9999",
    marginLeft: "0",
    boxShadow: "0 4px 16px rgba(0,0,0,0.4)",
  });
  document.body.appendChild(btn);
}

app.registerExtension({
  name: "ComfyHub.WorkflowBridge",
  async setup() {
    mountSaveButton();

    const params = new URLSearchParams(window.location.search);
    const slug = params.get("comfyhub_wf");
    if (!slug) return;
    lastLoadedSlug = slug;

    const preferredFile = params.get("comfyhub_file") || `${slug}.json`;
    const candidates = Array.from(new Set([preferredFile, `${slug}.ui.json`, `${slug}.json`]));

    for (const filename of candidates) {
      try {
        const encoded = encodeURIComponent(`workflows/ComfyHub/${filename}`);
        const res = await fetch(`/userdata/${encoded}`, { cache: "no-store" });
        if (!res.ok) continue;
        const graphData = await res.json();
        if (!graphData || typeof graphData !== "object") continue;

        await app.loadGraphData(graphData, true, true, `ComfyHub/${filename}`);

        params.delete("comfyhub_wf");
        params.delete("comfyhub_file");
        const nextQs = params.toString();
        const cleanUrl = `${window.location.pathname}${nextQs ? `?${nextQs}` : ""}${window.location.hash}`;
        window.history.replaceState({}, "", cleanUrl);
        return;
      } catch (err) {
        console.warn("[ComfyHub-Bridge] Failed to load", filename, err);
      }
    }
  },
});
