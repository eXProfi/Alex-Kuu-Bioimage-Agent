# Offline setup and tools

Run asset operations with files, installed applications and model weights on the machine. Open the containing project in an agent that loads this skill and invoke it: `$svg-3d-design` in Codex (`.agents/skills`), `/svg-3d-design` in Claude Code (`.claude/skills` pointer). On an air-gapped machine, use a local-model agent to run the skill. The commands below also work directly from a terminal.

## Generate a reference

A supplied reference file is enough to begin. For a new reference, use a local ComfyUI workflow already available on the machine or the bundled Z-Image-Turbo helper. The helper uses ComfyUI core nodes and submits only to `127.0.0.1`. It needs Python 3.10+ and the following files in the corresponding ComfyUI model folders.

| Folder under `ComfyUI/models` | Default file |
|---|---|
| `diffusion_models` | `z_image_turbo_int8_convrot_bf16emixed.safetensors` |
| `text_encoders` | `qwen3-4b_int8_convrot_fp16emixed.safetensors` |
| `vae` | `ae.safetensors` |

The filenames are configurable through `--unet`, `--text-encoder` and `--vae`. Use compatible Z-Image-Turbo weights, a Qwen3 4B text encoder and the matching VAE. Select models supported by the installed ComfyUI build and hardware.

Start the portable ComfyUI installation from its directory. This launch uses only core local nodes and binds to IPv4 loopback.

```powershell
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
.\python_embeded\python.exe -s .\ComfyUI\main.py --listen 127.0.0.1 --port 8188 --disable-all-custom-nodes --disable-api-nodes --disable-auto-launch --disable-metadata
```

From the skill directory, pass a concise visual brief and a new destination path.

```powershell
python scripts/generate_reference.py --prompt "Teal ceramic desk lamp, clear silhouette, three-quarter view, broad smooth gradients" --output reference.png --seed 42
```

Specify `--port` for a different local port and `--width` and `--height` for the required framing. The result is a raster reference. Use the construction guides to make the requested editable asset. Generate a separate preview from that asset and compare the two at matching scale.

## Export and verify

- **SVG and icons.** Use a local SVG editor, renderer or browser. Keep artwork self-contained by using local or embedded resources. Render the actual delivered SVG at target dimensions. Use [the budget check](../scripts/check_svg_budget.py) and [alpha review](../scripts/review_alpha.py) with Python and Pillow. Inspect the resulting PNG at intended size and test a representative edit in the source.
- **Visual 3D.** Use installed Blender. Save the editable `.blend`, render the main view and inspect a second angle. Package linked textures that the user needs, and reopen the requested export in a compatible local tool to verify the result.
- **Functional CAD.** Use installed CadQuery or the user's local CAD environment. Apply the dimension, geometry, export and fabrication checks in [physical design](physical-design.md). Preserve the parametric source alongside required STEP and STL exports.

## Source

Adapted from the OpenAI **SVG & 3D Design** plugin, release `0.1.2`, ID `Plugin_13c5903473e081919917a1070fad1dd1`. The five source guides, original validation scripts and original budget tests are included. This edition uses local ComfyUI for new references.
