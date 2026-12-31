// AarogyaMitr Spec 2 Phase E — Flag-gated Family Circle, Records Vault,
// Emergency Card, Appointments, Voice Notes, Proof-of-Life & Fasting Awareness.
// Strictly hidden when respective flags (`family_circle`, `records`, `fasting_aware`) are OFF.

let peMediaRecorder = null;
let peAudioChunks = [];

function peRoleReadOnly() {
  return Boolean(currentUser && currentUser.role === "caregiver_viewer");
}

function peHasWriteRole() {
  return Boolean(currentUser && currentUser.role !== "caregiver_viewer" && currentUser.role !== "partner_admin");
}

async function peFetchFlags() {
  try {
    const cfg = await (await fetch(`${API_BASE}/api/public/config`)).json();
    return (cfg && cfg.feature_flags) || {};
  } catch (_) {
    return {};
  }
}

function peHideSlot(id) {
  const el = document.getElementById(id);
  if (el) { el.style.display = "none"; el.innerHTML = ""; }
}

async function peSync() {
  if (!authToken || !activeMemberId || !currentUser) return;
  const flags = await peFetchFlags();
  const isParent = currentUser.role === "parent";
  const isHi = window.AM_I18N.getLang() === "hi";

  // 1) Parent view slots
  if (isParent) {
    if (flags.family_circle) {
      await peRenderParentProof();
      await peRenderParentVoice();
    } else {
      peHideSlot("p-pe-proof-slot");
      peHideSlot("p-pe-voice-slot");
    }
    if (flags.fasting_aware) {
      await peRenderFastingCard("p-pe-fasting-slot", isHi, true);
    } else {
      peHideSlot("p-pe-fasting-slot");
    }
    if (flags.records || flags.fasting_aware) {
      await peRenderParentSettingsExtras(flags, isHi);
    } else {
      peHideSlot("p-pe-abha-slot");
    }
    return;
  }

  // 2) Caregiver view slots
  if (flags.family_circle) {
    await peRenderCaregiverCircle(isHi);
  } else {
    peHideSlot("cg-pe-circle-slot");
  }
  if (flags.records) {
    await peRenderCaregiverRecords(isHi);
  } else {
    peHideSlot("cg-pe-records-slot");
  }
  if (flags.fasting_aware || flags.family_circle) {
    await peRenderCaregiverPlanExtras(flags, isHi);
  } else {
    peHideSlot("cg-pe-fasting-slot");
  }
}

async function peRenderParentProof() {
  const slot = document.getElementById("p-pe-proof-slot");
  if (!slot) return;
  try {
    const res = await apiFetch(`/api/circle/proof-of-life?member_id=${activeMemberId}`);
    slot.style.display = "flex";
    slot.innerHTML = `
      <div class="card stack-sm center-text">
        <div class="row-between wrap">
          <strong>${escapeHtml(t("pe.pol_title"))}</strong>
          <span class="badge ${res.tapped_today ? "badge-good" : "badge-neutral"}">${escapeHtml(res.tapped_today ? t("pe.pol_done") : t("pe.pol_pending"))}</span>
        </div>
        <button class="btn ${res.tapped_today ? "btn-soft" : "btn-primary"} btn-lg btn-full" type="button" onclick="peTapProof()">
          ${window.iconSvg("check-circle", 22)}
          <span>${escapeHtml(res.tapped_today ? t("pe.pol_tapped_btn") : t("pe.pol_btn"))}</span>
        </button>
        <p class="meta-txt">${escapeHtml(t("pe.pol_sub", { time: res.cutoff_time || "11:00" }))}</p>
      </div>`;
  } catch (_) { peHideSlot("p-pe-proof-slot"); }
}

async function peTapProof() {
  try {
    await apiFetch("/api/circle/proof-of-life", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ member_id: activeMemberId, action: "tap" }),
    });
    showToast(t("pe.pol_done"));
    await peRenderParentProof();
  } catch (err) { showToast(err.message); }
}

