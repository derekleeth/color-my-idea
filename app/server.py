"""Color My Idea: type an idea, get coloring pages, print one.

Starts ComfyUI if it isn't already running. Use start.bat, or run this with
ComfyUI's bundled Python, which already has everything it needs.
"""

import asyncio
import io
import os
import random
import re
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

import aiohttp
from aiohttp import web
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # ComfyUI's bundled Python leaves this out

from lineart import make_page, save_page  # noqa: E402

PAGES = HERE.parent / "output" / "pages"
COMFY_LOG = HERE.parent / "output" / "comfyui.log"
COMFY_DIR = Path(os.environ.get("COMFYUI_DIR", r"D:\AI\ComfyUI\ComfyUI_windows_portable"))
COMFY = "http://127.0.0.1:8188"
PORT = int(os.environ.get("PORT", "8200"))

WIDTH, HEIGHT = 896, 1152  # close to the shape of a Letter page
MAX_IDEA = 300
TIME_LIMIT = 300  # seconds for one drawing

STYLES = {
    "toddler": "Very simple drawing for a toddler: one big subject filling the page, "
    "extra thick black outlines, very few details, empty background",
    "kid": "Thick clean black outlines, simple shapes, large empty areas to color in",
    "big-kid": "Clean black outlines with lots of fun details, patterns and a full background scene to color in",
}
PROMPT = (
    "Black and white children's coloring book page of {idea}. {style}. "
    "Pure white background, no shading, no gray, no color, no text."
)


def node(kind, **inputs):
    return {"class_type": kind, "inputs": inputs}


def workflow(prompt, seed):
    """FLUX.2 klein 4B, as a ComfyUI graph."""
    return {
        "model": node("UNETLoader", unet_name="flux-2-klein-4b-fp8.safetensors", weight_dtype="default"),
        "clip": node("CLIPLoader", clip_name="qwen_3_4b.safetensors", type="flux2"),
        "vae": node("VAELoader", vae_name="flux2-vae.safetensors"),
        "pos": node("CLIPTextEncode", clip=["clip", 0], text=prompt),
        "neg": node("ConditioningZeroOut", conditioning=["pos", 0]),
        "guider": node("CFGGuider", model=["model", 0], positive=["pos", 0], negative=["neg", 0], cfg=1.0),
        "noise": node("RandomNoise", noise_seed=seed),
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
        "save": node("PreviewImage", images=["decode", 0]),
    }


class DrawingError(Exception):
    """Something went wrong that the person at the screen should hear about."""


async def comfy_ready(http):
    try:
        async with http.get(COMFY + "/system_stats", timeout=aiohttp.ClientTimeout(total=2)) as reply:
            return reply.status == 200
    except (aiohttp.ClientError, asyncio.TimeoutError):
        return False


async def draw(app, prompt, seed):
    """Have ComfyUI make one drawing and return it as a picture."""
    http = app["http"]
    give_up = time.monotonic() + TIME_LIMIT

    while not await comfy_ready(http):
        comfy = app["comfy"]
        if comfy and comfy.poll() is not None:
            raise DrawingError("The drawing engine stopped. Close this app and start it again.")
        if time.monotonic() > give_up:
            raise DrawingError("The drawing engine didn't start. Close this app and start it again.")
        await asyncio.sleep(1)

    async with http.post(COMFY + "/prompt", json={"prompt": workflow(prompt, seed)}) as reply:
        if reply.status != 200:
            print("ComfyUI refused the job:", await reply.text(), file=sys.stderr)
            raise DrawingError("The drawing engine couldn't start this page. Check that the FLUX files are installed.")
        job = (await reply.json())["prompt_id"]

    while True:
        async with http.get(f"{COMFY}/history/{job}") as reply:
            done = (await reply.json()).get(job)
        if done:
            break
        if time.monotonic() > give_up:
            raise DrawingError("That page took too long. Try again.")
        await asyncio.sleep(0.3)

    if done["status"]["status_str"] != "success":
        print("ComfyUI failed:", done["status"]["messages"][-1], file=sys.stderr)
        raise DrawingError("That page didn't finish. Try again.")
    saved = done["outputs"]["save"]["images"][0]
    where = {key: saved[key] for key in ("filename", "subfolder", "type")}
    async with http.get(COMFY + "/view", params=where) as reply:
        reply.raise_for_status()
        return Image.open(io.BytesIO(await reply.read()))


async def create_page(request):
    if request.content_type != "application/json":
        return web.json_response({"error": "Expected JSON."}, status=415)
    try:
        body = await request.json()
        idea, age = " ".join(str(body["idea"]).split()).rstrip("."), body["age"]
        style = STYLES[age]
    except (ValueError, KeyError, TypeError):
        return web.json_response({"error": "Type an idea and pick an age."}, status=400)
    if not idea or len(idea) > MAX_IDEA:
        return web.json_response({"error": f"Type an idea of up to {MAX_IDEA} characters."}, status=400)

    seed = random.randrange(2**32)
    slug = re.sub(r"[^a-z0-9]+", "-", idea.lower())[:40].strip("-") or "page"
    name = f"{time.strftime('%Y%m%d-%H%M%S')}-{slug}-{seed}"
    try:
        async with request.app["one_at_a_time"]:
            picture = await draw(request.app, PROMPT.format(idea=idea, style=style), seed)
        page = await asyncio.to_thread(make_page, picture)
        await asyncio.to_thread(save_page, page, PAGES / name)
    except (DrawingError, ValueError) as error:
        return web.json_response({"error": str(error)}, status=502)
    except aiohttp.ClientError as error:
        print("Lost ComfyUI:", error, file=sys.stderr)
        return web.json_response({"error": "Lost touch with the drawing engine. Try again."}, status=502)
    return web.json_response(
        {
            "png": f"/pages/{name}.png",
            "pdf": f"/pages/{name}.pdf",
            "sideways": page.width > page.height,
        }
    )


async def home(request):
    return web.FileResponse(HERE / "index.html", headers={"Cache-Control": "no-cache"})


async def background(app):
    """Runs for the life of the app: the HTTP client and, if needed, ComfyUI."""
    app["http"] = aiohttp.ClientSession()
    app["one_at_a_time"] = asyncio.Lock()
    app["comfy"] = log = None
    if not await comfy_ready(app["http"]):
        log = COMFY_LOG.open("w", encoding="utf-8")
        app["comfy"] = subprocess.Popen(
            [
                COMFY_DIR / "python_embeded" / "python.exe", "-s", COMFY_DIR / "ComfyUI" / "main.py",
                "--windows-standalone-build", "--disable-auto-launch", "--listen", "127.0.0.1", "--port", "8188",
            ],
            cwd=COMFY_DIR,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    if "--no-browser" not in sys.argv:
        asyncio.get_running_loop().call_later(1, webbrowser.open, f"http://127.0.0.1:{PORT}")
    yield
    if app["comfy"]:
        app["comfy"].terminate()
        log.close()
    await app["http"].close()


def main():
    if not (COMFY_DIR / "ComfyUI" / "main.py").exists():
        sys.exit(f"Can't find ComfyUI in {COMFY_DIR}. Set COMFYUI_DIR to its folder.")
    PAGES.mkdir(parents=True, exist_ok=True)
    app = web.Application()
    app.cleanup_ctx.append(background)
    app.router.add_get("/", home)
    app.router.add_post("/api/page", create_page)
    app.router.add_static("/pages", PAGES)
    # Only this computer can reach it.
    web.run_app(app, host="127.0.0.1", port=PORT)


if __name__ == "__main__":
    main()
