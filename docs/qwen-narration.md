# Optional Qwen3-TTS news-anchor narration

The default remains system speech. The optional Qwen worker runs on the same machine as StreamPulse in a separate Python environment. It uses Qwen's actual CustomVoice API, not Ollama's text-generation endpoint. No model download is performed by StreamPulse.

## Setup on a native workstation

Follow the official [Qwen3-TTS installation guide](https://github.com/QwenLM/Qwen3-TTS) in a separate environment, including compatible PyTorch/CUDA, soundfile and qwen-tts. Download the 1.7B CustomVoice model using the upstream instructions. The service requires the local model directory; use a smaller model only after verifying its supported voice/style controls.

Set the following environment variables in the model environment and the StreamPulse process as applicable.

| Variable | Purpose |
|---|---|
| STREAMPULSE_QWEN_MODEL_PATH | Local downloaded CustomVoice model directory (service only) |
| STREAMPULSE_QWEN_TOKEN | Same randomly generated secret, at least 16 characters, in both processes |
| STREAMPULSE_QWEN_DEVICE | cuda:0 (default) or cpu |
| STREAMPULSE_QWEN_SPEAKER | Ryan (default), or a speaker supported by the model |
| STREAMPULSE_QWEN_PORT | 8765 by default |
| STREAMPULSE_TTS_BACKEND | qwen to opt in; system by default; off to mute |
| STREAMPULSE_QWEN_FALLBACK | 1 (default) falls back to system speech on synthesis error; 0 stays silent |

Start the worker from the repo root with the model environment active:

```
python src/api/qwen_service.py
```

Start StreamPulse in its usual environment with the backend and token configured. On Windows the adapter plays PCM16 WAV through winsound; on Linux install ALSA's aplay and configure the intended output device. Capture that audio device in OBS. This path is designed for native desktop use; container audio routing is not included. Do not publish the service on an external interface or expose it through a tunnel.

After a synthesis failure, StreamPulse skips Qwen requests for 30 seconds measured with a monotonic clock. During that interval, new utterances use the configured system-speech fallback or remain silent. The next utterance after the interval attempts Qwen again; a successful synthesis restores normal neural narration automatically. Playback errors never trigger a second backend for the same utterance, because partial audio may already have been heard.

## Acceptance rehearsal

Use a recording-only OBS scene. Confirm a real model-generated sentence, clean pronunciation, no duplicate audio, and appropriate audio-device routing. Verify fallback or mute when the service is stopped. Monitor GPU memory when Ollama and Qwen are loaded together. The automated tests use a synthetic WAV and mocked model; they do not prove real neural synthesis or audible playback.
