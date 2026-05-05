const STATUS_LABELS = {
    new: "New",
    contacted: "Contacted",
    engaged: "Engaged",
    appointment_set: "Appt Set",
    appointment_confirmed: "Confirmed",
    sold: "Sold",
    lost: "Lost",
    do_not_contact: "DNC",
};

let state = { leads: [], selectedId: null, status: null };

async function api(path, opts = {}) {
    const res = await fetch(path, {
        headers: { "Content-Type": "application/json" },
        ...opts,
    });
    if (!res.ok) {
        const text = await res.text();
        throw new Error(text || res.statusText);
    }
    if (res.status === 204) return null;
    return res.json();
}

function toast(msg, kind = "") {
    const t = document.createElement("div");
    t.className = `toast ${kind}`;
    t.textContent = msg;
    document.body.appendChild(t);
    setTimeout(() => t.remove(), 4000);
}

// --- Status pills (integration health) -------------------------------------

async function loadStatus() {
    const s = await api("/api/status");
    const items = [
        ["Anthropic", s.anthropic],
        ["Whisper", s.whisper],
        ["Twilio", s.twilio],
        ["SMTP", s.smtp],
        ["DriveCentric", s.drivecentric],
        ["DMS", s.dms],
    ];
    const cluster = document.getElementById("statusCluster");
    cluster.innerHTML = items
        .map(([name, on]) => `<span class="status-pill ${on ? "live" : "mock"}" title="${on ? "Live" : "Mock mode — set credentials in .env to go live"}"><span class="dot"></span>${name}${on ? "" : " · mock"}</span>`)
        .join("");
}

// --- Stats -----------------------------------------------------------------

async function loadStats() {
    const s = await api("/api/stats");
    document.getElementById("statsRow").innerHTML = `
        <div class="stat-card"><h4>Total leads</h4><div class="v">${s.total_leads}</div><div class="sub">${s.new_leads} new this period</div></div>
        <div class="stat-card"><h4>Appointments</h4><div class="v">${s.appointments_set}</div><div class="sub">scheduled</div></div>
        <div class="stat-card"><h4>Touches today</h4><div class="v">${s.contacts_today}</div><div class="sub">across all channels</div></div>
        <div class="stat-card"><h4>By channel</h4><div class="v">${(s.by_channel.voice || 0) + (s.by_channel.sms || 0) + (s.by_channel.email || 0)}</div>
            <div class="sub">📞 ${s.by_channel.voice || 0} · 💬 ${s.by_channel.sms || 0} · ✉️ ${s.by_channel.email || 0}</div>
        </div>
    `;
}

// --- Leads -----------------------------------------------------------------

async function loadLeads() {
    const params = new URLSearchParams();
    const q = document.getElementById("leadSearch").value;
    const st = document.getElementById("statusFilter").value;
    if (q) params.set("q", q);
    if (st) params.set("status", st);
    state.leads = await api(`/api/leads?${params}`);
    renderLeads();
}

function renderLeads() {
    const list = document.getElementById("leadList");
    list.innerHTML = state.leads
        .map((l) => {
            const sub = [l.email, l.phone].filter(Boolean).join(" · ");
            const voi = l.vehicle_of_interest ? `🚗 ${l.vehicle_of_interest}` : "";
            return `
            <li class="lead-item ${l.id === state.selectedId ? "active" : ""}" data-id="${l.id}">
                <div style="display:flex;justify-content:space-between;align-items:center;">
                    <span class="lead-name">${escapeHtml(l.first_name)} ${escapeHtml(l.last_name)}</span>
                    <span class="lead-status status-${l.status}">${STATUS_LABELS[l.status] || l.status}</span>
                </div>
                <div class="lead-sub">${escapeHtml(sub)}</div>
                ${voi ? `<div class="lead-sub">${escapeHtml(voi)}</div>` : ""}
            </li>`;
        })
        .join("");
    list.querySelectorAll(".lead-item").forEach((el) =>
        el.addEventListener("click", () => selectLead(parseInt(el.dataset.id, 10)))
    );
}

function populateStatusFilter() {
    const sel = document.getElementById("statusFilter");
    Object.entries(STATUS_LABELS).forEach(([v, label]) => {
        const opt = document.createElement("option");
        opt.value = v;
        opt.textContent = label;
        sel.appendChild(opt);
    });
}

// --- Lead detail -----------------------------------------------------------

async function selectLead(id) {
    state.selectedId = id;
    renderLeads();
    document.getElementById("detailEmpty").classList.add("hidden");
    document.getElementById("detailContent").classList.remove("hidden");

    const lead = await api(`/api/leads/${id}`);
    document.getElementById("leadName").textContent = `${lead.first_name} ${lead.last_name}`.trim();
    document.getElementById("leadMeta").innerHTML = [
        lead.phone ? `<span>📞 ${escapeHtml(lead.phone)}</span>` : "",
        lead.email ? `<span>✉️ ${escapeHtml(lead.email)}</span>` : "",
        lead.vehicle_of_interest ? `<span>🚗 ${escapeHtml(lead.vehicle_of_interest)}</span>` : "",
        lead.trade_in ? `<span>🔁 Trade: ${escapeHtml(lead.trade_in)}</span>` : "",
        `<span class="lead-status status-${lead.status}">${STATUS_LABELS[lead.status] || lead.status}</span>`,
        lead.tcpa_consent ? `<span style="color:#6dd49a">✓ TCPA consent</span>` : `<span style="color:#ff8d8d">⚠ no TCPA consent</span>`,
    ].join("");

    document.getElementById("previewBox").classList.add("hidden");
    document.getElementById("customInstructions").value = "";

    await loadComms(id);
}

