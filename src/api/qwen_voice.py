"""Client for the optional, loopback-only Qwen narration service."""
import http.client
import io
import json
import os
import subprocess
import tempfile
import wave

MAX_WAV_BYTES = 16 * 1024 * 1024
MAX_SECONDS = 90


def validate_wav(data):
    if len(data) > MAX_WAV_BYTES:
        raise ValueError("Audio exceeds size limit")
    with wave.open(io.BytesIO(data), "rb") as audio:
        rate, count = audio.getframerate(), audio.getnframes()
        if not 8000 <= rate <= 96000 or not 0 < count <= rate * MAX_SECONDS:
            raise ValueError("Invalid audio duration or sample rate")
        if audio.getnchannels() not in (1, 2) or audio.getsampwidth() != 2:
            raise ValueError("Expected mono/stereo PCM16 WAV")
        expected = count * audio.getnchannels() * audio.getsampwidth()
        if len(audio.readframes(count)) != expected:
            raise ValueError("Truncated WAV")
    return data


def synthesize(text):
    token = os.getenv("STREAMPULSE_QWEN_TOKEN", "")
    if not token:
        raise RuntimeError("STREAMPULSE_QWEN_TOKEN is required")
    port = int(os.getenv("STREAMPULSE_QWEN_PORT", "8765"))
    body = json.dumps({"text": text[:1800]}).encode("utf-8")
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=120)
    try:
        connection.request("POST", "/synthesize", body,
                           {"Content-Type": "application/json", "Authorization": "Bearer " + token})
        response = connection.getresponse()
        if response.status != 200 or response.getheader("Content-Type") != "audio/wav":
            raise RuntimeError("Qwen service did not return WAV")
        data = response.read(MAX_WAV_BYTES + 1)
        return validate_wav(data)
    finally:
        connection.close()


def play_wav(data):
    validate_wav(data)
    if os.name == "nt":
        import winsound
        winsound.PlaySound(data, winsound.SND_MEMORY)
    else:
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "narration.wav")
            with open(path, "wb") as output:
                output.write(data)
            subprocess.run(["aplay", "-q", path], check=True, timeout=MAX_SECONDS + 5)
