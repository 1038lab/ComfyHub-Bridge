# ComfyHub-Bridge

Lightweight companion extension for **ComfyHub** (zero extra Python dependencies, no extra clutter in your node menu).

Install it on any ComfyUI machine (local PC or remote LAN/cloud worker such as Shuttle) to unlock direct canvas editing, one-click publishing back to ComfyHub, deep VRAM cleanup, and fast model inspection.

## Features

1. **One-Click Canvas Loader (`?comfyhub_wf=<slug>`)**
   - Clicking **"Edit in ComfyUI"** in ComfyHub opens the target machine's WebUI and automatically loads the selected workflow directly onto the canvas.
   - Automatically clears URL query parameters after loading so refreshing the browser won't overwrite unsaved edits.

2. **"Save to ComfyHub" Toolbar Button (`POST /comfyhub/save-workflow`)**
   - Adds a **Save to ComfyHub** button inside ComfyUI WebUI.
   - Uses ComfyUI's native `app.graphToPrompt()` to save **both** the exact executable API workflow (`.json`) and the editable canvas graph (`.ui.json`) into `ComfyUI/user/default/workflows/ComfyHub/` (or saves Subgraph UI workflows directly).

3. **Safe Deep VRAM & Cache Cleanup (`POST /comfyhub/free-all`)**
   - Protected by execution guard (`409` if actively generating) and non-blocking `asyncio.Lock` + `run_in_executor`.
   - Unloads all loaded models (`model_management.unload_all_models()`), empties ComfyUI soft cache, runs Python `gc.collect()`, and calls `torch.cuda.empty_cache()` + `ipc_collect()` to prevent OOM when switching between heavy workflows.
   - ComfyHub automatically uses `/comfyhub/free-all` when available and falls back to native `/free` on machines without the bridge.

4. **Fast Model Inventory (`GET /comfyhub/models`)**
   - Reads `folder_paths` directly to return installed `checkpoints`, `diffusion_models`, `unet`, `loras`, `vae`, `clip`, `text_encoders`, `controlnet`, and `upscale_models` without pulling the full `/object_info` payload.

5. **Real-Time Hardware & Model Telemetry (`GET /comfyhub/health`)**
   - Zero DLLs or extra pip installs required (uses ComfyUI's built-in `psutil`, `torch`, and optional `pynvml`).
   - Returns bridge version, `executing` busy flag, GPU name/utilization/temperature, VRAM (`vramTotal`, `vramFree`, `vramUsed`), system RAM (`ramTotal`, `ramUsed`, `ramFree`, `processRam`), CPU %, and currently loaded models in VRAM.

## Install

Run inside your target ComfyUI machine's `custom_nodes` directory:

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/1038lab/ComfyHub-Bridge.git
```

Then restart ComfyUI.

## Update

```bash
cd ComfyUI/custom_nodes/ComfyHub-Bridge
git pull
```

Then restart ComfyUI.

## API Endpoints

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/comfyhub/health` | Bridge version, GPU name, real-time VRAM & capabilities |
| `POST` | `/comfyhub/free-all` | Unload all models + deep CUDA/Python memory cleanup |
| `GET` | `/comfyhub/models` | Fast installed model inventory via `folder_paths` |
| `POST` | `/comfyhub/save-workflow` | Save exact API + editable UI workflow into `workflows/ComfyHub/` |

## License

GPL-3.0
