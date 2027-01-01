r"""Download official GGUF weights to D:\yxc18\ollama_models\gguf and import into local Ollama.

This avoids Ollama's strict TUN Fake-IP redirect check without requiring any proxy changes.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
import httpx

OLLAMA_EXE = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
MODELS_ROOT = Path(r"D:\yxc18\ollama_models")
GGUF_DIR = MODELS_ROOT / "gguf"

MODELS = [
    {
        "ollama_name": "bge-m3",
        "filename": "bge-m3-Q4_K_M.gguf",
        "urls": [
            "https://hf-mirror.com/gpustack/bge-m3-GGUF/resolve/main/bge-m3-Q4_K_M.gguf",
            "https://huggingface.co/gpustack/bge-m3-GGUF/resolve/main/bge-m3-Q4_K_M.gguf",
        ],
        "modelfile": "FROM {gguf_path}\n",
    },
    {
        "ollama_name": "qwen2.5:3b",
        "filename": "qwen2.5-3b-instruct-q4_k_m.gguf",
        "urls": [
            "https://hf-mirror.com/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/main/qwen2.5-3b-instruct-q4_k_m.gguf",
            "https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/main/qwen2.5-3b-instruct-q4_k_m.gguf",
        ],
        "modelfile": (
            "FROM {gguf_path}\n"
            'TEMPLATE """{{- if .System }}<|im_start|>system\n'
            "{{ .System }}<|im_end|>\n"
            "{{- end }}\n"
            "{{- range .Messages }}\n"
            "<|im_start|>{{ .Role }}\n"
            "{{ .Content }}<|im_end|>\n"
            "{{- end }}\n"
            '<|im_start|>assistant\n"""\n'
            'PARAMETER stop "<|im_start|>"\n'
            'PARAMETER stop "<|im_end|>"\n'
            "PARAMETER temperature 0.2\n"
        ),
    },
]


def download_file(urls: list[str], dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    for url in urls:
        try:
            existing = dest.stat().st_size if dest.exists() else 0
            headers = {"Range": f"bytes={existing}-"} if existing > 0 else {}
            with httpx.Client(follow_redirects=True, timeout=60.0) as client:
                with client.stream("GET", url, headers=headers) as r:
                    if r.status_code == 416:
                        print(f"[OK] Already fully downloaded: {dest.name}")
                        return
                    r.raise_for_status()
                    is_resume = r.status_code == 206
                    total = int(r.headers.get("content-length", 0)) + (existing if is_resume else 0)
                    mode = "ab" if is_resume else "wb"
                    downloaded = existing if is_resume else 0
                    print(f"[DL] {dest.name} from {url} (total ~{total / (1024*1024):.1f} MB)")
                    last_pct = -1
                    with open(dest, mode) as f:
                        for chunk in r.iter_bytes(chunk_size=1024 * 1024):
                            if not chunk:
                                continue
                            f.write(chunk)
                            downloaded += len(chunk)
                            if total > 0:
                                pct = int(downloaded * 100 / total)
                                if pct >= last_pct + 10:
                                    print(f"     {dest.name}: {pct}% ({downloaded / (1024*1024):.1f}/{total / (1024*1024):.1f} MB)", flush=True)
                                    last_pct = pct
            print(f"[OK] Finished downloading {dest.name}")
            return
        except Exception as e:
            print(f"[WARN] Failed from {url}: {e}", flush=True)
    raise RuntimeError(f"All mirrors failed for {dest.name}")


def ensure_ollama_server(env: dict[str, str]) -> subprocess.Popen | None:
    try:
        r = httpx.get("http://127.0.0.1:11434/api/tags", timeout=2.0)
        if r.status_code == 200:
            print("[OK] Ollama server already running.", flush=True)
            return None
    except Exception:
        pass
    print("[START] Launching local ollama serve with OLLAMA_MODELS=" + env["OLLAMA_MODELS"], flush=True)
    proc = subprocess.Popen(
        [str(OLLAMA_EXE), "serve"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(30):
        try:
            r = httpx.get("http://127.0.0.1:11434/api/tags", timeout=1.5)
            if r.status_code == 200:
                print("[OK] Ollama server is ready.", flush=True)
                return proc
        except Exception:
            time.sleep(0.5)
    raise RuntimeError("Failed to start local ollama serve")


def main() -> None:
    env = os.environ.copy()
    env["OLLAMA_MODELS"] = str(MODELS_ROOT)
    server_proc = ensure_ollama_server(env)
    try:
        for spec in MODELS:
            gguf_path = GGUF_DIR / spec["filename"]
            download_file(spec["urls"], gguf_path)

            modelfile_path = GGUF_DIR / f"Modelfile.{spec['ollama_name'].replace(':', '_')}"
            modelfile_path.write_text(
                spec["modelfile"].format(gguf_path=str(gguf_path)),
                encoding="utf-8",
            )
            print(f"[IMPORT] Running ollama create {spec['ollama_name']} ...", flush=True)
            res = subprocess.run(
                [str(OLLAMA_EXE), "create", spec["ollama_name"], "-f", str(modelfile_path)],
                env=env,
                capture_output=True,
                text=True,
            )
            if res.returncode != 0:
                print(res.stdout)
                print(res.stderr, file=sys.stderr)
                raise RuntimeError(f"ollama create failed for {spec['ollama_name']}")
            print(f"[OK] Imported {spec['ollama_name']} into Ollama!", flush=True)

            # Clean up raw gguf + modelfile after Ollama copied blob into D:\yxc18\ollama_models\blobs
            try:
                gguf_path.unlink(missing_ok=True)
                modelfile_path.unlink(missing_ok=True)
            except Exception:
                pass

        print("\n=== ollama list ===")
        subprocess.run([str(OLLAMA_EXE), "list"], env=env, check=False)
    finally:
        if server_proc is not None:
            server_proc.terminate()


if __name__ == "__main__":
    main()