async function peRenderParentVoice() {
  const slot = document.getElementById("p-pe-voice-slot");
  if (!slot) return;
  try {
    const res = await apiFetch(`/api/circle/voice-messages?member_id=${activeMemberId}`);
    const msgs = res.messages || [];
    slot.style.display = "flex";
    slot.innerHTML = `
      <div class="card stack-sm">
        <h2 class="card-title">${escapeHtml(t("pe.voice_title"))}</h2>
        ${msgs.length ? `<div class="list-group">${msgs.slice(0, 4).map((m) => `
          <div class="list-row" style="flex-direction:column;align-items:flex-start;gap:0.35rem;">
            <div class="row-between wrap" style="width:100%;">
              <strong>${escapeHtml(m.from_name)}</strong>
              <span class="badge ${m.played_at ? "badge-good" : "badge-watch"}">${escapeHtml(m.played_at ? t("pe.played") : t("pe.new_msg"))}</span>
            </div>
            ${m.transcript_note ? `<div class="body-txt">${escapeHtml(m.transcript_note)}</div>` : ""}
            <audio controls src="${escapeHtml(m.audio_data_url)}" onplay="peMarkVoicePlayed(${m.id})" style="width:100%;max-width:340px;"></audio>
          </div>`).join("")}</div>` : `<p class="muted-txt">${escapeHtml(t("pe.voice_empty"))}</p>`}
        <form class="inline-form" onsubmit="peSendVoiceNote(event, 'p-voice-reply')">
          <label for="p-voice-reply" class="sr-only">${escapeHtml(t("pe.voice_reply_ph"))}</label>
          <input id="p-voice-reply" class="input" placeholder="${escapeHtml(t("pe.voice_reply_ph"))}" required>
          <button class="btn btn-primary" type="submit">${escapeHtml(t("pe.voice_send"))}</button>
        </form>
      </div>`;
  } catch (_) { peHideSlot("p-pe-voice-slot"); }
}

async function peMarkVoicePlayed(id) {
  try {
    await apiFetch(`/api/circle/voice-messages/${id}/played`, { method: "POST" });
  } catch (_) {}
}

async function peSendVoiceNote(e, inputId) {
  e.preventDefault();
  const inp = document.getElementById(inputId);
  const note = inp ? inp.value.trim() : "";
  if (!note) return;
  try {
    await apiFetch("/api/circle/voice-messages", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ member_id: activeMemberId, transcript_note: note, duration_sec: 5 }),
    });
    if (inp) inp.value = "";
    showToast(t("pe.voice_sent"));
    await peSync();
  } catch (err) { showToast(err.message); }
}

async function peRenderFastingCard(slotId, isHi, compact) {
  const slot = document.getElementById(slotId);
  if (!slot) return;
  try {
    const res = await apiFetch(`/api/fasting/prefs?member_id=${activeMemberId}`);
    const upcoming = res.upcoming || [];
    if (!upcoming.length && !res.show_doctor_timing_prompt) { peHideSlot(slotId); return; }
    slot.style.display = "flex";
    const promptTxt = isHi ? res.prompt_hi : res.prompt_en;
    slot.innerHTML = `
      <div class="watch-box stack-sm">
        <div class="row-between wrap">
          <strong>${escapeHtml(t("pe.fasting_title"))}</strong>
          <span class="badge badge-watch">${escapeHtml(upcoming[0] ? window.AM_I18N.formatDateIN(upcoming[0].event_date) : "")}</span>
        </div>
        ${res.show_doctor_timing_prompt ? `<p class="body-txt"><strong>${escapeHtml(promptTxt)}</strong></p>` : ""}
        <div class="list-group">
          ${upcoming.slice(0, compact ? 2 : 4).map((u) => `
            <div class="list-row" style="flex-direction:column;align-items:flex-start;gap:0.2rem;">
              <strong>${escapeHtml(isHi ? u.name_hi : u.name_en)} (${escapeHtml(window.AM_I18N.formatDateIN(u.event_date))})</strong>
              <span class="meta-txt">${escapeHtml(isHi ? u.meal_guidance_hi : u.meal_guidance_en)}</span>
              <span class="meta-txt">${escapeHtml(t("pe.reviewed_by"))}: ${escapeHtml(u.approved_by || "—")}</span>
            </div>`).join("")}
        </div>
        <p class="meta-txt">${escapeHtml(t("pe.fasting_note"))}</p>
      </div>`;
  } catch (_) { peHideSlot(slotId); }
}

