"""Zero-quota Bevel-style exercise visual generator & multi-provider cached resolver.

Generates studio-lit 4:3 anatomical SVG illustrations (~3-6 KB, zero text, zero scripts)
matching the AarogyaMitr/Bevel design system (#F6F8F7 backdrop, matte slate figure,
neem teal #0F766E active muscle highlights, turmeric amber #E8A317 peak activation,
subtle directional movement arrows).

For newly created custom exercises:
  1. Checks local persistent cache first (0 API calls).
  2. Optionally tries external AI raster providers (Gemini/Imagen, HuggingFace FLUX, OpenAI)
     if enabled and keys are configured.
  3. Always falls back to the guaranteed zero-quota local Bevel SVG renderer and caches
     it permanently so the image is never regenerated twice.
"""
import base64
import json
import os
import re
import threading
import time
import urllib.request


_BG = "#F6F8F7"
_NEEM = "#0F766E"
_AMBER = "#E8A317"
_CHAIR_FILL = "#DDE4EA"
_CHAIR_STROKE = "#BAC6D1"

SVG_VERSION_MARKER = "bevel-svg-v2"
_GEMINI_IMG_CACHE_LOCK = threading.Lock()
_GEMINI_IMG_MODEL_CACHE = {"ts": 0.0, "imagen": [], "gemini": [], "error": ""}
LAST_IMAGE_GEN_STATUS = {"provider": "", "model": "", "ok": False, "detail": ""}


def is_current_svg(path):
    """Return True if an SVG file contains the current version marker."""
    try:
        with open(path, "rb") as f:
            head = f.read(512)
        return SVG_VERSION_MARKER.encode("ascii") in head
    except Exception:
        return False


def slugify_exercise(name):
    s = re.sub(r"[^a-z0-9]+", "_", str(name or "").lower()).strip("_")[:56]
    return s if len(s) >= 2 else "custom_exercise"


def _svg_shell(body, defs_extra=""):
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 480" width="640" height="480" role="img" aria-label="Exercise illustration">
  <!-- {SVG_VERSION_MARKER} -->
  <defs>
    <radialGradient id="floorShadow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#1B2A41" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="#1B2A41" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="bodyGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#C4CFD8"/>
      <stop offset="55%" stop-color="#9BAABA"/>
      <stop offset="100%" stop-color="#768799"/>
    </linearGradient>
    <linearGradient id="headGrad" x1="25%" y1="15%" x2="80%" y2="90%">
      <stop offset="0%" stop-color="#CDD7DF"/>
      <stop offset="100%" stop-color="#7F90A2"/>
    </linearGradient>
    <radialGradient id="muscleGlow" cx="50%" cy="45%" r="55%">
      <stop offset="0%" stop-color="{_AMBER}" stop-opacity="0.92"/>
      <stop offset="48%" stop-color="{_NEEM}" stop-opacity="0.90"/>
      <stop offset="100%" stop-color="{_NEEM}" stop-opacity="0.08"/>
    </radialGradient>
    <radialGradient id="tealGlow" cx="50%" cy="50%" r="55%">
      <stop offset="0%" stop-color="{_NEEM}" stop-opacity="0.88"/>
      <stop offset="100%" stop-color="{_NEEM}" stop-opacity="0.05"/>
    </radialGradient>
    <marker id="arrowTeal" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
      <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="{_NEEM}"/>
    </marker>
    {defs_extra}
  </defs>
  <rect width="640" height="480" fill="{_BG}"/>
  <ellipse cx="320" cy="408" rx="165" ry="20" fill="url(#floorShadow)"/>
  {body}
