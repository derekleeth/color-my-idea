"""The drawing models the app can use, as ComfyUI graphs.

To add one: download its files, then add an entry to MODELS. The page only
offers models whose files are all there.
"""


def node(kind, **inputs):
    return {"class_type": kind, "inputs": inputs}


def graph(diffusion, text_encoder, kind, prompt, size, photo):
    """The parts every model shares, up to the sampling step named "sample"."""
    width, height = size
    nodes = {
        "model": node("UNETLoader", unet_name=diffusion, weight_dtype="default"),
        "clip": node("CLIPLoader", clip_name=text_encoder, type=kind),
        "vae": node("VAELoader", vae_name="flux2-vae.safetensors"),
        "words": node("CLIPTextEncode", clip=["clip", 0], text=prompt),
        "no_words": node("ConditioningZeroOut", conditioning=["words", 0]),
        "latent": node("EmptyFlux2LatentImage", width=width, height=height, batch_size=1),
        "decode": node("VAEDecode", samples=["sample", 0], vae=["vae", 0]),
        "save": node("PreviewImage", images=["decode", 0]),
    }
    sides = {"positive": ["words", 0], "negative": ["no_words", 0]}
    if photo:
        nodes["photo"] = node("LoadImage", image=f"{photo} [temp]")
        nodes["encode"] = node("VAEEncode", pixels=["photo", 0], vae=["vae", 0])
        for side, source in sides.items():
            nodes[side] = node("ReferenceLatent", conditioning=source, latent=["encode", 0])
            sides[side] = [side, 0]
    return nodes, sides


def flux2(prompt, seed, size, photo=None):
    nodes, sides = graph(
        "flux-2-klein-4b-fp8.safetensors", "qwen_3_4b.safetensors", "flux2", prompt, size, photo
    )
    nodes |= {
        "guider": node("CFGGuider", model=["model", 0], cfg=1.0, **sides),
        "noise": node("RandomNoise", noise_seed=seed),
        "sampler": node("KSamplerSelect", sampler_name="euler"),
        "sigmas": node("Flux2Scheduler", steps=4, width=size[0], height=size[1]),
        "sample": node(
            "SamplerCustomAdvanced",
            noise=["noise", 0],
            guider=["guider", 0],
            sampler=["sampler", 0],
            sigmas=["sigmas", 0],
            latent_image=["latent", 0],
        ),
    }
    return nodes


def flux3(prompt, seed, size, photo=None):
    if photo:
        prompt = f"<ref_image_0> is the photo. {prompt}"
    nodes, sides = graph(
        "flux3-image-klein-int8-convrot.safetensors", "qwen3vl_4b_int8_convrot.safetensors", "flux3",
        prompt, size, photo,
    )
    # Steps and samplers are the ones in ComfyUI's own FLUX.3 klein examples.
    nodes["sample"] = node(
        "KSampler",
        model=["model", 0],
        latent_image=["latent", 0],
        seed=seed,
        steps=16 if photo else 15,
        cfg=1.0,
        sampler_name="euler" if photo else "er_sde",
        scheduler="simple",
        denoise=1.0,
        **sides,
    )
    return nodes


# The first one is the default.
MODELS = {
    "flux3": {
        "label": "FLUX.3",
        "graph": flux3,
        "files": [
            "diffusion_models/flux3-image-klein-int8-convrot.safetensors",
            "text_encoders/qwen3vl_4b_int8_convrot.safetensors",
            "vae/flux2-vae.safetensors",
        ],
    },
    "flux2": {
        "label": "FLUX.2",
        "graph": flux2,
        "files": [
            "diffusion_models/flux-2-klein-4b-fp8.safetensors",
            "text_encoders/qwen_3_4b.safetensors",
            "vae/flux2-vae.safetensors",
        ],
    },
}


def installed(models_dir):
    """The ids of the models whose files are all in ComfyUI's models folder."""
    return [key for key, model in MODELS.items() if all((models_dir / file).is_file() for file in model["files"])]
