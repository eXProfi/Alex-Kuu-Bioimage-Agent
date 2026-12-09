"""Generate a local Z-Image-Turbo reference through ComfyUI on IPv4 loopback."""

from __future__ import annotations

import argparse
import http.client
import json
from pathlib import Path
import time
from urllib.parse import urlencode


def reference_workflow(args: argparse.Namespace) -> dict:
    return {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {"unet_name": args.unet, "weight_dtype": "default"},
        },
        "2": {
            "class_type": "CLIPLoader",
            "inputs": {"clip_name": args.text_encoder, "type": "lumina2", "device": "default"},
        },
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": args.vae}},
        "4": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": args.prompt, "clip": ["2", 0]},
        },
        "5": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["4", 0]}},
        "6": {
            "class_type": "EmptySD3LatentImage",
            "inputs": {"width": args.width, "height": args.height, "batch_size": 1},
        },
        "7": {
            "class_type": "ModelSamplingAuraFlow",
            "inputs": {"model": ["1", 0], "shift": 3},
        },
        "8": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["7", 0],
                "positive": ["4", 0],
                "negative": ["5", 0],
                "latent_image": ["6", 0],
                "seed": args.seed,
                "steps": 9,
                "cfg": 1,
                "sampler_name": "euler",
                "scheduler": "simple",
                "denoise": 1,
            },
        },
        "9": {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["3", 0]}},
        "10": {"class_type": "PreviewImage", "inputs": {"images": ["9", 0]}},
    }


def request(port: int, path: str, payload: dict | None = None, *, image: bool = False):
    # A direct loopback connection ignores system proxies and never follows redirects.
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        if payload is None:
            connection.request("GET", path)
        else:
            connection.request(
                "POST", path, json.dumps(payload), {"Content-Type": "application/json"},
            )
        response = connection.getresponse()
        if response.status != 200:
            detail = response.read(4096).decode("utf-8", errors="replace")
            raise RuntimeError(f"ComfyUI {path.split('?')[0]} returned {response.status}. {detail}")
        limit = 32 * 1024 * 1024 if image else 2 * 1024 * 1024
        data = response.read(limit + 1)
        if len(data) > limit:
            raise RuntimeError("ComfyUI response exceeded the expected size")
        return data if image else json.loads(data)
    finally:
        connection.close()


def generate(args: argparse.Namespace) -> str:
    result = request(args.port, "/prompt", {"prompt": reference_workflow(args)})
    prompt_id = result["prompt_id"]
    deadline = time.monotonic() + args.timeout
    while time.monotonic() < deadline:
        history = request(args.port, f"/history/{prompt_id}").get(prompt_id)
        if history is None:
            time.sleep(1)
            continue
        if history["status"]["status_str"] != "success":
            errors = [
                details.get("exception_message", event)
                for event, details in history["status"]["messages"]
                if event in {"execution_error", "execution_interrupted"}
            ]
            raise RuntimeError(f"ComfyUI job {prompt_id} failed. {' '.join(errors)}")
        preview = history["outputs"]["10"]["images"][0]
        image = request(args.port, "/view?" + urlencode({
            "filename": preview["filename"],
            "subfolder": preview["subfolder"],
            "type": preview["type"],
        }), image=True)
        if not image.startswith(b"\x89PNG\r\n\x1a\n"):
            raise RuntimeError("ComfyUI preview did not return a PNG")
        with args.output.open("xb") as destination:
            destination.write(image)
        return prompt_id
    raise RuntimeError(f"Timed out waiting for ComfyUI job {prompt_id}. Check its local queue")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompt", required=True, help="Visual brief for the local model")
    parser.add_argument("--output", type=Path, required=True, help="New PNG path")
    parser.add_argument("--port", type=int, default=8188, help="Port on 127.0.0.1")
    parser.add_argument("--unet", default="z_image_turbo_int8_convrot_bf16emixed.safetensors")
    parser.add_argument("--text-encoder", default="qwen3-4b_int8_convrot_fp16emixed.safetensors")
    parser.add_argument("--vae", default="ae.safetensors")
    parser.add_argument("--width", type=int, default=768)
    parser.add_argument("--height", type=int, default=768)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--timeout", type=int, default=600, help="Seconds to wait for the job")
    args = parser.parse_args()
    if not args.prompt.strip():
        parser.error("the prompt must contain a visual brief")
    if not 1 <= args.port <= 65535 or args.timeout < 1 or not 0 <= args.seed < 2**64:
        parser.error("use a valid port, a positive timeout and an unsigned 64-bit seed")
    if any(size < 256 or size > 1536 or size % 16 for size in (args.width, args.height)):
        parser.error("width and height must be multiples of 16 between 256 and 1536")
    if args.output.suffix.lower() != ".png" or not args.output.parent.is_dir():
        parser.error("use a PNG path in an existing directory")
    if args.output.exists():
        parser.error(f"the output already exists at {args.output}")
    try:
        prompt_id = generate(args)
    except (OSError, http.client.HTTPException, RuntimeError, ValueError, KeyError, IndexError) as error:
        parser.exit(1, f"Local reference generation failed. {error}\n")
    print(f"Saved {args.output.resolve()} (ComfyUI job {prompt_id})")


if __name__ == "__main__":
    main()
