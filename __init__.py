import asyncio
import gc
import json
import os
import re
from aiohttp import web

WEB_DIRECTORY = "./web"
NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}
__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]

BRIDGE_VERSION = "1.2.1"
MODEL_FOLDERS = [
    "checkpoints",
    "diffusion_models",
    "unet",
    "loras",
    "vae",
    "clip",
    "text_encoders",
    "controlnet",
    "upscale_models",
]

_nvml_state = {"tried": False, "handle": None}
_unload_lock = None


def _get_lock():
    global _unload_lock
    if _unload_lock is None:
        _unload_lock = asyncio.Lock()
    return _unload_lock


def _sanitize_slug(raw: str) -> str:
    cleaned = re.sub(r"\.(ui\.)?json$", "", str(raw or ""), flags=re.IGNORECASE)
    cleaned = re.sub(r"[^a-zA-Z0-9._\-\u4e00-\u9fff ]+", "", cleaned).strip()
    if not cleaned or ".." in cleaned or "/" in cleaned or "\\" in cleaned:
        return ""
    return cleaned


def _is_executing() -> bool:
    try:
        from server import PromptServer

        return bool(PromptServer.instance.prompt_queue.currently_running)
    except Exception:
        return False


def _get_nvml_handle():
    if _nvml_state["tried"]:
        return _nvml_state["handle"]
    _nvml_state["tried"] = True
    try:
        import pynvml
        import torch

        pynvml.nvmlInit()
        idx = torch.cuda.current_device() if torch.cuda.is_available() else 0
        _nvml_state["handle"] = pynvml.nvmlDeviceGetHandleByIndex(idx)
    except Exception:
        _nvml_state["handle"] = None
    return _nvml_state["handle"]


def _get_hardware_metrics():
    gpu_name = None
    vram_total = None
    vram_free = None
    torch_allocated = None
    torch_reserved = None
    gpu_util = None
    gpu_temp = None

    try:
        import torch

        if torch.cuda.is_available():
            idx = torch.cuda.current_device()
            gpu_name = torch.cuda.get_device_name(idx)
            free_b, total_b = torch.cuda.mem_get_info(idx)
            vram_free = int(free_b)
            vram_total = int(total_b)
            torch_allocated = int(torch.cuda.memory_allocated(idx))
            torch_reserved = int(torch.cuda.memory_reserved(idx))
    except Exception:
        pass

    handle = _get_nvml_handle()
    if handle is not None:
        try:
            import pynvml

            util = pynvml.nvmlDeviceGetUtilizationRates(handle)
            gpu_util = int(util.gpu)
            gpu_temp = int(pynvml.nvmlDeviceGetTemperature(handle, pynvml.NVML_TEMPERATURE_GPU))
        except Exception:
            pass

    ram_total = None
    ram_used = None
    ram_free = None
    process_ram = None
    cpu_percent = None
    try:
        import psutil

        vm = psutil.virtual_memory()
        ram_total = int(vm.total)
        ram_used = int(vm.used)
        ram_free = int(vm.available)
        process_ram = int(psutil.Process(os.getpid()).memory_info().rss)
        cpu_percent = round(float(psutil.cpu_percent(interval=None)), 1)
    except Exception:
        pass

    vram_used = (vram_total - vram_free) if (vram_total is not None and vram_free is not None) else None
    return {
        "gpuName": gpu_name,
        "vramTotal": vram_total,
        "vramFree": vram_free,
        "vramUsed": vram_used,
        "torchAllocated": torch_allocated,
        "torchReserved": torch_reserved,
        "gpuUtil": gpu_util,
        "gpuTemp": gpu_temp,
        "ramTotal": ram_total,
        "ramUsed": ram_used,
        "ramFree": ram_free,
        "processRam": process_ram,
        "cpuPercent": cpu_percent,
    }


def _get_loaded_models():
    items = []
    try:
        import comfy.model_management as mm

        for idx, lm in enumerate(list(getattr(mm, "current_loaded_models", []))):
            patcher = getattr(lm, "model", None)
            model_obj = getattr(patcher, "model", None) if patcher else None
            if model_obj is None:
                continue
            name = model_obj.__class__.__name__
            size_b = int(patcher.model_size()) if hasattr(patcher, "model_size") else 0
            loaded_b = int(patcher.loaded_size()) if hasattr(patcher, "loaded_size") else 0
            items.append({"index": idx, "name": name, "sizeBytes": size_b, "loadedBytes": loaded_b})
    except Exception:
        pass
    return items