async function peRenderParentSettingsExtras(flags, isHi) {
  const slot = document.getElementById("p-pe-abha-slot");
  if (!slot) return;
  try {
    let ecHtml = "";
    if (flags.records) {
      const card = await apiFetch(`/api/records/emergency-card?member_id=${activeMemberId}`);
      const f = card.fields || {};
      ecHtml = `
        <div class="card stack-sm">
          <h2 class="card-title">${escapeHtml(t("pe.ec_title"))}</h2>
          <form class="stack-sm" onsubmit="peSaveEmergencyCard(event)">
            <div class="grid-2">
              <div class="field"><label for="pe-abha-num">${escapeHtml(t("pe.abha_label"))}</label><input id="pe-abha-num" class="input" value="${escapeHtml(card.abha_number || "")}" placeholder="91-XXXX-XXXX-XXXX"></div>
              <div class="field"><label for="pe-blood-grp">${escapeHtml(t("pe.blood_grp"))}</label><input id="pe-blood-grp" class="input" value="${escapeHtml(card.blood_group || "")}" placeholder="O+"></div>
              <div class="field"><label for="pe-allergies">${escapeHtml(t("pe.allergies"))}</label><input id="pe-allergies" class="input" value="${escapeHtml(card.allergies || "")}"></div>
              <div class="field"><label for="pe-hospital">${escapeHtml(t("pe.hospital"))}</label><input id="pe-hospital" class="input" value="${escapeHtml(card.hospital || "")}"></div>
            </div>
            <p class="meta-txt">${escapeHtml(t("pe.ec_toggle_hint"))}</p>
            <div class="consent-box">
              ${["blood_group", "allergies", "conditions", "medicines", "doctors", "contacts", "hospital"].map((k) => `
                <label class="check-row" for="pe-ecf-${k}"><input id="pe-ecf-${k}" type="checkbox" ${f[k] !== false ? "checked" : ""}><span>${escapeHtml(k.replace("_", " "))}</span></label>`).join("")}
            </div>
            <div class="row-gap wrap">
              <button class="btn btn-primary" type="submit">${escapeHtml(t("pe.save_ec"))}</button>
              <a class="btn btn-secondary" href="${escapeHtml(card.print_url)}" target="_blank" rel="noopener">${escapeHtml(t("pe.open_ec"))}</a>
            </div>
          </form>
        </div>`;
    }
    let fastHtml = "";
    if (flags.fasting_aware) {
      const fp = await apiFetch(`/api/fasting/prefs?member_id=${activeMemberId}`);
      const pr = fp.prefs || {};
      fastHtml = `
        <div class="card stack-sm">
          <h2 class="card-title">${escapeHtml(t("pe.fasting_prefs_title"))}</h2>
          <p class="meta-txt">${escapeHtml(t("pe.fasting_note"))}</p>
          <form class="stack-sm" onsubmit="peSaveFastingPrefs(event)">
            <div class="field"><label for="pe-fast-region">${escapeHtml(t("pe.fasting_region"))}</label><input id="pe-fast-region" class="input" value="${escapeHtml(pr.region || "All India")}"></div>
            <div class="field"><label for="pe-fast-notes">${escapeHtml(t("pe.fasting_notes"))}</label><input id="pe-fast-notes" class="input" value="${escapeHtml(pr.notes || "")}"></div>
            <button class="btn btn-secondary" type="submit">${escapeHtml(t("toast.saved"))}</button>
          </form>
        </div>`;
    }
    slot.style.display = "flex";
    slot.innerHTML = ecHtml + fastHtml;
  } catch (_) { peHideSlot("p-pe-abha-slot"); }
}

async function peSaveEmergencyCard(e) {
  e.preventDefault();
  const fields = {};
  ["blood_group", "allergies", "conditions", "medicines", "doctors", "contacts", "hospital"].forEach((k) => {
    const el = document.getElementById(`pe-ecf-${k}`);
    if (el) fields[k] = el.checked;
  });
  try {
    await apiFetch("/api/records/emergency-card", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        member_id: activeMemberId,
        abha_number: document.getElementById("pe-abha-num").value.trim(),
        blood_group: document.getElementById("pe-blood-grp").value.trim(),
        allergies: document.getElementById("pe-allergies").value.trim(),
        hospital: document.getElementById("pe-hospital").value.trim(),
        fields,
      }),
    });
    showToast(t("toast.saved"));
  } catch (err) { showToast(err.message); }
}

async function peSaveFastingPrefs(e) {
  e.preventDefault();
  try {
    await apiFetch("/api/fasting/prefs", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        member_id: activeMemberId,
        region: document.getElementById("pe-fast-region").value.trim(),
        notes: document.getElementById("pe-fast-notes").value.trim(),
        practices: ["light_fast"],
      }),
    });
    showToast(t("toast.saved"));
  } catch (err) { showToast(err.message); }
}

