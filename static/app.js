/**
 * Aid Station Resource Management - OS Concurrency Frontend Logic
 * Group 2: Operating Systems Project - Full Functional App
 */

// App State
let currentRole = null; // 'STATION_D' or 'STATION'
let currentStationId = null; // 'A', 'B', 'C'
let currentOperatorName = null;
let currentToken = null;
let approvalPollingTimer = null;
let dataPollingTimer = null;
let lastLogId = 0;
let currentAdminTab = 'tab-overview';

// ========================================================
// INITIALIZATION & SESSION PERSISTENCE
// ========================================================
document.addEventListener("DOMContentLoaded", () => {
  // Check if session exists in sessionStorage
  const savedRole = sessionStorage.getItem("os_role");
  const savedToken = sessionStorage.getItem("os_token");
  const savedStationId = sessionStorage.getItem("os_station_id");
  const savedOpName = sessionStorage.getItem("os_op_name");

  if (savedRole === "STATION_D" && savedToken) {
    currentRole = "STATION_D";
    currentToken = savedToken;
    showAdminScreen();
  } else if (savedRole === "STATION" && savedToken && savedStationId) {
    currentRole = "STATION";
    currentStationId = savedStationId;
    currentOperatorName = savedOpName;
    currentToken = savedToken;
    showStationScreen();
  } else {
    showRoleSelectionScreen();
  }

  // Stress test slider
  const slider = document.getElementById("slider-runners");
  if (slider) {
    slider.addEventListener("input", (e) => {
      document.getElementById("runner-val-display").innerText = e.target.value;
    });
  }

  // Clear trace log
  const btnClearLog = document.getElementById("btn-clear-log");
  if (btnClearLog) {
    btnClearLog.addEventListener("click", () => {
      document.getElementById("console-logs").innerHTML = "";
    });
  }
});

// ========================================================
// SCREEN SWITCHING
// ========================================================
function showRoleSelectionScreen() {
  stopPolling();
  document.getElementById("screen-role-selection").style.display = "flex";
  document.getElementById("screen-station-view").style.display = "none";
  document.getElementById("screen-admin-view").style.display = "none";
}

function showStationScreen() {
  stopPolling();
  document.getElementById("screen-role-selection").style.display = "none";
  document.getElementById("screen-station-view").style.display = "block";
  document.getElementById("screen-admin-view").style.display = "none";

  document.getElementById("station-badge-id").innerText = `STATION ${currentStationId}`;
  document.getElementById("station-view-name").innerText = `Aid Station ${currentStationId}`;
  document.getElementById("station-view-operator").innerText = currentOperatorName || "Volunteer";

  fetchStationData();
  dataPollingTimer = setInterval(fetchStationData, 800);
}

function showAdminScreen() {
  stopPolling();
  document.getElementById("screen-role-selection").style.display = "none";
  document.getElementById("screen-station-view").style.display = "none";
  document.getElementById("screen-admin-view").style.display = "block";

  fetchAdminData();
  loadDatabaseAuditLogs();
  dataPollingTimer = setInterval(() => {
    fetchAdminData();
    fetchLogs();
  }, 900);
}

function stopPolling() {
  if (dataPollingTimer) clearInterval(dataPollingTimer);
  if (approvalPollingTimer) clearInterval(approvalPollingTimer);
}

function logoutCurrentRole() {
  sessionStorage.clear();
  currentRole = null;
  currentStationId = null;
  currentToken = null;
  currentOperatorName = null;
  showRoleSelectionScreen();
}

// ========================================================
// ROLE SELECTION & AUTHENTICATION
// ========================================================
let pendingRegisterStationId = null;

function openStationRegisterModal(stationId, stationName) {
  pendingRegisterStationId = stationId;
  document.getElementById("register-modal-title").innerText = `Join ${stationName}`;
  document.getElementById("input-operator-name").value = "";
  document.getElementById("register-error").style.display = "none";
  openModal("modal-station-register");
}

function handleEnterRegister(e) {
  if (e.key === "Enter") submitStationRegistration();
}

function submitStationRegistration() {
  const name = document.getElementById("input-operator-name").value.trim();
  const errBox = document.getElementById("register-error");

  if (!name) {
    errBox.innerText = "Please enter your name or volunteer ID.";
    errBox.style.display = "block";
    return;
  }

  fetch("/api/auth/register_station", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      station_id: pendingRegisterStationId,
      operator_name: name
    })
  })
    .then(r => r.json())
    .then(data => {
      if (data.success) {
        closeModal("modal-station-register");
        const reg = data.registration;
        currentToken = reg.token;
        currentStationId = reg.station_id;
        currentOperatorName = reg.operator_name;

        // Open Waiting Approval Modal
        document.getElementById("waiting-station-name").innerText = `Station ${reg.station_id}`;
        document.getElementById("waiting-operator-name").innerText = reg.operator_name;
        openModal("modal-waiting-approval");

        // Start polling for approval
        approvalPollingTimer = setInterval(checkRegistrationApproval, 1000);
      } else {
        errBox.innerText = data.message || "Registration failed.";
        errBox.style.display = "block";
      }
    })
    .catch(err => {
      errBox.innerText = "Connection error. Please try again.";
      errBox.style.display = "block";
    });
}

