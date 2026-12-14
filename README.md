# color-my-idea

Turn a kid's idea, or a picture, into a printable coloring page.

> **Status:** early proof of concept. Nothing to run yet.

## The idea

1. Describe a page ("a T-Rex driving a garbage truck") or upload a picture.
2. Pick an age range, which sets how simple or detailed the drawing is.
3. Choose from a couple of options.
4. Print a clean black-and-white PDF.

## Proof of concept

The first question is whether open models can draw good coloring pages on a
consumer GPU with 8 GB of video memory. The plan is to run the same five
prompts through each candidate, print the results, and compare them.

| Candidate | Why |
|---|---|
| [FLUX.2 klein 4B](https://huggingface.co/black-forest-labs/FLUX.2-klein-4B) | Handles both text prompts and picture editing |
| Z-Image Turbo + [coloring book LoRA](https://huggingface.co/artificialguybr/COLORINGBOOK-REDMOND-ZIMAGE) | Trained specifically for coloring pages |

- [ ] Compare the candidate models
- [ ] Clean up the line art (pure black and white, no specks, thicker lines)
- [ ] Export a print-ready PDF
- [ ] Build a simple web page around it

## Privacy

Uploaded pictures, generated pages, model files and API keys are ignored by git
and should never be committed.
