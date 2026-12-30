"""Embed our two local modules in the download so it also works offline."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "docs" / "index.html"


def bundled_demo():
    modules = []
    for name in ("agent.mjs", "agent-chat.mjs"):
        source = (ROOT / "web" / "app" / name).read_text(encoding="utf-8")
        source = source.removeprefix('import {advise, starters} from "./agent.mjs";\n')
        if "</script" in source.lower():
            raise ValueError("Unsafe script delimiter in assistant")
        modules.append(source.replace("export function ", "function ").replace(
            "export async function ", "async function "
        ))
    before, rest = DEMO.read_text(encoding="utf-8").split("// BEGIN SHARED ASSISTANT\n")
    _, after = rest.split("// END SHARED ASSISTANT\n")
    return (before + "// BEGIN SHARED ASSISTANT\n" + "\n".join(modules)
            + "\n// END SHARED ASSISTANT\n" + after)


if __name__ == "__main__":
    DEMO.write_text(bundled_demo(), encoding="utf-8", newline="\n")
