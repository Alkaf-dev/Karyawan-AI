"""Karyawan AI render agent: draws story-video pictures and clips on this computer, for free.

The server cannot reach this computer, so this script asks it for work every few seconds, renders
each job with the local ComfyUI (Animagine XL 4.0 for anime pictures, Wan 2.2 I2V 14B for 5-second
clips) and uploads the result. Run it with ComfyUI's own Python (it has numpy, Pillow and PyAV):

    C:\\Users\\<you>\\ComfyUI\\venv\\Scripts\\python.exe render_agent.py

Settings come from %USERPROFILE%\\.karyawan-render-agent.json:
    {"server": "https://example.com", "token": "<RENDER_AGENT_TOKEN>", "name": "laptop"}
Optional keys: "comfy_url" (default http://127.0.0.1:8188), "comfy_dir" (default ~/ComfyUI).
Film pictures (style "film3d": faceless 3D character sheets and scene start pictures) also need
"film_checkpoint": the file name of a 3D-style checkpoint in ComfyUI's models/checkpoints folder. Its
licence MUST allow commercial use (the film is published on YouTube); check the model card first.
Without it, film jobs fail with a message asking you to set it. Anime jobs never need it.
"""
from __future__ import annotations

import io
import json
import random
import sys
import time
import traceback
import urllib.error
import urllib.request
import uuid
from pathlib import Path

CONFIG = Path.home() / ".karyawan-render-agent.json"
POLL_SECONDS = 10
CLIP_FPS = 16  # Wan 2.2 14B was trained at 16 fps

IMAGE_QUALITY = "masterpiece, high score, great score, absurdres"
IMAGE_NEGATIVE = (
    "lowres, bad anatomy, bad hands, text, error, missing finger, extra digits, fewer digits, cropped, "
    "worst quality, low quality, low score, bad score, average score, signature, watermark, username, blurry, "
    "modern clothing, modern buildings"
)
FILM_NEGATIVE = (
    "face, eyes, nose, mouth, lips, facial features, text, letters, watermark, logo, blood, gore, photo, "
    "realistic skin"
)
CLIP_NEGATIVE = (
    "text, watermark, logo, subtitles, blurry, low quality, distorted faces, extra limbs, deformed hands, "
    "jitter, flicker, static image, oversaturated"
)


def log(message: str) -> None:
    print(time.strftime("%H:%M:%S"), message, flush=True)


