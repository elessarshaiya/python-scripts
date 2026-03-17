from __future__ import annotations

import re
import sys
from pathlib import Path

try:
    from PIL import Image
except Exception:
    print("[ERROR] Pillow is not installed.")
    print("Install it with: python -m pip install pillow")
    sys.exit(1)


def parse_size(text: str) -> tuple[int, int]:
    m = re.fullmatch(r"\s*(\d+)\s*[xX]\s*(\d+)\s*", text)
    if not m:
        raise ValueError("Invalid size format. Example: 32x32")
    w = int(m.group(1))
    h = int(m.group(2))
    if w <= 0 or h <= 0:
        raise ValueError("Width and height must be greater than zero.")
    return w, h


def is_blank_tile(tile: Image.Image) -> bool:
    # Keep all tiles by default.
    # You can add blank-tile filtering here later if needed.
    return False


def split_one(src: Path, tile_w: int, tile_h: int, output_dir: Path | None = None) -> tuple[bool, str]:
    try:
        with Image.open(src) as im:
            im = im.convert("RGBA")
            width, height = im.size

            cols = width // tile_w
            rows = height // tile_h

            if cols <= 0 or rows <= 0:
                return False, f"{src.name}: image is smaller than the tile size"

            if width % tile_w != 0 or height % tile_h != 0:
                print(f"[WARNING] {src.name}: image does not divide evenly. Extra pixels will be ignored.")

            out_base = output_dir if output_dir else (src.parent / f"{src.stem}_split")
            out_base.mkdir(parents=True, exist_ok=True)

            out_count = 0
            for row in range(rows):
                for col in range(cols):
                    left = col * tile_w
                    top = row * tile_h
                    right = left + tile_w
                    bottom = top + tile_h
                    tile = im.crop((left, top, right, bottom))

                    if is_blank_tile(tile):
                        continue

                    out_count += 1
                    out_path = out_base / f"{src.stem}_{row:02d}_{col:02d}.png"
                    tile.save(out_path)

            return True, f"{src.name}: created {out_count} tile(s) -> {out_base}"
    except Exception as e:
        return False, f"{src.name}: error -> {e}"


def ask_input(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except EOFError:
        return ""


def main() -> int:
    print("=== Sprite / Icon Sheet Splitter ===")
    print(f"[INFO] Working folder: {Path.cwd()}")
    print()

    if len(sys.argv) >= 3:
        file_name = sys.argv[1].strip()
        size_text = sys.argv[2].strip()
    else:
        file_name = ask_input("File name (example: icon_wing.dds): ")
        size_text = ask_input("Tile size (example: 32x32): ")

    if not file_name:
        print("[ERROR] File name cannot be empty.")
        return 1

    try:
        tile_w, tile_h = parse_size(size_text)
    except Exception as e:
        print(f"[ERROR] {e}")
        return 1

    src = Path.cwd() / file_name
    if not src.exists():
        print(f"[ERROR] File not found: {src}")
        return 1

    ok, msg = split_one(src, tile_w, tile_h)
    print(("[OK]   " if ok else "[FAIL] ") + msg)
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
