#!/usr/bin/env python3
"""Generate or upgrade built-in Bevel-style exercise illustrations.

Usage:
  python3 scripts/generate_exercise_images.py --provider svg      # zero-quota local SVGs (default)
  python3 scripts/generate_exercise_images.py --provider gemini   # uses GEMINI_API_KEY
  python3 scripts/generate_exercise_images.py --provider hf       # uses HF_API_TOKEN (FLUX.1-schnell)
  python3 scripts/generate_exercise_images.py --provider openai   # uses OPENAI_API_KEY (gpt-image-1)
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import exercise_media
import server


def main():
    parser = argparse.ArgumentParser(description="Generate Bevel-style exercise visuals.")
    parser.add_argument("--provider", choices=("svg", "gemini", "hf", "openai"), default="svg")
    parser.add_argument("--out", default="public/exercises")
    args = parser.parse_args()

    os.makedirs(args.out, exist_ok=True)
    if args.provider == "svg":
        created = exercise_media.generate_missing_builtin_svgs(server.EXERCISES_DATABASE, args.out)
        print(f"Generated {len(created)} Bevel SVG illustrations in {args.out}")
        return

    gkey = os.environ.get("GEMINI_API_KEY", "").strip() if args.provider == "gemini" else ""
    saved = 0
    for ex in server.EXERCISES_DATABASE:
        eid = ex["id"]
        jpg_path = os.path.join(args.out, f"{eid}.jpg")
        if os.path.isfile(jpg_path) and os.path.getsize(jpg_path) > 1024:
            continue
        prompt = exercise_media._build_ai_prompt(
            ex.get("name_en", eid),
            ex.get("target_muscles_en", ""),
            ex.get("workout_type", "recovery"),
            ex.get("posture", "standing"),
        )
        raw, ext = exercise_media._try_external_ai_image(prompt, gemini_key=gkey)
        if raw and ext:
            with open(os.path.join(args.out, f"{eid}.{ext}"), "wb") as f:
                f.write(raw)
            saved += 1
            print(f"[AI] {eid}.{ext} ({len(raw)} bytes)")
        else:
            svg_txt = exercise_media.render_bevel_svg(
                ex.get("name_en", eid),
                ex.get("target_muscles_en", ""),
                ex.get("workout_type", "recovery"),
                ex.get("posture", "standing"),
                exercise_id=eid,
            )
            with open(os.path.join(args.out, f"{eid}.svg"), "w", encoding="utf-8") as f:
                f.write(svg_txt)
            print(f"[SVG fallback] {eid}.svg")
    print(f"Done. AI raster images saved: {saved}")


if __name__ == "__main__":
    main()
