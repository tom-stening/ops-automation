# Agent instructions

Shared record: read UNIFIED_STATE.md at the repo root first. It is the one record Claude, Codex, Gemini and ChatGPT all work from. Claim, release and hand off items as its 'How every agent uses this file' section says.

## Shared GPU queue (Tom, 22 Dec 2026)

Every project shares the GPUs on Tom's desktop through one queue, `gpuq`. Start any job there that uses a GPU (model training, local models in Ollama or llama-server, CUDA rendering or transcription) with `gpuq run --name <job> --repo <repo> --commit-gb <GB> -- <command>`. Never start GPU work directly, and never stop another project's job. Run `gpuq status` first to see who holds the GPUs and who is waiting. The rules and options live in `ops/gpu-queue/README.md` in tom-stening/localAgent. Cloud sessions have no GPU, so this applies only to work on the desktop.
