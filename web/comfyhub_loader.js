import { app } from "../../scripts/app.js";

app.registerExtension({
  name: "ComfyHub.WorkflowBridge",
  async setup() {
    const params = new URLSearchParams(window.location.search);
    const slug = params.get("comfyhub_wf");
    if (!slug) return;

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