async function peRenderCaregiverCircle(isHi) {
  const slot = document.getElementById("cg-pe-circle-slot");
  if (!slot) return;
  try {
    const [memRes, taskRes, noteRes, actRes, vmRes] = await Promise.all([
      apiFetch("/api/circle/members"),
      apiFetch("/api/circle/tasks"),
      apiFetch("/api/circle/notes"),
      apiFetch("/api/circle/activity"),
      apiFetch(`/api/circle/voice-messages?member_id=${activeMemberId}`),
    ]);
    const ro = peRoleReadOnly();
    const isPrimary = memRes.my_role === "caregiver_primary" || memRes.my_role === "platform_admin";
    slot.style.display = "flex";
    slot.innerHTML = `
      <div class="card stack-sm">
        <div class="row-between wrap">
          <h2 class="card-title">${escapeHtml(t("pe.circle_title"))}</h2>
          <span class="badge badge-neem">${escapeHtml(memRes.my_role)}</span>
        </div>
        <div class="list-group">
          ${(memRes.members || []).map((m) => `
            <div class="list-row"><div><strong>${escapeHtml(m.full_name)}</strong><div class="meta-txt">${escapeHtml(m.email)}</div></div><span class="badge badge-neutral">${escapeHtml(m.role)}</span></div>`).join("")}
        </div>
        ${isPrimary ? `
          <form class="inline-form" onsubmit="peInviteSibling(event)">
            <label for="pe-inv-email" class="sr-only">Sibling email</label>
            <input id="pe-inv-email" class="input" type="email" placeholder="sibling@example.com">
            <label for="pe-inv-role" class="sr-only">Role</label>
            <select id="pe-inv-role" class="input" style="max-width:200px;">
              <option value="caregiver_contributor">Contributor</option>
              <option value="caregiver_viewer">Viewer (read-only)</option>
            </select>
            <button class="btn btn-primary" type="submit">${escapeHtml(t("pe.invite_member"))}</button>
          </form>
          <div id="pe-inv-result" class="meta-txt"></div>` : `<p class="meta-txt">${escapeHtml(t("pe.readonly_note"))}</p>`}
      </div>

      <div class="card stack-sm">
        <h2 class="card-title">${escapeHtml(t("pe.tasks_title"))}</h2>
        <div class="list-group">
          ${(taskRes.tasks || []).map((tk) => `
            <div class="list-row">
              <div><strong>${escapeHtml(tk.title)}</strong><div class="meta-txt">${escapeHtml(tk.assignee_name || "Family")} · ${escapeHtml(tk.due_date ? window.AM_I18N.formatDateIN(tk.due_date) : "—")}</div></div>
              ${ro ? `<span class="badge badge-neutral">${escapeHtml(tk.status)}</span>` : `<button class="btn ${tk.status === "done" ? "btn-soft" : "btn-secondary"}" onclick="peToggleTask(${tk.id}, '${tk.status === "done" ? "open" : "done"}')" type="button">${escapeHtml(tk.status === "done" ? "Done" : "Mark done")}</button>`}
            </div>`).join("")}
        </div>
        ${!ro ? `
          <form class="inline-form" onsubmit="peAddTask(event)">
            <label for="pe-task-title" class="sr-only">${escapeHtml(t("pe.task_ph"))}</label>
            <input id="pe-task-title" class="input" placeholder="${escapeHtml(t("pe.task_ph"))}" required>
            <label for="pe-task-assignee" class="sr-only">Assignee</label>
            <input id="pe-task-assignee" class="input" style="max-width:150px;" placeholder="Assignee">
            <button class="btn btn-primary" type="submit">${escapeHtml(t("pe.add_task"))}</button>
          </form>` : ""}
      </div>

      <div class="card stack-sm">
        <h2 class="card-title">${escapeHtml(t("pe.notes_title"))}</h2>
        <div class="list-group">
          ${(noteRes.notes || []).slice(0, 6).map((n) => `
            <div class="list-row" style="flex-direction:column;align-items:flex-start;gap:0.2rem;">
              <strong>${escapeHtml(n.author_name)} <span class="badge badge-neutral">${escapeHtml(n.visibility)}</span></strong>
              <span class="body-txt">${escapeHtml(n.body)}</span>
            </div>`).join("")}
        </div>
        ${!ro ? `
          <form class="inline-form" onsubmit="peAddNote(event)">
            <label for="pe-note-body" class="sr-only">${escapeHtml(t("pe.note_ph"))}</label>
            <input id="pe-note-body" class="input" placeholder="${escapeHtml(t("pe.note_ph"))}" required>
            <button class="btn btn-secondary" type="submit">${escapeHtml(t("pe.add_note"))}</button>
          </form>` : ""}
      </div>

      <div class="card stack-sm">
        <h2 class="card-title">${escapeHtml(t("pe.voice_title"))}</h2>
        <div class="list-group">
          ${(vmRes.messages || []).slice(0, 4).map((m) => `
            <div class="list-row" style="flex-direction:column;align-items:flex-start;gap:0.25rem;">
              <div class="row-between wrap" style="width:100%;"><strong>${escapeHtml(m.from_name)} (${escapeHtml(m.direction)})</strong><span class="badge ${m.played_at ? "badge-good" : "badge-neutral"}">${escapeHtml(m.played_at ? t("pe.played") : t("pe.unplayed"))}</span></div>
              <span class="meta-txt">${escapeHtml(m.transcript_note || "")}</span>
            </div>`).join("")}
        </div>
        ${!ro ? `
          <form class="inline-form" onsubmit="peSendVoiceNote(event, 'cg-voice-note')">
            <label for="cg-voice-note" class="sr-only">${escapeHtml(t("pe.voice_reply_ph"))}</label>
            <input id="cg-voice-note" class="input" placeholder="${escapeHtml(t("pe.voice_reply_ph"))}" required>
            <button class="btn btn-primary" type="submit">${escapeHtml(t("pe.voice_send"))}</button>
          </form>` : ""}
      </div>

      <div class="card stack-sm">
        <h2 class="card-title">${escapeHtml(t("pe.activity_title"))}</h2>
        <div class="list-group">
          ${(actRes.activity || []).slice(0, 8).map((a) => `
            <div class="list-row"><span>${escapeHtml(a.summary)}</span><span class="meta-txt">${escapeHtml(window.AM_I18N.formatDateTimeIN(a.created_at))}</span></div>`).join("") || `<p class="muted-txt">—</p>`}
        </div>
      </div>`;
  } catch (_) { peHideSlot("cg-pe-circle-slot"); }
}