function checkRegistrationApproval() {
  if (!currentToken) return;

  fetch(`/api/auth/check_registration?token=${currentToken}`)
    .then(r => r.json())
    .then(data => {
      if (data.status === "APPROVED") {
        clearInterval(approvalPollingTimer);
        closeModal("modal-waiting-approval");

        // Save session
        sessionStorage.setItem("os_role", "STATION");
        sessionStorage.setItem("os_token", currentToken);
        sessionStorage.setItem("os_station_id", currentStationId);
        sessionStorage.setItem("os_op_name", currentOperatorName);

        currentRole = "STATION";
        showStationScreen();
      } else if (data.status === "REJECTED") {
        clearInterval(approvalPollingTimer);
        closeModal("modal-waiting-approval");
        alert("Your request to join this station was rejected by Station D.");
        logoutCurrentRole();
      }
    })
    .catch(err => console.error("Polling error:", err));
}

function cancelRegistrationWait() {
  clearInterval(approvalPollingTimer);
  closeModal("modal-waiting-approval");
  currentToken = null;
}

// Station D Login
function openAdminLoginModal() {
  document.getElementById("input-admin-password").value = "";
  document.getElementById("admin-login-error").style.display = "none";
  openModal("modal-admin-login");
}

function handleEnterAdminLogin(e) {
  if (e.key === "Enter") submitAdminLogin();
}

function submitAdminLogin() {
  const pwd = document.getElementById("input-admin-password").value;
  const errBox = document.getElementById("admin-login-error");

  fetch("/api/auth/login_admin", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ password: pwd })
  })
    .then(r => r.json())
    .then(data => {
      if (data.success) {
        closeModal("modal-admin-login");
        currentToken = data.token;
        currentRole = "STATION_D";

        sessionStorage.setItem("os_role", "STATION_D");
        sessionStorage.setItem("os_token", currentToken);
        showAdminScreen();
      } else {
        errBox.innerText = data.message || "Invalid password.";
        errBox.style.display = "block";
      }
    })
    .catch(err => {
      errBox.innerText = "Authentication request failed.";
      errBox.style.display = "block";
    });
}

// ========================================================
// STATION FIELD OPERATOR OPERATIONS (STATION A, B, C)
// ========================================================
function fetchStationData() {
  if (!currentStationId || !currentToken) return;

  fetch(`/api/station/state?station_id=${currentStationId}&token=${currentToken}`, {
    headers: { "Authorization": `Bearer ${currentToken}` }
  })
    .then(r => {
      if (r.status === 401 || r.status === 403) {
        alert("Session expired or station authorization revoked.");
        logoutCurrentRole();
        return null;
      }
      return r.json();
    })
    .then(data => {
      if (!data || !data.station) return;
      renderStationView(data.station);
    })
    .catch(err => console.error("Fetch station data error:", err));
}

function renderStationView(st) {
  // Update stock counts
  document.getElementById("st-drinks-count").innerText = st.stocks.drinks;
  document.getElementById("st-snacks-count").innerText = st.stocks.snacks;
  document.getElementById("st-meds-count").innerText = st.stocks.meds;

  document.getElementById("st-drinks-thresh").innerText = st.thresholds.drinks;
  document.getElementById("st-snacks-thresh").innerText = st.thresholds.snacks;
  document.getElementById("st-meds-thresh").innerText = st.thresholds.meds;

  // Mutex badge
  const mutexPill = document.getElementById("station-view-mutex");
  if (st.is_locked) {
    mutexPill.innerText = `MUTEX: LOCKED (${st.lock_holder || 'Busy'})`;
    mutexPill.className = "status-indicator-pill locked";
  } else {
    mutexPill.innerText = "MUTEX: UNLOCKED";
    mutexPill.className = "status-indicator-pill";
  }

  // Warning Banner
  const warningBanner = document.getElementById("station-warning-banner");
  const lowItems = [];
  if (st.stocks.drinks <= st.thresholds.drinks) lowItems.push(`Drinks (${st.stocks.drinks})`);
  if (st.stocks.snacks <= st.thresholds.snacks) lowItems.push(`Snacks (${st.stocks.snacks})`);
  if (st.stocks.meds <= st.thresholds.meds) lowItems.push(`Meds (${st.stocks.meds})`);

  if (lowItems.length > 0) {
    warningBanner.style.display = "flex";
    document.getElementById("banner-warning-desc").innerText = 
      `Low stock threshold breached for: ${lowItems.join(", ")}. Low-stock signal dispatched to Station D!`;
  } else {
    warningBanner.style.display = "none";
  }
}