class Agent:
    def __init__(self, config: dict):
        self.server = config["server"].rstrip("/")
        self.token = config["token"]
        self.name = config.get("name", "laptop")
        self.comfy = config.get("comfy_url", "http://127.0.0.1:8188").rstrip("/")
        self.comfy_dir = Path(config.get("comfy_dir") or Path.home() / "ComfyUI")
        self.film_checkpoint = (config.get("film_checkpoint") or "").strip()

    # ---------------------------------------------------------------- server

    def _server(self, method: str, path: str, body: bytes | None = None, content_type: str = "application/json"):
        request = urllib.request.Request(
            self.server + path,
            data=body,
            method=method,
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": content_type,
                     "User-Agent": "karyawan-render-agent/1"},
        )
        with urllib.request.urlopen(request, timeout=300) as response:
            return response.status, response.read()

    def styles(self) -> list[str]:
        """What this laptop can draw: film pictures only once a film checkpoint is configured."""
        return ["anime", "film3d"] if self.film_checkpoint else ["anime"]

    def claim(self) -> dict | None:
        body = json.dumps({"agent": self.name, "styles": self.styles()}).encode()
        status, data = self._server("POST", "/api/v1/render-agent/claim", body)
        return json.loads(data) if status == 200 and data else None

    def complete(self, job: dict, data: bytes, content_type: str) -> None:
        self._server("POST", f"/api/v1/render-agent/jobs/{job['id']}/complete", data, content_type)

    def fail(self, job: dict, error: str) -> None:
        try:
            self._server("POST", f"/api/v1/render-agent/jobs/{job['id']}/fail", json.dumps({"error": error[:900]}).encode())
        except Exception as exc:  # the server will requeue it when the claim goes stale
            log(f"Could not report the failure: {exc}")

    # ---------------------------------------------------------------- ComfyUI

    def comfy_ready(self) -> bool:
        try:
            with urllib.request.urlopen(self.comfy + "/system_stats", timeout=5):
                return True
        except Exception:
            return False

    def run_workflow(self, workflow: dict, prefix: str, poll: float) -> list[Path]:
        request = urllib.request.Request(
            self.comfy + "/prompt", data=json.dumps({"prompt": workflow}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            prompt_id = json.loads(response.read())["prompt_id"]
        while True:
            with urllib.request.urlopen(f"{self.comfy}/history/{prompt_id}", timeout=30) as response:
                history = json.loads(response.read())
            if prompt_id in history:
                status = history[prompt_id].get("status", {})
                if status.get("status_str") == "error":
                    raise RuntimeError(json.dumps(status.get("messages", [])[-1:])[:900])
                break
            time.sleep(poll)
        return sorted((self.comfy_dir / "output").glob(f"{prefix}_*.png"))

    def draw_picture(self, job: dict) -> bytes:
        prefix = f"karyawan-{uuid.uuid4().hex[:8]}"
        film = job.get("style") == "film3d"
        if film:
            # faceless 3D film picture: its own checkpoint, no Animagine quality tags
            checkpoint, text, negative = self.film_checkpoint, job["prompt"], FILM_NEGATIVE
            steps, cfg, sampler, scheduler = 30, 5.5, "dpmpp_2m", "karras"
        else:
            checkpoint, text, negative = "animagine-xl-4.0-opt.safetensors", f"{job['prompt']}, {IMAGE_QUALITY}", IMAGE_NEGATIVE
            steps, cfg, sampler, scheduler = 28, 5.0, "euler_ancestral", "normal"
        workflow = {
            "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": checkpoint}},
            "2": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": text}},
            "3": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": negative}},
            "4": {"class_type": "EmptyLatentImage", "inputs": {"width": job["width"], "height": job["height"], "batch_size": 1}},
            "5": {"class_type": "KSampler", "inputs": {
                "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["4", 0],
                "seed": random.randint(1, 2**31), "steps": steps, "cfg": cfg, "sampler_name": sampler,
                "scheduler": scheduler, "denoise": 1.0}},
            "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
            "7": {"class_type": "SaveImage", "inputs": {"images": ["6", 0], "filename_prefix": prefix}},
        }
        files = self.run_workflow(workflow, prefix, poll=2)
        if not files:
            raise RuntimeError("ComfyUI produced no picture")
        data = files[0].read_bytes()
        for path in files:
            path.unlink(missing_ok=True)
        return data

    def animate(self, job: dict) -> bytes:
        from PIL import Image

        status, picture = self._server("GET", job["input"])
        width, height = job["width"], job["height"]
        name = f"karyawan-{uuid.uuid4().hex[:8]}"
        image = fit(Image.open(io.BytesIO(picture)).convert("RGB"), width, height)
        source = self.comfy_dir / "input" / f"{name}.png"
        image.save(source)
        frames = int(round(float(job.get("seconds") or 5) * CLIP_FPS / 4)) * 4 + 1  # Wan needs 4n+1 frames
        sampler = {"sampler_name": "euler", "scheduler": "simple", "cfg": 1.0, "steps": 4,
                   "noise_seed": random.randint(1, 2**31)}
        workflow = {
            "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "Wan2.2-I2V-A14B-HighNoise-Q3_K_M.gguf"}},
            "2": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "Wan2.2-I2V-A14B-LowNoise-Q3_K_M.gguf"}},
            "3": {"class_type": "LoraLoaderModelOnly", "inputs": {
                "model": ["1", 0], "lora_name": "wan22_i2v_high_lightx2v_4step.safetensors", "strength_model": 1.0}},
            "4": {"class_type": "LoraLoaderModelOnly", "inputs": {
                "model": ["2", 0], "lora_name": "wan22_i2v_low_lightx2v_4step.safetensors", "strength_model": 1.0}},
            "5": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["3", 0], "shift": 5.0}},
            "6": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["4", 0], "shift": 5.0}},
            "7": {"class_type": "CLIPLoaderGGUF", "inputs": {"clip_name": "umt5-xxl-encoder-Q5_K_M.gguf", "type": "wan"}},
            "8": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["7", 0], "text": f"anime style. {job['prompt']}"}},
            "9": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["7", 0], "text": CLIP_NEGATIVE}},
            "10": {"class_type": "VAELoader", "inputs": {"vae_name": "wan_2.1_vae.safetensors"}},
            "11": {"class_type": "LoadImage", "inputs": {"image": source.name}},
            "12": {"class_type": "WanImageToVideo", "inputs": {
                "positive": ["8", 0], "negative": ["9", 0], "vae": ["10", 0], "start_image": ["11", 0],
                "width": width, "height": height, "length": frames, "batch_size": 1}},
            "13": {"class_type": "KSamplerAdvanced", "inputs": {
                **sampler, "model": ["5", 0], "positive": ["12", 0], "negative": ["12", 1], "latent_image": ["12", 2],
                "add_noise": "enable", "start_at_step": 0, "end_at_step": 2, "return_with_leftover_noise": "enable"}},
            "14": {"class_type": "KSamplerAdvanced", "inputs": {
                **sampler, "model": ["6", 0], "positive": ["12", 0], "negative": ["12", 1], "latent_image": ["13", 0],
                "add_noise": "disable", "start_at_step": 2, "end_at_step": 10000, "return_with_leftover_noise": "disable"}},
            "15": {"class_type": "VAEDecode", "inputs": {"samples": ["14", 0], "vae": ["10", 0]}},
            "16": {"class_type": "SaveImage", "inputs": {"images": ["15", 0], "filename_prefix": name}},
        }
        try:
            files = self.run_workflow(workflow, name, poll=5)
            if not files:
                raise RuntimeError("ComfyUI produced no frames")
            data = encode_mp4(files)
        finally:
            source.unlink(missing_ok=True)
            for path in (self.comfy_dir / "output").glob(f"{name}_*.png"):
                path.unlink(missing_ok=True)
        return data

    # ---------------------------------------------------------------- loop

    def run(self) -> None:
        log(f"Render agent '{self.name}' -> {self.server}. Ctrl+C to stop.")
        log("Offering styles: " + ", ".join(self.styles()))
        if not self.film_checkpoint:
            log(f"Film pictures are off. Set 'film_checkpoint' in {CONFIG} to draw them.")
        waiting_for_comfy = False
        while True:
            if not self.comfy_ready():
                if not waiting_for_comfy:
                    log("Waiting for ComfyUI at " + self.comfy + " ...")
                    waiting_for_comfy = True
                time.sleep(POLL_SECONDS)
                continue
            waiting_for_comfy = False
            try:
                job = self.claim()
            except urllib.error.HTTPError as exc:
                log(f"Server refused the request ({exc.code}). Check the token in {CONFIG}.")
                time.sleep(60)
                continue
            except Exception as exc:
                log(f"Server unreachable: {exc}")
                time.sleep(30)
                continue
            if not job:
                time.sleep(POLL_SECONDS)
                continue
            started = time.time()
            if job.get("style") == "film3d" and not self.film_checkpoint:
                self.fail(job, "Set 'film_checkpoint' in ~/.karyawan-render-agent.json")
                log("Film job failed: 'film_checkpoint' is not set in " + str(CONFIG))
                continue
            what = "picture" if job["kind"] == "image" else "clip"
            log(f"Drawing a {what}: {job['prompt'][:90]}")
            try:
                if job["kind"] == "image":
                    self.complete(job, self.draw_picture(job), "image/png")
                else:
                    self.complete(job, self.animate(job), "video/mp4")
                log(f"Done in {time.time() - started:.0f} s")
            except KeyboardInterrupt:
                self.fail(job, "The agent was stopped.")
                raise
            except Exception as exc:
                traceback.print_exc()
                self.fail(job, f"{type(exc).__name__}: {exc}")


