import gc
import json
import os
import re
from aiohttp import web

WEB_DIRECTORY = "./web"
NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}
__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]

BRIDGE_VERSION = "1.1.0"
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


def _sanitize_slug(raw: str) -> str:
    cleaned = re.sub(r"\.(ui\.)?json$", "", str(raw or ""), flags=re.IGNORECASE)
    cleaned = re.sub(r"[^a-zA-Z0-9._\-\u4e00-\u9fff ]+", "", cleaned).strip()
    if not cleaned or ".." in cleaned or "/" in cleaned or "\\" in cleaned:
        return ""
    return cleaned


def _get_gpu_stats():
    gpu_name = None
    vram_total = None
    vram_free = None
    try:
        import torch

        if torch.cuda.is_available():
            idx = torch.cuda.current_device()
            gpu_name = torch.cuda.get_device_name(idx)
            free_b, total_b = torch.cuda.mem_get_info(idx)
            vram_free = int(free_b)
            vram_total = int(total_b)
    except Exception:
        pass
    return gpu_name, vram_total, vram_free


def _get_comfyhub_workflows_dir() -> str:
    import folder_paths

    user_dir = folder_paths.get_user_directory()
    target = os.path.join(user_dir, "default", "workflows", "ComfyHub")
    os.makedirs(target, exist_ok=True)
    return target


def _register_routes():
    try:
        import comfy.model_management as model_management
        import folder_paths
        from server import PromptServer
    except Exception:
        return

    routes = PromptServer.instance.routes

    @routes.get("/comfyhub/health")
    async def comfyhub_health(_request):
        gpu_name, vram_total, vram_free = _get_gpu_stats()
        vram_used = (vram_total - vram_free) if (vram_total is not None and vram_free is not None) else None
        return web.json_response(
            {
                "ok": True,
                "bridgeVersion": BRIDGE_VERSION,
                "gpuName": gpu_name,
                "vramTotal": vram_total,
                "vramFree": vram_free,
                "vramUsed": vram_used,
                "capabilities": ["canvas-loader", "save-workflow", "free-all", "models"],
            }
        )

    @routes.post("/comfyhub/free-all")
    async def comfyhub_free_all(_request):
        try:
            model_management.unload_all_models()
            model_management.soft_empty_cache()
        except Exception:
            pass
        gc.collect()
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
                torch.cuda.ipc_collect()
        except Exception:
            pass
        _, vram_total, vram_free = _get_gpu_stats()
        return web.json_response({"ok": True, "vramTotal": vram_total, "vramFree": vram_free})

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

        # If uiWorkflow has native subgraphs, save it as primary .json so ComfyHub renders the Subgraph UI;
        # otherwise save exact apiWorkflow as .json (100% reliable execution) + uiWorkflow as .ui.json (canvas editing).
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
