"""Color My Idea: type an idea or add a photo, get coloring pages, print one.

Starts ComfyUI if it isn't already running. Use start.bat, or run this with
ComfyUI's bundled Python, which already has everything it needs.
"""

import asyncio
import io
import ipaddress
import os
import random
import re
import socket
import subprocess
import sys
import time
import urllib.parse
import uuid
import webbrowser
from pathlib import Path

import aiohttp
from aiohttp import web
from PIL import Image, ImageOps

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # ComfyUI's bundled Python leaves this out

from downloads import read_page, to_png, to_svg  # noqa: E402
from lineart import make_page, save_page  # noqa: E402
from models import MODELS, installed  # noqa: E402

PAGES = HERE.parent / "output" / "pages"
DELETED = HERE.parent / "output" / "deleted"  # deleted pages wait here, so they can be put back
COMFY_LOG = HERE.parent / "output" / "comfyui.log"
COMFY_DIR = Path(os.environ.get("COMFYUI_DIR", r"D:\AI\ComfyUI\ComfyUI_windows_portable"))
COMFY = "http://127.0.0.1:8188"
PORT = int(os.environ.get("PORT", "8200"))

WIDTH, HEIGHT = 896, 1152  # close to the shape of a Letter page
MAX_IDEA = 300
PAGES_AT_ONCE = 24  # how many earlier pages to list per request
MAX_UPLOAD = 40 * 1024 * 1024  # bytes
TIME_LIMIT = 300  # seconds for one drawing

# Asking for "patterns" or a "full background" makes FLUX.3 fill the page with
# oddities, so only the silly styles do that.
STYLES = {
    "toddler": "Very simple drawing for a toddler: one big subject filling the page, "
    "extra thick black outlines, very few details, empty background",
    "kid": "Thick clean black outlines, simple shapes, large empty areas to color in",
    "big-kid": "Clean black outlines with interesting details on the main subject, in a simple believable setting "
    "with a few background objects that fit the scene, open white space to color in",
}
SILLY_STYLES = {
    "toddler": "Very simple drawing for a toddler: one big subject, extra thick black outlines, "
    "with a few big silly things floating in the background",
    "kid": "Thick clean black outlines and simple shapes, with a background full of big silly surprises",
    "big-kid": "Clean black outlines with lots of fun details and patterns, and a full background scene "
    "packed with silly creatures and surprises",
}
PROMPT = (
    "Black and white children's coloring book page of {idea}. {style}. "
    "Pure white background, no shading, no gray, no color, no text."
)
# Photos are full of clutter, so each age says what to do with the background.
PHOTO_STYLES = {
    "toddler": "Turn the main subject of this photo into a very simple cute cartoon for a toddler's coloring book. "
    "{background} Extra thick black outlines, big rounded shapes, "
    "only a few lines, no texture, no fur or hair strands, no patterns",
    "kid": "Turn this photo into a simple cartoon page for a children's coloring book. "
    "Keep the main subjects and their poses. {background} "
    "Thick clean black outlines, smooth surfaces with no texture, large empty areas to color in",
    "big-kid": "Redraw this photo as a detailed children's coloring book page. "
    "Keep the same subjects and poses. {background} Clean black outlines with fun details to color in",
}
PHOTO_BACKGROUNDS = {
    "toddler": "Remove the entire background and leave it blank white.",
    "kid": "Remove the clutter and keep just a few large, simple background objects that fit the place.",
    "big-kid": "Keep the same background.",
}
SILLY_PHOTO_BACKGROUND = (
    "Erase the original background completely, with nothing left of the real place. "
    "Surround the subject with big funny cartoon creatures and silly floating things instead."
)
PHOTO_PROMPT = "{style}.{change} Only black outlines on pure white, no shading, no gray, no color, no text."


def prepare_photo(data):
    """Turn an uploaded file into an upright picture of a size FLUX likes."""
    with Image.open(io.BytesIO(data)) as photo:
        photo = ImageOps.exif_transpose(photo).convert("RGBA")
    # See-through areas would otherwise turn black.
    photo = Image.alpha_composite(Image.new("RGBA", photo.size, "white"), photo).convert("RGB")
    scale = (WIDTH * HEIGHT / (photo.width * photo.height)) ** 0.5
    return photo.resize([max(256, round(side * scale / 16) * 16) for side in photo.size], Image.Resampling.LANCZOS)


class DrawingError(Exception):
    """Something went wrong that the person at the screen should hear about."""


async def comfy_ready(http):
    try:
        async with http.get(COMFY + "/system_stats", timeout=aiohttp.ClientTimeout(total=2)) as reply:
            return reply.status == 200
    except (aiohttp.ClientError, asyncio.TimeoutError):
        return False


