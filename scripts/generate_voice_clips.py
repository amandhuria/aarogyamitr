"""Generate pre-rendered neural TTS MP3 clips for AarogyaMitr exercises.

Free-tier default: Google Cloud TTS Neural2 (1M free chars/month) via GOOGLE_TTS_API_KEY.
Optional paid upgrade: Sarvam AI Bulbul (--provider sarvam) via SARVAM_API_KEY.

Usage:
  GOOGLE_TTS_API_KEY=... python3 scripts/generate_voice_clips.py --provider google --langs en,hi
  SARVAM_API_KEY=... python3 scripts/generate_voice_clips.py --provider sarvam --langs en,hi
"""
import argparse
import base64
import json
import os
import sys
import urllib.request

SCRIPTS_PATH = os.path.join(os.path.dirname(__file__), "..", "public", "audio", "scripts.json")
OUT_DIR = os.path.join(os.path.dirname(__file__), "..", "public", "audio")

GOOGLE_VOICES = {
    "en": ("en-IN", "en-IN-Neural2-A"),
    "hi": ("hi-IN", "hi-IN-Neural2-A"),
}
SARVAM_SPEAKERS = {
    "en": ("en-IN", "meera"),
    "hi": ("hi-IN", "meera"),
}


def synth_google(text, lang, api_key):
    lang_code, voice_name = GOOGLE_VOICES[lang]
    body = json.dumps({
        "input": {"text": text},
        "voice": {"languageCode": lang_code, "name": voice_name},
        "audioConfig": {"audioEncoding": "MP3", "speakingRate": 0.90, "pitch": 0.0},
    }).encode("utf-8")
    req = urllib.request.Request(
        f"https://texttospeech.googleapis.com/v1/text:synthesize?key={api_key}",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        res = json.loads(resp.read().decode("utf-8"))
        return base64.b64decode(res["audioContent"])


def synth_sarvam(text, lang, api_key):
    lang_code, speaker = SARVAM_SPEAKERS[lang]
    body = json.dumps({
        "inputs": [text],
        "target_language_code": lang_code,
        "speaker": speaker,
        "pace": 0.90,
        "enable_preprocessing": True,
        "model": "bulbul:v2",
    }).encode("utf-8")
    req = urllib.request.Request(
        "https://api.sarvam.ai/text-to-speech",
        data=body,
        headers={"Content-Type": "application/json", "api-subscription-key": api_key},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        res = json.loads(resp.read().decode("utf-8"))
        return base64.b64decode(res["audios"][0])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", choices=("google", "sarvam"), default="google")
    ap.add_argument("--langs", default="en,hi")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    langs = [x.strip() for x in args.langs.split(",") if x.strip() in ("en", "hi")]
    with open(SCRIPTS_PATH, "r", encoding="utf-8") as f:
        catalog = json.load(f)

    scripts = catalog.get("scripts") or {}
    if args.dry_run:
        total_chars = sum(len(v.get(lang, "")) for v in scripts.values() for lang in langs)
        print(f"DRY RUN: {len(scripts)} scripts x {len(langs)} langs = {total_chars} characters total (provider={args.provider}).")
        return

    api_key = os.environ.get("GOOGLE_TTS_API_KEY" if args.provider == "google" else "SARVAM_API_KEY", "").strip()
    if not api_key:
        sys.exit(f"Missing {'GOOGLE_TTS_API_KEY' if args.provider == 'google' else 'SARVAM_API_KEY'} environment variable.")

    for lang in langs:
        os.makedirs(os.path.join(OUT_DIR, lang), exist_ok=True)
    generated = 0
    for sid, entry in scripts.items():
        for lang in langs:
            txt = (entry.get(lang) or "").replace("[pause 2s]", "... ").replace("[pause 1s]", ".. ").strip()
            if not txt:
                continue
            out_path = os.path.join(OUT_DIR, lang, f"{sid}.mp3")
            audio = synth_google(txt, lang, api_key) if args.provider == "google" else synth_sarvam(txt, lang, api_key)
            with open(out_path, "wb") as wf:
                wf.write(audio)
            generated += 1
            print(f"  wrote {out_path} ({len(audio)} bytes)")
    print(f"Done: {generated} MP3 clips generated.")


if __name__ == "__main__":
    main()