async function peInviteSibling(e) {
  e.preventDefault();
  try {
    const res = await apiFetch("/api/circle/members", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: document.getElementById("pe-inv-email").value.trim(),
        role: document.getElementById("pe-inv-role").value,
      }),
    });
    const r = document.getElementById("pe-inv-result");
    if (r) r.textContent = `Invite code: ${res.code} (${res.role}, expires ${window.AM_I18N.formatDateTimeIN(res.expires_at)})`;
    showToast(t("toast.saved"));
  } catch (err) { showToast(err.message); }
}

async function peAddTask(e) {
  e.preventDefault();
  try {
    await apiFetch("/api/circle/tasks", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        member_id: activeMemberId,
        title: document.getElementById("pe-task-title").value.trim(),
        assignee_name: document.getElementById("pe-task-assignee").value.trim(),
      }),
    });
    showToast(t("toast.saved"));
    await peRenderCaregiverCircle(window.AM_I18N.getLang() === "hi");
  } catch (err) { showToast(err.message); }
}

async function peToggleTask(tid, status) {
  try {
    await apiFetch(`/api/circle/tasks/${tid}/update`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    });
    await peRenderCaregiverCircle(window.AM_I18N.getLang() === "hi");
  } catch (err) { showToast(err.message); }
}

async function peAddNote(e) {
  e.preventDefault();
  try {
    await apiFetch("/api/circle/notes", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ member_id: activeMemberId, body: document.getElementById("pe-note-body").value.trim(), visibility: "family" }),
    });
    showToast(t("toast.saved"));
    await peRenderCaregiverCircle(window.AM_I18N.getLang() === "hi");
  } catch (err) { showToast(err.message); }
}