</svg>
'''


def _chair_side(x=245, y=250):
    return f'''
    <g fill="{_CHAIR_FILL}" stroke="{_CHAIR_STROKE}" stroke-width="2.5" stroke-linejoin="round">
      <rect x="{x}" y="{y-108}" width="18" height="118" rx="6"/>
      <rect x="{x}" y="{y}" width="112" height="18" rx="6"/>
      <rect x="{x+10}" y="{y+18}" width="12" height="132" rx="4"/>
      <rect x="{x+90}" y="{y+18}" width="12" height="132" rx="4"/>
    </g>'''


def _chair_front(x=250, y=256):
    return f'''
    <g fill="{_CHAIR_FILL}" stroke="{_CHAIR_STROKE}" stroke-width="2.5" stroke-linejoin="round">
      <rect x="{x+8}" y="{y-102}" width="124" height="86" rx="14"/>
      <rect x="{x}" y="{y}" width="140" height="18" rx="6"/>
      <rect x="{x+14}" y="{y+18}" width="12" height="128" rx="4"/>
      <rect x="{x+114}" y="{y+18}" width="12" height="128" rx="4"/>
    </g>'''


def _limb(x1, y1, x2, y2, w=24):
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="url(#bodyGrad)" stroke-width="{w}" stroke-linecap="round"/>'


def _glow(cx, cy, rx, ry=None, rot=0):
    ry = ry if ry is not None else rx
    tr = f' transform="rotate({rot} {cx} {cy})"' if rot else ""
    return f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="url(#muscleGlow)"{tr}/>'


def _tglow(cx, cy, rx, ry=None, rot=0):
    ry = ry if ry is not None else rx
    tr = f' transform="rotate({rot} {cx} {cy})"' if rot else ""
    return f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="url(#tealGlow)"{tr}/>'


def _arrow(d):
    return f'<path d="{d}" fill="none" stroke="{_NEEM}" stroke-width="4" stroke-linecap="round" marker-end="url(#arrowTeal)"/>'


def _head(cx, cy, r=24):
    return f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="url(#headGrad)"/>'


def _pose_road_cycling():
    return _svg_shell(f'''
    <g stroke="#516170" stroke-width="5" fill="none" stroke-linecap="round" stroke-linejoin="round">
      <circle cx="215" cy="332" r="64" stroke="#8C9CAD" stroke-width="6"/>
      <circle cx="215" cy="332" r="56" stroke="#D1DBE3" stroke-width="2"/>
      <circle cx="430" cy="332" r="64" stroke="#8C9CAD" stroke-width="6"/>
      <circle cx="430" cy="332" r="56" stroke="#D1DBE3" stroke-width="2"/>
      <path d="M 215 332 L 305 332 L 392 252 L 268 252 Z"/>
      <path d="M 305 332 L 268 228 L 246 228"/>
      <path d="M 430 332 L 386 218 L 418 214"/>
    </g>
    <g>
      {_limb(272, 224, 336, 152, 42)}
      {_limb(336, 152, 398, 212, 20)}
      {_limb(274, 232, 326, 274, 26)}
      {_limb(326, 274, 314, 344, 20)}
      {_limb(266, 230, 300, 292, 26)}
      {_limb(300, 292, 294, 356, 20)}
      {_head(362, 122, 23)}
      {_glow(302, 254, 26, 16, 36)}
      {_glow(320, 312, 15, 24, -8)}
      {_tglow(284, 266, 22, 14, 52)}
      {_arrow("M 332 372 A 42 42 0 1 1 356 320")}
      {_arrow("M 455 215 L 515 215")}
    </g>''')


def _pose_bodyweight_squat():
    return _svg_shell(f'''
    <g>
      {_limb(278, 218, 318, 134, 46)}
      {_limb(286, 226, 362, 242, 28)}
      {_limb(362, 242, 352, 376, 24)}
      {_limb(274, 228, 344, 254, 26)}
      {_limb(344, 254, 334, 376, 22)}
      {_limb(318, 148, 412, 168, 20)}
      {_head(326, 100, 24)}
      <line x1="336" y1="384" x2="386" y2="384" stroke="url(#bodyGrad)" stroke-width="14" stroke-linecap="round"/>
      {_glow(324, 236, 32, 18, 12)}
      {_glow(286, 232, 24, 20)}
      {_tglow(356, 304, 16, 28)}
      {_arrow("M 218 205 L 218 282")}
      {_arrow("M 200 282 L 200 205")}
    </g>''')


def _pose_supported_mini_squat():
    return _svg_shell(f'''
    {_chair_side(350, 252)}
    <g>
      {_limb(250, 224, 280, 140, 44)}
      {_limb(280, 152, 354, 162, 18)}
      {_limb(254, 232, 298, 268, 26)}
      {_limb(298, 268, 286, 382, 22)}
      {_limb(246, 232, 282, 272, 24)}
      {_limb(282, 272, 274, 382, 20)}
      {_head(290, 106, 23)}
      <line x1="274" y1="388" x2="314" y2="388" stroke="url(#bodyGrad)" stroke-width="13" stroke-linecap="round"/>
      {_glow(276, 252, 24, 18, 30)}
      {_tglow(244, 234, 20, 18)}
      {_arrow("M 188 212 L 188 272")}
      {_arrow("M 170 272 L 170 212")}
    </g>''')


def _pose_tempo_walk_jog():
    return _svg_shell(f'''
    <g>
      {_limb(292, 228, 336, 134, 42)}
      {_limb(332, 152, 388, 184, 19)}
      {_limb(388, 184, 412, 144, 17)}
      {_limb(318, 156, 262, 186, 19)}
      {_limb(262, 186, 282, 226, 17)}
      {_limb(296, 234, 368, 286, 25)}
      {_limb(368, 286, 344, 376, 20)}
      {_limb(286, 232, 236, 302, 24)}
      {_limb(236, 302, 184, 342, 19)}
      {_head(348, 100, 23)}
      {_glow(332, 262, 26, 14, 34)}
      {_glow(324, 166, 22, 18)}
      {_tglow(254, 284, 18, 28, 28)}
      {_tglow(356, 330, 14, 24, 12)}
      {_arrow("M 218 390 L 420 390")}
      {_arrow("M 412 108 Q 456 118 474 148")}
    </g>''')


def _pose_gentle_stair_tap():
    return _svg_shell(f'''
    <rect x="318" y="346" width="132" height="52" rx="8" fill="{_CHAIR_FILL}" stroke="{_CHAIR_STROKE}" stroke-width="2.5"/>
    <line x1="210" y1="154" x2="210" y2="398" stroke="#BAC6D1" stroke-width="10" stroke-linecap="round"/>
    <line x1="176" y1="168" x2="262" y2="168" stroke="#BAC6D1" stroke-width="8" stroke-linecap="round"/>
    <g>
      {_limb(274, 218, 280, 130, 42)}
      {_limb(272, 152, 222, 170, 18)}
      {_limb(276, 226, 272, 382, 24)}
      {_limb(282, 228, 344, 274, 24)}
      {_limb(344, 274, 358, 338, 20)}
      {_head(284, 96, 23)}
      {_glow(316, 252, 24, 15, 34)}
      {_glow(352, 312, 14, 20)}
      {_tglow(274, 326, 15, 26)}
      {_arrow("M 312 368 Q 378 292 388 334")}
    </g>''')


def _pose_light_band_row():
    return _svg_shell(f'''
    {_chair_side(215, 254)}
    <line x1="486" y1="226" x2="486" y2="398" stroke="#BAC6D1" stroke-width="12" stroke-linecap="round"/>
    <line x1="306" y1="230" x2="482" y2="230" stroke="{_NEEM}" stroke-width="6" stroke-linecap="round"/>
    <g>
      {_limb(270, 244, 276, 146, 44)}
      {_limb(276, 162, 244, 214, 21)}
      {_limb(244, 214, 312, 230, 19)}
      {_limb(274, 250, 356, 252, 26)}
      {_limb(356, 252, 358, 380, 22)}
      {_head(282, 112, 23)}
      {_glow(256, 178, 20, 28)}
      {_glow(274, 218, 20, 14)}
      {_tglow(278, 192, 16, 20)}
      {_arrow("M 366 202 L 296 202")}
      {_arrow("M 232 184 L 194 184")}
    </g>''')


def _pose_wall_angel_glide():
    return _svg_shell(f'''
    <rect x="210" y="54" width="220" height="346" rx="14" fill="#E8EEF2" stroke="#CFD9E2" stroke-width="2.5"/>
    <g>
      {_limb(320, 234, 320, 134, 52)}
      {_limb(308, 240, 294, 382, 24)}
      {_limb(332, 240, 346, 382, 24)}
      {_limb(294, 150, 238, 146, 19)}
      {_limb(238, 146, 238, 92, 17)}
      {_limb(346, 150, 402, 146, 19)}
      {_limb(402, 146, 402, 92, 17)}
      {_head(320, 100, 23)}
      {_glow(296, 156, 22, 16)}
      {_glow(344, 156, 22, 16)}
      {_tglow(320, 180, 28, 30)}
      {_arrow("M 218 176 L 218 106")}
      {_arrow("M 422 176 L 422 106")}
    </g>''')


def _pose_side_leg_lift():
    return _svg_shell(f'''
    {_chair_front(150, 260)}
    <g>
      {_limb(338, 228, 338, 134, 46)}
      {_limb(314, 150, 250, 176, 18)}
      {_limb(362, 150, 392, 210, 18)}
      {_limb(324, 234, 322, 384, 24)}
      {_limb(352, 234, 456, 306, 24)}
      {_head(338, 100, 23)}
      {_glow(372, 242, 24, 18, 22)}
      {_glow(412, 274, 28, 14, 35)}
      {_tglow(322, 326, 15, 28)}
      {_arrow("M 406 368 Q 478 360 478 292")}
    </g>''')


def _pose_single_leg_stand():
    return _svg_shell(f'''
    {_chair_front(154, 260)}
    <g>
      {_limb(346, 228, 346, 134, 46)}
      {_limb(322, 150, 256, 178, 18)}
      {_limb(370, 150, 412, 204, 18)}
      {_limb(334, 236, 334, 386, 24)}
      {_limb(362, 236, 404, 294, 22)}
      {_limb(404, 294, 380, 346, 19)}
      {_head(346, 100, 23)}
      {_glow(334, 336, 18, 28)}
      {_glow(334, 382, 20, 12)}
      {_tglow(346, 214, 22, 14)}
      {_arrow("M 294 342 A 42 42 0 0 0 294 378")}
      {_arrow("M 374 342 A 42 42 0 0 1 374 378")}
    </g>''')


def _pose_seated_cat_cow():
    return _svg_shell(f'''
    {_chair_side(236, 254)}
    <g>
      <path d="M 288 246 Q 318 192 292 140" fill="none" stroke="url(#bodyGrad)" stroke-width="44" stroke-linecap="round"/>
      {_limb(300, 160, 366, 236, 20)}
      {_limb(292, 250, 376, 250, 26)}
      {_limb(376, 250, 376, 380, 22)}
      {_head(308, 108, 23)}
      {_glow(300, 194, 18, 36, 16)}
      {_tglow(322, 174, 18, 22)}
      {_arrow("M 228 198 Q 204 168 232 142")}
      {_arrow("M 350 132 Q 382 162 356 192")}
    </g>''')


def _pose_seated_chest_opener():
    return _svg_shell(f'''
    {_chair_front(250, 258)}
    <g>
      {_limb(320, 240, 320, 140, 54)}
      {_limb(298, 248, 276, 378, 24)}
      {_limb(342, 248, 364, 378, 24)}
      {_limb(290, 158, 226, 178, 20)}
      {_limb(226, 178, 214, 128, 17)}
      {_limb(350, 158, 414, 178, 20)}
      {_limb(414, 178, 426, 128, 17)}
      {_head(320, 102, 23)}
      {_glow(320, 166, 34, 22)}
      {_tglow(284, 156, 18, 14)}
      {_tglow(356, 156, 18, 14)}
      {_arrow("M 206 160 L 154 160")}
      {_arrow("M 434 160 L 486 160")}
    </g>''')


def _pose_seated_marching():
    return _svg_shell(f'''
    {_chair_side(236, 254)}
    <g>
      {_limb(286, 244, 286, 142, 44)}
      {_limb(286, 160, 266, 224, 19)}
      {_limb(290, 250, 368, 250, 26)}
      {_limb(368, 250, 368, 380, 22)}
      {_limb(296, 242, 372, 200, 26)}
      {_limb(372, 200, 384, 314, 21)}
      {_head(290, 108, 23)}
      {_glow(332, 220, 28, 16, -24)}
      {_tglow(296, 218, 20, 16)}
      {_arrow("M 426 264 L 426 196")}
      {_arrow("M 448 206 L 448 274")}
    </g>''')


def _pose_seated_leg_slides():
    return _svg_shell(f'''
    {_chair_side(222, 252)}
    <g>
      {_limb(274, 242, 276, 140, 44)}
      {_limb(276, 160, 254, 236, 19)}
      {_limb(278, 248, 354, 248, 25)}
      {_limb(354, 248, 354, 380, 21)}
      {_limb(282, 248, 374, 288, 25)}
      {_limb(374, 288, 456, 374, 20)}
      {_head(280, 106, 23)}
      {_glow(330, 278, 30, 16, 24)}
      {_tglow(412, 330, 22, 13, 44)}
      {_arrow("M 378 394 L 474 394")}
    </g>''')


def _pose_seated_hamstring_stretch():
    return _svg_shell(f'''
    {_chair_side(206, 252)}
    <g>
      {_limb(274, 244, 306, 146, 44)}
      {_limb(300, 168, 352, 228, 19)}
      {_limb(276, 248, 344, 250, 24)}
      {_limb(344, 250, 344, 380, 20)}
      {_limb(280, 248, 380, 302, 25)}
      {_limb(380, 302, 466, 376, 20)}
      {_head(322, 112, 23)}
      {_glow(334, 286, 34, 15, 28)}
      {_glow(424, 344, 28, 13, 40)}
      {_arrow("M 342 134 Q 388 156 398 202")}
    </g>''')


def _pose_seated_hip_abduction():
    return _svg_shell(f'''
    {_chair_front(248, 258)}
    <path d="M 244 300 Q 320 314 396 300" fill="none" stroke="{_NEEM}" stroke-width="11" stroke-linecap="round" opacity="0.85"/>
    <g>
      {_limb(320, 242, 320, 142, 54)}
      {_limb(294, 166, 272, 242, 19)}
      {_limb(346, 166, 368, 242, 19)}
      {_limb(296, 248, 246, 316, 26)}
      {_limb(246, 316, 246, 384, 22)}
      {_limb(344, 248, 394, 316, 26)}
      {_limb(394, 316, 394, 384, 22)}
      {_head(320, 102, 23)}
      {_glow(274, 252, 24, 20)}
      {_glow(366, 252, 24, 20)}
      {_arrow("M 224 294 L 166 294")}
      {_arrow("M 416 294 L 474 294")}
    </g>''')


def _pose_wrist_finger_mobility():
    return _svg_shell(f'''
    <g>
      {_limb(320, 320, 320, 178, 86)}
      {_head(320, 114, 38)}
      {_limb(262, 206, 208, 264, 32)}
      {_limb(208, 264, 236, 224, 26)}
      {_limb(378, 206, 432, 264, 32)}
      {_limb(432, 264, 404, 224, 26)}
      <circle cx="242" cy="204" r="24" fill="url(#bodyGrad)"/>
      <circle cx="398" cy="204" r="24" fill="url(#bodyGrad)"/>
      <g stroke="url(#bodyGrad)" stroke-width="8" stroke-linecap="round">
        <line x1="224" y1="194" x2="200" y2="176"/><line x1="234" y1="184" x2="220" y2="156"/>
        <line x1="246" y1="182" x2="246" y2="150"/><line x1="258" y1="188" x2="270" y2="160"/>
        <line x1="416" y1="194" x2="440" y2="176"/><line x1="406" y1="184" x2="420" y2="156"/>
        <line x1="394" y1="182" x2="394" y2="150"/><line x1="382" y1="188" x2="370" y2="160"/>
      </g>
      {_glow(240, 210, 36, 30)}
      {_glow(400, 210, 36, 30)}
      {_arrow("M 184 236 A 42 42 0 0 1 206 146")}
      {_arrow("M 456 236 A 42 42 0 0 0 434 146")}
    </g>''')


def _pose_box_breathing():
    return _svg_shell(f'''
    {_chair_front(250, 258)}
    <rect x="190" y="76" width="260" height="220" rx="28" fill="none" stroke="{_NEEM}" stroke-width="3" stroke-dasharray="10 8" opacity="0.48"/>
    {_arrow("M 262 76 L 378 76")}
    {_arrow("M 450 132 L 450 240")}
    {_arrow("M 378 296 L 262 296")}
    {_arrow("M 190 240 L 190 132")}
    <g>
      {_limb(320, 240, 320, 144, 52)}
      {_limb(294, 166, 278, 244, 19)}
      {_limb(346, 166, 362, 244, 19)}
      {_limb(298, 250, 274, 378, 24)}
      {_limb(342, 250, 366, 378, 24)}
      {_head(320, 106, 23)}
      {_glow(320, 186, 34, 32)}
    </g>''')


def _pose_plank_core():
    return _svg_shell(f'''
    <rect x="115" y="346" width="410" height="12" rx="6" fill="#DCE5EC"/>
    <g>
      {_limb(190, 286, 330, 260, 44)}
      {_limb(330, 260, 456, 332, 24)}
      {_limb(200, 294, 200, 340, 19)}
      {_limb(200, 340, 248, 340, 17)}
      {_head(158, 264, 23)}
      {_glow(274, 274, 46, 18, -10)}
      {_tglow(206, 300, 22, 16)}
      {_arrow("M 248 214 L 338 214")}
    </g>''')


def _pose_swimming():
    return _svg_shell(f'''
    <g stroke="{_NEEM}" stroke-width="3" fill="none" opacity="0.32">
      <path d="M 90 280 Q 150 264 210 280 T 330 280 T 450 280 T 550 280"/>
      <path d="M 110 314 Q 170 298 230 314 T 350 314 T 470 314 T 530 314"/>
    </g>
    <g>
      {_limb(250, 246, 368, 244, 42)}
      {_limb(242, 246, 148, 224, 22)}
      {_limb(244, 252, 168, 274, 20)}
      {_limb(368, 238, 462, 206, 18)}
      {_limb(366, 252, 314, 292, 18)}
      {_head(396, 228, 22)}
      {_glow(326, 244, 34, 18)}
      {_tglow(196, 242, 32, 18)}
      {_arrow("M 432 162 Q 486 168 518 206")}
    </g>''')


def _pose_forward_lunge():
    """Side-view athletic split-stance forward lunge (front knee ~90 deg, back knee lowered)."""
    return _svg_shell(f'''
    <!-- pose:forward_lunge -->
    <g>
      <!-- Back leg (trailing, lowered knee) -->
      {_limb(292, 232, 224, 314, 24)}
      {_limb(224, 314, 166, 376, 20)}
      <line x1="152" y1="382" x2="180" y2="382" stroke="url(#bodyGrad)" stroke-width="13" stroke-linecap="round"/>
      <!-- Upright torso -->
      {_limb(298, 228, 304, 130, 44)}
      <!-- Front leg (leading, bent ~90 degrees) -->
      {_limb(306, 228, 396, 250, 26)}
      {_limb(396, 250, 396, 374, 22)}
      <line x1="384" y1="382" x2="432" y2="382" stroke="url(#bodyGrad)" stroke-width="14" stroke-linecap="round"/>
      <!-- Arms bent gently at hips/sides for balance -->
      {_limb(302, 146, 268, 198, 18)}
      {_limb(268, 198, 294, 224, 16)}
      {_limb(308, 146, 344, 196, 18)}
      {_limb(344, 196, 326, 224, 16)}
      {_head(308, 94, 23)}
      <!-- Primary muscle glows: front quad, glute, and trailing thigh -->
      {_glow(352, 240, 32, 18, 12)}
      {_glow(294, 228, 24, 20)}
      {_tglow(258, 276, 28, 16, -48)}
      <!-- Vertical descent & rise arrows -->
      {_arrow("M 468 206 L 468 290")}
      {_arrow("M 488 290 L 488 206")}
    </g>''')


def _pose_pushup_floor():
    """Diagonal athletic floor push-up pose with chest/triceps/shoulder activation."""
    return _svg_shell(f'''
    <!-- pose:pushup_floor -->
    <rect x="110" y="352" width="420" height="12" rx="6" fill="#DCE5EC"/>
    <g>
      <!-- Straight torso & legs -->
      {_limb(216, 266, 352, 304, 42)}
      {_limb(352, 304, 482, 344, 24)}
      <line x1="478" y1="344" x2="500" y2="352" stroke="url(#bodyGrad)" stroke-width="14" stroke-linecap="round"/>
      <!-- Bent arms supporting chest -->
      {_limb(226, 270, 200, 306, 20)}
      {_limb(200, 306, 214, 348, 18)}
      {_head(178, 248, 22)}
      {_glow(232, 272, 28, 18, 15)}
      {_glow(214, 294, 18, 22)}
      {_tglow(318, 294, 36, 14, 15)}
      {_arrow("M 262 204 L 262 260")}
      {_arrow("M 282 260 L 282 204")}
    </g>''')


def _pose_glute_bridge():
    """Supine glute bridge on mat with shoulders grounded and hips lifted."""
    return _svg_shell(f'''
    <!-- pose:glute_bridge -->
    <rect x="110" y="352" width="420" height="12" rx="6" fill="#DCE5EC"/>
    <g>
      <!-- Grounded head and shoulders -->
      {_head(160, 326, 22)}
      {_limb(194, 336, 316, 268, 42)}
      <!-- Bent knees down to feet -->
      {_limb(316, 268, 412, 244, 26)}
      {_limb(412, 244, 446, 344, 22)}
      <line x1="436" y1="348" x2="478" y2="348" stroke="url(#bodyGrad)" stroke-width="13" stroke-linecap="round"/>
      <!-- Arm flat along mat -->
      {_limb(204, 342, 322, 346, 16)}
      {_glow(318, 270, 32, 20, -14)}
      {_tglow(366, 256, 28, 16, -14)}
      {_arrow("M 316 334 L 316 286")}
    </g>''')


def _pose_calf_raise():
    """Standing tall raising onto tiptoes with calf activation."""
    return _svg_shell(f'''
    <!-- pose:calf_raise -->
    <g>
      {_limb(320, 234, 320, 128, 48)}
      {_limb(300, 146, 280, 236, 18)}
      {_limb(340, 146, 360, 236, 18)}
      {_limb(304, 238, 302, 362, 23)}
      {_limb(336, 238, 338, 362, 23)}
      <!-- Heels lifted onto toes -->
      <line x1="292" y1="364" x2="318" y2="386" stroke="url(#bodyGrad)" stroke-width="14" stroke-linecap="round"/>
      <line x1="328" y1="364" x2="354" y2="386" stroke="url(#bodyGrad)" stroke-width="14" stroke-linecap="round"/>
      {_head(320, 92, 23)}
      {_glow(300, 328, 16, 26)}
      {_glow(340, 328, 16, 26)}
      {_tglow(320, 278, 24, 16)}
      {_arrow("M 248 378 L 248 312")}
      {_arrow("M 392 378 L 392 312")}
    </g>''')


def _pose_neck_shoulder():
    """Upper-body standing/seated neutral posture with neck & shoulder mobility glow."""
    return _svg_shell(f'''
    <!-- pose:neck_shoulder -->
    <g>
      {_limb(320, 280, 320, 152, 62)}
      {_limb(284, 164, 250, 258, 22)}
      {_limb(356, 164, 390, 258, 22)}
      {_limb(320, 152, 320, 126, 22)}
      {_head(328, 100, 28)}
      {_limb(296, 284, 288, 386, 28)}
      {_limb(344, 284, 352, 386, 28)}
      {_glow(320, 146, 36, 18)}
      {_tglow(284, 166, 20, 18)}
      {_tglow(356, 166, 20, 18)}
      {_arrow("M 272 82 Q 320 46 372 82")}
    </g>''')


def _pose_yoga_stretch():
    """Flowing yoga/tai-chi standing reach with elevated arms and spine elongation."""
    return _svg_shell(f'''
    <!-- pose:yoga_stretch -->
    <g>
      {_limb(320, 238, 320, 134, 46)}
      {_limb(304, 242, 276, 378, 24)}
      {_limb(336, 242, 364, 378, 24)}
      {_limb(298, 146, 244, 90, 18)}
      {_limb(342, 146, 396, 90, 18)}
      {_head(320, 98, 22)}
      {_glow(320, 186, 30, 34)}
      {_tglow(274, 122, 20, 24, -40)}
      {_tglow(366, 122, 20, 24, 40)}
      {_arrow("M 218 170 Q 212 108 238 66")}
      {_arrow("M 422 170 Q 428 108 402 66")}
    </g>''')


def _pose_dumbbell_strength():
    return _svg_shell(f'''
    <!-- pose:dumbbell_strength -->
    <g>
      {_limb(320, 236, 320, 134, 52)}
      {_limb(302, 242, 294, 384, 24)}
      {_limb(338, 242, 346, 384, 24)}
      {_limb(294, 152, 256, 214, 20)}
      {_limb(256, 214, 256, 164, 19)}
      {_limb(346, 152, 384, 214, 20)}
      {_limb(384, 214, 384, 164, 19)}
      <rect x="234" y="152" width="44" height="10" rx="5" fill="#637486"/>
      <rect x="362" y="152" width="44" height="10" rx="5" fill="#637486"/>
      {_head(320, 98, 23)}
      {_glow(274, 182, 20, 24)}
      {_glow(366, 182, 20, 24)}
      {_tglow(320, 156, 30, 16)}
      {_arrow("M 218 228 L 218 166")}
      {_arrow("M 422 228 L 422 166")}
    </g>''')


_EXACT_RENDERERS = {
    "road_cycling_active": _pose_road_cycling,
    "bodyweight_squats_active": _pose_bodyweight_squat,
    "supported_mini_squat": _pose_supported_mini_squat,
    "tempo_walk_jog": _pose_tempo_walk_jog,
    "gentle_stair_tap": _pose_gentle_stair_tap,
    "light_band_row": _pose_light_band_row,
    "wall_angel_glide": _pose_wall_angel_glide,
    "supported_side_leg_lift": _pose_side_leg_lift,
    "single_leg_stand_support": _pose_single_leg_stand,
    "seated_cat_cow": _pose_seated_cat_cow,
    "seated_chest_opener": _pose_seated_chest_opener,
    "seated_marching": _pose_seated_marching,
    "seated_leg_slides": _pose_seated_leg_slides,
    "seated_hamstring_stretch": _pose_seated_hamstring_stretch,
    "seated_hip_abduction": _pose_seated_hip_abduction,
    "wrist_finger_mobility": _pose_wrist_finger_mobility,
    "box_breathing_cooldown": _pose_box_breathing,
}


def _match_keywords(text, keywords):
    """Word-boundary matcher for ASCII phrases; direct substring for non-ASCII (e.g. Hindi)."""
    if not text:
        return False
    for kw in keywords:
        if all(ord(ch) < 128 for ch in kw):
            if re.search(r"(?<![a-z])" + re.escape(kw) + r"(?![a-z])", text):
                return True
        else:
            if kw in text:
                return True
    return False


def _match_pose(text):
    """Match an exercise description string to the best anatomical pose renderer, or None."""
    if not text:
        return None
    cleaned = text.lower()
    # 1. Cycling
    if _match_keywords(cleaned, ("cycle", "cycling", "bike", "biking", "bicycle", "pedal", "pedaling", "spin", "spinning", "साइकिल")):
        return _pose_road_cycling
    # 2. Swimming
    if _match_keywords(cleaned, ("swim", "swimming", "pool", "freestyle", "backstroke", "breaststroke", "aqua", "तैराकी")):
        return _pose_swimming
    # 3. Lunges (must precede squats and any equipment checks)
    if _match_keywords(cleaned, ("lunge", "lunges", "forward lunge", "reverse lunge", "walking lunge", "split squat", "chair lunge", "लंजेस", "लंज")):
        return _pose_forward_lunge
    # 4. Mini/supported/chair squat
    if _match_keywords(cleaned, ("mini squat", "supported squat", "chair squat", "sit to stand", "sit-to-stand")):
        return _pose_supported_mini_squat
    # 5. Squats
    if _match_keywords(cleaned, ("squat", "squats", "स्क्वाट")):
        return _pose_bodyweight_squat
    # 6. Push-ups
    if _match_keywords(cleaned, ("pushup", "pushups", "push-up", "push-ups", "push up", "push ups", "पुशअप")):
        return _pose_pushup_floor
    # 7. Glute / hip bridge
    if _match_keywords(cleaned, ("bridge", "bridges", "glute bridge", "hip thrust", "ब्रिज")):
        return _pose_glute_bridge
    # 8. Plank / core hold / crunch / dead bug
    if _match_keywords(cleaned, ("plank", "planks", "core hold", "crunch", "crunches", "dead bug", "bird dog", "प्लैंक")):
        return _pose_plank_core
    # 9. Calf raise / heel raise
    if _match_keywords(cleaned, ("calf raise", "calf raises", "heel raise", "heel raises", "tiptoe", "tiptoes")):
        return _pose_calf_raise
    # 10. Step / stair
    if _match_keywords(cleaned, ("stair", "stairs", "step-up", "step-ups", "step up", "step ups", "step tap", "सीढ़ी")):
        return _pose_gentle_stair_tap
    # 11. Band / row / pull
    if _match_keywords(cleaned, ("row", "rows", "rowing", "band", "pull-apart", "towel pull", "बैंड")):
        return _pose_light_band_row
    # 12. Wall angel / wall slide
    if _match_keywords(cleaned, ("wall angel", "wall posture", "wall slide")):
        return _pose_wall_angel_glide
    # 13. Side leg lift / abductor
    if _match_keywords(cleaned, ("side leg", "leg lift", "leg raise", "abductor")):
        return _pose_side_leg_lift
    # 14. Single-leg balance / heel-to-toe
    if _match_keywords(cleaned, ("single-leg", "single leg", "one leg", "heel-to-toe", "heel to toe", "tandem", "balance")):
        return _pose_single_leg_stand
    # 15. Cat-cow / spine / back mobility
    if _match_keywords(cleaned, ("cat-cow", "cat cow", "spine", "spinal", "back stretch", "back mobility", "पीठ", "रीढ़")):
        return _pose_seated_cat_cow
    # 16. Chest opener / posture
    if _match_keywords(cleaned, ("chest opener", "pec stretch", "posture")):
        return _pose_seated_chest_opener
    # 17. Marching / high knees
    if _match_keywords(cleaned, ("march", "marching", "high knees", "मार्च")):
        return _pose_seated_marching
    # 18. Heel slide / leg slide / knee extension
    if _match_keywords(cleaned, ("heel slide", "leg slide", "knee extension", "leg extension")):
        return _pose_seated_leg_slides
    # 19. Hamstring / calf / leg stretch
    if _match_keywords(cleaned, ("hamstring", "calf stretch", "leg stretch", "quad stretch", "stretch", "stretching")):
        return _pose_seated_hamstring_stretch
    # 20. Clam / seated hip abduction / knee press
    if _match_keywords(cleaned, ("clam", "clamshell", "hip abduction", "knee press")):
        return _pose_seated_hip_abduction
    # 21. Neck / shoulder rolls / arm raises
    if _match_keywords(cleaned, ("neck", "shoulder roll", "shoulder rolls", "shoulder circle", "shoulder circles", "arm raise", "arm raises", "arm circle", "arm circles", "traps", "गर्दन", "कंधा")):
        return _pose_neck_shoulder
    # 22. Wrist / finger / hand / grip / ankle
    if _match_keywords(cleaned, ("wrist", "finger", "fingers", "hand", "grip", "ankle", "ankles", "कलाई", "टखना")):
        return _pose_wrist_finger_mobility
    # 23. Yoga / surya namaskar / tai chi / pilates
    if _match_keywords(cleaned, ("yoga", "surya", "namaskar", "tai chi", "pilates", "asana", "योग", "आसन")):
        return _pose_yoga_stretch
    # 24. Breathing / pranayama / meditation / cool-down
    if _match_keywords(cleaned, ("breath", "breathing", "pranayama", "anulom", "bhramari", "meditat", "meditation", "cool-down", "cooldown", "relax", "relaxation", "श्वास", "प्राणायाम")):
        return _pose_box_breathing
    # 25. Walk / jog / run / sprint / cardio / skipping / jumping
    if _match_keywords(cleaned, ("jog", "jogging", "run", "running", "sprint", "walk", "walking", "brisk", "skipping", "jump rope", "jumping jack", "jumping jacks", "burpee", "burpees", "cardio", "दौड़", "सैर")):
        return _pose_tempo_walk_jog
    # 26. Equipment strength LAST (explicitly strip 'bodyweight' / 'body weight' first)
    eq_text = re.sub(r"\bbody[\s-]*weight\b", " ", cleaned)
    if _match_keywords(eq_text, ("dumbbell", "dumbbells", "barbell", "kettlebell", "bicep curl", "bicep curls", "hammer curl", "curl", "curls", "overhead press", "shoulder press", "chest press", "bench press", "deadlift", "deadlifts", "free weights", "weight training", "weight lifting", "बांह")):
        return _pose_dumbbell_strength
    return None


def render_bevel_svg(exercise_name, target_muscles="", workout_type="recovery", posture="standing", exercise_id=""):
    """Render a deterministic zero-quota Bevel-style anatomical SVG illustration."""
    if exercise_id in _EXACT_RENDERERS:
        return _EXACT_RENDERERS[exercise_id]()
    name_text = str(exercise_name or "").lower()
    muscles_text = str(target_muscles or "").lower()
    # Match exercise_name FIRST so muscle labels (e.g., Balance/Back/Core) never hijack the pose
    renderer = _match_pose(name_text)
    if renderer is not None:
        return renderer()
    renderer = _match_pose(muscles_text)
    if renderer is not None:
        return renderer()
    wtype = str(workout_type or "recovery").lower()
    if wtype == "cardio":
        return _pose_tempo_walk_jog()
    if wtype == "strength":
        if re.search(r"\bbody[\s-]*weight\b", name_text):
            return _pose_bodyweight_squat()
        return _pose_light_band_row() if posture == "seated" else _pose_dumbbell_strength()
    return _pose_seated_cat_cow() if posture == "seated" else _pose_box_breathing()


def _build_ai_prompt(exercise_name, target_muscles, workout_type, posture):
    mus = target_muscles or ("primary active muscles" if workout_type != "recovery" else "back, spine and shoulders")
    return (
        f"Minimalist 3D anatomical fitness illustration in the style of the Bevel fitness app: "
        f"matte light-slate sculpted human figure performing {exercise_name} ({posture} posture). "
        f"Active target muscles ({mus}) glowing smoothly in neem teal (#0F766E) with warm turmeric amber (#E8A317) peak highlights. "
        f"One subtle crisp neem-teal directional motion arrow showing the movement path. "
        f"Clean flat #F6F8F7 studio background, soft grounded shadow, balanced 4:3 framing, "
        f"strictly zero text, zero numbers, zero letters, zero watermarks."
    )


def discover_gemini_image_models(gemini_key, force=False):
    """Auto-discover active Imagen and Gemini Image models via /v1beta/models (6h cache)."""
    if not gemini_key:
        return {"imagen": [], "gemini": [], "error": "no_key"}
    now = time.time()
    with _GEMINI_IMG_CACHE_LOCK:
        if not force and (now - _GEMINI_IMG_MODEL_CACHE["ts"]) < 21600 and (_GEMINI_IMG_MODEL_CACHE["imagen"] or _GEMINI_IMG_MODEL_CACHE["gemini"]):
            return {
                "imagen": list(_GEMINI_IMG_MODEL_CACHE["imagen"]),
                "gemini": list(_GEMINI_IMG_MODEL_CACHE["gemini"]),
                "error": _GEMINI_IMG_MODEL_CACHE["error"],
            }
    imagen_models = []
    gemini_models = []
    err_msg = ""
    try:
        req = urllib.request.Request(
            "https://generativelanguage.googleapis.com/v1beta/models?pageSize=200",
            headers={"x-goog-api-key": gemini_key},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        for m in payload.get("models") or []:
            raw_name = str(m.get("name") or "")
            short = raw_name.split("/", 1)[1] if "/" in raw_name else raw_name
            low = short.lower()
            methods = set(m.get("supportedGenerationMethods") or [])
            if low.startswith("imagen-") and ("predict" in methods or not methods):
                imagen_models.append(short)
            elif low.startswith("gemini-") and "image" in low and "generateContent" in methods:
                gemini_models.append(short)
        imagen_models.sort(reverse=True)
        gemini_models.sort(reverse=True)
    except Exception as exc:
        err_msg = f"{type(exc).__name__}: {str(exc)[:140]}"
    with _GEMINI_IMG_CACHE_LOCK:
        _GEMINI_IMG_MODEL_CACHE["ts"] = now
        _GEMINI_IMG_MODEL_CACHE["imagen"] = imagen_models
        _GEMINI_IMG_MODEL_CACHE["gemini"] = gemini_models
        _GEMINI_IMG_MODEL_CACHE["error"] = err_msg
    return {"imagen": list(imagen_models), "gemini": list(gemini_models), "error": err_msg}


def _set_img_status(provider, model, ok, detail):
    LAST_IMAGE_GEN_STATUS["provider"] = provider
    LAST_IMAGE_GEN_STATUS["model"] = model
    LAST_IMAGE_GEN_STATUS["ok"] = bool(ok)
    LAST_IMAGE_GEN_STATUS["detail"] = str(detail)[:220]


def _try_external_ai_image(prompt, gemini_key=""):
    """Try optional raster AI providers in priority order; returns (bytes, ext) or (None, None)."""
    # 1. Google Imagen / Gemini Image (auto-discovered active models)
    if gemini_key:
        disc = discover_gemini_image_models(gemini_key)
        imagen_list = list(disc.get("imagen") or [])
        gemini_list = list(disc.get("gemini") or [])
        if not imagen_list and not gemini_list:
            imagen_list = ["imagen-4.0-fast-generate-001", "imagen-3.0-generate-002"]
            gemini_list = ["gemini-2.5-flash-image", "gemini-2.0-flash-preview-image-generation"]

        for model_name in imagen_list[:3]:
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:predict"
                body = json.dumps({
                    "instances": [{"prompt": prompt}],
                    "parameters": {"sampleCount": 1, "aspectRatio": "4:3"},
                }).encode("utf-8")
                req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", "x-goog-api-key": gemini_key})
                with urllib.request.urlopen(req, timeout=14) as resp:
                    preds = json.loads(resp.read().decode("utf-8")).get("predictions") or []
                if preds and preds[0].get("bytesBase64Encoded"):
                    raw = base64.b64decode(preds[0]["bytesBase64Encoded"])
                    if len(raw) > 1024:
                        _set_img_status("imagen", model_name, True, f"Generated {len(raw)} bytes")
                        return raw, "jpg"
            except Exception as exc:
                _set_img_status("imagen", model_name, False, f"{type(exc).__name__}: {str(exc)[:120]}")

        for model_name in gemini_list[:3]:
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
                body = json.dumps({
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
                }).encode("utf-8")
                req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", "x-goog-api-key": gemini_key})
                with urllib.request.urlopen(req, timeout=14) as resp:
                    parts = (((json.loads(resp.read().decode("utf-8")).get("candidates") or [{}])[0].get("content") or {}).get("parts")) or []
                for p in parts:
                    inline = (p.get("inlineData") or p.get("inline_data")) if isinstance(p, dict) else None
                    if isinstance(inline, dict) and inline.get("data"):
                        mime = str(inline.get("mimeType") or inline.get("mime_type") or "image/jpeg").lower()
                        ext = "png" if "png" in mime else ("webp" if "webp" in mime else "jpg")
                        raw = base64.b64decode(inline["data"])
                        if len(raw) > 1024:
                            _set_img_status("gemini_image", model_name, True, f"Generated {len(raw)} bytes")
                            return raw, ext
                _set_img_status("gemini_image", model_name, False, "No inline image returned")
            except Exception as exc:
                _set_img_status("gemini_image", model_name, False, f"{type(exc).__name__}: {str(exc)[:120]}")

    # 2. HuggingFace Inference API (optional HF_API_TOKEN)
    hf_tok = (os.environ.get("HF_API_TOKEN") or "").strip()
    if hf_tok:
        try:
            url = "https://api-inference.huggingface.co/models/black-forest-labs/FLUX.1-schnell"
            req = urllib.request.Request(
                url,
                data=json.dumps({"inputs": prompt}).encode("utf-8"),
                headers={"Authorization": f"Bearer {hf_tok}", "Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=12) as resp:
                raw = resp.read()
            if len(raw) > 2048 and resp.headers.get("Content-Type", "").startswith("image/"):
                _set_img_status("huggingface", "FLUX.1-schnell", True, f"Generated {len(raw)} bytes")
                return raw, "jpg"
        except Exception as exc:
            _set_img_status("huggingface", "FLUX.1-schnell", False, f"{type(exc).__name__}: {str(exc)[:120]}")

    # 3. OpenAI gpt-image-1 (optional OPENAI_API_KEY)
    oai_key = (os.environ.get("OPENAI_API_KEY") or "").strip()
    if oai_key:
        try:
            url = "https://api.openai.com/v1/images/generations"
            req = urllib.request.Request(
                url,
                data=json.dumps({"model": "gpt-image-1", "prompt": prompt, "size": "1024x1024"}).encode("utf-8"),
                headers={"Authorization": f"Bearer {oai_key}", "Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8")).get("data") or []
            if data and data[0].get("b64_json"):
                raw = base64.b64decode(data[0]["b64_json"])
                if len(raw) > 2048:
                    _set_img_status("openai", "gpt-image-1", True, f"Generated {len(raw)} bytes")
                    return raw, "png"
        except Exception as exc:
            _set_img_status("openai", "gpt-image-1", False, f"{type(exc).__name__}: {str(exc)[:120]}")

    return None, None


def resolve_exercise_image(
    cache_dir,
    exercise_name,
    target_muscles="",
    workout_type="recovery",
    posture="standing",
    gemini_key="",
    allow_external_ai=True,
    exercise_id="",
    force_refresh=False,
):
    """Cache-first resolver: returns existing raster/current v2 SVG, optional AI raster, or persistent Bevel SVG."""
    os.makedirs(cache_dir, exist_ok=True)
    slug = slugify_exercise(exercise_name)
    if not force_refresh:
        for ext in ("jpg", "png", "webp"):
            candidate = os.path.join(cache_dir, f"{slug}.{ext}")
            if os.path.isfile(candidate) and os.path.getsize(candidate) > 500:
                return f"/api/exercise-image/{slug}.{ext}"
        svg_candidate = os.path.join(cache_dir, f"{slug}.svg")
        if os.path.isfile(svg_candidate) and os.path.getsize(svg_candidate) > 500 and is_current_svg(svg_candidate):
            return f"/api/exercise-image/{slug}.svg"

    if allow_external_ai and (gemini_key or os.environ.get("HF_API_TOKEN") or os.environ.get("OPENAI_API_KEY")):
        prompt = _build_ai_prompt(exercise_name, target_muscles, workout_type, posture)
        raw, ext = _try_external_ai_image(prompt, gemini_key=gemini_key)
        if raw and ext:
            out_path = os.path.join(cache_dir, f"{slug}.{ext}")
            with open(out_path, "wb") as f:
                f.write(raw)
            return f"/api/exercise-image/{slug}.{ext}"

    # Zero-quota guaranteed local Bevel-style anatomical SVG (persisted once!)
    svg_txt = render_bevel_svg(exercise_name, target_muscles, workout_type, posture, exercise_id=exercise_id)
    out_svg = os.path.join(cache_dir, f"{slug}.svg")
    with open(out_svg, "w", encoding="utf-8") as f:
        f.write(svg_txt)
    return f"/api/exercise-image/{slug}.svg"


def generate_missing_builtin_svgs(exercises, out_dir):
    """Generate unique Bevel SVG files for built-in exercises that don't yet have a bespoke .jpg."""
    os.makedirs(out_dir, exist_ok=True)
    created = []
    for ex in exercises:
        eid = ex["id"]
        jpg_path = os.path.join(out_dir, f"{eid}.jpg")
        svg_path = os.path.join(out_dir, f"{eid}.svg")
        if os.path.isfile(jpg_path) and os.path.getsize(jpg_path) > 1024:
            continue
        svg_txt = render_bevel_svg(
            ex.get("name_en", eid),
            ex.get("target_muscles_en", ""),
            ex.get("workout_type", "recovery"),
            ex.get("posture", "standing"),
            exercise_id=eid,
        )
        with open(svg_path, "w", encoding="utf-8") as f:
            f.write(svg_txt)
        created.append(svg_path)
    return created