// Station Take - Single Tap
function stationTake(item, amount = 1) {
  executeTake(item, amount);
}

// Station Take - Manual Input Box
function stationTakeFromInput(item) {
  const inputEl = document.getElementById(`input-take-${item}`);
  const val = parseInt(inputEl.value);

  if (isNaN(val) || val <= 0) {
    alert("Please enter a valid positive number.");
    inputEl.focus();
    return;
  }

  executeTake(item, val);
  inputEl.value = "";
}

function handleEnterTake(event, item) {
  if (event.key === "Enter") {
    stationTakeFromInput(item);
  }
}

function checkPublicUrl() {
  fetch("/api/public_url")
    .then(r => r.json())
    .then(data => {
      const input = document.getElementById("share-link-input");
      const btn = document.getElementById("btn-copy-link");
      if (data && data.public_url) {
        if (input) {
          input.value = data.public_url;
          input.classList.add("ready");
        }
        if (btn) btn.disabled = false;
      }
    })
    .catch(() => {});
}

function copyWhatsAppLink() {
  const input = document.getElementById("share-link-input");
  if (!input || !input.value) return;

  navigator.clipboard.writeText(input.value)
    .then(() => {
      showToast("📋 Shareable link copied!");
    })
    .catch(() => {
      input.select();
      document.execCommand("copy");
      showToast("📋 Link copied to clipboard!");
    });
}

// Check public URL periodically on startup
setInterval(checkPublicUrl, 3000);
setTimeout(checkPublicUrl, 1000);

function showToast(message, duration = 3000) {
  let toast = document.getElementById("app-toast");
  if (!toast) {
    toast = document.createElement("div");
    toast.id = "app-toast";
    toast.className = "toast-notice";
    document.body.appendChild(toast);
  }
  toast.innerText = message;
  toast.style.display = "block";
  setTimeout(() => {
    if (toast) toast.style.display = "none";
  }, duration);
}

function executeTake(item, amount) {
  fetch("/api/runner/take", {
    method: "POST",
    headers: { 
      "Content-Type": "application/json",
      "Authorization": `Bearer ${currentToken}`
    },
    body: JSON.stringify({
      station_id: currentStationId,
      item: item,
      amount: amount,
      use_mutex: true,
      token: currentToken
    })
  })
    .then(r => r.json())
    .then(res => {
      if (!res.success) {
        alert(res.message || "Take failed");
      }
      fetchStationData();
    })
    .catch(err => {
      console.error("Take network error:", err);
      showToast("⚠️ Weak signal: Retrying deduction...");
      setTimeout(() => executeTake(item, amount), 2000);
    });
}

// Submit Restock Request from Station to Station D
function submitRestockRequest() {
  const item = document.getElementById("req-item-select").value;
  const amount = parseInt(document.getElementById("req-amount-input").value) || 20;
  const feedback = document.getElementById("station-req-feedback");

  fetch("/api/station/request_restock", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Authorization": `Bearer ${currentToken}`
    },
    body: JSON.stringify({
      station_id: currentStationId,
      item: item,
      amount: amount,
      token: currentToken
    })
  })
    .then(r => r.json())
    .then(res => {
      feedback.style.display = "block";
      if (res.success) {
        feedback.className = "feedback-msg success";
        feedback.innerText = `✅ Restock request for ${amount}x ${item.toUpperCase()} sent to Station D!`;
      } else {
        feedback.className = "feedback-msg";
        feedback.innerText = res.message || "Request failed";
      }
      setTimeout(() => { feedback.style.display = "none"; }, 5000);
    });
}

// ========================================================
// STATION D MASTER CONTROLLER OPERATIONS
// ========================================================
function switchAdminTab(tabId) {
  currentAdminTab = tabId;
  document.querySelectorAll(".tab-btn").forEach(btn => btn.classList.remove("active"));
  document.querySelectorAll(".tab-content").forEach(c => c.classList.remove("active"));

  const targetBtn = document.querySelector(`.tab-btn[data-tab='${tabId}']`);
  const targetContent = document.getElementById(tabId);
  if (targetBtn) targetBtn.classList.add("active");
  if (targetContent) targetContent.classList.add("active");

  if (tabId === "tab-database") {
    loadDatabaseAuditLogs();
  } else if (tabId === "tab-approvals") {
    loadAdminApprovals();
  }
}