async def draw(app, model, prompt, seed, photo=None):
    """Have ComfyUI make one drawing, from a photo if given, and return it as a picture."""
    await wait_for_comfy(app)
    workflow = MODELS[model]["graph"]
    if photo is None:
        return await run(app, workflow(prompt, seed, (WIDTH, HEIGHT)))

    data = io.BytesIO()
    photo.save(data, "PNG")
    name = f"color-my-idea-{uuid.uuid4().hex}.png"
    form = aiohttp.FormData({"type": "temp"})
    form.add_field("image", data.getvalue(), filename=name, content_type="image/png")
    try:
        async with app["http"].post(COMFY + "/upload/image", data=form) as reply:
            reply.raise_for_status()
        return await run(app, workflow(prompt, seed, photo.size, name))
    finally:
        # Don't leave family photos lying around.
        (COMFY_DIR / "ComfyUI" / "temp" / name).unlink(missing_ok=True)


async def wait_for_comfy(app):
    http = app["http"]
    give_up = time.monotonic() + TIME_LIMIT
    while not await comfy_ready(http):
        comfy = app["comfy"]
        if comfy and comfy.poll() is not None:
            raise DrawingError("The drawing engine stopped. Close this app and start it again.")
        if time.monotonic() > give_up:
            raise DrawingError("The drawing engine didn't start. Close this app and start it again.")
        await asyncio.sleep(1)


async def run(app, graph):
    http = app["http"]
    give_up = time.monotonic() + TIME_LIMIT
    async with http.post(COMFY + "/prompt", json={"prompt": graph}) as reply:
        if reply.status != 200:
            print("ComfyUI refused the job:", await reply.text(), file=sys.stderr)
            raise DrawingError("The drawing engine couldn't start this page. Try the other model, or restart the app.")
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


@web.middleware
async def direct_visits_only(request, handler):
    """Answer only to this computer's own address, not to a website's name pointed at it."""
    name = request.host.rsplit(":", 1)[0]
    try:
        direct = name == "localhost" or ipaddress.ip_address(name).is_private
    except ValueError:
        direct = False
    if not direct:
        return problem("Open the app by its address.", 403)
    # Other websites open in the same browser must not be able to draw or delete.
    if request.method == "POST" and request.headers.get("Origin") != f"http://{request.host}":
        return problem("Open the app itself to do that.", 403)
    return await handler(request)


def problem(message, status=400):
    return web.json_response({"error": message}, status=status)


async def create_page(request):
    try:
        form = await request.post()
    except web.HTTPRequestEntityTooLarge:
        return problem(f"That photo is too big. Use one under {MAX_UPLOAD // 1024**2} MB.", 413)

    idea = " ".join(str(form.get("idea", "")).split()).rstrip(".")
    age = form.get("age")
    silly = form.get("silly") == "on"
    upload = form.get("photo")
    if age not in STYLES:
        return problem("Pick an age.")
    model = form.get("model")
    if model not in installed(COMFY_DIR / "ComfyUI" / "models"):
        return problem("That model isn't installed. Pick another one.")
    if len(idea) > MAX_IDEA:
        return problem(f"Keep it under {MAX_IDEA} characters.")

    photo = None
    if isinstance(upload, web.FileField):
        try:
            photo = await asyncio.to_thread(prepare_photo, upload.file.read())
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            return problem("That photo couldn't be opened. Use a JPG, PNG or WebP picture.")
        style = PHOTO_STYLES[age].format(background=SILLY_PHOTO_BACKGROUND if silly else PHOTO_BACKGROUNDS[age])
        prompt = PHOTO_PROMPT.format(change=f" Also change this: {idea}." if idea else "", style=style)
    elif idea:
        prompt = PROMPT.format(idea=idea, style=(SILLY_STYLES if silly else STYLES)[age])
    else:
        return problem("Type an idea or add a photo.")

    seed = random.randrange(2**32)
    slug = re.sub(r"[^a-z0-9]+", "-", idea.lower())[:40].strip("-") or ("photo" if photo else "page")
    name = f"{time.strftime('%Y%m%d-%H%M%S')}-{slug}-{model}-{seed}"
    try:
        async with request.app["one_at_a_time"]:
            picture = await draw(request.app, model, prompt, seed, photo)
        page = await asyncio.to_thread(make_page, picture)
        await asyncio.to_thread(save_page, page, PAGES / name, idea or "From a photo")
    except (DrawingError, ValueError) as error:
        return problem(str(error), 502)
    except aiohttp.ClientError as error:
        print("Lost ComfyUI:", error, file=sys.stderr)
        return problem("Lost touch with the drawing engine. Try again.", 502)
    return web.json_response(describe(name))


def describe(name):
    """What the page needs to show a saved drawing, or None if `name` isn't one."""
    match = re.fullmatch(r"(\d{8}-\d{6})-([a-z0-9-]+?)(?:-flux\d)?-\d+", name)
    try:
        made = time.strptime(match[1], "%Y%m%d-%H%M%S")
        with Image.open(PAGES / f"{name}.png") as picture:
            # Pages from before titles were saved only have the shortened idea in their name.
            title = picture.info.get("Title") or match[2].replace("-", " ").capitalize()
            sideways = picture.width > picture.height
    except (OSError, TypeError, ValueError):
        return None
    return {
        "name": name,
        "title": "From a photo" if title == "Photo" else title,
        "made": time.strftime("%Y-%m-%dT%H:%M:%S", made),
        "png": f"/pages/{name}.png",
        "pdf": f"/pages/{name}.pdf",
        "sideways": sideways,
    }


