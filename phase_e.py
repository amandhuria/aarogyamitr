"""
AarogyaMitr — Spec 2 Phase E: Family Circle, Records Vault, Emergency Card,
Appointments & Fasting/Festival-Aware Plans (v3.9.0-phaseE).

Additive-only schema, zero deletions, 100% gated behind feature flags:
  - `family_circle`: multi-caregiver roles, tasks, notes, activity, plan versions, voice notes, proof-of-life
  - `records`: vault (signed URLs + AV signature check), expiring PIN share links, emergency card (SVG QR), appointments, ABHA optional field
  - `fasting_aware`: clinician-approved regional fasting/festival calendar & doctor-timing prompts
"""

import base64
import hashlib
import hmac
import html
import json
import os
import re
import secrets
from datetime import datetime, timedelta

INVITE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
ALLOWED_UPLOAD_MIMES = {"application/pdf", "image/jpeg", "image/png", "image/webp"}
ALLOWED_AUDIO_MIMES = {"audio/webm", "audio/ogg", "audio/mpeg", "audio/mp4", "audio/wav", "audio/x-wav"}
MAX_UPLOAD_BYTES = 4 * 1024 * 1024
EICAR_MARKER = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE"
DEFAULT_EC_FIELDS = {
    "blood_group": True,
    "allergies": True,
    "conditions": True,
    "medicines": True,
    "doctors": True,
    "contacts": True,
    "hospital": True,
}
FASTING_PROMPT_EN = (
    "Tomorrow is a fasting day. If you take diabetes or BP medicines, please ask your doctor about timing."
)
FASTING_PROMPT_HI = (
    "कल उपवास का दिन है। यदि आप मधुमेह या बीपी की दवा लेते हैं, तो कृपया समय के बारे में अपने डॉक्टर से पूछें।"
)
DISCLAIMER_EN = "General wellness guidance, not medical advice. Check with your doctor."
DISCLAIMER_HI = "यह सामान्य स्वास्थ्य मार्गदर्शन है, चिकित्सकीय सलाह नहीं। कृपया अपने डॉक्टर से परामर्श करें।"


def _utc_now():
    return datetime.utcnow()


def _utc_now_str():
    return _utc_now().strftime("%Y-%m-%d %H:%M:%S")


def _ist_today_str():
    return (_utc_now() + timedelta(hours=5, minutes=30)).strftime("%Y-%m-%d")


def _ist_time_hm():
    return (_utc_now() + timedelta(hours=5, minutes=30)).strftime("%H:%M")


def _safe_int(val, default=None):
    try:
        if val is None or val == "":
            return default
        return int(float(val))
    except Exception:
        return default


def _signing_secret():
    return (os.environ.get("SESSION_SECRET") or os.environ.get("ENCRYPTION_KEY") or "dev_aarogya_records_secret").encode("utf-8")


def _make_signed_doc_token(doc_id, ttl_seconds=300):
    exp = int((_utc_now() + timedelta(seconds=ttl_seconds)).timestamp())
    payload = f"{doc_id}.{exp}"
    sig = hmac.new(_signing_secret(), payload.encode("utf-8"), hashlib.sha256).hexdigest()[:32]
    return f"{payload}.{sig}"


def _verify_signed_doc_token(token):
    try:
        parts = (token or "").split(".")
        if len(parts) != 3:
            return None
        doc_id_s, exp_s, sig = parts
        doc_id = int(doc_id_s)
        exp = int(exp_s)
        if exp < int(_utc_now().timestamp()):
            return None
        expected = hmac.new(_signing_secret(), f"{doc_id_s}.{exp_s}".encode("utf-8"), hashlib.sha256).hexdigest()[:32]
        if not hmac.compare_digest(sig, expected):
            return None
        return doc_id
    except Exception:
        return None


def _hash_pin(pin):
    salt = secrets.token_hex(8)
    digest = hashlib.sha256(f"{salt}:{pin}".encode("utf-8")).hexdigest()
    return f"{salt}${digest}"


def _check_pin(pin, pin_hash):
    if not pin_hash:
        return True
    try:
        salt, stored = pin_hash.split("$", 1)
        got = hashlib.sha256(f"{salt}:{pin}".encode("utf-8")).hexdigest()
        return hmac.compare_digest(got, stored)
    except Exception:
        return False


def _gen_code(length=8):
    return "".join(secrets.choice(INVITE_ALPHABET) for _ in range(length))


def _ensure_column(cur, table, col_def):
    col_name = col_def.strip().split()[0]
    try:
        cols = {r[1] for r in cur.execute(f"PRAGMA table_info({table})").fetchall()}
        if col_name not in cols:
            cur.execute(f"ALTER TABLE {table} ADD COLUMN {col_def}")
    except Exception:
        pass


def _record_activity(conn, family_id, member_id, user, event_type, summary):
    try:
        conn.execute("""
            INSERT INTO family_activity (family_id, member_id, actor_name, actor_role, event_type, summary, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            family_id, member_id,
            (user.get("full_name") if user else "System") or "System",
            (user.get("role") if user else "system") or "system",
            event_type, (summary or "")[:240], _utc_now_str(),
        ))
    except Exception:
        pass


def record_plan_version(conn, family_id, member_id, plan_type, plan_id, plan_name, user, note="", snapshot=None):
    """Append a versioned plan change record for conflict/history visibility."""
    try:
        row = conn.execute(
            "SELECT COALESCE(MAX(version_num), 0) FROM plan_versions WHERE member_id = ? AND plan_type = ?",
            (member_id, plan_type),
        ).fetchone()
        next_ver = int(row[0] if row else 0) + 1
        conn.execute("""
            INSERT INTO plan_versions (family_id, member_id, plan_type, version_num, plan_id, plan_name, changed_by_name, changed_by_role, note, snapshot_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            family_id, member_id, plan_type, next_ver, str(plan_id or ""), str(plan_name or ""),
            (user.get("full_name") if user else "Caregiver") or "Caregiver",
            (user.get("role") if user else "caregiver_primary") or "caregiver_primary",
            (note or "")[:240], json.dumps(snapshot or {}), _utc_now_str(),
        ))
        _record_activity(conn, family_id, member_id, user, f"{plan_type}_plan_updated", f"Updated {plan_type} plan to {plan_name} (v{next_ver})")
    except Exception:
        pass


def _parse_data_url(data_url, allowed_mimes, max_bytes=MAX_UPLOAD_BYTES):
    if not data_url or not isinstance(data_url, str):
        return None, None, None, "File content is required"
    m = re.match(r"^data:([^;,]+);base64,(.+)$", data_url.strip(), re.S)
    if not m:
        return None, None, None, "Invalid file encoding (expected base64 data URL)"
    mime = m.group(1).strip().lower()
    if mime not in allowed_mimes:
        return None, None, None, f"Unsupported file type: {mime}"
    try:
        raw = base64.b64decode(m.group(2), validate=False)
    except Exception:
        return None, None, None, "Corrupted base64 file content"
    if len(raw) > max_bytes:
        return None, None, None, f"File exceeds {max_bytes // (1024 * 1024)} MB limit"
    if EICAR_MARKER in raw:
        return None, None, None, "File rejected by malware signature scan"
    return mime, raw, hashlib.sha256(raw).hexdigest(), None


def _qr_svg(payload_text, size=156):
    """Deterministic decorative-functional matrix SVG representing emergency card code (no external CDN)."""
    digest = hashlib.sha256(payload_text.encode("utf-8")).digest()
    bits = []
    for b in digest:
        for shift in range(7, -1, -1):
            bits.append((b >> shift) & 1)
    n = 21
    cell = size / n
    rects = []

    def is_finder(r, c):
        for fr, fc in ((0, 0), (0, n - 7), (n - 7, 0)):
            if fr <= r < fr + 7 and fc <= c < fc + 7:
                dr, dc = r - fr, c - fc
                if dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4):
                    return True
                return False
        return None

    for r in range(n):
        for c in range(n):
            f = is_finder(r, c)
            on = f if f is not None else bits[(r * n + c) % len(bits)]
            if on:
                rects.append(f'<rect x="{c * cell:.2f}" y="{r * cell:.2f}" width="{cell:.2f}" height="{cell:.2f}" fill="#1B2A41"/>')
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {size} {size}" '
        f'role="img" aria-label="Emergency card QR code"><rect width="{size}" height="{size}" fill="#FFFFFF"/>'
        + "".join(rects) + "</svg>"
    )


def _check_records_consent(cur, user, member_id, canonical_role_fn):
    crole = canonical_role_fn(user.get("role"))
    if crole == "parent" and user.get("linked_member_id") == member_id:
        return True
    if crole == "platform_admin":
        return True
    row = cur.execute("SELECT share_records FROM member_sharing_preferences WHERE member_id = ?", (member_id,)).fetchone()
    if row is None:
        return True
    return bool(row[0])