def fit(image, width: int, height: int):
    """Centre-crop to the target ratio, then resize (no squashing)."""
    from PIL import Image

    target = width / height
    w, h = image.size
    if w / h > target:
        new_w = int(h * target)
        image = image.crop(((w - new_w) // 2, 0, (w - new_w) // 2 + new_w, h))
    else:
        new_h = int(w / target)
        image = image.crop((0, (h - new_h) // 2, w, (h - new_h) // 2 + new_h))
    return image.resize((width, height), Image.LANCZOS)


def encode_mp4(frames: list[Path]) -> bytes:
    import tempfile

    import av
    import numpy as np
    from PIL import Image

    with tempfile.TemporaryDirectory() as folder:
        output = Path(folder) / "clip.mp4"
        container = av.open(str(output), mode="w")
        first = Image.open(frames[0])
        stream = container.add_stream("libx264", rate=CLIP_FPS)
        stream.width, stream.height = first.size
        stream.pix_fmt = "yuv420p"
        stream.options = {"crf": "18", "preset": "slow"}
        for path in frames:
            frame = av.VideoFrame.from_ndarray(np.asarray(Image.open(path).convert("RGB")), format="rgb24")
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)
        container.close()
        return output.read_bytes()


def main() -> None:
    if not CONFIG.exists():
        sys.exit(f"Missing {CONFIG}. It needs: server, token (RENDER_AGENT_TOKEN from the server) and name.")
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    try:
        Agent(config).run()
    except KeyboardInterrupt:
        log("Stopped.")


if __name__ == "__main__":
    main()