def earlier_pages(before):
    """Saved pages, newest first, starting after the one named `before`."""
    # Names start with the date and time, so sorting by name sorts by age.
    names = sorted((file.stem for file in PAGES.glob("*.pdf")), reverse=True)
    if before:
        names = [name for name in names if name < before]
    pages = [page for page in map(describe, names[:PAGES_AT_ONCE]) if page]
    return {"pages": pages, "next": names[PAGES_AT_ONCE - 1] if len(names) > PAGES_AT_ONCE else None}


async def download(request):
    """A full-size PNG or SVG of a page, made when asked for."""
    name, kind = request.match_info["name"], request.match_info["kind"]
    page = describe(name)
    if not page:
        return problem("That page isn't here any more.", 404)

    def convert():
        drawing = read_page(PAGES / f"{name}.pdf")
        return to_png(drawing) if kind == "png" else to_svg(drawing, page["title"])

    try:
        body = await asyncio.to_thread(convert)
    except (OSError, ValueError) as error:
        print("Couldn't convert a page:", error, file=sys.stderr)
        return problem("That page couldn't be converted.", 500)
    filename = re.sub(r'[\x00-\x1f\\/:*?"<>|]+', " ", page["title"])[:80].strip(" .") or "Coloring page"
    return web.Response(
        body=body,
        content_type="image/png" if kind == "png" else "image/svg+xml",
        headers={
            "Content-Disposition": f'attachment; filename="coloring-page.{kind}"; '
            f"filename*=UTF-8''{urllib.parse.quote(filename)}.{kind}"
        },
    )


async def list_pages(request):
    return web.json_response(await asyncio.to_thread(earlier_pages, request.query.get("before")))


def move_pages(names, source, target):
    """Move pages between folders. Returns the names that were moved."""
    moved = []
    for name in names:
        # Page names never have dots or slashes, so this can't reach other files.
        if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9-]+", name):
            continue
        if not (source / f"{name}.pdf").is_file():
            continue
        for kind in (".png", ".pdf"):
            if (source / f"{name}{kind}").is_file():
                (source / f"{name}{kind}").replace(target / f"{name}{kind}")
        moved.append(name)
    return moved


def page_mover(source, target):
    async def handler(request):
        try:
            names = (await request.json())["names"]
            if not isinstance(names, list):
                raise TypeError
        except (ValueError, KeyError, TypeError):
            return problem("Pick some pages first.")
        try:
            moved = await asyncio.to_thread(move_pages, names, source, target)
        except OSError as error:
            print("Couldn't move a page:", error, file=sys.stderr)
            return problem("Some pages are in use. Close them, refresh, and try again.", 500)
        return web.json_response({"names": moved})

    return handler


async def list_models(request):
    ready = installed(COMFY_DIR / "ComfyUI" / "models")
    return web.json_response([{"id": key, "label": MODELS[key]["label"]} for key in ready])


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


def wifi_address():
    """This computer's address on the home network. Nothing is actually sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))
            return probe.getsockname()[0]
        except OSError:
            return None


def main():
    if not (COMFY_DIR / "ComfyUI" / "main.py").exists():
        sys.exit(f"Can't find ComfyUI in {COMFY_DIR}. Set COMFYUI_DIR to its folder.")
    PAGES.mkdir(parents=True, exist_ok=True)
    DELETED.mkdir(exist_ok=True)
    app = web.Application(client_max_size=MAX_UPLOAD, middlewares=[direct_visits_only])
    app.cleanup_ctx.append(background)
    app.router.add_get("/", home)
    app.router.add_get("/api/models", list_models)
    app.router.add_get("/api/pages", list_pages)
    app.router.add_post("/api/pages/delete", page_mover(PAGES, DELETED))
    app.router.add_post("/api/pages/restore", page_mover(DELETED, PAGES))
    app.router.add_get(r"/download/{name:[a-z0-9-]+}.{kind:png|svg}", download)
    app.router.add_post("/api/page", create_page)
    app.router.add_static("/pages", PAGES)
    wifi = "--wifi" in sys.argv
    print(f"\n  On this computer:  http://127.0.0.1:{PORT}", flush=True)
    if wifi:
        print(f"  On your phone:     http://{wifi_address() or 'not connected to Wi-Fi'}:{PORT}", flush=True)
        print("  Anyone on your Wi-Fi can use it while this window is open.", flush=True)
    # Without --wifi, only this computer can reach it. ComfyUI itself is never shared.
    web.run_app(app, host="0.0.0.0" if wifi else "127.0.0.1", port=PORT, print=None)


if __name__ == "__main__":
    main()
