"""ComfyUI API workflow builders for supported image architectures."""
from __future__ import annotations

from typing import Any


def build_flux2_klein_workflow(
    *,
    unet_name: str,
    clip_name: str,
    vae_name: str,
    prompt: str,
    negative_prompt: str = "",
    width: int = 1024,
    height: int = 1024,
    steps: int = 4,
    seed: int = 0,
    lora_name: str | None = None,
    lora_strength: float = 0.75,
) -> dict[str, dict[str, Any]]:
    """Build the API-format graph matching the FLUX.2 Klein GGUF UI workflow.

    LoRAs are deliberately opt-in. With no LoRA selected, the sampler consumes
    the base GGUF model directly.
    """
    workflow: dict[str, dict[str, Any]] = {
        "1": {
            "class_type": "UnetLoaderGGUF",
            "inputs": {"unet_name": unet_name},
        },
        "2": {
            "class_type": "CLIPLoaderGGUF",
            "inputs": {"clip_name": clip_name, "type": "flux2"},
        },
        "3": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": vae_name},
        },
        "4": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": prompt, "clip": ["2", 0]},
        },
        "5": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": negative_prompt, "clip": ["2", 0]},
        },
        "6": {
            "class_type": "EmptyFlux2LatentImage",
            "inputs": {"width": width, "height": height, "batch_size": 1},
        },
    }

    model_output: list[str | int] = ["1", 0]
    sampler_id = "7"
    decode_id = "8"
    save_id = "9"

    if lora_name:
        workflow["7"] = {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {
                "model": ["1", 0],
                "lora_name": lora_name,
                "strength_model": lora_strength,
            },
        }
        model_output = ["7", 0]
        sampler_id, decode_id, save_id = "8", "9", "10"

    workflow[sampler_id] = {
        "class_type": "KSampler",
        "inputs": {
            "seed": seed,
            "steps": steps,
            "cfg": 1.0,
            "sampler_name": "euler",
            "scheduler": "simple",
            "denoise": 1.0,
            "model": model_output,
            "positive": ["4", 0],
            "negative": ["5", 0],
            "latent_image": ["6", 0],
        },
    }
    workflow[decode_id] = {
        "class_type": "VAEDecode",
        "inputs": {"samples": [sampler_id, 0], "vae": ["3", 0]},
    }
    workflow[save_id] = {
        "class_type": "PreviewImage",
        "inputs": {"filename_prefix": "AERIS/Flux2Klein", "images": [decode_id, 0]},
    }
    return workflow



def build_flux2_klein_img2img_workflow(
    *,
    unet_name: str,
    clip_name: str,
    vae_name: str,
    prompt: str,
    image_name: str,
    width: int,
    height: int,
    steps: int,
    seed: int,
    denoise: float,
    lora_name: str | None = None,
    lora_strength: float = 0.75,
) -> dict[str, dict[str, Any]]:
    """Build FLUX.2 Klein image-to-image using ComfyUI's native image/latent nodes."""
    workflow: dict[str, dict[str, Any]] = {
        "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": unet_name}},
        "2": {"class_type": "CLIPLoaderGGUF", "inputs": {"clip_name": clip_name, "type": "flux2"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": vae_name}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["2", 0]}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": "", "clip": ["2", 0]}},
        "6": {"class_type": "LoadImage", "inputs": {"image": image_name}},
        "7": {
            "class_type": "ImageScale",
            "inputs": {"upscale_method": "lanczos", "width": width, "height": height, "crop": "center", "image": ["6", 0]},
        },
        "8": {"class_type": "VAEEncode", "inputs": {"pixels": ["7", 0], "vae": ["3", 0]}},
    }
    model_output: list[str | int] = ["1", 0]
    sampler_id, decode_id, save_id = "9", "10", "11"
    if lora_name:
        workflow["9"] = {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {"model": ["1", 0], "lora_name": lora_name, "strength_model": lora_strength},
        }
        model_output = ["9", 0]
        sampler_id, decode_id, save_id = "10", "11", "12"
    workflow[sampler_id] = {
        "class_type": "KSampler",
        "inputs": {
            "seed": seed, "steps": steps, "cfg": 1.0,
            "sampler_name": "euler", "scheduler": "simple", "denoise": denoise,
            "model": model_output, "positive": ["4", 0], "negative": ["5", 0],
            "latent_image": ["8", 0],
        },
    }
    workflow[decode_id] = {"class_type": "VAEDecode", "inputs": {"samples": [sampler_id, 0], "vae": ["3", 0]}}
    workflow[save_id] = {
        "class_type": "PreviewImage",
        "inputs": {"filename_prefix": "AERIS/AIEdit", "images": [decode_id, 0]},
    }
    return workflow