function fetchAdminData() {
  if (!currentToken || currentRole !== "STATION_D") return;

  fetch("/api/state", {
    headers: { "Authorization": `Bearer ${currentToken}` }
  })
    .then(r => {
      if (r.status === 401) {
        alert("Station D session expired. Please log in again.");
        logoutCurrentRole();
        return null;
      }
      return r.json();
    })
    .then(data => {
      if (!data) return;
      renderAdminOverview(data);
      loadAdminApprovals(); // check pending counts
    })
    .catch(err => console.error("Admin fetch error:", err));
}

function renderAdminOverview(data) {
  const { vault, stations, operator } = data;

  // Vault Rendering
  const initD = vault.initial.drinks || 200;
  const initS = vault.initial.snacks || 200;
  const initM = vault.initial.meds || 100;

  document.getElementById("adm-vault-drinks-count").innerText = `${vault.drinks} / ${initD}`;
  document.getElementById("adm-vault-snacks-count").innerText = `${vault.snacks} / ${initS}`;
  document.getElementById("adm-vault-meds-count").innerText = `${vault.meds} / ${initM}`;

  document.getElementById("adm-sem-drinks").innerText = vault.drinks;
  document.getElementById("adm-sem-snacks").innerText = vault.snacks;
  document.getElementById("adm-sem-meds").innerText = vault.meds;

  document.getElementById("adm-vault-drinks-fill").style.width = `${Math.max(0, Math.min(100, (vault.drinks / initD) * 100))}%`;
  document.getElementById("adm-vault-snacks-fill").style.width = `${Math.max(0, Math.min(100, (vault.snacks / initS) * 100))}%`;
  document.getElementById("adm-vault-meds-fill").style.width = `${Math.max(0, Math.min(100, (vault.meds / initM) * 100))}%`;

  // Telemetry row
  const telVault = document.getElementById("adm-tel-vault");
  if (vault.is_locked) {
    telVault.innerHTML = `<span class="badge badge-red">LOCKED (${vault.lock_holder})</span>`;
    document.getElementById("adm-vault-lock-badge").innerText = `Locked by ${vault.lock_holder}`;
    document.getElementById("adm-vault-lock-badge").className = "status-indicator badge badge-red";
  } else {
    telVault.innerHTML = `<span class="badge badge-green">UNLOCKED</span>`;
    document.getElementById("adm-vault-lock-badge").innerText = "Mutex Free";
    document.getElementById("adm-vault-lock-badge").className = "status-indicator badge badge-green";
  }

  // Operator Thread
  const telOp = document.getElementById("adm-tel-operator");
  if (operator.status.includes("SLEEPING")) {
    telOp.innerHTML = `<span class="badge badge-blue">SLEEPING (cond.wait)</span>`;
  } else if (operator.status.includes("RESTOCKING")) {
    telOp.innerHTML = `<span class="badge badge-red">RESTOCKING</span>`;
  } else {
    telOp.innerHTML = `<span class="badge badge-amber">WOKEN (Alert Queued)</span>`;
  }

  // Auto/Manual mode text
  const modeText = document.getElementById("admin-mode-text");
  if (operator.auto_dispatch) {
    modeText.innerText = "Autonomous Dispatch";
    modeText.style.color = "var(--color-emerald)";
  } else {
    modeText.innerText = "Manual Approval Required";
    modeText.style.color = "var(--color-amber)";
  }

  // Stations Cards
  for (const sid of ["A", "B", "C"]) {
    const st = stations[sid];
    if (!st) continue;

    document.getElementById(`adm-${sid}-drinks`).innerText = st.stocks.drinks;
    document.getElementById(`adm-${sid}-snacks`).innerText = st.stocks.snacks;
    document.getElementById(`adm-${sid}-meds`).innerText = st.stocks.meds;

    const badge = document.getElementById(`adm-mutex-badge-${sid}`);
    const telB = document.getElementById(`adm-tel-mutex-${sid}`);
    if (st.is_locked) {
      badge.innerText = `MUTEX: LOCKED (${st.lock_holder || 'Busy'})`;
      badge.className = "mutex-badge locked";
      telB.innerHTML = `<span class="badge badge-red">LOCKED</span>`;
    } else {
      badge.innerText = "MUTEX: FREE";
      badge.className = "mutex-badge";
      telB.innerHTML = `<span class="badge badge-green">UNLOCKED</span>`;
    }
  }
}