async function peRenderCaregiverRecords(isHi) {
  const slot = document.getElementById("cg-pe-records-slot");
  if (!slot) return;
  try {
    const [docsRes, sharesRes, ecRes, apptRes] = await Promise.all([
      apiFetch(`/api/records/documents?member_id=${activeMemberId}`),
      apiFetch(`/api/records/share-links?member_id=${activeMemberId}`),
      apiFetch(`/api/records/emergency-card?member_id=${activeMemberId}`),
      apiFetch(`/api/records/appointments?member_id=${activeMemberId}`),
    ]);
    const ro = peRoleReadOnly();
    const docs = docsRes.documents || [];
    slot.style.display = "flex";
    slot.innerHTML = `
      <div class="card stack-sm">
        <div class="row-between wrap">
          <h2 class="card-title">${escapeHtml(t("pe.records_title"))}</h2>
          <a class="btn btn-secondary" href="${escapeHtml(ecRes.print_url)}" target="_blank" rel="noopener">${escapeHtml(t("pe.open_ec"))}</a>
        </div>
        ${docsRes.consent_hidden ? `<div class="watch-box">${escapeHtml(t("pe.records_hidden"))}</div>` : `
          ${!ro ? `
            <form class="stack-sm" onsubmit="peUploadDoc(event)">
              <div class="grid-2">
                <div class="field"><label for="pe-doc-title">${escapeHtml(t("pe.doc_title"))}</label><input id="pe-doc-title" class="input" required placeholder="Blood test PDF"></div>
                <div class="field"><label for="pe-doc-type">${escapeHtml(t("pe.doc_type"))}</label><select id="pe-doc-type" class="input"><option value="lab">Lab</option><option value="prescription">Prescription</option><option value="discharge_summary">Discharge summary</option><option value="insurance">Insurance</option><option value="other">Other</option></select></div>
                <div class="field"><label for="pe-doc-date">${escapeHtml(t("pe.doc_date"))}</label><input id="pe-doc-date" class="input" type="date"></div>
                <div class="field"><label for="pe-doc-file">${escapeHtml(t("pe.doc_file"))}</label><input id="pe-doc-file" class="input" type="file" accept=".pdf,image/png,image/jpeg,image/webp"></div>
              </div>
              <button class="btn btn-primary" type="submit">${escapeHtml(t("pe.upload_doc"))}</button>
            </form>` : ""}
          <div class="list-group">
            ${docs.map((d) => `
              <div class="list-row" style="flex-wrap:wrap;gap:0.5rem;">
                <div><strong>${escapeHtml(d.title)}</strong><div class="meta-txt">${escapeHtml(d.doc_type)} · ${escapeHtml(window.AM_I18N.formatDateIN(d.doc_date))} · ${escapeHtml(d.scan_status)}</div></div>
                <div class="row-gap wrap">
                  <a class="btn btn-secondary" href="${escapeHtml(d.signed_url)}" target="_blank" rel="noopener">Open</a>
                  ${!ro ? `<button class="btn btn-soft" onclick="peCreateShareLink(${d.id})" type="button">${escapeHtml(t("pe.create_share"))}</button>` : ""}
                </div>
              </div>`).join("") || `<p class="muted-txt">${escapeHtml(t("pe.records_empty"))}</p>`}
          </div>
          <div id="pe-share-links-list" class="list-group">
            ${(sharesRes.share_links || []).map((s) => `
              <div class="list-row" style="flex-wrap:wrap;gap:0.4rem;">
                <div><a href="${escapeHtml(s.share_url)}" target="_blank" rel="noopener">${escapeHtml(s.share_url)}</a><div class="meta-txt">${escapeHtml(s.document_title)} · ${s.has_pin ? "PIN" : "No PIN"} · Logs: ${(s.access_logs || []).length}</div></div>
                ${s.revoked_at ? `<span class="badge badge-urgent">Revoked</span>` : (!ro ? `<button class="btn btn-danger" onclick="peRevokeShare(${s.id})" type="button">${escapeHtml(t("pe.revoke_share"))}</button>` : "")}
              </div>`).join("")}
          </div>`}
      </div>

      <div class="card stack-sm">
        <div class="row-between wrap">
          <h2 class="card-title">${escapeHtml(t("pe.ec_title"))}</h2>
          <button class="btn btn-secondary" onclick="peDownloadEmergencyWallpaper()" type="button">${escapeHtml(t("pe.download_wall"))}</button>
        </div>
        <div class="row-between wrap">
          <div class="stack-sm" style="max-width:460px;">
            <p class="body-txt"><strong>${escapeHtml(ecRes.name)}</strong> · ${escapeHtml(ecRes.fields && ecRes.fields.blood_group !== false ? (ecRes.blood_group || "—") : "Hidden by parent")}</p>
            <p class="meta-txt">${escapeHtml(ecRes.fields && ecRes.fields.hospital !== false ? (ecRes.hospital || "") : "")}</p>
            ${ecRes.abha_number ? `<p class="meta-txt">ABHA: ${escapeHtml(ecRes.abha_number)}</p>` : ""}
          </div>
          <div>${ecRes.qr_svg || ""}</div>
        </div>
      </div>

      <div class="card stack-sm">
        <h2 class="card-title">${escapeHtml(t("pe.appts_title"))}</h2>
        ${!ro ? `
          <form class="stack-sm" onsubmit="peAddAppt(event)">
            <div class="grid-2">
              <div class="field"><label for="pe-appt-doc">${escapeHtml(t("pe.appt_doc"))}</label><input id="pe-appt-doc" class="input" required placeholder="Dr. A. Kapoor"></div>
              <div class="field"><label for="pe-appt-at">${escapeHtml(t("pe.appt_when"))}</label><input id="pe-appt-at" class="input" type="datetime-local" required></div>
            </div>
            <div class="field"><label for="pe-appt-q">${escapeHtml(t("pe.appt_questions"))}</label><input id="pe-appt-q" class="input" placeholder="Check HbA1c target, morning walk"></div>
            <button class="btn btn-primary" type="submit">${escapeHtml(t("pe.add_appt"))}</button>
          </form>` : ""}
        <div class="list-group">
          ${(apptRes.appointments || []).map((a) => `
            <div class="list-row" style="flex-direction:column;align-items:flex-start;gap:0.3rem;">
              <strong>${escapeHtml(a.doctor_name)} · ${escapeHtml(window.AM_I18N.formatDateTimeIN(a.appointment_at))}</strong>
              ${a.post_visit_summary ? `<div class="meta-txt">${escapeHtml(a.post_visit_summary)}</div>` : (!ro ? `
                <form class="inline-form" style="width:100%;" onsubmit="peSaveApptSummary(event, ${a.id})">
                  <label for="pe-sum-${a.id}" class="sr-only">Post-visit note</label>
                  <input id="pe-sum-${a.id}" class="input" placeholder="Post-visit note" required>
                  <button class="btn btn-secondary" type="submit">Summarize</button>
                </form>` : "")}
            </div>`).join("") || `<p class="muted-txt">${escapeHtml(t("pe.appts_empty"))}</p>`}
        </div>
      </div>`;
  } catch (_) { peHideSlot("cg-pe-records-slot"); }
}