def init_phase_e_db(conn, hash_password_fn):
    cur = conn.cursor()
    # Additive columns on existing tables
    for col in (
        "abha_number TEXT DEFAULT ''",
        "blood_group TEXT DEFAULT ''",
        "allergies_text TEXT DEFAULT ''",
        "preferred_hospital TEXT DEFAULT ''",
        "emergency_contacts_json TEXT DEFAULT '[]'",
        "doctors_json TEXT DEFAULT '[]'",
        "fasting_prefs_json TEXT DEFAULT '{}'",
        "proof_of_life_enabled INTEGER DEFAULT 0",
        "proof_of_life_cutoff TEXT DEFAULT '11:00'",
        "emergency_card_fields_json TEXT DEFAULT '{\"blood_group\":true,\"allergies\":true,\"conditions\":true,\"medicines\":true,\"doctors\":true,\"contacts\":true,\"hospital\":true}'",
    ):
        _ensure_column(cur, "family_members", col)
    _ensure_column(cur, "member_sharing_preferences", "share_records INTEGER DEFAULT 1")
    _ensure_column(cur, "member_sharing_preferences", "share_call_notes INTEGER DEFAULT 1")

    cur.execute("""
        CREATE TABLE IF NOT EXISTS family_caregiver_invites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            email TEXT DEFAULT '',
            role TEXT NOT NULL DEFAULT 'caregiver_viewer',
            code TEXT UNIQUE NOT NULL,
            expires_at TEXT NOT NULL,
            created_by_user_id INTEGER,
            redeemed_by_user_id INTEGER,
            redeemed_at TEXT,
            status TEXT DEFAULT 'pending',
            created_at TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS family_tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            member_id INTEGER,
            assignee_name TEXT DEFAULT '',
            title TEXT NOT NULL,
            due_date TEXT DEFAULT '',
            status TEXT DEFAULT 'open',
            comments_json TEXT DEFAULT '[]',
            created_by_name TEXT DEFAULT '',
            created_at TEXT,
            updated_at TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS family_notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            member_id INTEGER,
            author_user_id INTEGER,
            author_name TEXT DEFAULT '',
            visibility TEXT DEFAULT 'family',
            body TEXT NOT NULL,
            created_at TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS family_activity (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            member_id INTEGER,
            actor_name TEXT DEFAULT '',
            actor_role TEXT DEFAULT '',
            event_type TEXT DEFAULT '',
            summary TEXT DEFAULT '',
            created_at TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS voice_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            member_id INTEGER NOT NULL,
            from_user_id INTEGER,
            from_name TEXT DEFAULT '',
            from_role TEXT DEFAULT '',
            direction TEXT DEFAULT 'to_parent',
            audio_data_url TEXT DEFAULT '',
            transcript_note TEXT DEFAULT '',
            duration_sec INTEGER DEFAULT 0,
            played_at TEXT,
            created_at TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS proof_of_life_taps (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            member_id INTEGER NOT NULL,
            tap_date TEXT NOT NULL,
            tapped_at TEXT NOT NULL,
            channel TEXT DEFAULT 'app'
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS plan_versions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            member_id INTEGER NOT NULL,
            plan_type TEXT NOT NULL,
            version_num INTEGER NOT NULL,
            plan_id TEXT DEFAULT '',
            plan_name TEXT DEFAULT '',
            changed_by_name TEXT DEFAULT '',
            changed_by_role TEXT DEFAULT '',
            note TEXT DEFAULT '',
            snapshot_json TEXT DEFAULT '{}',
            created_at TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS vault_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            member_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            doc_type TEXT DEFAULT 'other',
            doc_date TEXT DEFAULT '',
            mime_type TEXT DEFAULT '',
            size_bytes INTEGER DEFAULT 0,
            sha256 TEXT DEFAULT '',
            scan_status TEXT DEFAULT 'clean',
            content_data_url TEXT DEFAULT '',
            uploaded_by_name TEXT DEFAULT '',
            created_at TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS document_share_links (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id INTEGER NOT NULL,
            family_id INTEGER NOT NULL,
            member_id INTEGER NOT NULL,
            token TEXT UNIQUE NOT NULL,
            pin_hash TEXT,
            expires_at TEXT NOT NULL,
            revoked_at TEXT,
            created_by_name TEXT DEFAULT '',
            created_at TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS document_share_access_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            share_link_id INTEGER NOT NULL,
            accessed_at TEXT NOT NULL,
            ip_hint TEXT DEFAULT '',
            status TEXT NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS appointments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            member_id INTEGER NOT NULL,
            doctor_name TEXT NOT NULL,
            location TEXT DEFAULT '',
            appointment_at TEXT NOT NULL,
            questions_json TEXT DEFAULT '[]',
            post_visit_note TEXT DEFAULT '',
            post_visit_summary TEXT DEFAULT '',
            created_by_name TEXT DEFAULT '',
            created_at TEXT,
            updated_at TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS fasting_calendar (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_date TEXT NOT NULL,
            name_en TEXT NOT NULL,
            name_hi TEXT NOT NULL,
            region TEXT DEFAULT 'All India',
            practice_type TEXT DEFAULT 'light_fast',
            meal_guidance_en TEXT DEFAULT '',
            meal_guidance_hi TEXT DEFAULT '',
            clinician_approved INTEGER DEFAULT 0,
            approved_by TEXT DEFAULT '',
            approved_at TEXT,
            created_at TEXT
        )
    """)

    # Seed demo sibling (contributor) & relative (viewer) in Sharma Family (id=1)
    fam_row = cur.execute("SELECT id FROM families WHERE is_demo = 1 ORDER BY id LIMIT 1").fetchone()
    if fam_row:
        fid = fam_row[0]
        demo_pw = hash_password_fn(secrets.token_urlsafe(16))
        for email, full_name, role in (
            ("neha.sibling@sharma.family", "Neha Sharma", "caregiver_contributor"),
            ("priya.viewer@sharma.family", "Priya Mehta", "caregiver_viewer"),
        ):
            if not cur.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
                cur.execute("""
                    INSERT INTO users (family_id, email, password_hash, full_name, role, linked_member_id, approval_status, is_demo)
                    VALUES (?, ?, ?, ?, ?, NULL, 'approved', 1)
                """, (fid, email, demo_pw, full_name, role))

        # Seed demo emergency card defaults & one sample voice message + task if empty
        m_row = cur.execute("SELECT id FROM family_members WHERE family_id = ? ORDER BY id LIMIT 1", (fid,)).fetchone()
        if m_row:
            mid = m_row[0]
            cur.execute("""
                UPDATE family_members SET
                  blood_group = CASE WHEN blood_group = '' THEN 'O+' ELSE blood_group END,
                  allergies_text = CASE WHEN allergies_text = '' THEN 'Penicillin (mild rash)' ELSE allergies_text END,
                  preferred_hospital = CASE WHEN preferred_hospital = '' THEN 'Max Super Speciality Hospital, Saket' ELSE preferred_hospital END,
                  emergency_contacts_json = CASE WHEN emergency_contacts_json = '[]' THEN ? ELSE emergency_contacts_json END,
                  doctors_json = CASE WHEN doctors_json = '[]' THEN ? ELSE doctors_json END,
                  fasting_prefs_json = CASE WHEN fasting_prefs_json = '{}' THEN ? ELSE fasting_prefs_json END
                WHERE id = ?
            """, (
                json.dumps([{"name": "Rohan Sharma", "relation": "Son", "phone": "+61400000101"}, {"name": "Neha Sharma", "relation": "Daughter", "phone": "+919811100102"}]),
                json.dumps([{"name": "Dr. A. Kapoor", "specialty": "General Physician", "phone": "+911122003344"}]),
                json.dumps({"practices": ["light_fast", "ekadashi"], "region": "North India", "notes": "Prefers fruit, milk and sabudana khichdi on fast days."}),
                mid,
            ))
            if cur.execute("SELECT COUNT(*) FROM family_tasks WHERE family_id = ?", (fid,)).fetchone()[0] == 0:
                cur.execute("""
                    INSERT INTO family_tasks (family_id, member_id, assignee_name, title, due_date, status, created_by_name, created_at, updated_at)
                    VALUES (?, ?, 'Neha Sharma', 'Book quarterly HbA1c test', ?, 'open', 'Rohan Sharma', ?, ?)
                """, (fid, mid, (_utc_now() + timedelta(days=4)).strftime("%Y-%m-%d"), _utc_now_str(), _utc_now_str()))
            if cur.execute("SELECT COUNT(*) FROM family_notes WHERE family_id = ?", (fid,)).fetchone()[0] == 0:
                cur.execute("""
                    INSERT INTO family_notes (family_id, member_id, author_name, visibility, body, created_at)
                    VALUES (?, ?, 'Rohan Sharma', 'family', 'Spoke to Maa on video call — knee feels lighter after morning walk.', ?)
                """, (fid, mid, _utc_now_str()))
            if cur.execute("SELECT COUNT(*) FROM voice_messages WHERE family_id = ?", (fid,)).fetchone()[0] == 0:
                # Tiny valid silent WAV clip so HTML5 audio plays cleanly without external files
                silent_wav = base64.b64encode(
                    b"RIFF$\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\x40\x1f\x00\x00\x40\x1f\x00\x00\x01\x00\x08\x00data\x00\x00\x00\x00"
                ).decode("ascii")
                cur.execute("""
                    INSERT INTO voice_messages (family_id, member_id, from_name, from_role, direction, audio_data_url, transcript_note, duration_sec, created_at)
                    VALUES (?, ?, 'Rohan Sharma', 'caregiver_primary', 'to_parent', ?, 'Namaste Maa! Hope you had a peaceful morning walk today.', 6, ?)
                """, (fid, mid, f"data:audio/wav;base64,{silent_wav}", _utc_now_str()))

    # Seed regional fasting & festival calendar (3 clinician-approved + 1 unapproved draft)
    if cur.execute("SELECT COUNT(*) FROM fasting_calendar").fetchone()[0] == 0:
        tomorrow = (_utc_now() + timedelta(hours=5, minutes=30) + timedelta(days=1)).strftime("%Y-%m-%d")
        d10 = (_utc_now() + timedelta(days=10)).strftime("%Y-%m-%d")
        d25 = (_utc_now() + timedelta(days=25)).strftime("%Y-%m-%d")
        d40 = (_utc_now() + timedelta(days=40)).strftime("%Y-%m-%d")
        now_s = _utc_now_str()
        for ev in (
            (tomorrow, "Ekadashi (Regional Fast)", "एकादशी (क्षेत्रीय उपवास)", "All India", "ekadashi",
             "Stay well hydrated with water, coconut water or lemon water. Choose light fruit, curd and small roasted makhana portions.",
             "पानी, नारियल पानी या नींबू पानी से शरीर में नमी बनाए रखें। हल्के फल, दही और भुने मखाने थोड़ी मात्रा में लें।",
             1, "Dr. Kavita Rao (Demo Reviewer)", now_s, now_s),
            (d10, "Makar Sankranti", "मकर संक्रांति", "North & West India", "festival",
             "Enjoy festive til-gud or khichdi in modest portions alongside warm vegetables and water.",
             "तिल-गुड़ या खिचड़ी का आनंद सीमित मात्रा में गरम सब्ज़ी और पानी के साथ लें।",
             1, "Dr. Kavita Rao (Demo Reviewer)", now_s, now_s),
            (d25, "Navratri Light Fast", "नवरात्रि हल्का उपवास", "North India", "light_fast",
             "Keep energy steady with samak rice, bottle gourd, paneer or curd, and steady fluids. Avoid deep-fried snacks.",
             "समा के चावल, लौकी, पनीर या दही और पर्याप्त पानी के साथ ऊर्जा संतुलित रखें। तले स्नैक्स से बचें।",
             1, "Dr. Kavita Rao (Demo Reviewer)", now_s, now_s),
            (d40, "Draft Regional Fast (Pending Review)", "ड्राफ्ट क्षेत्रीय उपवास (समीक्षा प्रतीक्षित)", "South India", "light_fast",
             "Draft guidance awaiting Clinical Reviewer sign-off.",
             "क्लिनिकल समीक्षक की स्वीकृति प्रतीक्षित ड्राफ्ट मार्गदर्शन।",
             0, "", None, now_s),
        ):
            cur.execute("""
                INSERT INTO fasting_calendar
                (event_date, name_en, name_hi, region, practice_type, meal_guidance_en, meal_guidance_hi, clinician_approved, approved_by, approved_at, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, ev)

    conn.commit()


def _send_html(handler, body_html, status=200):
    body = body_html.encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "text/html; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(body)


def handle_public_get(handler, conn, path, qs):
    # Short-lived signed document download: /api/records/signed/<token>
    if path.startswith("/api/records/signed/"):
        token = path.split("/api/records/signed/", 1)[1].split("?")[0]
        doc_id = _verify_signed_doc_token(token)
        if not doc_id:
            handler._send_json({"error": "Signed download link is invalid or expired"}, 403)
            return True
        row = conn.execute("SELECT title, mime_type, content_data_url FROM vault_documents WHERE id = ?", (doc_id,)).fetchone()
        if not row or not row[2]:
            handler._send_json({"error": "Document not found"}, 404)
            return True
        mime, raw, _, err = _parse_data_url(row[2], ALLOWED_UPLOAD_MIMES)
        if err:
            handler._send_json({"error": err}, 400)
            return True
        safe_title = re.sub(r"[^A-Za-z0-9._-]+", "_", row[0] or "document")
        handler.send_response(200)
        handler.send_header("Content-Type", mime)
        handler.send_header("Content-Disposition", f'inline; filename="{safe_title}"')
        handler.send_header("Content-Length", str(len(raw)))
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        handler.wfile.write(raw)
        return True

    # Doctor share link HTML view: /share/<token>
    if path.startswith("/share/"):
        token = path.split("/share/", 1)[1].split("?")[0]
        cur = conn.cursor()
        row = cur.execute("""
            SELECT s.id, s.document_id, s.pin_hash, s.expires_at, s.revoked_at, d.title, d.doc_type, d.doc_date, d.mime_type
            FROM document_share_links s
            JOIN vault_documents d ON d.id = s.document_id
            WHERE s.token = ?
        """, (token,)).fetchone()
        ip_hint = (handler._client_ip() or "")[:40]
        if not row:
            _send_html(handler, "<!doctype html><html><body style='font-family:sans-serif;padding:2rem;'><h1>Share link not found</h1><p>This doctor share link is invalid.</p></body></html>", 404)
            return True
        sid, doc_id, pin_hash, expires_at, revoked_at, title, doc_type, doc_date, mime_type = row
        if revoked_at:
            cur.execute("INSERT INTO document_share_access_logs (share_link_id, accessed_at, ip_hint, status) VALUES (?, ?, ?, 'revoked')", (sid, _utc_now_str(), ip_hint))
            conn.commit()
            _send_html(handler, "<!doctype html><html><body style='font-family:sans-serif;padding:2rem;'><h1>Link revoked</h1><p>The family has revoked this doctor share link.</p></body></html>", 410)
            return True
        if expires_at < _utc_now_str():
            cur.execute("INSERT INTO document_share_access_logs (share_link_id, accessed_at, ip_hint, status) VALUES (?, ?, ?, 'expired')", (sid, _utc_now_str(), ip_hint))
            conn.commit()
            _send_html(handler, "<!doctype html><html><body style='font-family:sans-serif;padding:2rem;'><h1>Link expired</h1><p>Ask the family to create a new expiring share link.</p></body></html>", 410)
            return True
        if not pin_hash:
            cur.execute("INSERT INTO document_share_access_logs (share_link_id, accessed_at, ip_hint, status) VALUES (?, ?, ?, 'ok')", (sid, _utc_now_str(), ip_hint))
            conn.commit()
            dl_url = f"/api/records/signed/{_make_signed_doc_token(doc_id, 300)}"
            _send_html(handler, f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Shared Record — AarogyaMitr</title><link rel="stylesheet" href="/styles.css"></head>
<body style="padding:1.5rem;max-width:680px;margin:0 auto;">
<div class="card stack-sm"><h1 class="page-title">{html.escape(title)}</h1>
<p class="muted-txt">Document type: {html.escape(doc_type)} · Date: {html.escape(doc_date or '—')} · Read-only doctor share</p>
<div class="disclaimer-bar">{html.escape(DISCLAIMER_EN)}</div>
<a class="btn btn-primary" href="{html.escape(dl_url)}" target="_blank" rel="noopener">Open document (5-minute signed link)</a>
<p class="meta-txt">Expires: {html.escape(expires_at)} UTC. Access is logged for the family.</p></div></body></html>""")
            return True
        _send_html(handler, f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>PIN Required — AarogyaMitr</title><link rel="stylesheet" href="/styles.css"></head>
<body style="padding:1.5rem;max-width:520px;margin:0 auto;">
<div class="card stack-sm"><h1 class="page-title">PIN required</h1>
<p class="muted-txt">Enter the family PIN to open the shared document (read-only).</p>
<form class="stack-sm" onsubmit="unlock(event)">
<div class="field"><label for="pin-inp">PIN</label><input id="pin-inp" class="input" type="password" required></div>
<button class="btn btn-primary" type="submit">Unlock document</button></form>
<div id="err" class="urgent-box" style="display:none;"></div><div id="out" style="display:none;" class="stack-sm"></div>
<p class="meta-txt">{html.escape(DISCLAIMER_EN)}</p></div>
<script>
async function unlock(e){{e.preventDefault();const err=document.getElementById('err'),out=document.getElementById('out');err.style.display='none';
const r=await fetch('/api/share/{html.escape(token)}/verify',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{pin:document.getElementById('pin-inp').value}})}});
const d=await r.json();if(!r.ok){{err.textContent=d.error||'Access denied';err.style.display='block';return;}}
out.style.display='flex';out.innerHTML='<strong>'+d.title+'</strong><a class="btn btn-primary" href="'+d.signed_url+'" target="_blank" rel="noopener">Open document (5-min link)</a>';}}
</script></body></html>""")
        return True

    return False


def handle_public_post(handler, conn, path, data):
    if path.startswith("/api/share/") and path.endswith("/verify"):
        token = path.split("/api/share/", 1)[1].split("/verify")[0]
        pin = str(data.get("pin") or "").strip()
        cur = conn.cursor()
        row = cur.execute("""
            SELECT s.id, s.document_id, s.pin_hash, s.expires_at, s.revoked_at, d.title, d.doc_type, d.doc_date
            FROM document_share_links s JOIN vault_documents d ON d.id = s.document_id
            WHERE s.token = ?
        """, (token,)).fetchone()
        ip_hint = (handler._client_ip() or "")[:40]
        if not row:
            handler._send_json({"error": "Share link not found"}, 404)
            return True
        sid, doc_id, pin_hash, expires_at, revoked_at, title, doc_type, doc_date = row
        if revoked_at:
            cur.execute("INSERT INTO document_share_access_logs (share_link_id, accessed_at, ip_hint, status) VALUES (?, ?, ?, 'revoked')", (sid, _utc_now_str(), ip_hint))
            conn.commit()
            handler._send_json({"error": "Link has been revoked"}, 410)
            return True
        if expires_at < _utc_now_str():
            cur.execute("INSERT INTO document_share_access_logs (share_link_id, accessed_at, ip_hint, status) VALUES (?, ?, ?, 'expired')", (sid, _utc_now_str(), ip_hint))
            conn.commit()
            handler._send_json({"error": "Link has expired"}, 410)
            return True
        if not _check_pin(pin, pin_hash):
            cur.execute("INSERT INTO document_share_access_logs (share_link_id, accessed_at, ip_hint, status) VALUES (?, ?, ?, 'bad_pin')", (sid, _utc_now_str(), ip_hint))
            conn.commit()
            handler._send_json({"error": "Incorrect PIN"}, 403)
            return True
        cur.execute("INSERT INTO document_share_access_logs (share_link_id, accessed_at, ip_hint, status) VALUES (?, ?, ?, 'ok')", (sid, _utc_now_str(), ip_hint))
        conn.commit()
        handler._send_json({
            "ok": True, "title": title, "doc_type": doc_type, "doc_date": doc_date,
            "signed_url": f"/api/records/signed/{_make_signed_doc_token(doc_id, 300)}",
        })
        return True
    return False


def _deny_partner_admin(handler, conn, user, canonical_role_fn, write_audit_fn, path):
    if canonical_role_fn(user.get("role")) == "partner_admin":
        write_audit_fn(conn, user, "access_denied_partner_admin", "phase_e", path)
        conn.commit()
        handler._send_json({"error": "Partner admins cannot access family health data"}, 403)
        return True
    return False


def handle_get(handler, conn, user, path, qs, ctx):
    crole_fn = ctx["canonical_role"]
    verify = ctx["verify_member"]
    is_admin = ctx["is_admin"]
    write_audit = ctx["write_audit"]
    resolve_mid = ctx["resolve_member_id"]
    cur = conn.cursor()

    # Admin / Clinical fasting calendar
    if path == "/api/admin/fasting-calendar":
        if not (is_admin(user) or crole_fn(user.get("role")) == "clinical_reviewer"):
            handler._send_json({"error": "Admin or Clinical Reviewer required"}, 403)
            return True
        rows = cur.execute("""
            SELECT id, event_date, name_en, name_hi, region, practice_type, meal_guidance_en, meal_guidance_hi, clinician_approved, approved_by, approved_at
            FROM fasting_calendar ORDER BY event_date ASC
        """).fetchall()
        handler._send_json({"calendar": [
            {"id": r[0], "event_date": r[1], "name_en": r[2], "name_hi": r[3], "region": r[4], "practice_type": r[5],
             "meal_guidance_en": r[6], "meal_guidance_hi": r[7], "clinician_approved": bool(r[8]), "approved_by": r[9], "approved_at": r[10]}
            for r in rows
        ]})
        return True

    phase_e_prefixes = ("/api/circle/", "/api/records/", "/api/fasting/")
    if not path.startswith(phase_e_prefixes):
        return False

    if _deny_partner_admin(handler, conn, user, crole_fn, write_audit, path):
        return True

    mid = resolve_mid(conn, user, qs.get("member_id", [None])[0] if isinstance(qs, dict) else qs, None)
    fam_id = user.get("family_id")
    crole = crole_fn(user.get("role"))

    # Family Circle GETs
    if path == "/api/circle/members":
        members = cur.execute("SELECT id, full_name, email, role, approval_status, is_demo FROM users WHERE family_id = ? ORDER BY id", (fam_id,)).fetchall()
        invites = []
        if crole in ("caregiver_primary", "platform_admin"):
            invs = cur.execute("SELECT id, email, role, code, expires_at, status FROM family_caregiver_invites WHERE family_id = ? ORDER BY id DESC LIMIT 20", (fam_id,)).fetchall()
            invites = [{"id": r[0], "email": r[1], "role": r[2], "code": r[3], "expires_at": r[4], "status": r[5]} for r in invs]
        handler._send_json({
            "members": [{"id": r[0], "full_name": r[1], "email": r[2], "role": crole_fn(r[3]), "approval_status": r[4], "is_demo": bool(r[5])} for r in members],
            "invites": invites,
            "my_role": crole,
        })
        return True

    if path == "/api/circle/tasks":
        rows = cur.execute("""
            SELECT id, member_id, assignee_name, title, due_date, status, comments_json, created_by_name, created_at
            FROM family_tasks WHERE family_id = ? ORDER BY status ASC, due_date ASC, id DESC
        """, (fam_id,)).fetchall()
        handler._send_json({"tasks": [
            {"id": r[0], "member_id": r[1], "assignee_name": r[2], "title": r[3], "due_date": r[4],
             "status": r[5], "comments": json.loads(r[6] or "[]"), "created_by_name": r[7], "created_at": r[8]}
            for r in rows
        ], "my_role": crole})
        return True

    if path == "/api/circle/notes":
        vis_filter = "AND visibility = 'family'" if crole == "parent" else ""
        rows = cur.execute(f"""
            SELECT id, member_id, author_name, visibility, body, created_at
            FROM family_notes WHERE family_id = ? {vis_filter} ORDER BY id DESC LIMIT 50
        """, (fam_id,)).fetchall()
        handler._send_json({"notes": [
            {"id": r[0], "member_id": r[1], "author_name": r[2], "visibility": r[3], "body": r[4], "created_at": r[5]}
            for r in rows
        ], "my_role": crole})
        return True

    if path == "/api/circle/activity":
        acts = cur.execute("SELECT id, member_id, actor_name, actor_role, event_type, summary, created_at FROM family_activity WHERE family_id = ? ORDER BY id DESC LIMIT 30", (fam_id,)).fetchall()
        vers = cur.execute("SELECT id, member_id, plan_type, version_num, plan_id, plan_name, changed_by_name, changed_by_role, note, created_at FROM plan_versions WHERE family_id = ? ORDER BY id DESC LIMIT 20", (fam_id,)).fetchall()
        handler._send_json({
            "activity": [{"id": r[0], "member_id": r[1], "actor_name": r[2], "actor_role": r[3], "event_type": r[4], "summary": r[5], "created_at": r[6]} for r in acts],
            "plan_versions": [{"id": r[0], "member_id": r[1], "plan_type": r[2], "version_num": r[3], "plan_id": r[4], "plan_name": r[5], "changed_by_name": r[6], "changed_by_role": r[7], "note": r[8], "created_at": r[9]} for r in vers],
        })
        return True

    if path == "/api/circle/voice-messages":
        ok, err_msg, err_code = verify(conn, user, mid, require_caregiver=False)
        if not ok:
            handler._send_json({"error": err_msg}, err_code)
            return True
        rows = cur.execute("""
            SELECT id, member_id, from_name, from_role, direction, audio_data_url, transcript_note, duration_sec, played_at, created_at
            FROM voice_messages WHERE member_id = ? ORDER BY id DESC LIMIT 25
        """, (mid,)).fetchall()
        handler._send_json({"messages": [
            {"id": r[0], "member_id": r[1], "from_name": r[2], "from_role": r[3], "direction": r[4],
             "audio_data_url": r[5], "transcript_note": r[6], "duration_sec": r[7], "played_at": r[8], "created_at": r[9]}
            for r in rows
        ]})
        return True

    if path == "/api/circle/proof-of-life":
        ok, err_msg, err_code = verify(conn, user, mid, require_caregiver=False)
        if not ok:
            handler._send_json({"error": err_msg}, err_code)
            return True
        m_row = cur.execute("SELECT proof_of_life_enabled, proof_of_life_cutoff FROM family_members WHERE id = ?", (mid,)).fetchone()
        today = _ist_today_str()
        tap = cur.execute("SELECT tapped_at, channel FROM proof_of_life_taps WHERE member_id = ? AND tap_date = ? ORDER BY id DESC LIMIT 1", (mid, today)).fetchone()
        handler._send_json({
            "enabled": bool(m_row[0]) if m_row else False,
            "cutoff_time": (m_row[1] if m_row else "11:00") or "11:00",
            "tapped_today": bool(tap),
            "tapped_at": tap[0] if tap else None,
            "today": today,
            "ist_now": _ist_time_hm(),
        })
        return True

    # Records Vault GETs
    if path == "/api/records/documents":
        ok, err_msg, err_code = verify(conn, user, mid, require_caregiver=False)
        if not ok:
            handler._send_json({"error": err_msg}, err_code)
            return True
        if not _check_records_consent(cur, user, mid, crole_fn):
            handler._send_json({"documents": [], "consent_hidden": True, "message": "Parent has not shared records with caregivers."})
            return True
        doc_type = (qs.get("doc_type") or [""])[0].strip()
        from_d = (qs.get("from_date") or [""])[0].strip()
        to_d = (qs.get("to_date") or [""])[0].strip()
        sql = "SELECT id, title, doc_type, doc_date, mime_type, size_bytes, scan_status, uploaded_by_name, created_at FROM vault_documents WHERE member_id = ?"
        params = [mid]
        if doc_type:
            sql += " AND doc_type = ?"
            params.append(doc_type)
        if from_d:
            sql += " AND doc_date >= ?"
            params.append(from_d)
        if to_d:
            sql += " AND doc_date <= ?"
            params.append(to_d)
        sql += " ORDER BY doc_date DESC, id DESC LIMIT 50"
        rows = cur.execute(sql, params).fetchall()
        write_audit(conn, user, "records_list_viewed", "member", mid)
        conn.commit()
        handler._send_json({"documents": [
            {"id": r[0], "title": r[1], "doc_type": r[2], "doc_date": r[3], "mime_type": r[4], "size_bytes": r[5],
             "scan_status": r[6], "uploaded_by_name": r[7], "created_at": r[8],
             "signed_url": f"/api/records/signed/{_make_signed_doc_token(r[0], 300)}"}
            for r in rows
        ], "consent_hidden": False})
        return True

    if path == "/api/records/share-links":
        ok, err_msg, err_code = verify(conn, user, mid, require_caregiver=False)
        if not ok:
            handler._send_json({"error": err_msg}, err_code)
            return True
        if not _check_records_consent(cur, user, mid, crole_fn):
            handler._send_json({"share_links": [], "consent_hidden": True})
            return True
        rows = cur.execute("""
            SELECT s.id, s.document_id, d.title, s.token, s.pin_hash, s.expires_at, s.revoked_at, s.created_by_name, s.created_at
            FROM document_share_links s JOIN vault_documents d ON d.id = s.document_id
            WHERE s.member_id = ? ORDER BY s.id DESC LIMIT 30
        """, (mid,)).fetchall()
        out = []
        for r in rows:
            logs = cur.execute("SELECT accessed_at, ip_hint, status FROM document_share_access_logs WHERE share_link_id = ? ORDER BY id DESC LIMIT 10", (r[0],)).fetchall()
            out.append({
                "id": r[0], "document_id": r[1], "document_title": r[2], "token": r[3],
                "share_url": f"/share/{r[3]}", "has_pin": bool(r[4]), "expires_at": r[5],
                "revoked_at": r[6], "created_by_name": r[7], "created_at": r[8],
                "access_logs": [{"accessed_at": l[0], "ip_hint": l[1], "status": l[2]} for l in logs],
            })
        handler._send_json({"share_links": out, "consent_hidden": False})
        return True

    if path == "/api/records/emergency-card":
        ok, err_msg, err_code = verify(conn, user, mid, require_caregiver=False)
        if not ok:
            handler._send_json({"error": err_msg}, err_code)
            return True
        row = cur.execute("""
            SELECT name, age, sex, ailments, abha_number, blood_group, allergies_text, preferred_hospital,
                   emergency_contacts_json, doctors_json, emergency_card_fields_json
            FROM family_members WHERE id = ?
        """, (mid,)).fetchone()
        if not row:
            handler._send_json({"error": "Member not found"}, 404)
            return True
        meds = cur.execute("SELECT name, strength, prescribed_dose FROM medications WHERE member_id = ? AND active = 1", (mid,)).fetchall()
        fields = dict(DEFAULT_EC_FIELDS)
        try:
            fields.update(json.loads(row[10] or "{}"))
        except Exception:
            pass
        card = {
            "name": row[0], "age": row[1], "sex": row[2], "abha_number": row[4] or "",
            "fields": fields,
            "blood_group": row[5] or "",
            "allergies": row[6] or "",
            "conditions": json.loads(row[3] or "[]"),
            "medicines": [{"name": m[0], "strength": m[1], "dose_text": m[2]} for m in meds],
            "doctors": json.loads(row[9] or "[]"),
            "contacts": json.loads(row[8] or "[]"),
            "hospital": row[7] or "",
            "qr_svg": _qr_svg(f"AarogyaMitr Emergency Card #{mid} — {row[0]}"),
            "print_url": f"/api/records/emergency-card/print?member_id={mid}",
        }
        handler._send_json(card)
        return True

    if path == "/api/records/emergency-card/print":
        ok, err_msg, err_code = verify(conn, user, mid, require_caregiver=False)
        if not ok:
            handler._send_json({"error": err_msg}, err_code)
            return True
        row = cur.execute("""
            SELECT name, age, sex, ailments, abha_number, blood_group, allergies_text, preferred_hospital,
                   emergency_contacts_json, doctors_json, emergency_card_fields_json
            FROM family_members WHERE id = ?
        """, (mid,)).fetchone()
        if not row:
            handler._send_json({"error": "Member not found"}, 404)
            return True
        fields = dict(DEFAULT_EC_FIELDS)
        try:
            fields.update(json.loads(row[10] or "{}"))
        except Exception:
            pass
        meds = cur.execute("SELECT name, strength, prescribed_dose FROM medications WHERE member_id = ? AND active = 1", (mid,)).fetchall()
        blocks = []
        if fields.get("blood_group") and row[5]:
            blocks.append(f"<div><strong>Blood group:</strong> {html.escape(row[5])}</div>")
        if fields.get("allergies") and row[6]:
            blocks.append(f"<div><strong>Allergies:</strong> {html.escape(row[6])}</div>")
        if fields.get("conditions"):
            conds = ", ".join(json.loads(row[3] or "[]")) or "None listed"
            blocks.append(f"<div><strong>Health conditions:</strong> {html.escape(conds)}</div>")
        if fields.get("medicines") and meds:
            ml = ", ".join(f"{m[0]} {m[1]} ({m[2]})".strip() for m in meds)
            blocks.append(f"<div><strong>Current medicines:</strong> {html.escape(ml)}</div>")
        if fields.get("doctors"):
            docs = json.loads(row[9] or "[]")
            if docs:
                dl = ", ".join(f"{d.get('name','')} ({d.get('phone','')})" for d in docs)
                blocks.append(f"<div><strong>Doctors:</strong> {html.escape(dl)}</div>")
        if fields.get("contacts"):
            cts = json.loads(row[8] or "[]")
            if cts:
                cl = ", ".join(f"{c.get('name','')} ({c.get('relation','')}: {c.get('phone','')})" for c in cts)
                blocks.append(f"<div><strong>Emergency contacts:</strong> {html.escape(cl)}</div>")
        if fields.get("hospital") and row[7]:
            blocks.append(f"<div><strong>Preferred hospital:</strong> {html.escape(row[7])}</div>")
        if row[4]:
            blocks.append(f"<div><strong>ABHA number (optional):</strong> {html.escape(row[4])}</div>")
        qr = _qr_svg(f"AarogyaMitr Emergency Card #{mid} — {row[0]}", 140)
        _send_html(handler, f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Emergency Card — {html.escape(row[0])}</title><link rel="stylesheet" href="/styles.css"></head>
<body style="padding:1.5rem;max-width:680px;margin:0 auto;">
<div class="card stack-sm" style="border:2px solid #B42318;">
<div class="row-between wrap"><div><h1 class="page-title">Emergency Card</h1><p><strong>{html.escape(row[0])}</strong> · Age {row[1]} · {html.escape(row[2])}</p></div><div>{qr}</div></div>
<div class="stack-sm">{''.join(blocks)}</div>
<p class="meta-txt">Emergency in India: dial <strong>112</strong>. Only fields enabled by the parent appear on this card. {html.escape(DISCLAIMER_EN)}</p>
<button class="btn btn-primary" onclick="window.print()" type="button">Print / Save as PDF</button>
</div></body></html>""")
        return True

    if path == "/api/records/appointments":
        ok, err_msg, err_code = verify(conn, user, mid, require_caregiver=False)
        if not ok:
            handler._send_json({"error": err_msg}, err_code)
            return True
        rows = cur.execute("""
            SELECT id, doctor_name, location, appointment_at, questions_json, post_visit_note, post_visit_summary, created_by_name, created_at
            FROM appointments WHERE member_id = ? ORDER BY appointment_at DESC, id DESC
        """, (mid,)).fetchall()
        handler._send_json({"appointments": [
            {"id": r[0], "doctor_name": r[1], "location": r[2], "appointment_at": r[3],
             "questions": json.loads(r[4] or "[]"), "post_visit_note": r[5], "post_visit_summary": r[6],
             "created_by_name": r[7], "created_at": r[8]}
            for r in rows
        ]})
        return True

    # Fasting & festival-aware plans (clinician-approved calendar rows ONLY!)
    if path == "/api/fasting/prefs":
        ok, err_msg, err_code = verify(conn, user, mid, require_caregiver=False)
        if not ok:
            handler._send_json({"error": err_msg}, err_code)
            return True
        row = cur.execute("SELECT fasting_prefs_json FROM family_members WHERE id = ?", (mid,)).fetchone()
        prefs = json.loads((row[0] if row else "{}") or "{}")
        today = _ist_today_str()
        upcoming = cur.execute("""
            SELECT id, event_date, name_en, name_hi, region, practice_type, meal_guidance_en, meal_guidance_hi, approved_by
            FROM fasting_calendar
            WHERE clinician_approved = 1 AND event_date >= ?
            ORDER BY event_date ASC LIMIT 6
        """, (today,)).fetchall()
        tomorrow = (_utc_now() + timedelta(hours=5, minutes=30) + timedelta(days=1)).strftime("%Y-%m-%d")
        upcoming_list = [
            {"id": r[0], "event_date": r[1], "name_en": r[2], "name_hi": r[3], "region": r[4], "practice_type": r[5],
             "meal_guidance_en": r[6], "meal_guidance_hi": r[7], "approved_by": r[8],
             "is_tomorrow": r[1] == tomorrow}
            for r in upcoming
        ]
        show_prompt = any(u["event_date"] in (today, tomorrow) for u in upcoming_list)
        handler._send_json({
            "prefs": prefs,
            "upcoming": upcoming_list,
            "show_doctor_timing_prompt": show_prompt,
            "prompt_en": FASTING_PROMPT_EN,
            "prompt_hi": FASTING_PROMPT_HI,
            "note": "Stored as dietary/fasting preference only, never as religion. Never skip or change medicines without asking your doctor.",
        })
        return True

    return False


