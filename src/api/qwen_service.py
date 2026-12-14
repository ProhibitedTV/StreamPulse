"""Optional local Qwen3-TTS worker. Run in a dedicated model environment."""
import hmac
import io
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

MAX_TEXT = 1800
MAX_REQUEST = 16384
MAX_WAV = 16 * 1024 * 1024


class CustomVoice:
    def __init__(self):
        self.model = None

    def synthesize(self, text):
        import torch
        import soundfile as sf
        from qwen_tts import Qwen3TTSModel

        if self.model is None:
            device = os.getenv("STREAMPULSE_QWEN_DEVICE", "cuda:0")
            self.model = Qwen3TTSModel.from_pretrained(
                os.environ["STREAMPULSE_QWEN_MODEL_PATH"],
                device_map=device,
                dtype=torch.bfloat16 if device.startswith("cuda") else torch.float32,
                local_files_only=True,
            )
        wavs, rate = self.model.generate_custom_voice(
            text=text, language="English",
            speaker=os.getenv("STREAMPULSE_QWEN_SPEAKER", "Ryan"),
            instruct="Read in a calm, clear, neutral professional news-anchor voice.",
            max_new_tokens=2048,
        )
        output = io.BytesIO()
        sf.write(output, wavs[0], rate, format="WAV", subtype="PCM_16")
        data = output.getvalue()
        if len(data) > MAX_WAV:
            raise ValueError("Generated audio too large")
        return data


def handler_for(voice, token):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            if self.path != "/synthesize":
                self.send_error(404)
                return
            supplied = self.headers.get("Authorization", "")
            if not hmac.compare_digest(supplied.encode(), ("Bearer " + token).encode()):
                self.send_error(401)
                return
            if self.headers.get("Content-Type") != "application/json" or self.headers.get("Origin"):
                self.send_error(415)
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= MAX_REQUEST:
                    raise ValueError("Invalid body size")
                text = json.loads(self.rfile.read(size))["text"]
                if not isinstance(text, str) or not 0 < len(text.strip()) <= MAX_TEXT:
                    raise ValueError("Invalid text")
            except (ValueError, KeyError, TypeError):
                self.send_error(400)
                return
            try:
                audio = voice.synthesize(text)
            except Exception:
                self.send_error(503, "Synthesis unavailable")
                return
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(audio)))
            self.end_headers()
            self.wfile.write(audio)

        def setup(self):
            super().setup()
            self.connection.settimeout(10)

    return Handler


def main():
    token = os.environ.get("STREAMPULSE_QWEN_TOKEN", "")
    if len(token) < 16:
        raise SystemExit("Set STREAMPULSE_QWEN_TOKEN to a random secret of at least 16 characters")
    if not os.path.isdir(os.environ.get("STREAMPULSE_QWEN_MODEL_PATH", "")):
        raise SystemExit("Set STREAMPULSE_QWEN_MODEL_PATH to a downloaded CustomVoice model directory")
    port = int(os.getenv("STREAMPULSE_QWEN_PORT", "8765"))
    with HTTPServer(("127.0.0.1", port), handler_for(CustomVoice(), token)) as server:
        print(f"Local Qwen narration service listening on 127.0.0.1:{port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