function peFileToDataUrl(file) {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(r.result);
    r.onerror = () => reject(new Error("Could not read file"));
    r.readAsDataURL(file);
  });
}

async function peUploadDoc(e) {
  e.preventDefault();
  try {
    const fInp = document.getElementById("pe-doc-file");
    let dataUrl = "";
    if (fInp && fInp.files && fInp.files[0]) {
      dataUrl = await peFileToDataUrl(fInp.files[0]);
    } else {
      // Minimal valid 1-pixel PNG fallback when testing upload flow without file picker
      dataUrl = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==";
    }
    await apiFetch("/api/records/documents", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        member_id: activeMemberId,
        title: document.getElementById("pe-doc-title").value.trim(),
        doc_type: document.getElementById("pe-doc-type").value,
        doc_date: document.getElementById("pe-doc-date").value,
        content_data_url: dataUrl,
      }),
    });
    showToast(t("toast.saved"));
    await peRenderCaregiverRecords(window.AM_I18N.getLang() === "hi");
  } catch (err) { showToast(err.message); }
}

async function peCreateShareLink(docId) {
  const pin = window.prompt("Optional PIN for doctor share link (leave blank for no PIN):", "") || "";
  try {
    const res = await apiFetch("/api/records/share-links", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ document_id: docId, expires_hours: 24, pin }),
    });
    showToast(`Created share link: ${res.share_url}`);
    await peRenderCaregiverRecords(window.AM_I18N.getLang() === "hi");
  } catch (err) { showToast(err.message); }
}

async function peRevokeShare(sid) {
  try {
    await apiFetch(`/api/records/share-links/${sid}/revoke`, { method: "POST" });
    showToast("Share link revoked");
    await peRenderCaregiverRecords(window.AM_I18N.getLang() === "hi");
  } catch (err) { showToast(err.message); }
}

async function peAddAppt(e) {
  e.preventDefault();
  try {
    await apiFetch("/api/records/appointments", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        member_id: activeMemberId,
        doctor_name: document.getElementById("pe-appt-doc").value.trim(),
        appointment_at: document.getElementById("pe-appt-at").value,
        questions: [document.getElementById("pe-appt-q").value.trim()].filter(Boolean),
      }),
    });
    showToast(t("toast.saved"));
    await peRenderCaregiverRecords(window.AM_I18N.getLang() === "hi");
  } catch (err) { showToast(err.message); }
}

