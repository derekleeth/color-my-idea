"""Make the same coloring pages with each candidate model and time them.

Needs ComfyUI running locally. Run it with ComfyUI's bundled Python (for Pillow):

    python compare_models.py               # all five pages
    python compare_models.py trex-truck    # just the named page(s)

Pictures, timings and side-by-side sheets go to ../output/compare (git-ignored).
"""

import io
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SERVER = "http://127.0.0.1:8188"
OUT = Path(__file__).resolve().parent.parent / "output" / "compare"
WIDTH, HEIGHT = 896, 1152  # close to the shape of a Letter page
SEED = 42

PAGES = {
    "trex-truck": "a friendly T-Rex driving a garbage truck",
    "bunny-picnic": "three cute bunnies having a picnic with carrots and cupcakes",
    "unicorn-rainbow": "a happy unicorn with a long flowing mane jumping over a rainbow",
    "fire-engine": "a big fire engine with a ladder parked outside a fire station",
    "farm-scene": "a busy farm with a red barn, a tractor, a cow, a pig, two chickens "
    "and a farmer waving",
}

STYLE = (
    "Black and white children's coloring book page of {idea}. "
    "Thick clean black outlines on a pure white background, simple shapes, "
    "large empty areas to color in, no shading, no gray, no color, no text."
)


def klein(prompt):
    return {
        "model": node("UNETLoader", unet_name="flux-2-klein-4b-fp8.safetensors", weight_dtype="default"),
        "clip": node("CLIPLoader", clip_name="qwen_3_4b.safetensors", type="flux2"),
        "vae": node("VAELoader", vae_name="flux2-vae.safetensors"),
        "pos": node("CLIPTextEncode", clip=["clip", 0], text=prompt),
        "neg": node("ConditioningZeroOut", conditioning=["pos", 0]),
        "guider": node("CFGGuider", model=["model", 0], positive=["pos", 0], negative=["neg", 0], cfg=1.0),
        "noise": node("RandomNoise", noise_seed=SEED),
        "sampler": node("KSamplerSelect", sampler_name="euler"),
        "sigmas": node("Flux2Scheduler", steps=4, width=WIDTH, height=HEIGHT),
        "latent": node("EmptyFlux2LatentImage", width=WIDTH, height=HEIGHT, batch_size=1),
        "sample": node(
            "SamplerCustomAdvanced",
            noise=["noise", 0],
            guider=["guider", 0],
            sampler=["sampler", 0],
            sigmas=["sigmas", 0],
            latent_image=["latent", 0],
        ),
        "decode": node("VAEDecode", samples=["sample", 0], vae=["vae", 0]),
        "save": node("SaveImage", images=["decode", 0], filename_prefix="color-my-idea/klein"),
    }


def zimage(prompt):
    return {
        "model": node("UNETLoader", unet_name="z_image_turbo_int8_convrot.safetensors", weight_dtype="default"),
        "lora": node(
            "LoraLoaderModelOnly",
            model=["model", 0],
            lora_name="ColoringBook_Redmond_ZImage.safetensors",
            strength_model=1.0,
        ),
        "shift": node("ModelSamplingAuraFlow", model=["lora", 0], shift=3.0),
        "clip": node("CLIPLoader", clip_name="qwen_3_4b.safetensors", type="lumina2"),
        "vae": node("VAELoader", vae_name="ae.safetensors"),
        # The add-on's trigger words
        "pos": node("CLIPTextEncode", clip=["clip", 0], text="Coloring Book, ColoringBookAF. " + prompt),
        "neg": node("ConditioningZeroOut", conditioning=["pos", 0]),
        "latent": node("EmptySD3LatentImage", width=WIDTH, height=HEIGHT, batch_size=1),
        "sample": node(
            "KSampler",
            model=["shift", 0],
            positive=["pos", 0],
            negative=["neg", 0],
            latent_image=["latent", 0],
            seed=SEED,
            steps=8,
            cfg=1.0,
            sampler_name="res_multistep",
            scheduler="simple",
            denoise=1.0,
        ),
        "decode": node("VAEDecode", samples=["sample", 0], vae=["vae", 0]),
        "save": node("SaveImage", images=["decode", 0], filename_prefix="color-my-idea/zimage"),
    }


MODELS = {"FLUX.2 klein 4B": klein, "Z-Image Turbo + coloring add-on": zimage}


def node(kind, **inputs):
    return {"class_type": kind, "inputs": inputs}


def call(path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(SERVER + path, data, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        sys.exit(f"ComfyUI refused {path}: {error.read().decode()}")


def generate(graph):
    """Run one workflow. Returns the picture and the seconds it took."""
    start = time.perf_counter()
    job = json.loads(call("/prompt", {"prompt": graph}))["prompt_id"]
    while True:
        done = json.loads(call(f"/history/{job}")).get(job)
        if done:
            break
        if time.perf_counter() - start > 900:
            sys.exit("Gave up after 15 minutes")
        time.sleep(0.25)
    seconds = time.perf_counter() - start
    if done["status"]["status_str"] != "success":
        sys.exit("Generation failed: " + json.dumps(done["status"]["messages"][-1], indent=1))
    picture = done["outputs"]["save"]["images"][0]
    data = call("/view?" + urllib.parse.urlencode(picture))
    return Image.open(io.BytesIO(data)).convert("RGB"), seconds


def side_by_side(page, results):
    top = 60
    sheet = Image.new("RGB", (WIDTH * len(results) + 20 * (len(results) - 1), HEIGHT + top), "white")
    draw = ImageDraw.Draw(sheet)
    for i, (name, (picture, seconds)) in enumerate(results.items()):
        x = i * (WIDTH + 20)
        draw.text((x + 16, 14), f"{name}: {seconds:.0f}s", fill="black", font=ImageFont.load_default(28))
        sheet.paste(picture, (x, top))
    sheet.save(OUT / f"{page}_compare.png")


def main():
    pages = sys.argv[1:] or list(PAGES)
    unknown = [p for p in pages if p not in PAGES]
    if unknown:
        sys.exit(f"Unknown page(s) {unknown}. Choose from {list(PAGES)}")
    OUT.mkdir(parents=True, exist_ok=True)

    results = {page: {} for page in pages}
    # One model at a time, so only the first page of each includes loading time.
    for name, build in MODELS.items():
        for i, page in enumerate(pages):
            picture, seconds = generate(build(STYLE.format(idea=PAGES[page])))
            picture.save(OUT / f"{page}_{build.__name__}.png")
            results[page][name] = (picture, seconds)
            print(f"{name} | {page} | {seconds:.1f}s{' (includes loading)' if i == 0 else ''}", flush=True)
    for page in pages:
        side_by_side(page, results[page])


if __name__ == "__main__":
    main()
