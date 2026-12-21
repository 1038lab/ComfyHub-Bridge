# ComfyHub-Bridge

Lightweight ComfyUI frontend extension for **ComfyHub** that enables one-click **"Edit in ComfyUI"** — automatically loading the selected workflow directly onto the ComfyUI canvas when opened from ComfyHub.

## Install

Run inside your target ComfyUI machine's `custom_nodes` directory (e.g., Local PC or remote worker like Shuttle):

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/1038lab/ComfyHub-Bridge.git
```

Then restart ComfyUI.

## How It Works
- ComfyHub syncs the selected workflow to `ComfyUI/user/default/workflows/ComfyHub/` and opens `http://<worker>:8188/?comfyhub_wf=<slug>&comfyhub_file=<filename>`.
- `web/comfyhub_loader.js` fetches that workflow from `/userdata/` and calls `app.loadGraphData(...)` to open it on the canvas immediately, then cleans the URL query parameters so page refreshes won't overwrite your edits.
- Zero Python dependencies; no custom nodes added to your node menu.
