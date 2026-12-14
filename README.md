# color-my-idea

Turn a kid's idea, or a photo, into a printable coloring page, using an open
model on your own computer. No per-page cost, and your ideas and photos never
leave the machine.

> **Status:** early proof of concept, built for one family's Windows laptop.

## How it works

1. Describe a page ("a bunny riding a unicorn over a rainbow"), or add a photo
   and, if you like, a change ("add a wizard hat").
2. Pick an age, which sets how simple or detailed the drawing is. Switch on
   **Silly background** for surprises.
3. Get three versions, about 10 seconds each on an RTX 4060 laptop (8 GB),
   or 24 from a photo.
4. Print your favorite as a clean black-and-white Letter PDF.
5. Pick any page, new or old, to see it bigger, print it, or download it as a
   full-size PNG or a scalable SVG. Use **Select pages** to delete old ones.

The drawing runs through [ComfyUI](https://github.com/comfyanonymous/ComfyUI)
with either FLUX.3 klein (the default) or FLUX.2 klein 4B. If both are
installed, the page lets you choose.
The app then removes grays and specks, enlarges the drawing to fill the page,
and turns the page sideways when that fits better.

## Setup

You need Windows, an NVIDIA graphics card with about 8 GB of memory, and
roughly 30 GB of disk space.

1. Unpack the [ComfyUI Windows portable build](https://github.com/comfyanonymous/ComfyUI/releases)
   for NVIDIA.
2. Download the files for one or both models into its `ComfyUI\models` folder:

   | Model | File | Folder |
   |---|---|---|
   | Both | [`flux2-vae.safetensors`](https://huggingface.co/Comfy-Org/Flux-2-Klein-4B/tree/main/split_files/vae) | `vae` |
   | FLUX.3 | [`flux3-image-klein-int8-convrot.safetensors`](https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy/tree/main/diffusion_models) | `diffusion_models` |
   | FLUX.3 | [`qwen3vl_4b_int8_convrot.safetensors`](https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy/tree/main/text_encoders) | `text_encoders` |
   | FLUX.2 | [`flux-2-klein-4b-fp8.safetensors`](https://huggingface.co/black-forest-labs/FLUX.2-klein-4b-fp8) | `diffusion_models` |
   | FLUX.2 | [`qwen_3_4b.safetensors`](https://huggingface.co/Comfy-Org/Flux-2-Klein-4B/tree/main/split_files/text_encoders) | `text_encoders` |

   FLUX.3 klein needs a Hugging Face account and has its own license, which you
   accept on its page. FLUX.2 klein 4B is Apache 2.0.

3. If ComfyUI isn't in `D:\AI\ComfyUI\ComfyUI_windows_portable`, set the
   `COMFYUI_DIR` environment variable to its folder.
4. Double-click `start.bat`. It starts ComfyUI and opens the app at
   <http://127.0.0.1:8200>. Close its window when you're done.

### Use it from a phone

Run `start-wifi.bat` instead, and open the address it shows on a phone that is
on the same Wi-Fi. Anyone on that network can use the app and see every page
it has made, including ones drawn from photos, so only do this at home.

Windows blocks phones until you allow the app once. In PowerShell, opened as
administrator (change the path if your ComfyUI is elsewhere):

```powershell
New-NetFirewallRule -DisplayName "Color My Idea" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8200 -RemoteAddress LocalSubnet -Program "D:\AI\ComfyUI\ComfyUI_windows_portable\python_embeded\python.exe"
```

To undo it: `Remove-NetFirewallRule -DisplayName "Color My Idea"`.

There is nothing else to install: the app uses ComfyUI's bundled Python.

## Choosing a model

Each model drew "a busy farm with a barn, a tractor, a cow, a pig, two chickens
and a farmer waving" nine times. FLUX.3 got the right animals 8 times out of 9,
though a few were drawn oddly. FLUX.2 never did, and gave two cows a second
head. FLUX.2 is about twice as fast.

An earlier test, `poc/compare_models.py`, ruled out Z-Image Turbo with a
coloring book add-on.

## Next

- [x] Compare the candidate models
- [x] Clean up the line art
- [x] Export a print-ready PDF
- [x] Build a simple web page around it
- [x] Turn a photo into a coloring page
- [x] Browse and reprint earlier pages

## Privacy

The app only accepts connections from the computer it runs on, unless you start
it with `start-wifi.bat`. Photos are deleted as soon as each page is drawn.
Finished pages are saved in `output/pages`, and deleted ones move to
`output/deleted` until you empty that folder. Git ignores all of `output/`,
along with model files and API keys.
