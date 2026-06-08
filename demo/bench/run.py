#!/usr/bin/env /usr/bin/python3
"""Run the full automated quality benchmark:
   fetch dataset -> render all variants -> judge with a LOCAL vision model -> score.

The judge is fully LOCAL: Ollama `gemma4:e4b` (see judge.py) -- no API key, no
network, nothing sent to any cloud model. Each stage is also runnable on its own.
Run with /usr/bin/python3; needs a local Ollama server with a vision model.
"""
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
PY = "/usr/bin/python3"


def stage(name, skip_if=None):
    if skip_if and skip_if():
        print(f"== {name}: already done, skipping ==")
        return
    print(f"== {name} ==")
    subprocess.run([PY, str(HERE / name)], check=True)


def main():
    stage("fetch.py", skip_if=lambda: (HERE / "labels.json").exists())
    stage("render_all.py", skip_if=lambda: (HERE / "rendered").exists())
    stage("judge.py")          # LOCAL Ollama gemma4:e4b (no API key)
    stage("score.py")


if __name__ == "__main__":
    main()