// Replenish Vault
function replenishVault(item, amount) {
  fetch("/api/operator/replenish_vault", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Authorization": `Bearer ${currentToken}`
    },
    body: JSON.stringify({ item: item, amount: amount })
  })
    .then(r => r.json())
    .then(res => {
      if (res.success) {
        showToast(`✅ Added +${amount} ${item} to Vault`);
      } else {
        alert(res.message || "Failed to replenish Vault");
      }
      fetchAdminData();
      loadDatabaseAuditLogs();
    });
}

function replenishVaultFromInput(item) {
  const inputEl = document.getElementById(`input-vault-add-${item}`);
  const val = parseInt(inputEl.value);
  if (isNaN(val) || val <= 0) {
    alert("Please enter a valid positive number.");
    inputEl.focus();
    return;
  }
  replenishVault(item, val);
  inputEl.value = "";
}

function handleEnterVaultAdd(event, item) {
  if (event.key === "Enter") {
    replenishVaultFromInput(item);
  }
}

// Load Approvals & Pending Requests for Station D
function loadAdminApprovals() {
  if (!currentToken) return;

  // 1. Pending Operator Registrations
  fetch("/api/operator/pending_registrations", {
    headers: { "Authorization": `Bearer ${currentToken}` }
  })
    .then(r => r.json())
    .then(data => {
      const regs = data.registrations || [];
      const pendingRegs = regs.filter(r => r.status === "PENDING");
      document.getElementById("adm-pending-regs-count").innerText = `${pendingRegs.length} Pending`;

      const container = document.getElementById("adm-registrations-container");
      if (regs.length === 0) {
        container.innerHTML = `<div class="empty-state">No operator registrations recorded.</div>`;
      } else {
        container.innerHTML = `
          <table class="reg-table">
            <thead>
              <tr>
                <th>Station</th>
                <th>Operator Name</th>
                <th>Requested At</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              ${regs.map(r => `
                <tr>
                  <td><strong>Station ${r.station_id}</strong></td>
                  <td>${r.operator_name}</td>
                  <td>${r.requested_at}</td>
                  <td>
                    <span class="badge ${r.status === 'APPROVED' ? 'badge-green' : r.status === 'REJECTED' ? 'badge-red' : 'badge-amber'}">
                      ${r.status}
                    </span>
                  </td>
                  <td>
                    ${r.status === 'PENDING' ? `
                      <button class="btn btn-xs btn-primary" onclick="reviewRegistration(${r.id}, 'APPROVED')">✅ Approve</button>
                      <button class="btn btn-xs btn-outline" onclick="reviewRegistration(${r.id}, 'REJECTED')">❌ Reject</button>
                    ` : `
                      <button class="btn btn-xs btn-outline" onclick="removeRegistration(${r.id}, '${(r.operator_name || '').replace(/'/g, "\\'")}', '${r.station_id}')">🗑️ Remove</button>
                    `}
                  </td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        `;
      }

      // Update badge on nav tab
      updateNavBadge(pendingRegs.length);
    });

  // 2. Pending Restock Requests & Live Alerts
  fetch("/api/operator/pending_requests", {
    headers: { "Authorization": `Bearer ${currentToken}` }
  })
    .then(r => r.json())
    .then(data => {
      const alerts = data.live_alerts || [];
      const reqs = data.restock_requests || [];
      const pendingReqs = reqs.filter(rq => rq.status === "PENDING");
      document.getElementById("adm-pending-restocks-count").innerText = `${alerts.length + pendingReqs.length} Active`;

      const container = document.getElementById("adm-restock-requests-container");
      if (alerts.length === 0 && pendingReqs.length === 0) {
        container.innerHTML = `<div class="empty-state">No pending alerts. All aid stations are currently operating within threshold limits.</div>`;
        return;
      }

      let html = "";
      // Render Live Threshold Alerts
      alerts.forEach(a => {
        html += `
          <div class="alert-approval-card low-stock">
            <div class="alert-info-col">
              <div class="alert-title-text">⚠️ ${a.station_name} LOW STOCK ALERT: ${a.item.toUpperCase()}</div>
              <div class="alert-meta-text">Current: ${a.current_stock} &le; Threshold: ${a.threshold} • Time: ${a.timestamp}</div>
            </div>
            <div class="alert-action-col">
              <label style="font-size:12px;color:var(--text-muted)">Distribute Qty:</label>
              <input type="number" id="alert-qty-${a.station_id}-${a.item}" class="num-input custom-qty-box" value="${a.requested_restock || 20}" min="5" step="5">
              <button class="btn btn-sm btn-primary" onclick="approveAlertRestock('${a.station_id}', '${a.item}')">
                ⚡ Approve & Transfer
              </button>
              <button class="btn btn-sm btn-outline" onclick="declineAlertRestock('${a.station_id}', '${a.item}')">
                ❌ Decline
              </button>
            </div>
          </div>
        `;
      });

      // Render Station Submitted Requests
      pendingReqs.forEach(rq => {
        html += `
          <div class="alert-approval-card">
            <div class="alert-info-col">
              <div class="alert-title-text">📩 Station ${rq.station_id} Requested Restock: ${rq.item.toUpperCase()}</div>
              <div class="alert-meta-text">Requested: ${rq.requested_amount} units • Submitted: ${rq.requested_at}</div>
            </div>
            <div class="alert-action-col">
              <label style="font-size:12px;color:var(--text-muted)">Distribute Qty:</label>
              <input type="number" id="req-qty-${rq.id}" class="num-input custom-qty-box" value="${rq.requested_amount}" min="5" step="5">
              <button class="btn btn-sm btn-primary" onclick="reviewRestockRequest(${rq.id}, '${rq.station_id}', '${rq.item}', 'APPROVE')">
                ⚡ Approve & Transfer
              </button>
              <button class="btn btn-sm btn-outline" onclick="reviewRestockRequest(${rq.id}, '${rq.station_id}', '${rq.item}', 'DECLINE')">
                ❌ Decline
              </button>
            </div>
          </div>
        `;
      });

      container.innerHTML = html;
    });
}

function updateNavBadge(pendingRegsCount) {
  const badge = document.getElementById("nav-badge-requests");
  if (pendingRegsCount > 0) {
    badge.innerText = pendingRegsCount;
    badge.style.display = "inline-flex";
  } else {
    badge.style.display = "none";
  }
}

// Approve / Reject Operator Registration
function reviewRegistration(regId, status) {
  fetch("/api/operator/review_registration", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Authorization": `Bearer ${currentToken}`
    },
    body: JSON.stringify({ registration_id: regId, status: status })
  })
    .then(r => r.json())
    .then(() => {
      loadAdminApprovals();
      loadDatabaseAuditLogs();
    });
}

// Remove Operator Registration (Revoke access so they can switch stations)
function removeRegistration(regId, operatorName, stationId) {
  if (!confirm(`Remove ${operatorName} from Station ${stationId}? They will be returned to the station selection screen.`)) {
    return;
  }
  fetch("/api/operator/remove_registration", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Authorization": `Bearer ${currentToken}`
    },
    body: JSON.stringify({ registration_id: regId })
  })
    .then(r => r.json())
    .then(res => {
      if (res.success) {
        showToast(`Removed ${operatorName} from Station ${stationId}`);
      } else {
        alert(res.message || "Failed to remove operator");
      }
      loadAdminApprovals();
      loadDatabaseAuditLogs();
    });
}

// Approve Restock from Condition Variable Alert
function approveAlertRestock(stationId, item) {
  const inputEl = document.getElementById(`alert-qty-${stationId}-${item}`);
  const amount = parseInt(inputEl.value) || 20;

  fetch("/api/operator/review_restock", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Authorization": `Bearer ${currentToken}`
    },
    body: JSON.stringify({
      station_id: stationId,
      item: item,
      action: "APPROVE",
      amount: amount
    })
  })
    .then(r => r.json())
    .then(res => {
      if (!res.success) alert(res.message || "Restock failed");
      fetchAdminData();
      loadAdminApprovals();
      loadDatabaseAuditLogs();
    });
}

// Decline Restock from Alert
function declineAlertRestock(stationId, item) {
  fetch("/api/operator/review_restock", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Authorization": `Bearer ${currentToken}`
    },
    body: JSON.stringify({
      station_id: stationId,
      item: item,
      action: "DECLINE"
    })
  })
    .then(r => r.json())
    .then(() => {
      fetchAdminData();
      loadAdminApprovals();
      loadDatabaseAuditLogs();
    });
}

// Review Formal Restock Request
function reviewRestockRequest(reqId, stationId, item, action) {
  let amount = 20;
  const inputEl = document.getElementById(`req-qty-${reqId}`);
  if (inputEl) amount = parseInt(inputEl.value) || 20;

  fetch("/api/operator/review_restock", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Authorization": `Bearer ${currentToken}`
    },
    body: JSON.stringify({
      request_id: reqId,
      station_id: stationId,
      item: item,
      action: action,
      amount: amount
    })
  })
    .then(r => r.json())
    .then(res => {
      if (!res.success && action === "APPROVE") alert(res.message || "Restock failed");
      fetchAdminData();
      loadAdminApprovals();
      loadDatabaseAuditLogs();
    });
}

// Direct Manual Restock Dispatch Modal
let directDispatchTargetStation = "A";

function openDirectDispatchModal(stationId) {
  directDispatchTargetStation = stationId;
  document.getElementById("dispatch-modal-title").innerText = `Manual Restock Dispatch &rarr; Station ${stationId}`;
  openModal("modal-direct-dispatch");
}

function executeDirectDispatch() {
  const item = document.getElementById("dispatch-item-select").value;
  const amount = parseInt(document.getElementById("dispatch-amount-input").value) || 20;

  fetch("/api/operator/review_restock", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Authorization": `Bearer ${currentToken}`
    },
    body: JSON.stringify({
      station_id: directDispatchTargetStation,
      item: item,
      action: "APPROVE",
      amount: amount
    })
  })
    .then(r => r.json())
    .then(res => {
      closeModal("modal-direct-dispatch");
      if (!res.success) alert(res.message || "Dispatch failed");
      fetchAdminData();
      loadDatabaseAuditLogs();
    });
}

// Toggle Auto/Manual Mode for Station D
const btnToggleAuto = document.getElementById("btn-toggle-auto");
if (btnToggleAuto) {
  btnToggleAuto.addEventListener("click", () => {
    fetch("/api/operator/toggle_auto", {
      method: "POST",
      headers: { "Authorization": `Bearer ${currentToken}` }
    })
      .then(r => r.json())
      .then(() => fetchAdminData());
  });
}

// ========================================================
// PERSISTENT DATABASE AUDIT VIEWER (STATION D ONLY)
// ========================================================
function loadDatabaseAuditLogs() {
  if (!currentToken || currentRole !== "STATION_D") return;

  const filterStation = document.getElementById("db-filter-station")?.value || "";
  const tbody = document.getElementById("db-audit-tbody");

  fetch(`/api/database/transactions?station_id=${filterStation}&limit=120`, {
    headers: { "Authorization": `Bearer ${currentToken}` }
  })
    .then(r => r.json())
    .then(data => {
      const txs = data.transactions || [];
      if (txs.length === 0) {
        tbody.innerHTML = `<tr><td colspan="9" class="text-center">No transaction records found.</td></tr>`;
        return;
      }

      tbody.innerHTML = txs.map(t => {
        const changeStr = t.change_amount > 0 ? `+${t.change_amount}` : `${t.change_amount}`;
        const changeClass = t.change_amount > 0 ? 'color: var(--color-emerald); font-weight:700;' : 'color: var(--color-rose); font-weight:700;';
        return `
          <tr>
            <td>#${t.id}</td>
            <td>${t.timestamp}</td>
            <td><strong>${t.station_id}</strong></td>
            <td>${t.item.toUpperCase()}</td>
            <td style="${changeClass}">${changeStr}</td>
            <td>${t.balance_after !== null ? t.balance_after : '--'}</td>
            <td><span class="badge ${t.action_type.includes('TAKE') ? 'badge-blue' : 'badge-purple'}">${t.action_type}</span></td>
            <td>${t.performed_by}</td>
            <td style="color:var(--text-muted)">${t.details || ''}</td>
          </tr>
        `;
      }).join("");
    })
    .catch(err => console.error("Database audit error:", err));
}

// ========================================================
// OS TELEMETRY TRACE & STRESS TEST
// ========================================================
function fetchLogs() {
  fetch(`/api/logs?since=${lastLogId}`)
    .then(r => r.json())
    .then(data => {
      const logs = data.logs || [];
      if (logs.length === 0) return;

      const consoleBox = document.getElementById("console-logs");
      logs.forEach(entry => {
        if (entry.id > lastLogId) lastLogId = entry.id;
        const div = document.createElement("div");
        div.className = `log-line log-${entry.category}`;
        div.innerHTML = `[${entry.timestamp}] <strong>[${entry.category}]</strong> (${entry.thread}) <em>${entry.action}</em>: ${entry.details}`;
        consoleBox.appendChild(div);
      });
      consoleBox.scrollTop = consoleBox.scrollHeight;
    });
}

// Concurrency Stress Test Trigger (Station D Only)
const btnLaunchRush = document.getElementById("btn-launch-rush");
if (btnLaunchRush) {
  btnLaunchRush.addEventListener("click", () => {
    const runners = parseInt(document.getElementById("slider-runners").value);
    const item = document.getElementById("stress-item-select").value;
    const useMutex = document.getElementById("check-use-mutex").checked;
    const banner = document.getElementById("stress-result-banner");

    btnLaunchRush.disabled = true;
    btnLaunchRush.innerText = "Running Concurrent Threads...";

    fetch("/api/stress_test/rush", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Authorization": `Bearer ${currentToken}`
      },
      body: JSON.stringify({
        runners: runners,
        stations: ["A", "B", "C"],
        item: item,
        use_mutex: useMutex
      })
    })
      .then(r => r.json())
      .then(() => {
        const pollTimer = setInterval(() => {
          fetch("/api/state", { headers: { "Authorization": `Bearer ${currentToken}` } })
            .then(r => r.json())
            .then(st => {
              renderAdminOverview(st);
              fetchLogs();
              loadDatabaseAuditLogs();
              if (!st.active_rush && st.rush_stats && st.rush_stats.completed) {
                clearInterval(pollTimer);
                btnLaunchRush.disabled = false;
                btnLaunchRush.innerText = "🚀 Launch Peak Runner Rush";
                renderRushResults(st.rush_stats);
              }
            });
        }, 200);
      });
  });
}

function renderRushResults(stats) {
  const banner = document.getElementById("stress-result-banner");
  banner.style.display = "block";
  const { total_runners, item, use_mutex, success_count, elapsed_ms, initial_stocks, final_stocks } = stats;

  let totalInitial = 0;
  let totalFinal = 0;
  for (const s in initial_stocks) {
    totalInitial += initial_stocks[s];
    totalFinal += final_stocks[s];
  }
  const actualDecrease = totalInitial - totalFinal;

  if (use_mutex) {
    banner.className = "stress-result success";
    document.getElementById("result-title").innerHTML = "✅ MUTEX ACTIVE: 100% DATA CONSISTENCY GUARANTEED";
    document.getElementById("result-details").innerHTML = `
      Threads spawned: <strong>${total_runners}</strong> concurrent runners | Execution: <strong>${elapsed_ms}ms</strong><br>
      Expected: <strong>-${success_count}</strong> ${item} | Actual Database Reduction: <strong>-${actualDecrease}</strong> ${item}<br>
      <em>All operations synchronized via Station Mutexes. No lost updates.</em>
    `;
  } else {
    const lostUpdates = success_count - actualDecrease;
    banner.className = "stress-result danger";
    document.getElementById("result-title").innerHTML = "⚠️ RACE CONDITION DEMONSTRATED! LOST UPDATES DETECTED";
    document.getElementById("result-details").innerHTML = `
      Threads spawned: <strong>${total_runners}</strong> (No Mutex) | Execution: <strong>${elapsed_ms}ms</strong><br>
      Reported takes: <strong>${success_count}</strong> | Actual stock decreased: <strong>${actualDecrease}</strong><br>
      <strong>LOST UPDATES: ${lostUpdates} items un-synchronized!</strong>
    `;
  }
}

// Initial Setup Modal
function openInitialSetupModal() {
  openModal("setup-modal");
}

function saveInitialSetup() {
  const payload = {
    vault_drinks: parseInt(document.getElementById("inp-vault-drinks").value) || 200,
    vault_snacks: parseInt(document.getElementById("inp-vault-snacks").value) || 200,
    vault_meds: parseInt(document.getElementById("inp-vault-meds").value) || 100,
    alloc_a: {
      drinks: parseInt(document.getElementById("inp-a-drinks").value) || 0,
      snacks: parseInt(document.getElementById("inp-a-snacks").value) || 0,
      meds: parseInt(document.getElementById("inp-a-meds").value) || 0,
    },
    alloc_b: {
      drinks: parseInt(document.getElementById("inp-b-drinks").value) || 0,
      snacks: parseInt(document.getElementById("inp-b-snacks").value) || 0,
      meds: parseInt(document.getElementById("inp-b-meds").value) || 0,
    },
    alloc_c: {
      drinks: parseInt(document.getElementById("inp-c-drinks").value) || 0,
      snacks: parseInt(document.getElementById("inp-c-snacks").value) || 0,
      meds: parseInt(document.getElementById("inp-c-meds").value) || 0,
    }
  };

  fetch("/api/reset", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Authorization": `Bearer ${currentToken}`
    },
    body: JSON.stringify(payload)
  })
    .then(r => r.json())
    .then(() => {
      closeModal("setup-modal");
      fetchAdminData();
      loadDatabaseAuditLogs();
    });
}

// Modal Helpers
function openModal(modalId) {
  const el = document.getElementById(modalId);
  if (el) {
    el.style.display = "flex";
    setTimeout(() => {
      const input = el.querySelector("input");
      if (input) input.focus();
    }, 100);
  }
}

function closeModal(modalId) {
  const el = document.getElementById(modalId);
  if (el) el.style.display = "none";
}

// Window Global Function Exposures for Mobile Browsers
window.openAdminLoginModal = openAdminLoginModal;
window.submitAdminLogin = submitAdminLogin;
window.openStationRegisterModal = openStationRegisterModal;
window.submitStationRegistration = submitStationRegistration;
window.openModal = openModal;
window.closeModal = closeModal;
window.copyWhatsAppLink = copyWhatsAppLink;
window.logoutCurrentRole = logoutCurrentRole;