async function loadComms(id) {
    const items = await api(`/api/communications?lead_id=${id}&limit=50`);
    const list = document.getElementById("commsList");
    if (items.length === 0) {
        list.innerHTML = `<li class="comm" style="color:var(--muted)">No communications yet — send the first touch above.</li>`;
        return;
    }
    list.innerHTML = items
        .reverse()
        .map((c) => {
            const tag = c.ai_generated ? `<span class="comm-tag">AI</span>` : `<span class="comm-tag">Human</span>`;
            const status = c.provider_status ? `<span class="comm-tag">${escapeHtml(c.provider_status)}</span>` : "";
            const channelIcon = { voice: "📞", sms: "💬", email: "✉️", note: "📝" }[c.channel] || "•";
            const subj = c.subject ? `<div class="comm-subject">${escapeHtml(c.subject)}</div>` : "";
            const time = new Date(c.created_at).toLocaleString();
            return `
            <li class="comm ${c.direction}">
                <div class="comm-meta">
                    <span class="comm-channel ${c.channel}">${channelIcon} ${c.channel.toUpperCase()} · ${c.direction}${tag}${status}</span>
                    <span>${time}</span>
                </div>
                ${subj}
                <div class="comm-body">${escapeHtml(c.body || c.transcript || "")}</div>
            </li>`;
        })
        .join("");
}

// --- Agent actions ---------------------------------------------------------

async function previewMessage() {
    if (!state.selectedId) return;
    const channel = document.getElementById("channelSel").value;
    const objective = document.getElementById("objectiveSel").value;
    const custom_instructions = document.getElementById("customInstructions").value || null;
    try {
        const draft = await api("/api/agent/preview", {
            method: "POST",
            body: JSON.stringify({
                lead_id: state.selectedId,
                channel,
                objective,
                custom_instructions,
            }),
        });
        const box = document.getElementById("previewBox");
        const subj = draft.metadata && draft.metadata.subject;
        document.getElementById("previewText").textContent = (subj ? `Subject: ${subj}\n\n` : "") + draft.message;
        box.classList.remove("hidden");
    } catch (e) {
        toast(`Preview failed: ${e.message}`, "error");
    }
}

async function sendMessage() {
    if (!state.selectedId) return;
    const channel = document.getElementById("channelSel").value;
    const objective = document.getElementById("objectiveSel").value;
    const custom_instructions = document.getElementById("customInstructions").value || null;
    try {
        await api("/api/agent/send", {
            method: "POST",
            body: JSON.stringify({
                lead_id: state.selectedId,
                channel,
                objective,
                custom_instructions,
            }),
        });
        toast(`Sent ${channel.toUpperCase()} via AI agent`, "success");
        document.getElementById("previewBox").classList.add("hidden");
        await Promise.all([loadComms(state.selectedId), loadStats(), loadLeads()]);
    } catch (e) {
        toast(`Send failed: ${e.message}`, "error");
    }
}

// --- New lead modal --------------------------------------------------------

function setupModal() {
    const modal = document.getElementById("newLeadModal");
    document.getElementById("newLeadBtn").addEventListener("click", () => modal.classList.remove("hidden"));
    document.getElementById("cancelNewLead").addEventListener("click", () => modal.classList.add("hidden"));
    document.getElementById("newLeadForm").addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const fd = new FormData(ev.target);
        const data = Object.fromEntries(fd.entries());
        data.tcpa_consent = fd.get("tcpa_consent") === "on";
        for (const k of ["email", "phone", "vehicle_of_interest", "trade_in", "notes", "last_name"]) {
            if (data[k] === "") delete data[k];
        }
        try {
            const lead = await api("/api/leads", { method: "POST", body: JSON.stringify(data) });
            toast(`Lead created: ${lead.first_name} ${lead.last_name}`, "success");
            modal.classList.add("hidden");
            ev.target.reset();
            await loadLeads();
            await loadStats();
            selectLead(lead.id);
        } catch (e) {
            toast(`Create failed: ${e.message}`, "error");
        }
    });
}

// --- Helpers ---------------------------------------------------------------

function escapeHtml(s) {
    if (s === null || s === undefined) return "";
    return String(s)
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;");
}

// --- Init ------------------------------------------------------------------

async function init() {
    populateStatusFilter();
    setupModal();
    document.getElementById("leadSearch").addEventListener("input", debounce(loadLeads, 250));
    document.getElementById("statusFilter").addEventListener("change", loadLeads);
    document.getElementById("previewBtn").addEventListener("click", previewMessage);
    document.getElementById("sendBtn").addEventListener("click", sendMessage);

    await Promise.all([loadStatus(), loadStats(), loadLeads()]);
    // Auto-refresh every 15s so live calls/SMS show up.
    setInterval(() => {
        loadStats();
        if (state.selectedId) loadComms(state.selectedId);
    }, 15000);
}

function debounce(fn, ms) {
    let t;
    return (...args) => {
        clearTimeout(t);
        t = setTimeout(() => fn(...args), ms);
    };
}

init();
