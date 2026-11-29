"""Writes every system prompt the app can send into a folder, one file each, exactly as sent.

    python -m mi_engine.prompts ../proxy/prompts          (from the engine folder; standard library only)

The shared-key proxy only forwards requests whose system prompt it knows; approve the written files with
`node admin.mjs allow-prompts prompts` in proxy/ after every change of the prompts, the schema
documents, the examples or config.json's example lists.
"""
import json
import os
import sys

from . import CORE

import prompt_text  # noqa: E402  (core module)


def main() -> None:
    out = sys.argv[1] if len(sys.argv) > 1 else "prompts"
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(CORE, "config.json"), encoding="utf-8") as f:
        config = json.load(f)
    prompts = prompt_text.all_prompts(config)
    for old in os.listdir(out):
        if old.endswith(".md"):
            os.remove(os.path.join(out, old))
    for name, text in prompts.items():
        with open(os.path.join(out, name + ".md"), "w", encoding="utf-8", newline="") as f:
            f.write(text)
    print(f"{len(prompts)} prompts written to {os.path.abspath(out)}")


if __name__ == "__main__":
    main()