async function peSaveApptSummary(e, aid) {
  e.preventDefault();
  try {
    await apiFetch(`/api/records/appointments/${aid}/summary`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ post_visit_note: document.getElementById(`pe-sum-${aid}`).value.trim() }),
    });
    showToast(t("toast.saved"));
    await peRenderCaregiverRecords(window.AM_I18N.getLang() === "hi");
  } catch (err) { showToast(err.message); }
}

async function peDownloadEmergencyWallpaper() {
  try {
    const ec = await apiFetch(`/api/records/emergency-card?member_id=${activeMemberId}`);
    const c = document.createElement("canvas");
    c.width = 720; c.height = 1280;
    const ctx = c.getContext("2d");
    ctx.fillStyle = "#1B2A41"; ctx.fillRect(0, 0, 720, 1280);
    ctx.fillStyle = "#FFFFFF"; ctx.fillRect(48, 120, 624, 620);
    ctx.fillStyle = "#B42318"; ctx.font = "bold 40px sans-serif"; ctx.fillText("Emergency Medical Card", 84, 200);
    ctx.fillStyle = "#1B2A41"; ctx.font = "bold 34px sans-serif"; ctx.fillText(String(ec.name || ""), 84, 270);
    ctx.font = "28px sans-serif";
    if (ec.fields && ec.fields.blood_group !== false) ctx.fillText(`Blood group: ${ec.blood_group || "—"}`, 84, 340);
    if (ec.fields && ec.fields.allergies !== false) ctx.fillText(`Allergies: ${String(ec.allergies || "None").slice(0, 32)}`, 84, 400);
    if (ec.fields && ec.fields.hospital !== false) ctx.fillText(`Hospital: ${String(ec.hospital || "—").slice(0, 30)}`, 84, 460);
    ctx.fillStyle = "#B42318"; ctx.font = "bold 32px sans-serif"; ctx.fillText("Emergency (India): Dial 112", 84, 560);
    ctx.fillStyle = "#475569"; ctx.font = "20px sans-serif"; ctx.fillText("Generated by AarogyaMitr", 84, 650);
    const a = document.createElement("a");
    a.href = c.toDataURL("image/png"); a.download = "emergency-card-wallpaper.png"; a.click();
    showToast("Wallpaper downloaded");
  } catch (err) { showToast(err.message); }
}

async function peRenderCaregiverPlanExtras(flags, isHi) {
  const slot = document.getElementById("cg-pe-fasting-slot");
  if (!slot) return;
  let htmlOut = "";
  if (flags.fasting_aware) {
    try {
      const res = await apiFetch(`/api/fasting/prefs?member_id=${activeMemberId}`);
      const upcoming = res.upcoming || [];
      if (upcoming.length || res.show_doctor_timing_prompt) {
        htmlOut += `
          <div class="watch-box stack-sm">
            <strong>${escapeHtml(t("pe.fasting_title"))}</strong>
            ${res.show_doctor_timing_prompt ? `<p class="body-txt">${escapeHtml(isHi ? res.prompt_hi : res.prompt_en)}</p>` : ""}
            <span class="meta-txt">${upcoming.slice(0, 2).map((u) => `${escapeHtml(isHi ? u.name_hi : u.name_en)} (${escapeHtml(window.AM_I18N.formatDateIN(u.event_date))})`).join(" · ")}</span>
          </div>`;
      }
    } catch (_) {}
  }
  if (flags.family_circle) {
    try {
      const act = await apiFetch("/api/circle/activity");
      const vers = act.plan_versions || [];
      if (vers.length) {
        htmlOut += `
          <div class="card stack-sm">
            <h2 class="card-title">${escapeHtml(t("pe.plan_versions_title"))}</h2>
            <div class="list-group">${vers.slice(0, 6).map((v) => `
              <div class="list-row"><span>${escapeHtml(v.plan_type)} v${v.version_num}: ${escapeHtml(v.plan_name)} (${escapeHtml(v.changed_by_name)})</span><span class="meta-txt">${escapeHtml(window.AM_I18N.formatDateTimeIN(v.created_at))}</span></div>`).join("")}</div>
          </div>`;
      }
    } catch (_) {}
  }
  if (htmlOut) { slot.style.display = "flex"; slot.innerHTML = htmlOut; }
  else peHideSlot("cg-pe-fasting-slot");
}

const _pePrevRenderApp = window.renderApp;
window.renderApp = function () {
  _pePrevRenderApp();
  peSync().catch(() => {});
};
