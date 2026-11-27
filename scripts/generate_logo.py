"""OpenRouter の画像生成モデルでアプリのロゴ（発光する波形）を作る。

使い方:
    python scripts/generate_logo.py <config.json か APIキーの入った環境変数 OPENROUTER_API_KEY> <出力PNG>
config.json は {"api_key": "..."} を含むファイル。背景は黒で生成し、画面では「スクリーン」合成で黒を消す。
"""

from __future__ import annotations

import base64
import json
import os
import sys
import urllib.request

MODEL = "google/gemini-2.5-flash-image"
PROMPT = (
    "App logo icon, square, pure black background (#000000). A single glowing neon audio waveform glyph: "
    "vertical bars of varying height arranged symmetrically like a sound wave, electric cyan to bright blue "
    "gradient, soft bloom glow, centered, crisp edges, no text, no letters, no frame, no circle, flat black "
    "background, minimal, high contrast."
)


def main() -> int:
    src, out = sys.argv[1], sys.argv[2]
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        with open(src, encoding="utf-8") as f:
            key = json.load(f)["api_key"]
    body = json.dumps({
        "model": MODEL,
        "modalities": ["image", "text"],
        "messages": [{"role": "user", "content": PROMPT}],
    }).encode()
    req = urllib.request.Request("https://openrouter.ai/api/v1/chat/completions", data=body, headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json",
        "User-Agent": "audio-mix-studio-logo/1.0",
    })
    with urllib.request.urlopen(req, timeout=180) as r:
        data = json.load(r)
    images = data["choices"][0]["message"].get("images") or []
    if not images:
        print("画像が返りませんでした:", json.dumps(data)[:500])
        return 1
    url = images[0]["image_url"]["url"]
    raw = base64.b64decode(url.split(",", 1)[1])
    with open(out, "wb") as f:
        f.write(raw)
    print("saved", out, len(raw))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
