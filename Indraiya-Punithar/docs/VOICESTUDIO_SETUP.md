# VoiceStudio Setup & Operations Guide — Indraiya Punithar

VoiceStudio (`debpalash/VoiceStudio`) is integrated as an **additional, separate** voice-generation provider alongside Sarvam AI, ElevenLabs, and human recordings. The upstream VoiceStudio source repository is **never** copied into `Viral-Reel-Studio`; it runs as an isolated headless Docker backend.

---

## 1. Architecture & Connection

- **Backend container:** `ghcr.io/debpalash/voicestudio:stable` (headless CPU server mode)
- **Bound port:** `127.0.0.1:3900` (loopback only, authenticated with `OMNIVOICE_API_KEY`)
- **Persistent volume:** `indraiya-voicestudio-data` → `/app/omnivoice_data` (model cache, voice profiles, settings)
- **Shared audio directory:** `Indraiya-Punithar/output/audio` ↔ `/shared_audio` (MCP `files` mode)
- **Pipeline connection:** REST API via [`voicestudio_client.py`](../pipeline/voicestudio_client.py)
- **MCP endpoint (for MCP-capable clients):** `http://127.0.0.1:3900/mcp/` (config template in [`voicestudio/mcp.example.json`](../voicestudio/mcp.example.json))

---

## 2. First-Time Setup

1. Copy the environment template and generate a strong random API key (never commit `.env`):
   ```bash
   cp Indraiya-Punithar/.env.example Indraiya-Punithar/.env
   python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
   ```
   Paste that generated value into `OMNIVOICE_API_KEY=` inside `Indraiya-Punithar/.env`.

2. Start the headless CPU backend:
   ```bash
   docker compose -f Indraiya-Punithar/voicestudio/docker-compose.yml \
     --env-file Indraiya-Punithar/.env up -d
   ```

3. Verify health and discover real engines, models, and voices (never invent IDs):
   ```bash
   .venv/bin/python Indraiya-Punithar/pipeline/voicestudio_client.py health
   .venv/bin/python Indraiya-Punithar/pipeline/voicestudio_client.py engines
   .venv/bin/python Indraiya-Punithar/pipeline/voicestudio_client.py models
   .venv/bin/python Indraiya-Punithar/pipeline/voicestudio_client.py voices
   ```

---

## 3. Model Sizes & Licences (Check Before Downloading)

| Model | Engine | Approx. Size | Hardware | Tamil (`ta`) | Licence |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `k2-fsa/OmniVoice` | `omnivoice` | ~3.3 GB | CPU works (fp32, slow); GPU ≥6 GB VRAM ideal | **Confirmed** (`ta`, 423.09 hrs) | `CC-BY-NC` (non-commercial) + Higgs Audio 2 + Meta Llama 3 |
| `Serveurperso/OmniVoice-GGUF` | `omnivoice-gguf` | ~659 MB (Q4_K_M) / ~945 MB (Q8_0) | **Best CPU footprint** (RAM-bound) | Same OmniVoice model | `CC-BY-NC-4.0` (non-commercial) + Higgs Audio 2 + Meta Llama 3 |
| `Supertone/supertonic-3` | `supertonic3` | ~400 MB | Fast CPU-only ONNX | 31 languages, 7 presets (no cloning) | `OpenRAIL-M` |

---

## 4. Target Voice — Tamil Female Devotional Storyteller

All daily Reels use **one consistent female devotional narrator** across every scene:
- Warm, gentle, serene, clear, reverent devotional storytelling tone
- Clear Tamil pronunciation + clean English/proper-noun pronunciation
- Natural breathing and pauses between sentences (`380 ms`) and scenes (`500 ms`)
- **Banned permanently:** flat/robotic `edge-tts` voices (`ta-IN-PallaviNeural`, `ta-SG-VenbaNeural`)

---

## 5. Scene-by-Scene Narration Workflow (Phase 7)

Generate audio only (without rendering video scenes):
```bash
.venv/bin/python Indraiya-Punithar/pipeline/build_reel.py \
  --config Indraiya-Punithar/daily_configs/2026-12-30-pope-saint-felix-i.json \
  --provider voicestudio --script-mode tamil --audio-only
```

Regenerate **one** scene while preserving all other approved scene WAVs:
```bash
.venv/bin/python Indraiya-Punithar/pipeline/build_reel.py \
  --config Indraiya-Punithar/daily_configs/2026-12-30-pope-saint-felix-i.json \
  --provider voicestudio --regen-scene scene_03_truth --audio-only
```

Approve a scene after listening:
```bash
.venv/bin/python Indraiya-Punithar/pipeline/build_reel.py \
  --config Indraiya-Punithar/daily_configs/2026-12-30-pope-saint-felix-i.json \
  --approve-scene scene_03_truth
```

Assemble approved narration + unique slow copyright-free music + render final 9:16 Reel:
```bash
.venv/bin/python Indraiya-Punithar/pipeline/build_reel.py \
  --config Indraiya-Punithar/daily_configs/2026-12-30-pope-saint-felix-i.json \
  --provider voicestudio --use-approved-audio
```

---

## 6. Restart & Manage Backend

```bash
# View logs (watch first-run model progress)
docker logs -f indraiya-voicestudio

# Restart cleanly
docker compose -f Indraiya-Punithar/voicestudio/docker-compose.yml \
  --env-file Indraiya-Punithar/.env restart

# Stop (keeps downloaded models & saved voices in indraiya-voicestudio-data)
docker compose -f Indraiya-Punithar/voicestudio/docker-compose.yml \
  --env-file Indraiya-Punithar/.env down
```

---

## 7. Troubleshooting

- **HTTP 401 / 403:** Verify `OMNIVOICE_API_KEY` in `Indraiya-Punithar/.env` matches the key used when starting the container.
- **Slow CPU synthesis:** Expected on 4-vCPU CPU-only hosts (`fp32`). OmniVoice CPU budgets scale automatically (`OMNIVOICE_CPU_GENERATE_TIMEOUT_S`). Test short phrases first and keep generated scene WAVs cached/approved.
- **JSON saved instead of WAV:** `voicestudio_client.py` checks `Content-Type` and probes every file with `ffprobe` automatically, deleting invalid outputs instead of passing them to FFmpeg.
- **Never commit secrets/audio/weights:** `.env`, `output/audio/`, `output/videos/`, `*.gguf`, `*.safetensors`, `*.onnx` are all excluded by `.gitignore`.