def _do_deep_cleanup():
    # Schedule model unload on ComfyUI's own prompt_worker thread to avoid
    # cross-thread CUDA / comfy_kitchen quantized tensor access violations on Windows.
    scheduled_via_queue = False
    try:
        from server import PromptServer

        q = getattr(PromptServer.instance, "prompt_queue", None)
        if q is not None and hasattr(q, "set_flag"):
            q.set_flag("unload_models", True)
            q.set_flag("free_memory", True)
            scheduled_via_queue = True
    except Exception:
        pass

    if not scheduled_via_queue:
        try:
            import comfy.model_management as mm

            mm.unload_all_models()
            if hasattr(mm, "soft_empty_cache"):
                mm.soft_empty_cache()
        except Exception:
            pass

    gc.collect()


def _get_comfyhub_workflows_dir() -> str:
    import folder_paths

    user_dir = folder_paths.get_user_directory()
    target = os.path.join(user_dir, "default", "workflows", "ComfyHub")
    os.makedirs(target, exist_ok=True)
    return target


def _register_routes():
    try:
        import folder_paths
        from server import PromptServer
    except Exception:
        return

    routes = PromptServer.instance.routes

    @routes.get("/comfyhub/health")
    async def comfyhub_health(_request):
        metrics = _get_hardware_metrics()
        loaded_models = _get_loaded_models()
        return web.json_response(
            {
                "ok": True,
                "bridgeVersion": BRIDGE_VERSION,
                "executing": _is_executing(),
                **metrics,
                "loadedModelsCount": len(loaded_models),
                "loadedModels": loaded_models,
                "capabilities": ["canvas-loader", "save-workflow", "free-all", "models", "telemetry"],
            }
        )

    @routes.post("/comfyhub/free-all")
    async def comfyhub_free_all(request):
        force = request.rel_url.query.get("force") == "1"
        if _is_executing() and not force:
            return web.json_response({"ok": False, "error": "cannot_unload_during_execution"}, status=409)
        async with _get_lock():
            await asyncio.get_running_loop().run_in_executor(None, _do_deep_cleanup)
        metrics = _get_hardware_metrics()
        return web.json_response(
            {
                "ok": True,
                "vramTotal": metrics["vramTotal"],
                "vramFree": metrics["vramFree"],
                "ramTotal": metrics["ramTotal"],
                "ramFree": metrics["ramFree"],
            }
        )

    @routes.get("/comfyhub/models")
    async def comfyhub_models(_request):
        result = {}
        for folder in MODEL_FOLDERS:
            try:
                files = folder_paths.get_filename_list(folder)
                if files:
                    result[folder] = list(files)
            except Exception:
                continue
        return web.json_response({"ok": True, "models": result})

    @routes.post("/comfyhub/save-workflow")
    async def comfyhub_save_workflow(request):
        try:
            body = await request.json()
        except Exception:
            return web.json_response({"ok": False, "error": "invalid_json"}, status=400)

        slug = _sanitize_slug(body.get("slug", ""))
        if not slug:
            return web.json_response({"ok": False, "error": "invalid_slug"}, status=400)

        api_wf = body.get("apiWorkflow")
        ui_wf = body.get("uiWorkflow")
        if not isinstance(api_wf, dict) and not isinstance(ui_wf, dict):
            return web.json_response({"ok": False, "error": "missing_workflow"}, status=400)

        wf_dir = _get_comfyhub_workflows_dir()
        saved_files = []

        has_subgraph = (
            isinstance(ui_wf, dict)
            and isinstance(ui_wf.get("definitions", {}).get("subgraphs"), list)
            and len(ui_wf["definitions"]["subgraphs"]) > 0
        )

        primary_wf = ui_wf if has_subgraph else (api_wf if isinstance(api_wf, dict) else ui_wf)
        primary_name = f"{slug}.json"
        with open(os.path.join(wf_dir, primary_name), "w", encoding="utf-8") as f:
            json.dump(primary_wf, f, ensure_ascii=False, indent=2)
        saved_files.append(primary_name)

        if isinstance(ui_wf, dict):
            ui_name = f"{slug}.ui.json"
            with open(os.path.join(wf_dir, ui_name), "w", encoding="utf-8") as f:
                json.dump(ui_wf, f, ensure_ascii=False, indent=2)
            saved_files.append(ui_name)

        meta_path = os.path.join(wf_dir, f"{slug}.meta.json")
        if not os.path.exists(meta_path):
            meta_obj = {
                "title": body.get("title") or slug.replace("-", " ").replace("_", " "),
                "description": "",
                "category": "image",
                "tags": [],
            }
            with open(meta_path, "w", encoding="utf-8") as f:
                json.dump(meta_obj, f, ensure_ascii=False, indent=2)
            saved_files.append(f"{slug}.meta.json")

        return web.json_response({"ok": True, "slug": slug, "savedFiles": saved_files})


_register_routes()
