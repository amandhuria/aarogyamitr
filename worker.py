#!/usr/bin/env python3
"""
AarogyaMitr — Standalone Scheduled Messaging Worker (Spec 2 Phase D)
Decoupled from the web process so scheduled reminders/digests never block HTTP requests.
Run once via: python3 worker.py --once
"""

import os
import sys
import sqlite3
from datetime import datetime

import server
import phase_d


def run_once(db_path=None):
    target_db = db_path or os.environ.get("DATABASE_PATH") or server.DB_PATH
    conn = sqlite3.connect(target_db)
    enabled = server._is_flag_enabled(conn, "whatsapp", False)
    if not enabled:
        conn.close()
        return {"ran": False, "reason": "whatsapp flag is OFF"}
    opt_ins = conn.execute("SELECT family_id, member_id, language FROM whatsapp_opt_ins WHERE status = 'opted_in'").fetchall()
    sent = 0
    for fam_id, mid, lang in opt_ins:
        txt, _ = phase_d._render_template("daily_checkin", lang or "en")
        res = phase_d.send_outbound_message(conn, fam_id, mid, txt, template_key="daily_checkin",
                                            urgent=False, bcfg=server.BUSINESS_CONFIG, write_audit_fn=server._write_audit)
        if res.get("ok"):
            sent += 1
    conn.close()
    return {"ran": True, "checked_opt_ins": len(opt_ins), "sent": sent, "timestamp": datetime.utcnow().isoformat()}


if __name__ == "__main__":
    print(run_once())
    if "--once" not in sys.argv:
        print("Pass --once for single scheduled sweep.")
