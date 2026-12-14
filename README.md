# color-my-idea

Turn a kid's idea into a printable coloring page, using an open model on your
own computer. No per-page cost, and nothing you type leaves the machine.

> **Status:** early proof of concept, built for one family's Windows laptop.

## How it works

1. Describe a page ("a bunny riding a unicorn over a rainbow").
2. Pick an age, which sets how simple or detailed the drawing is.
3. Get three versions, about 7 seconds each on an RTX 4060 laptop (8 GB).
4. Print your favorite as a clean black-and-white Letter PDF.

[FLUX.2 klein 4B](https://huggingface.co/black-forest-labs/FLUX.2-klein-4B)
makes the drawing through [ComfyUI](https://github.com/comfyanonymous/ComfyUI).
The app then removes grays and specks, enlarges the drawing to fill the page,
and turns the page sideways when that fits better.

## Setup

You need Windows, an NVIDIA graphics card with about 8 GB of memory, and
roughly 20 GB of disk space.

1. Unpack the [ComfyUI Windows portable build](https://github.com/comfyanonymous/ComfyUI/releases)
   for NVIDIA.
2. Put these files in its `ComfyUI\models` folder:

   | File | Folder |
   |---|---|
   | [`flux-2-klein-4b-fp8.safetensors`](https://huggingface.co/black-forest-labs/FLUX.2-klein-4b-fp8) | `diffusion_models` |
   | [`qwen_3_4b.safetensors`](https://huggingface.co/Comfy-Org/Flux-2-Klein-4B/tree/main/split_files/text_encoders) | `text_encoders` |
   | [`flux2-vae.safetensors`](https://huggingface.co/Comfy-Org/Flux-2-Klein-4B/tree/main/split_files/vae) | `vae` |

3. If ComfyUI isn't in `D:\AI\ComfyUI\ComfyUI_windows_portable`, set the
   `COMFYUI_DIR` environment variable to its folder.
4. Double-click `start.bat`. It starts ComfyUI and opens the app at
   <http://127.0.0.1:8200>. Close its window when you're done.

There is nothing else to install: the app uses ComfyUI's bundled Python.

## Why FLUX.2 klein

`poc/compare_models.py` made the same five pages with FLUX.2 klein and with
Z-Image Turbo plus a coloring book add-on. FLUX was twice as fast and followed
busy scenes better. Z-Image drew two chickens as one chicken with two heads.

## Next

- [x] Compare the candidate models
- [x] Clean up the line art
- [x] Export a print-ready PDF
- [x] Build a simple web page around it
- [ ] Turn an uploaded picture into a coloring page
- [ ] Browse and reprint earlier pages

## Privacy

The app only accepts connections from the computer it runs on. Pages are saved
in `output/`, which git ignores along with uploads, model files and API keys.