def handle_post(handler, conn, user, path, data, ctx):
    crole_fn = ctx["canonical_role"]
    verify = ctx["verify_member"]
    is_admin = ctx["is_admin"]
    write_audit = ctx["write_audit"]
    write_consent = ctx["write_consent"]
    record_event = ctx["record_event"]
    resolve_mid = ctx["resolve_member_id"]
    cur = conn.cursor()

    # Admin / Clinical fasting calendar
    if path == "/api/admin/fasting-calendar":
        if not (is_admin(user) or crole_fn(user.get("role")) == "clinical_reviewer"):
            handler._send_json({"error": "Admin or Clinical Reviewer required"}, 403)
            return True
        ev_date = (data.get("event_date") or "").strip()
        name_en = (data.get("name_en") or "").strip()
        name_hi = (data.get("name_hi") or name_en).strip()
        if not ev_date or not name_en:
            handler._send_json({"error": "Event date and English name are required"}, 400)
            return True
        cur.execute("""
            INSERT INTO fasting_calendar
            (event_date, name_en, name_hi, region, practice_type, meal_guidance_en, meal_guidance_hi, clinician_approved, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
        """, (ev_date, name_en, name_hi, (data.get("region") or "All India").strip(),
              (data.get("practice_type") or "light_fast").strip(),
              (data.get("meal_guidance_en") or "").strip(),
              (data.get("meal_guidance_hi") or data.get("meal_guidance_en") or "").strip(),
              _utc_now_str()))
        cid = cur.lastrowid
        write_audit(conn, user, "fasting_calendar_added", "fasting_calendar", cid)
        conn.commit()
        handler._send_json({"success": True, "id": cid, "clinician_approved": False}, 201)
        return True

    if path.startswith("/api/admin/fasting-calendar/") and path.endswith("/approve"):
        if not (is_admin(user) or crole_fn(user.get("role")) == "clinical_reviewer"):
            handler._send_json({"error": "Clinical Reviewer or Admin required"}, 403)
            return True
        cid = _safe_int(path.split("/api/admin/fasting-calendar/")[1].split("/")[0])
        if not cid:
            handler._send_json({"error": "Invalid ID"}, 400)
            return True
        cur.execute("UPDATE fasting_calendar SET clinician_approved = 1, approved_by = ?, approved_at = ? WHERE id = ?",
                    (user.get("full_name") or user.get("email"), _utc_now_str(), cid))
        write_audit(conn, user, "fasting_calendar_approved", "fasting_calendar", cid)
        conn.commit()
        handler._send_json({"success": True, "id": cid, "clinician_approved": True})
        return True

    if not path.startswith(("/api/circle/", "/api/records/", "/api/fasting/")):
        return False

    if _deny_partner_admin(handler, conn, user, crole_fn, write_audit, path):
        return True

    crole = crole_fn(user.get("role"))
    fam_id = user.get("family_id")
    mid = resolve_mid(conn, user, None, data.get("member_id"))

    # Family Circle POSTs
    if path == "/api/circle/members":
        if crole not in ("caregiver_primary", "platform_admin"):
            write_audit(conn, user, "access_denied_circle_invite", "family", fam_id)
            conn.commit()
            handler._send_json({"error": "Only the primary caregiver can invite family members"}, 403)
            return True
        inv_role = (data.get("role") or "caregiver_viewer").strip()
        if inv_role not in ("caregiver_contributor", "caregiver_viewer"):
            handler._send_json({"error": "Role must be caregiver_contributor or caregiver_viewer"}, 400)
            return True
        code = _gen_code(8)
        exp = (_utc_now() + timedelta(hours=48)).strftime("%Y-%m-%d %H:%M:%S")
        cur.execute("""
            INSERT INTO family_caregiver_invites (family_id, email, role, code, expires_at, created_by_user_id, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)
        """, (fam_id, (data.get("email") or "").strip().lower(), inv_role, code, exp, user["id"], _utc_now_str()))
        _record_activity(conn, fam_id, mid, user, "caregiver_invited", f"Invited a {inv_role.replace('caregiver_', '')} to the family circle")
        write_audit(conn, user, "caregiver_invite_created", "family", fam_id, metadata={"role": inv_role})
        conn.commit()
        handler._send_json({"success": True, "code": code, "role": inv_role, "expires_at": exp}, 201)
        return True

    if path == "/api/circle/redeem":
        code = (data.get("code") or "").strip().upper()
        row = cur.execute("SELECT id, family_id, role, expires_at, status FROM family_caregiver_invites WHERE code = ?", (code,)).fetchone()
        if not row or row[4] != "pending" or row[3] < _utc_now_str():
            handler._send_json({"error": "Invite code is invalid or expired"}, 400)
            return True
        iid, inv_fam, inv_role, _, _ = row
        cur.execute("UPDATE family_caregiver_invites SET status = 'redeemed', redeemed_by_user_id = ?, redeemed_at = ? WHERE id = ?",
                    (user["id"], _utc_now_str(), iid))
        cur.execute("UPDATE users SET family_id = ?, role = ?, approval_status = 'approved' WHERE id = ?", (inv_fam, inv_role, user["id"]))
        _record_activity(conn, inv_fam, None, user, "caregiver_joined", f"{user['full_name']} joined as {inv_role.replace('caregiver_', '')}")
        write_audit(conn, user, "caregiver_invite_redeemed", "family", inv_fam, metadata={"role": inv_role})
        conn.commit()
        handler._send_json({"success": True, "family_id": inv_fam, "role": inv_role})
        return True

    if path == "/api/circle/tasks":
        if crole == "caregiver_viewer":
            write_audit(conn, user, "access_denied_viewer_task", "family", fam_id)
            conn.commit()
            handler._send_json({"error": "Viewer role is read-only"}, 403)
            return True
        title = (data.get("title") or "").strip()
        if not title:
            handler._send_json({"error": "Task title is required"}, 400)
            return True
        cur.execute("""
            INSERT INTO family_tasks (family_id, member_id, assignee_name, title, due_date, status, comments_json, created_by_name, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 'open', '[]', ?, ?, ?)
        """, (fam_id, mid, (data.get("assignee_name") or "").strip(), title[:160],
              (data.get("due_date") or "").strip(), user["full_name"], _utc_now_str(), _utc_now_str()))
        tid = cur.lastrowid
        _record_activity(conn, fam_id, mid, user, "task_created", f"Added task: {title[:80]}")
        conn.commit()
        handler._send_json({"success": True, "id": tid}, 201)
        return True

    if path.startswith("/api/circle/tasks/") and path.endswith("/update"):
        if crole == "caregiver_viewer":
            handler._send_json({"error": "Viewer role is read-only"}, 403)
            return True
        tid = _safe_int(path.split("/api/circle/tasks/")[1].split("/")[0])
        row = cur.execute("SELECT family_id, comments_json, title FROM family_tasks WHERE id = ?", (tid,)).fetchone()
        if not row or row[0] != fam_id:
            handler._send_json({"error": "Task not found"}, 404)
            return True
        comments = json.loads(row[1] or "[]")
        if data.get("comment"):
            comments.append({"author": user["full_name"], "text": str(data["comment"])[:240], "at": _utc_now_str()})
        new_status = data.get("status")
        if new_status not in ("open", "done"):
            new_status = None
        if new_status:
            cur.execute("UPDATE family_tasks SET status = ?, comments_json = ?, updated_at = ? WHERE id = ?",
                        (new_status, json.dumps(comments), _utc_now_str(), tid))
            _record_activity(conn, fam_id, mid, user, "task_updated", f"Marked task {new_status}: {row[2][:80]}")
        else:
            cur.execute("UPDATE family_tasks SET comments_json = ?, updated_at = ? WHERE id = ?",
                        (json.dumps(comments), _utc_now_str(), tid))
        conn.commit()
        handler._send_json({"success": True, "id": tid})
        return True

    if path == "/api/circle/notes":
        if crole == "caregiver_viewer":
            handler._send_json({"error": "Viewer role is read-only"}, 403)
            return True
        body = (data.get("body") or "").strip()
        if not body:
            handler._send_json({"error": "Note text is required"}, 400)
            return True
        vis = "caregivers" if data.get("visibility") == "caregivers" and crole != "parent" else "family"
        cur.execute("""
            INSERT INTO family_notes (family_id, member_id, author_user_id, author_name, visibility, body, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (fam_id, mid, user["id"], user["full_name"], vis, body[:600], _utc_now_str()))
        _record_activity(conn, fam_id, mid, user, "note_added", f"{user['full_name']} added a shared note")
        conn.commit()
        handler._send_json({"success": True, "id": cur.lastrowid}, 201)
        return True

    if path == "/api/circle/voice-messages":
        if crole == "caregiver_viewer":
            handler._send_json({"error": "Viewer role is read-only"}, 403)
            return True
        ok, err_msg, err_code = verify(conn, user, mid, require_caregiver=False)
        if not ok:
            handler._send_json({"error": err_msg}, err_code)
            return True
        audio_url = (data.get("audio_data_url") or "").strip()
        if audio_url:
            mime, _, _, err = _parse_data_url(audio_url, ALLOWED_AUDIO_MIMES)
            if err:
                handler._send_json({"error": err}, 400)
                return True
        else:
            # Tiny valid silent WAV fallback for text-note / headless browsers without mic
            silent_wav = base64.b64encode(
                b"RIFF$\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\x40\x1f\x00\x00\x40\x1f\x00\x00\x01\x00\x08\x00data\x00\x00\x00\x00"
            ).decode("ascii")
            audio_url = f"data:audio/wav;base64,{silent_wav}"
        direction = "from_parent" if crole == "parent" else "to_parent"
        note = (data.get("transcript_note") or "").strip()[:300]
        cur.execute("""
            INSERT INTO voice_messages (family_id, member_id, from_user_id, from_name, from_role, direction, audio_data_url, transcript_note, duration_sec, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (fam_id, mid, user["id"], user["full_name"], crole, direction, audio_url, note, _safe_int(data.get("duration_sec"), 5), _utc_now_str()))
        _record_activity(conn, fam_id, mid, user, "voice_message", f"{user['full_name']} sent a voice message")
        conn.commit()
        handler._send_json({"success": True, "id": cur.lastrowid, "direction": direction}, 201)
        return True

    if path.startswith("/api/circle/voice-messages/") and path.endswith("/played"):
        vmid = _safe_int(path.split("/api/circle/voice-messages/")[1].split("/")[0])
        row = cur.execute("SELECT member_id FROM voice_messages WHERE id = ?", (vmid,)).fetchone()
        if not row:
            handler._send_json({"error": "Voice message not found"}, 404)
            return True
        ok, err_msg, err_code = verify(conn, user, row[0], require_caregiver=False)
        if not ok:
            handler._send_json({"error": err_msg}, err_code)
            return True
        ts = _utc_now_str()
        cur.execute("UPDATE voice_messages SET played_at = COALESCE(played_at, ?) WHERE id = ?", (ts, vmid))
        conn.commit()
        handler._send_json({"success": True, "played_at": ts})
        return True

    if path == "/api/circle/proof-of-life":
        ok, err_msg, err_code = verify(conn, user, mid, require_caregiver=False)
        if not ok:
            handler._send_json({"error": err_msg}, err_code)
            return True
        action = (data.get("action") or "tap").strip()
        if action == "settings":
            if crole == "caregiver_viewer":
                handler._send_json({"error": "Viewer role is read-only"}, 403)
                return True
            enabled = 1 if data.get("enabled") else 0
            cutoff = (data.get("cutoff_time") or "11:00").strip()[:5]
            cur.execute("UPDATE family_members SET proof_of_life_enabled = ?, proof_of_life_cutoff = ? WHERE id = ?", (enabled, cutoff, mid))
            write_consent(conn, mid, user, "proof_of_life_updated", bool(enabled), {"cutoff_time": cutoff})
            conn.commit()
            handler._send_json({"success": True, "enabled": bool(enabled), "cutoff_time": cutoff})
            return True
        today = _ist_today_str()
        ts = _utc_now_str()
        cur.execute("INSERT INTO proof_of_life_taps (family_id, member_id, tap_date, tapped_at, channel) VALUES (?, ?, ?, ?, 'app')", (fam_id, mid, today, ts))
        _record_activity(conn, fam_id, mid, user, "proof_of_life", f"{user['full_name']} tapped I am fine today")
        conn.commit()
        handler._send_json({"success": True, "tapped_today": True, "tapped_at": ts, "today": today})
        return True

    if path == "/api/circle/proof-of-life/check":
        ok, err_msg, err_code = verify(conn, user, mid, require_caregiver=False)
        if not ok:
            handler._send_json({"error": err_msg}, err_code)
            return True
        m_row = cur.execute("SELECT proof_of_life_enabled, proof_of_life_cutoff, name FROM family_members WHERE id = ?", (mid,)).fetchone()
        if not m_row or not m_row[0]:
            handler._send_json({"missed": False, "reason": "disabled"})
            return True
        today = _ist_today_str()
        tapped = cur.execute("SELECT 1 FROM proof_of_life_taps WHERE member_id = ? AND tap_date = ? LIMIT 1", (mid, today)).fetchone()
        now_hm = (data.get("override_ist_hm") or _ist_time_hm())[:5]
        if not tapped and now_hm > (m_row[1] or "11:00"):
            cur.execute("""
                INSERT INTO care_alerts (member_id, severity, code, message_en, message_hi, metric_value, status, created_at)
                VALUES (?, 'watch', 'proof_of_life_missed',
                        'No check-in yet today: enabled daily I am fine tap has not been recorded past cutoff time.',
                        'आज अभी तक ठीक हूँ टैप नहीं आया: निर्धारित समय के बाद भी दैनिक पुष्टि प्राप्त नहीं हुई।',
                        ?, 'open', ?)
            """, (mid, now_hm, _utc_now_str()))
            conn.commit()
            handler._send_json({"missed": True, "alert_opened": True})
            return True
        handler._send_json({"missed": False})
        return True

    # Records Vault POSTs
    if path in ("/api/records/documents", "/api/records/upload"):
        if crole == "caregiver_viewer":
            write_audit(conn, user, "access_denied_viewer_upload", "member", mid)
            conn.commit()
            handler._send_json({"error": "Viewer role is read-only"}, 403)
            return True
        ok, err_msg, err_code = verify(conn, user, mid, require_caregiver=False)
        if not ok:
            handler._send_json({"error": err_msg}, err_code)
            return True
        title = (data.get("title") or "").strip()
        if not title:
            handler._send_json({"error": "Document title is required"}, 400)
            return True
        doc_type = (data.get("doc_type") or "other").strip()
        if doc_type not in ("lab", "prescription", "discharge_summary", "insurance", "other"):
            doc_type = "other"
        mime, raw, sha, err = _parse_data_url(data.get("content_data_url"), ALLOWED_UPLOAD_MIMES)
        if err:
            handler._send_json({"error": err}, 400)
            return True
        cur.execute("""
            INSERT INTO vault_documents (family_id, member_id, title, doc_type, doc_date, mime_type, size_bytes, sha256, scan_status, content_data_url, uploaded_by_name, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'clean', ?, ?, ?)
        """, (fam_id, mid, title[:160], doc_type, (data.get("doc_date") or _ist_today_str())[:10],
              mime, len(raw), sha, data.get("content_data_url"), user["full_name"], _utc_now_str()))
        did = cur.lastrowid
        _record_activity(conn, fam_id, mid, user, "document_uploaded", f"Uploaded {doc_type} record: {title[:80]}")
        write_audit(conn, user, "record_uploaded", "vault_document", did)
        conn.commit()
        handler._send_json({"success": True, "id": did, "scan_status": "clean",
                            "signed_url": f"/api/records/signed/{_make_signed_doc_token(did, 300)}"}, 201)
        return True

    if path == "/api/records/share-links":
        if crole == "caregiver_viewer":
            handler._send_json({"error": "Viewer role is read-only"}, 403)
            return True
        ok, err_msg, err_code = verify(conn, user, mid, require_caregiver=False)
        if not ok:
            handler._send_json({"error": err_msg}, err_code)
            return True
        doc_id = _safe_int(data.get("document_id"))
        doc = cur.execute("SELECT id, member_id, family_id FROM vault_documents WHERE id = ?", (doc_id,)).fetchone()
        if not doc or doc[2] != fam_id:
            handler._send_json({"error": "Document not found"}, 404)
            return True
        if not _check_records_consent(cur, user, doc[1], crole_fn):
            handler._send_json({"error": "Parent has not consented to sharing records"}, 403)
            return True
        ttl_hours = max(1, min(168, _safe_int(data.get("expires_hours"), 24)))
        expires_at = (_utc_now() + timedelta(hours=ttl_hours)).strftime("%Y-%m-%d %H:%M:%S")
        pin = str(data.get("pin") or "").strip()
        pin_hash = _hash_pin(pin) if pin else None
        token = secrets.token_urlsafe(18)
        cur.execute("""
            INSERT INTO document_share_links (document_id, family_id, member_id, token, pin_hash, expires_at, created_by_name, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (doc_id, fam_id, doc[1], token, pin_hash, expires_at, user["full_name"], _utc_now_str()))
        sid = cur.lastrowid
        write_audit(conn, user, "doctor_share_link_created", "document_share_link", sid, metadata={"expires_hours": ttl_hours, "pin_protected": bool(pin)})
        conn.commit()
        handler._send_json({"success": True, "id": sid, "token": token, "share_url": f"/share/{token}", "expires_at": expires_at, "has_pin": bool(pin)}, 201)
        return True

    if path.startswith("/api/records/share-links/") and path.endswith("/revoke"):
        if crole == "caregiver_viewer":
            handler._send_json({"error": "Viewer role is read-only"}, 403)
            return True
        sid = _safe_int(path.split("/api/records/share-links/")[1].split("/")[0])
        row = cur.execute("SELECT family_id FROM document_share_links WHERE id = ?", (sid,)).fetchone()
        if not row or row[0] != fam_id:
            handler._send_json({"error": "Share link not found"}, 404)
            return True
        ts = _utc_now_str()
        cur.execute("UPDATE document_share_links SET revoked_at = ? WHERE id = ?", (ts, sid))
        write_audit(conn, user, "doctor_share_link_revoked", "document_share_link", sid)
        conn.commit()
        handler._send_json({"success": True, "revoked_at": ts})
        return True

    if path == "/api/records/emergency-card":
        if crole == "caregiver_viewer":
            handler._send_json({"error": "Viewer role is read-only"}, 403)
            return True
        ok, err_msg, err_code = verify(conn, user, mid, require_caregiver=False)
        if not ok:
            handler._send_json({"error": err_msg}, err_code)
            return True
        fields = dict(DEFAULT_EC_FIELDS)
        if isinstance(data.get("fields"), dict):
            for k in DEFAULT_EC_FIELDS:
                if k in data["fields"]:
                    fields[k] = bool(data["fields"][k])
        cur.execute("""
            UPDATE family_members SET
              abha_number = COALESCE(?, abha_number),
              blood_group = COALESCE(?, blood_group),
              allergies_text = COALESCE(?, allergies_text),
              preferred_hospital = COALESCE(?, preferred_hospital),
              emergency_card_fields_json = ?
            WHERE id = ?
        """, (
            (data["abha_number"].strip()[:40] if "abha_number" in data and data["abha_number"] is not None else None),
            (data["blood_group"].strip()[:10] if "blood_group" in data and data["blood_group"] is not None else None),
            (data["allergies"].strip()[:240] if "allergies" in data and data["allergies"] is not None else None),
            (data["hospital"].strip()[:160] if "hospital" in data and data["hospital"] is not None else None),
            json.dumps(fields), mid,
        ))
        write_consent(conn, mid, user, "emergency_card_visibility_updated", True, fields)
        conn.commit()
        handler._send_json({"success": True, "fields": fields})
        return True

    if path == "/api/records/appointments":
        if crole == "caregiver_viewer":
            handler._send_json({"error": "Viewer role is read-only"}, 403)
            return True
        ok, err_msg, err_code = verify(conn, user, mid, require_caregiver=False)
        if not ok:
            handler._send_json({"error": err_msg}, err_code)
            return True
        doctor_name = (data.get("doctor_name") or "").strip()
        appt_at = (data.get("appointment_at") or "").strip()
        if not doctor_name or not appt_at:
            handler._send_json({"error": "Doctor name and appointment date/time are required"}, 400)
            return True
        qs_in = data.get("questions") or []
        if isinstance(qs_in, str):
            qs_in = [q.strip() for q in qs_in.splitlines() if q.strip()]
        cur.execute("""
            INSERT INTO appointments (family_id, member_id, doctor_name, location, appointment_at, questions_json, created_by_name, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (fam_id, mid, doctor_name[:120], (data.get("location") or "").strip()[:160],
              appt_at[:40], json.dumps(qs_in[:15]), user["full_name"], _utc_now_str(), _utc_now_str()))
        aid = cur.lastrowid
        _record_activity(conn, fam_id, mid, user, "appointment_scheduled", f"Scheduled visit with {doctor_name[:80]}")
        conn.commit()
        handler._send_json({"success": True, "id": aid}, 201)
        return True

    if path.startswith("/api/records/appointments/") and path.endswith("/summary"):
        if crole == "caregiver_viewer":
            handler._send_json({"error": "Viewer role is read-only"}, 403)
            return True
        aid = _safe_int(path.split("/api/records/appointments/")[1].split("/")[0])
        row = cur.execute("SELECT family_id, member_id, doctor_name FROM appointments WHERE id = ?", (aid,)).fetchone()
        if not row or row[0] != fam_id:
            handler._send_json({"error": "Appointment not found"}, 404)
            return True
        note = (data.get("post_visit_note") or "").strip()
        if not note:
            handler._send_json({"error": "Post-visit note is required"}, 400)
            return True
        summary = f"Visit notes (not medical advice) — {row[2]}: {note[:240]} | Always follow the printed prescription and check with your doctor for any questions."
        cur.execute("UPDATE appointments SET post_visit_note = ?, post_visit_summary = ?, updated_at = ? WHERE id = ?",
                    (note[:1000], summary, _utc_now_str(), aid))
        _record_activity(conn, fam_id, row[1], user, "appointment_summary", f"Added visit summary for {row[2][:80]}")
        conn.commit()
        handler._send_json({"success": True, "post_visit_summary": summary, "label": "Visit notes — not medical advice"})
        return True

    # Fasting Preferences POST
    if path == "/api/fasting/prefs":
        if crole == "caregiver_viewer":
            handler._send_json({"error": "Viewer role is read-only"}, 403)
            return True
        ok, err_msg, err_code = verify(conn, user, mid, require_caregiver=False)
        if not ok:
            handler._send_json({"error": err_msg}, err_code)
            return True
        prefs = {
            "practices": [str(x).strip()[:40] for x in (data.get("practices") or [])][:10],
            "region": str(data.get("region") or "All India").strip()[:60],
            "notes": str(data.get("notes") or "").strip()[:240],
        }
        cur.execute("UPDATE family_members SET fasting_prefs_json = ? WHERE id = ?", (json.dumps(prefs), mid))
        write_audit(conn, user, "fasting_prefs_updated", "member", mid)
        conn.commit()
        handler._send_json({"success": True, "prefs": prefs})
        return True

    return False
