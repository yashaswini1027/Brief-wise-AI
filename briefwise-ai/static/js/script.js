(function () {
  "use strict";

  const SESSION_KEY = "briefwise_active_analysis_v1";

  const SAMPLE_REQUESTS = [
    {
      id: "vague-website",
      label: "Vague Website Request",
      audience: "Small Business · High Ambiguity",
      role: "Freelance Developer",
      text: "Hi! Can you build a modern website quickly for my boutique bakery? It needs to be fast, user-friendly, and look great on phones. Customers should be able to browse our menu and contact us easily. Also make sure it is secure and shows up well on Google. Let me know how soon you can finish!",
    },
    {
      id: "clinic-booking",
      label: "Clinic Booking & Portal",
      audience: "Healthcare Intake · Missing Integrations",
      role: "Project Manager / Business Analyst",
      text: "We run a 4-doctor physiotherapy clinic and want an online appointment booking web app. Patients should pick a therapist, choose an available time slot, and get reminders. Staff need a clean admin calendar to manage schedules and cancellations. Ideally we integrate with our existing billing system later and accept advance deposits. Must be HIPAA-friendly and launch within 6 weeks on a modest budget.",
    },
    {
      id: "student-capstone",
      label: "Campus Peer-Tutoring App",
      audience: "Student Team · Scope & Feasibility",
      role: "Small Software / Student Team",
      text: "For our 10-week capstone project, we want to build a campus peer-tutoring platform where students can sign up with their university email, post subjects they need help with, book 1-on-1 study sessions, and chat inside the app. Tutors should have verified ratings and a smart matching feed. Needs to work smoothly on mobile browsers and handle notifications reliably.",
    },
    {
      id: "ops-dashboard",
      label: "Inventory Operations Portal",
      audience: "Internal Ops · Unclear Roles & Data",
      role: "Client / Small Business Owner",
      text: "Our warehouse team is tired of tracking orders across five Google Sheets. We need a simple internal dashboard where managers see low-stock alerts, daily dispatch totals, and supplier delays in real time. Warehouse staff should update counts from tablets on the floor. Export to CSV is a must, and it needs to be rock-solid and intuitive without a steep learning curve.",
    },
    {
      id: "conflicting-portal",
      label: "Conflicting Clinic Records App",
      audience: "Contradictions · Access, Offline & Scope",
      role: "Project Manager / Business Analyst",
      text: "We need a patient-records app that operates 100% offline with zero internet connection or cloud storage for privacy, while also syncing patient updates in real time across 6 city clinics. Anyone should open the portal immediately with no login or password required, yet doctors and billing staff must have strict role-based private accounts. Launch native iOS and Android apps plus a full web portal within 5 days on a $300 total budget.",
    },
  ];

  const SENSITIVE_PATTERNS = [
    { label: "private key block", regex: /-----BEGIN [A-Z ]*PRIVATE KEY-----/i },
    { label: "API key or token", regex: /\b(sk-[a-zA-Z0-9]{16,}|AIza[0-9A-Za-z_-]{20,}|ghp_[a-zA-Z0-9]{20,})\b/ },
    { label: "password assignment", regex: /\b(password|passwd|pwd)\s*[:=]\s*\S+/i },
    { label: "payment card number", regex: /\b(?:\d[ -]*?){13,16}\b/ },
  ];

  const BRIEF_SECTIONS = [
    { key: "objectives", title: "Project Objectives", subtitle: "Core outcomes derived from the request" },
    { key: "targetUsers", title: "Target Users", subtitle: "Intended users or internal roles" },
    { key: "inScope", title: "Requested In-Scope Items", subtitle: "Features explicitly requested or confirmed" },
    { key: "assumptions", title: "Unconfirmed Assumptions", subtitle: "Working assumptions requiring client sign-off" },
    { key: "exclusions", title: "Exclusions / Out of Scope", subtitle: "Boundaries to prevent scope creep" },
    { key: "nextSteps", title: "Recommended Next Steps", subtitle: "Actions before quoting or development" },
  ];

  let toastTimer = null;
  function showToast(message, isError) {
    const el = document.getElementById("toast");
    if (!el) return;
    el.textContent = message;
    el.classList.toggle("is-error", Boolean(isError));
    el.classList.remove("hidden");
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      el.classList.add("hidden");
    }, 3200);
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  async function copyTextToClipboard(text) {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      try {
        await navigator.clipboard.writeText(text);
        return true;
      } catch (_) {
        // Fallback below for restricted iframe / HTTP contexts
      }
    }
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    ta.style.pointerEvents = "none";
    document.body.appendChild(ta);
    ta.select();
    let copied = false;
    try {
      copied = document.execCommand("copy");
    } catch (_) {
      copied = false;
    }
    document.body.removeChild(ta);
    return copied;
  }

  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") || "" : "";
  }

  function setCsrfToken(token) {
    if (!token) return;
    const meta = document.querySelector('meta[name="csrf-token"]');
    if (meta) meta.setAttribute("content", token);
  }

  async function apiFetch(url, options) {
    const opts = Object.assign({ credentials: "same-origin" }, options || {});
    const method = (opts.method || "GET").toUpperCase();
    opts.headers = Object.assign({}, opts.headers || {});
    if (["POST", "PUT", "PATCH", "DELETE"].indexOf(method) !== -1) {
      const csrf = getCsrfToken();
      if (csrf) opts.headers["X-CSRF-Token"] = csrf;
    }
    return fetch(url, opts);
  }

  async function parseJsonSafe(res) {
    const text = await res.text();
    if (!text) return {};
    try {
      return JSON.parse(text);
    } catch (_) {
      return { error: "Unexpected server response (" + res.status + ")." };
    }
  }

  function normalizeAnalysisPayload(data) {
    if (!data || typeof data !== "object" || Array.isArray(data)) {
      return null;
    }
    const hasCoreShape =
      typeof data.projectTitle === "string" ||
      typeof data.originalRequest === "string" ||
      Array.isArray(data.requirements);
    if (!hasCoreShape) {
      return null;
    }

    data.requirements = Array.isArray(data.requirements) ? data.requirements : [];
    data.ambiguities = Array.isArray(data.ambiguities) ? data.ambiguities : [];
    data.conflicts = Array.isArray(data.conflicts) ? data.conflicts : [];
    data.questions = Array.isArray(data.questions) ? data.questions : [];
    data.risks = Array.isArray(data.risks) ? data.risks : [];
    data.deliverables = Array.isArray(data.deliverables) ? data.deliverables : [];
    data.phases = Array.isArray(data.phases) ? data.phases : [];

    const brief = data.brief && typeof data.brief === "object" && !Array.isArray(data.brief)
      ? data.brief
      : {};
    ["objectives", "targetUsers", "inScope", "assumptions", "exclusions", "nextSteps"].forEach(
      function (k) {
        if (!Array.isArray(brief[k])) brief[k] = [];
      }
    );
    data.brief = brief;
    return data;
  }

  function saveSessionAnalysis(data) {
    try {
      const normalized = normalizeAnalysisPayload(data);
      if (!normalized) return;
      sessionStorage.setItem(SESSION_KEY, JSON.stringify(normalized));
    } catch (_) {
      // Ignore storage limits
    }
  }

  function loadSessionAnalysis() {
    try {
      const raw = sessionStorage.getItem(SESSION_KEY);
      if (!raw) return null;
      return normalizeAnalysisPayload(JSON.parse(raw));
    } catch (_) {
      return null;
    }
  }

  // =========================================================================
  // AUTH & WORKSPACE CONTROLS (All pages)
  // =========================================================================
  function initAuthControls(onAuthChange) {
    const badge = document.getElementById("workspace-badge");
    const openBtn = document.getElementById("auth-open-btn");
    const logoutBtn = document.getElementById("auth-logout-btn");
    const modal = document.getElementById("auth-modal");
    const closeBtn = document.getElementById("auth-close-btn");
    const cancelBtn = document.getElementById("auth-cancel-btn");
    const tabLogin = document.getElementById("auth-tab-login");
    const tabRegister = document.getElementById("auth-tab-register");
    const nameGroup = document.getElementById("auth-name-group");
    const nameInput = document.getElementById("auth-name");
    const emailInput = document.getElementById("auth-email");
    const passwordInput = document.getElementById("auth-password");
    const authForm = document.getElementById("auth-form");
    const authError = document.getElementById("auth-error");
    const submitBtn = document.getElementById("auth-submit-btn");
    const submitLabel = document.getElementById("auth-submit-label");
    const submitSpinner = document.getElementById("auth-spinner");

    if (!badge || !openBtn || !modal || !authForm) return;

    let authMode = "login";

    function applyAuthUI(state) {
      if (state && state.csrfToken) setCsrfToken(state.csrfToken);
      const isSignedIn = Boolean(state && state.authenticated && state.user);
      if (isSignedIn) {
        badge.textContent = state.user.displayName || state.user.email;
        badge.title = "Signed in as " + state.user.email;
        openBtn.classList.add("hidden");
        logoutBtn.classList.remove("hidden");
      } else {
        badge.textContent = "Demo Workspace";
        badge.title = "Isolated Demo Workspace for this browser session";
        openBtn.classList.remove("hidden");
        logoutBtn.classList.add("hidden");
      }
    }

    function setMode(nextMode) {
      authMode = nextMode;
      const isReg = authMode === "register";
      tabLogin.classList.toggle("is-active", !isReg);
      tabRegister.classList.toggle("is-active", isReg);
      nameGroup.classList.toggle("hidden", !isReg);
      passwordInput.setAttribute("autocomplete", isReg ? "new-password" : "current-password");
      submitLabel.textContent = isReg ? "Create Account" : "Sign In";
      authError.classList.add("hidden");
    }

    function openModal() {
      setMode("login");
      authForm.reset();
      modal.classList.remove("hidden");
      emailInput.focus();
    }

    function closeModal() {
      modal.classList.add("hidden");
      authError.classList.add("hidden");
    }

    openBtn.addEventListener("click", openModal);
    closeBtn.addEventListener("click", closeModal);
    cancelBtn.addEventListener("click", closeModal);
    modal.addEventListener("click", function (e) {
      if (e.target === modal) closeModal();
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && !modal.classList.contains("hidden")) {
        closeModal();
      }
    });

    tabLogin.addEventListener("click", function () { setMode("login"); });
    tabRegister.addEventListener("click", function () { setMode("register"); });

    authForm.addEventListener("submit", async function (e) {
      e.preventDefault();
      authError.classList.add("hidden");
      submitBtn.disabled = true;
      submitSpinner.classList.remove("hidden");
      submitLabel.textContent = authMode === "register" ? "Creating Account..." : "Signing In...";

      try {
        const endpoint = authMode === "register" ? "/api/auth/register" : "/api/auth/login";
        const payload = {
          email: emailInput.value.trim(),
          password: passwordInput.value,
        };
        if (authMode === "register") {
          payload.displayName = nameInput.value.trim();
        }
        const res = await apiFetch(endpoint, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const data = await parseJsonSafe(res);
        if (!res.ok) {
          throw new Error(data.error || "Authentication failed.");
        }
        applyAuthUI(data);
        closeModal();
        const migratedNote = data.migratedProjectsCount > 0
          ? " (" + data.migratedProjectsCount + " session brief(s) moved to your account)"
          : "";
        showToast(
          (authMode === "register" ? "Account created." : "Signed in.") + migratedNote
        );
        if (typeof onAuthChange === "function") onAuthChange(data);
      } catch (err) {
        authError.textContent = err.message || "Unable to complete authentication.";
        authError.classList.remove("hidden");
      } finally {
        submitBtn.disabled = false;
        submitSpinner.classList.add("hidden");
        submitLabel.textContent = authMode === "register" ? "Create Account" : "Sign In";
      }
    });

    logoutBtn.addEventListener("click", async function () {
      logoutBtn.disabled = true;
      try {
        const res = await apiFetch("/api/auth/logout", { method: "POST" });
        const data = await parseJsonSafe(res);
        if (!res.ok) throw new Error(data.error || "Sign out failed.");
        applyAuthUI(data);
        showToast("Signed out. Switched to a fresh Demo Workspace.");
        if (typeof onAuthChange === "function") onAuthChange(data);
      } catch (err) {
        showToast(err.message || "Could not sign out.", true);
      } finally {
        logoutBtn.disabled = false;
      }
    });

    apiFetch("/api/auth/session")
      .then(parseJsonSafe)
      .then(applyAuthUI)
      .catch(function () {});
  }

  // =========================================================================
  // PAGE 1: INTAKE (index.html)
  // =========================================================================
  function initIntakePage() {
    const textarea = document.getElementById("client-request-input");
    const charCounter = document.getElementById("char-counter");
    const sensitiveWarning = document.getElementById("sensitive-warning");
    const intakeError = document.getElementById("intake-error");
    const analyzeBtn = document.getElementById("analyze-btn");
    const analyzeSpinner = document.getElementById("analyze-spinner");
    const analyzeLabel = document.getElementById("analyze-btn-label");
    const loadingPanel = document.getElementById("analyze-loading-panel");
    const clearBtn = document.getElementById("clear-input-btn");
    const sampleList = document.getElementById("sample-list");
    const roleSelector = document.getElementById("role-selector");
    const returnActiveLink = document.getElementById("return-active-link");

    let selectedRole = "Freelance Developer";
    let loadedSampleId = null;

    const existing = loadSessionAnalysis();
    if (existing && existing.originalRequest) {
      returnActiveLink.classList.remove("hidden");
    }

    function updateRoleButtons(role) {
      selectedRole = role;
      roleSelector.querySelectorAll(".role-btn").forEach(function (btn) {
        btn.classList.toggle("is-selected", btn.dataset.role === role);
      });
    }

    roleSelector.querySelectorAll(".role-btn").forEach(function (btn) {
      btn.addEventListener("click", function () {
        updateRoleButtons(btn.dataset.role);
      });
    });

    SAMPLE_REQUESTS.forEach(function (sample) {
      const btn = el("button", "sample-item");
      btn.type = "button";
      btn.dataset.sampleId = sample.id;
      const left = el("div");
      left.appendChild(el("div", "sample-title", sample.label));
      left.appendChild(el("div", "sample-meta", sample.audience));
      const action = el("span", "sample-action", "Load text");
      btn.appendChild(left);
      btn.appendChild(action);
      btn.addEventListener("click", function () {
        loadedSampleId = sample.id;
        textarea.value = sample.text;
        updateRoleButtons(sample.role);
        sampleList.querySelectorAll(".sample-item").forEach(function (item) {
          const isMatch = item.dataset.sampleId === sample.id;
          item.classList.toggle("is-loaded", isMatch);
          item.querySelector(".sample-action").textContent = isMatch ? "Loaded" : "Load text";
        });
        syncInputState();
        textarea.focus();
      });
      sampleList.appendChild(btn);
    });

    function syncInputState() {
      const val = textarea.value;
      charCounter.textContent = val.length.toLocaleString() + " / 12,000 characters";
      charCounter.style.color = val.length > 11000 ? "var(--amber)" : "var(--ink-secondary)";
      analyzeBtn.disabled = val.trim().length < 10;

      const matches = SENSITIVE_PATTERNS.filter(function (rule) {
        return rule.regex.test(val);
      }).map(function (rule) {
        return rule.label;
      });

      if (matches.length > 0) {
        sensitiveWarning.textContent =
          "Possible sensitive data detected (" +
          matches.join(", ") +
          "). Please remove private credentials before analyzing.";
        sensitiveWarning.classList.remove("hidden");
      } else {
        sensitiveWarning.classList.add("hidden");
      }
    }

    textarea.addEventListener("input", function () {
      if (loadedSampleId) {
        loadedSampleId = null;
        sampleList.querySelectorAll(".sample-item").forEach(function (item) {
          item.classList.remove("is-loaded");
          item.querySelector(".sample-action").textContent = "Load text";
        });
      }
      syncInputState();
    });

    clearBtn.addEventListener("click", function () {
      textarea.value = "";
      loadedSampleId = null;
      sampleList.querySelectorAll(".sample-item").forEach(function (item) {
        item.classList.remove("is-loaded");
        item.querySelector(".sample-action").textContent = "Load text";
      });
      intakeError.classList.add("hidden");
      syncInputState();
      textarea.focus();
    });

    analyzeBtn.addEventListener("click", async function () {
      const requestText = textarea.value.trim();
      if (requestText.length < 10) return;

      intakeError.classList.add("hidden");
      analyzeBtn.disabled = true;
      clearBtn.disabled = true;
      roleSelector.querySelectorAll(".role-btn").forEach(function (b) { b.disabled = true; });
      sampleList.querySelectorAll(".sample-item").forEach(function (b) { b.disabled = true; });
      analyzeSpinner.classList.remove("hidden");
      analyzeLabel.textContent = "Analyzing Request...";
      if (loadingPanel) loadingPanel.classList.remove("hidden");

      try {
        const res = await apiFetch("/api/analyze", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ requestText: requestText, role: selectedRole }),
        });
        const data = await parseJsonSafe(res);
        if (!res.ok) {
          throw new Error(data.error || "Analysis failed. Please try again.");
        }
        saveSessionAnalysis(data);
        window.location.href = "/results";
      } catch (err) {
        intakeError.textContent = err.message || "Unable to reach analysis service.";
        intakeError.classList.remove("hidden");
        analyzeBtn.disabled = false;
        clearBtn.disabled = false;
        roleSelector.querySelectorAll(".role-btn").forEach(function (b) { b.disabled = false; });
        sampleList.querySelectorAll(".sample-item").forEach(function (b) { b.disabled = false; });
        analyzeSpinner.classList.add("hidden");
        analyzeLabel.textContent = "Analyze Request";
        if (loadingPanel) loadingPanel.classList.add("hidden");
      }
    });

    syncInputState();
  }

  // =========================================================================
  // PAGE 2: RESULTS WORKSPACE (results.html)
  // =========================================================================
  function initResultsPage() {
    const body = document.body;
    const projectIdAttr = body.dataset.projectId;
    const notFoundAttr = body.dataset.notFound === "true";
    const accessDeniedAttr = body.dataset.accessDenied === "true";

    const emptyState = document.getElementById("results-empty-state");
    const emptyMsg = document.getElementById("empty-state-msg");
    const workspace = document.getElementById("results-workspace");
    const topPdfBtn = document.getElementById("top-export-pdf-btn");

    let analysis = null;
    let activeTab = "evidence";
    let reqFilter = "All";
    let reqSearch = "";
    let selectedReqId = null;
    let selectedAmbPhrase = null;
    let editingReqId = null;
    let conflictFilter = "All";
    let editingConflictId = null;

    async function bootstrap() {
      if (accessDeniedAttr) {
        emptyMsg.textContent =
          "Access denied: this saved project belongs to another user account or browser workspace. Sign in with the owning account to view it.";
        emptyState.classList.remove("hidden");
        return;
      }

      if (notFoundAttr) {
        emptyMsg.textContent = "The requested saved project brief could not be found in PostgreSQL.";
        emptyState.classList.remove("hidden");
        return;
      }

      if (projectIdAttr) {
        try {
          const res = await apiFetch("/api/projects/" + encodeURIComponent(projectIdAttr));
          const data = await parseJsonSafe(res);
          if (res.status === 403) {
            emptyMsg.textContent = data.error || "Access denied for this project.";
            emptyState.classList.remove("hidden");
            return;
          }
          if (!res.ok) throw new Error(data.error || "Not found");
          analysis = data;
          saveSessionAnalysis(analysis);
        } catch (_) {
          emptyMsg.textContent = "Could not load saved project #" + projectIdAttr + ".";
          emptyState.classList.remove("hidden");
          return;
        }
      } else {
        analysis = loadSessionAnalysis();
        if (!analysis) {
          emptyState.classList.remove("hidden");
          return;
        }
      }

      analysis = normalizeAnalysisPayload(analysis);
      if (!analysis) {
        emptyState.classList.remove("hidden");
        return;
      }

      const reqs = analysis.requirements;
      const firstWithQuote = reqs.find(function (r) {
        return r && typeof r.sourceQuote === "string" && r.sourceQuote.trim().length > 0;
      });
      selectedReqId = firstWithQuote
        ? firstWithQuote.id
        : (reqs[0] && reqs[0].id) || null;

      if (topPdfBtn) topPdfBtn.classList.remove("hidden");
      workspace.classList.remove("hidden");
      bindWorkspaceEvents();
      renderAll();
    }

    function persistLocal() {
      if (analysis) saveSessionAnalysis(analysis);
    }

    function buildCompleteBriefText() {
      const lines = [
        "# " + analysis.projectTitle,
        "Perspective: " + analysis.targetRole,
        "Review Status: " + (analysis.humanReviewed ? "Human Reviewed & Approved" : "Draft — Pending Human Review"),
        "Estimates Status: " + (analysis.estimatesApproved ? "Tentative Estimates Approved" : "Tentative Estimates Unapproved"),
        "",
        "## Executive Summary",
        analysis.summary,
        "",
        "## Preserved Client Request",
        '"' + analysis.originalRequest + '"',
        "",
        "## Requirements & Supporting Evidence",
      ];

      (analysis.requirements || []).forEach(function (r) {
        lines.push(
          "- [" + r.status + "] " + r.id + " (" + r.category + ", Est. " + r.confidence + "%): " + r.statement
        );
        if (r.sourceQuote) lines.push('  Supporting quote: "' + r.sourceQuote + '"');
      });

      lines.push("", "## Deliverables Checklist");
      (analysis.deliverables || []).forEach(function (d) {
        lines.push("- [" + (d.completed ? "x" : " ") + "] " + d.title + (d.description ? " — " + d.description : ""));
      });

      BRIEF_SECTIONS.forEach(function (sec) {
        lines.push("", "## " + sec.title);
        const items = (analysis.brief && analysis.brief[sec.key]) || [];
        if (items.length === 0) {
          lines.push("- None specified");
        } else {
          items.forEach(function (item) {
            lines.push("- " + item);
          });
        }
      });

      lines.push("", "## AI Conflict Detector (Contradictions & Consistency Check)");
      const allConflicts = analysis.conflicts || [];
      if (allConflicts.length === 0) {
        lines.push("- No contradictory requirements detected in the original client request.");
      } else {
        allConflicts.forEach(function (c) {
          lines.push(
            "- [" + c.severity + " · " + c.category + " · " + c.status + "] " + c.id + ": " + c.description
          );
          (c.supportingStatements || []).forEach(function (s) {
            lines.push('  Supporting original statement: "' + s + '"');
          });
          lines.push("  Explanation: " + c.explanation);
          if (c.clarificationQuestion) {
            lines.push("  Suggested clarification question: " + c.clarificationQuestion);
          }
          if (c.possibleResolution) {
            lines.push("  AI Suggestion (Possible resolution — requires human review): " + c.possibleResolution);
          }
        });
      }

      lines.push("", "## Client Clarification Questions");
      (analysis.questions || []).forEach(function (q) {
        lines.push("- [" + (q.resolved ? "x" : " ") + "] (" + q.priority + ") " + q.question);
        if (q.clientResponse && q.clientResponse.trim()) {
          lines.push("  Client answer: " + q.clientResponse.trim());
        }
      });

      lines.push("", "## Potential Risks (Prompts for Human Review)");
      (analysis.risks || []).forEach(function (r) {
        lines.push("- [" + r.severity + " · " + r.category + "] " + r.title + ": " + r.description);
        lines.push("  Mitigation: " + r.mitigation);
      });

      lines.push("", "## Suggested Development Phases");
      (analysis.phases || []).forEach(function (p) {
        lines.push("### " + p.name + " (" + p.tentativeDuration + ")");
        (p.tasks || []).forEach(function (t) {
          lines.push("- [" + (t.completed ? "x" : " ") + "] " + t.title + " (" + t.tentativeEstimate + ")");
        });
      });

      if (analysis.reviewerNotes && analysis.reviewerNotes.trim()) {
        lines.push("", "## Reviewer Notes", analysis.reviewerNotes.trim());
      }

      return lines.join("\n");
    }

    async function downloadReportLabPdf() {
      if (!analysis) return;
      const btn = document.getElementById("export-pdf-btn");
      const topBtn = document.getElementById("top-export-pdf-btn");
      btn.disabled = true;
      topBtn.disabled = true;
      btn.textContent = "Generating PDF...";
      topBtn.textContent = "Generating...";

      try {
        const res = await apiFetch("/api/export-pdf", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(analysis),
        });
        if (!res.ok) {
          const errData = await parseJsonSafe(res);
          throw new Error(errData.error || "PDF generation failed.");
        }
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        const slug = (analysis.projectTitle || "project-brief")
          .toLowerCase()
          .replace(/[^a-z0-9]+/g, "-")
          .replace(/^-|-$/g, "");
        link.download = (slug || "project-brief") + "-briefwise.pdf";
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
        setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
        showToast("ReportLab PDF downloaded.");
      } catch (err) {
        showToast(err.message || "Unable to export PDF.", true);
      } finally {
        btn.disabled = false;
        topBtn.disabled = false;
        btn.textContent = "Download ReportLab PDF";
        topBtn.textContent = "Download PDF";
      }
    }

    async function saveToDatabase() {
      const saveBtn = document.getElementById("save-project-btn");
      saveBtn.disabled = true;
      const isUpdate = Boolean(analysis.id);
      saveBtn.textContent = isUpdate ? "Updating..." : "Saving...";

      try {
        const url = isUpdate ? "/api/projects/" + analysis.id : "/api/projects";
        const method = isUpdate ? "PUT" : "POST";
        const res = await apiFetch(url, {
          method: method,
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(analysis),
        });
        const data = await parseJsonSafe(res);
        if (!res.ok) throw new Error(data.error || "Failed to save project.");

        analysis = data;
        persistLocal();
        if (!isUpdate && analysis.id) {
          window.history.replaceState({}, "", "/results/" + analysis.id);
        }
        renderHeaderAndCounts();
        showToast(isUpdate ? "Saved brief updated in PostgreSQL." : "Brief saved to PostgreSQL (#" + analysis.id + ").");
      } catch (err) {
        showToast(err.message || "Could not save project.", true);
      } finally {
        saveBtn.disabled = false;
        saveBtn.textContent = analysis.id ? "Update Saved Brief" : "Save to PostgreSQL";
      }
    }

    function switchTab(nextTab) {
      activeTab = nextTab;
      document.querySelectorAll('[role="tab"]').forEach(function (b) {
        const active = b.dataset.tab === activeTab;
        b.classList.toggle("is-active", active);
        b.setAttribute("aria-selected", active ? "true" : "false");
      });
      document.getElementById("tab-evidence").classList.toggle("hidden", activeTab !== "evidence");
      document.getElementById("tab-conflicts").classList.toggle("hidden", activeTab !== "conflicts");
      document.getElementById("tab-clarifications").classList.toggle("hidden", activeTab !== "clarifications");
      document.getElementById("tab-brief").classList.toggle("hidden", activeTab !== "brief");
    }

    function bindWorkspaceEvents() {
      document.querySelectorAll('[role="tab"]').forEach(function (tabBtn) {
        tabBtn.addEventListener("click", function () {
          switchTab(tabBtn.dataset.tab);
        });
      });

      document.getElementById("jump-to-conflicts-btn").addEventListener("click", function () {
        switchTab("conflicts");
      });

      document.getElementById("conflict-status-filters").querySelectorAll("button").forEach(function (btn) {
        btn.addEventListener("click", function () {
          conflictFilter = btn.dataset.conflictFilter;
          document.getElementById("conflict-status-filters").querySelectorAll("button").forEach(function (b) {
            b.classList.toggle("is-active", b.dataset.conflictFilter === conflictFilter);
          });
          renderConflicts();
        });
      });

      document.getElementById("save-project-btn").addEventListener("click", saveToDatabase);
      document.getElementById("export-pdf-btn").addEventListener("click", downloadReportLabPdf);
      document.getElementById("top-export-pdf-btn").addEventListener("click", downloadReportLabPdf);

      document.getElementById("copy-brief-btn").addEventListener("click", async function () {
        const ok = await copyTextToClipboard(buildCompleteBriefText());
        if (ok) {
          showToast("Complete updated brief copied to clipboard.");
        } else {
          showToast("Clipboard permission unavailable.", true);
        }
      });

      // Requirement filters & search
      document.getElementById("req-status-filters").querySelectorAll("button").forEach(function (btn) {
        btn.addEventListener("click", function () {
          reqFilter = btn.dataset.filter;
          document.getElementById("req-status-filters").querySelectorAll("button").forEach(function (b) {
            b.classList.toggle("is-active", b.dataset.filter === reqFilter);
          });
          renderRequirements();
        });
      });

      document.getElementById("req-search-input").addEventListener("input", function (e) {
        reqSearch = e.target.value;
        renderRequirements();
      });

      // Add manual requirement
      const addReqForm = document.getElementById("add-req-form");
      document.getElementById("toggle-add-req-btn").addEventListener("click", function () {
        addReqForm.classList.toggle("hidden");
      });
      document.getElementById("cancel-add-req-btn").addEventListener("click", function () {
        addReqForm.classList.add("hidden");
      });
      addReqForm.addEventListener("submit", function (e) {
        e.preventDefault();
        const statement = document.getElementById("new-req-statement").value.trim();
        if (!statement) return;
        const category = document.getElementById("new-req-category").value;
        let status = document.getElementById("new-req-status").value;
        let quote = document.getElementById("new-req-quote").value.trim();

        if (status === "Missing") quote = "";
        const verified = Boolean(
          quote && analysis.originalRequest.toLowerCase().includes(quote.toLowerCase())
        );
        if (status === "Confirmed" && !verified) {
          status = "Unclear";
          showToast("Marked Unclear because the quote was not found verbatim in original text.", true);
        }

        const newId = "REQ-" + String(analysis.requirements.length + 1).padStart(2, "0");
        analysis.requirements.push({
          id: newId,
          category: category,
          statement: statement,
          status: status,
          sourceQuote: verified ? quote : "",
          supportingSentence: verified ? quote : "",
          confidence: verified ? 100 : 60,
          rationale: "Added during reviewer inspection.",
          evidenceVerified: verified,
          userEdited: true,
        });
        selectedReqId = newId;
        document.getElementById("new-req-statement").value = "";
        document.getElementById("new-req-quote").value = "";
        addReqForm.classList.add("hidden");
        persistLocal();
        renderHeaderAndCounts();
        renderPreservedRequest();
        renderRequirements();
      });

      // Copy questions & Refine Brief
      document.getElementById("copy-questions-btn").addEventListener("click", async function () {
        const open = (analysis.questions || []).filter(function (q) { return !q.resolved; });
        const list = (open.length ? open : analysis.questions || [])
          .map(function (q, i) { return (i + 1) + ". [" + q.targetCategory + "] " + q.question; })
          .join("\n");
        const msg = 'Hi! Before finalizing scope for "' + analysis.projectTitle + '", could you clarify:\n\n' + list;
        const ok = await copyTextToClipboard(msg);
        if (ok) {
          showToast("Clarification questions copied.");
        } else {
          showToast("Clipboard unavailable.", true);
        }
      });

      document.getElementById("refine-brief-btn").addEventListener("click", async function () {
        const resolved = (analysis.questions || [])
          .filter(function (q) { return q.clientResponse && q.clientResponse.trim(); })
          .map(function (q) {
            return {
              question: q.question,
              targetCategory: q.targetCategory,
              clientResponse: q.clientResponse.trim(),
            };
          });
        if (resolved.length === 0) return;

        const btn = document.getElementById("refine-brief-btn");
        const spinner = document.getElementById("refine-spinner");
        const label = document.getElementById("refine-btn-label");
        const errBox = document.getElementById("refine-error");
        errBox.classList.add("hidden");
        btn.disabled = true;
        spinner.classList.remove("hidden");
        label.textContent = "Updating Brief...";

        try {
          const res = await apiFetch("/api/refine-brief", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              originalRequest: analysis.originalRequest,
              resolvedQuestions: resolved,
              currentBrief: analysis.brief,
            }),
          });
          const data = await parseJsonSafe(res);
          if (!res.ok) throw new Error(data.error || "Failed to update brief.");
          analysis.brief = data.brief;
          persistLocal();
          renderBriefAndPlan();
          document.querySelector('[data-tab="brief"]').click();
          showToast("Brief sections updated from recorded answers.");
        } catch (err) {
          errBox.textContent = err.message || "Unable to refine brief.";
          errBox.classList.remove("hidden");
        } finally {
          btn.disabled = false;
          spinner.classList.add("hidden");
          label.textContent = "Update Brief from Answers";
        }
      });

      // Editable Title, Summary, Reviewer Notes & Checkboxes
      document.getElementById("edit-project-title").addEventListener("input", function (e) {
        analysis.projectTitle = e.target.value;
        persistLocal();
        renderHeaderAndCounts();
      });

      document.getElementById("edit-project-summary").addEventListener("input", function (e) {
        analysis.summary = e.target.value;
        persistLocal();
        renderHeaderAndCounts();
      });

      document.getElementById("edit-reviewer-notes").addEventListener("input", function (e) {
        analysis.reviewerNotes = e.target.value;
        persistLocal();
      });

      document.getElementById("chk-human-reviewed").addEventListener("change", function (e) {
        analysis.humanReviewed = e.target.checked;
        persistLocal();
        renderHeaderAndCounts();
      });

      document.getElementById("chk-estimates-approved").addEventListener("change", function (e) {
        analysis.estimatesApproved = e.target.checked;
        persistLocal();
        renderBriefAndPlan();
      });

      // Add Deliverable
      document.getElementById("add-deliverable-form").addEventListener("submit", function (e) {
        e.preventDefault();
        const input = document.getElementById("new-deliverable-input");
        const title = input.value.trim();
        if (!title) return;
        analysis.deliverables = analysis.deliverables || [];
        analysis.deliverables.push({
          id: "DEL-" + String(analysis.deliverables.length + 1).padStart(2, "0"),
          title: title,
          description: "",
          completed: false,
        });
        input.value = "";
        persistLocal();
        renderDeliverables();
      });
    }

    function renderAll() {
      renderHeaderAndCounts();
      renderPreservedRequest();
      renderAmbiguities();
      renderRequirements();
      renderConflicts();
      renderQuestions();
      renderRisks();
      renderBriefAndPlan();
    }

    function renderHeaderAndCounts() {
      document.getElementById("meta-role").textContent = analysis.targetRole || "Freelance Developer";
      const dt = analysis.analyzedAt ? new Date(analysis.analyzedAt) : new Date();
      document.getElementById("meta-timestamp").textContent =
        "Analyzed " + dt.toLocaleDateString() + " " + dt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
      document.getElementById("meta-save-state").textContent = analysis.id
        ? "Saved in PostgreSQL (#" + analysis.id + ")"
        : "Unsaved session draft";

      document.getElementById("save-project-btn").textContent = analysis.id
        ? "Update Saved Brief"
        : "Save to PostgreSQL";

      document.getElementById("header-project-title").textContent = analysis.projectTitle || "Untitled Project Brief";
      document.getElementById("header-project-summary").textContent = analysis.summary || "";

      const reqs = analysis.requirements || [];
      const confirmed = reqs.filter(function (r) { return r.status === "Confirmed"; }).length;
      const unclear = reqs.filter(function (r) { return r.status === "Unclear"; }).length;
      const missing = reqs.filter(function (r) { return r.status === "Missing"; }).length;
      const linked = reqs.filter(function (r) { return r.sourceQuote && r.sourceQuote.trim().length > 0; }).length;
      const conflicts = analysis.conflicts || [];
      const activeConflicts = conflicts.filter(function (c) { return c.status === "Active"; }).length;

      document.getElementById("count-confirmed").textContent = String(confirmed);
      document.getElementById("count-unclear").textContent = String(unclear);
      document.getElementById("count-missing").textContent = String(missing);
      document.getElementById("count-evidence").textContent = linked + "/" + reqs.length;
      document.getElementById("count-conflicts").textContent = String(conflicts.length);
      document.getElementById("count-conflicts-sub").textContent =
        conflicts.length === 0
          ? "No conflicts detected"
          : activeConflicts > 0
            ? activeConflicts + " active to review"
            : "All conflicts reviewed";

      document.getElementById("review-status-summary").textContent = analysis.humanReviewed
        ? "Human reviewed · Ready for export"
        : "Draft — pending human review";
    }

    function renderPreservedRequest() {
      const box = document.getElementById("preserved-request-box");
      const detail = document.getElementById("selected-evidence-detail");
      const text = analysis.originalRequest || "";
      const lower = text.toLowerCase();

      const selectedReq = (analysis.requirements || []).find(function (r) {
        return r.id === selectedReqId;
      });
      const activeQuote = selectedReq && selectedReq.sourceQuote ? selectedReq.sourceQuote.trim() : "";

      const spans = [];
      if (activeQuote.length >= 2) {
        const idx = lower.indexOf(activeQuote.toLowerCase());
        if (idx !== -1) {
          spans.push({ start: idx, end: idx + activeQuote.length, kind: "quote" });
        }
      }

      (analysis.ambiguities || []).forEach(function (amb) {
        const phrase = (amb.phrase || "").trim().toLowerCase();
        if (phrase.length < 2) return;
        let from = 0;
        while (from < lower.length) {
          const idx = lower.indexOf(phrase, from);
          if (idx === -1) break;
          const overlaps = spans.some(function (s) {
            return idx < s.end && idx + phrase.length > s.start;
          });
          if (!overlaps) {
            spans.push({ start: idx, end: idx + phrase.length, kind: "amb" });
          }
          from = idx + phrase.length;
        }
      });

      spans.sort(function (a, b) { return a.start - b.start; });
      box.textContent = "";

      let cursor = 0;
      spans.forEach(function (span) {
        if (span.start > cursor) {
          box.appendChild(document.createTextNode(text.slice(cursor, span.start)));
        }
        const mark = document.createElement("mark");
        mark.className = span.kind === "quote" ? "hl-quote" : "hl-amb";
        mark.textContent = text.slice(span.start, span.end);
        box.appendChild(mark);
        cursor = span.end;
      });
      if (cursor < text.length) {
        box.appendChild(document.createTextNode(text.slice(cursor)));
      }

      detail.textContent = "";
      if (selectedReq) {
        const topLine = el("div", "meta-row");
        topLine.appendChild(el("span", "font-mono", selectedReq.id + " · " + selectedReq.category));
        topLine.appendChild(el("span", "tabular-nums", "Model confidence estimate: " + selectedReq.confidence + "%"));
        detail.appendChild(topLine);
        if (selectedReq.supportingSentence) {
          detail.appendChild(
            el("p", "", 'Supporting sentence: "' + selectedReq.supportingSentence + '"')
          );
        }
        detail.appendChild(el("p", "", selectedReq.rationale || ""));
      }
    }

    function renderAmbiguities() {
      const list = document.getElementById("ambiguity-list");
      const count = document.getElementById("ambiguity-count");
      const ambiguities = analysis.ambiguities || [];
      count.textContent = ambiguities.length + " flagged";
      list.textContent = "";

      if (ambiguities.length === 0) {
        list.appendChild(el("div", "item-row", "No vague phrases detected in the original request."));
        return;
      }

      ambiguities.forEach(function (amb) {
        const row = el("div", "item-row is-clickable" + (selectedAmbPhrase === amb.phrase ? " is-selected" : ""));
        const top = el("div", "meta-row");
        top.appendChild(el("strong", "text-amber", '"' + amb.phrase + '"'));
        top.appendChild(el("span", "font-mono", amb.id));
        row.appendChild(top);
        row.appendChild(el("p", "", amb.reason));
        const needed = el("p", "", "Needed criteria: " + amb.neededCriteria);
        needed.style.fontWeight = "600";
        needed.style.marginTop = "4px";
        needed.style.fontSize = "0.75rem";
        row.appendChild(needed);
        row.addEventListener("click", function () {
          selectedAmbPhrase = selectedAmbPhrase === amb.phrase ? null : amb.phrase;
          renderAmbiguities();
        });
        list.appendChild(row);
      });
    }

    function renderRequirements() {
      const list = document.getElementById("requirements-list");
      list.textContent = "";
      const q = reqSearch.trim().toLowerCase();

      const filtered = (analysis.requirements || []).filter(function (r) {
        if (reqFilter !== "All" && r.status !== reqFilter) return false;
        if (q) {
          return (
            r.statement.toLowerCase().includes(q) ||
            r.category.toLowerCase().includes(q) ||
            (r.sourceQuote || "").toLowerCase().includes(q)
          );
        }
        return true;
      });

      if (filtered.length === 0) {
        list.appendChild(el("div", "item-row", "No requirements match the current filter."));
        return;
      }

      filtered.forEach(function (req) {
        const isSelected = selectedReqId === req.id;
        const row = el("div", "item-row is-clickable" + (isSelected ? " is-selected" : ""));

        const meta = el("div", "item-meta-line");
        const left = el("div", "item-meta-left");

        const statusClass =
          req.status === "Confirmed"
            ? "semantic-tag tag-confirmed"
            : req.status === "Unclear"
              ? "semantic-tag tag-unclear"
              : "semantic-tag tag-missing";
        left.appendChild(el("span", statusClass, req.status));
        left.appendChild(el("span", "font-mono", req.id));
        left.appendChild(el("span", "", "·"));
        left.appendChild(el("span", "", req.category));
        if (req.userEdited) {
          left.appendChild(el("span", "", "·"));
          left.appendChild(el("span", "text-cobalt", "Edited"));
        }
        meta.appendChild(left);

        const right = el("div", "item-meta-left tabular-nums");
        right.appendChild(el("span", "", "Confidence est. " + req.confidence + "%"));
        const editBtn = el("button", "mini-btn", editingReqId === req.id ? "Close" : "Edit");
        editBtn.type = "button";
        editBtn.addEventListener("click", function (e) {
          e.stopPropagation();
          editingReqId = editingReqId === req.id ? null : req.id;
          renderRequirements();
        });
        right.appendChild(editBtn);
        meta.appendChild(right);
        row.appendChild(meta);

        if (editingReqId === req.id) {
          const editWrap = el("div");
          editWrap.style.marginTop = "10px";
          editWrap.style.display = "flex";
          editWrap.style.flexDirection = "column";
          editWrap.style.gap = "8px";
          editWrap.addEventListener("click", function (e) { e.stopPropagation(); });

          const stmtInput = el("input", "input-control");
          stmtInput.type = "text";
          stmtInput.value = req.statement;

          const quoteInput = el("input", "input-control");
          quoteInput.type = "text";
          quoteInput.value = req.sourceQuote || "";
          quoteInput.placeholder = "Supporting quote (leave blank if Missing)";

          const saveEditBtn = el("button", "btn btn-primary btn-sm", "Save Changes");
          saveEditBtn.type = "button";
          saveEditBtn.style.alignSelf = "flex-end";
          saveEditBtn.addEventListener("click", function () {
            const newStmt = stmtInput.value.trim();
            const newQuote = quoteInput.value.trim();
            if (newStmt) req.statement = newStmt;
            const verified = Boolean(
              newQuote && analysis.originalRequest.toLowerCase().includes(newQuote.toLowerCase())
            );
            req.sourceQuote = req.status === "Missing" ? "" : (verified ? newQuote : "");
            req.supportingSentence = req.status === "Missing" ? "" : (verified ? newQuote : "");
            req.evidenceVerified = verified;
            if (req.status === "Confirmed" && !verified) {
              req.status = "Unclear";
              showToast("Reclassified to Unclear: supporting quote not found verbatim.", true);
            }
            req.userEdited = true;
            editingReqId = null;
            persistLocal();
            renderHeaderAndCounts();
            renderPreservedRequest();
            renderRequirements();
          });

          editWrap.appendChild(stmtInput);
          editWrap.appendChild(quoteInput);
          editWrap.appendChild(saveEditBtn);
          row.appendChild(editWrap);
        } else {
          const p = el("p", "", req.statement);
          p.style.fontSize = "0.875rem";
          p.style.marginTop = "8px";
          p.style.lineHeight = "1.5";
          row.appendChild(p);
        }

        const bottom = el("div", "meta-row");
        bottom.style.marginTop = "10px";
        bottom.style.paddingTop = "8px";
        bottom.style.borderTop = "1px solid var(--border-hairline)";

        const evText = req.sourceQuote
          ? 'Evidence: "' + req.sourceQuote + '"'
          : req.status === "Missing"
            ? "Missing from request (no fabricated quote)"
            : "No verbatim quote matched";
        bottom.appendChild(el("span", "", evText));

        const override = el("div", "override-group");
        override.addEventListener("click", function (e) { e.stopPropagation(); });
        override.appendChild(el("span", "", "Set:"));
        ["Confirmed", "Unclear", "Missing"].forEach(function (st) {
          const stBtn = el("button", "mini-btn" + (req.status === st ? " is-active" : ""), st);
          stBtn.type = "button";
          stBtn.addEventListener("click", function () {
            if (st === "Confirmed" && !req.evidenceVerified) {
              showToast("Add a verbatim quote from the request first before marking Confirmed.", true);
              editingReqId = req.id;
              renderRequirements();
              return;
            }
            if (st === "Missing") {
              req.sourceQuote = "";
              req.supportingSentence = "";
              req.evidenceVerified = false;
            }
            req.status = st;
            req.userEdited = true;
            persistLocal();
            renderHeaderAndCounts();
            renderPreservedRequest();
            renderRequirements();
          });
          override.appendChild(stBtn);
        });
        bottom.appendChild(override);
        row.appendChild(bottom);

        row.addEventListener("click", function () {
          selectedReqId = req.id;
          renderPreservedRequest();
          renderRequirements();
        });

        list.appendChild(row);
      });
    }

    function renderConflicts() {
      const conflicts = analysis.conflicts || [];
      const activeCount = conflicts.filter(function (c) { return c.status === "Active"; }).length;
      const resolvedCount = conflicts.filter(function (c) { return c.status === "Resolved"; }).length;
      const dismissedCount = conflicts.filter(function (c) { return c.status === "Dismissed"; }).length;

      document.getElementById("tab-conflicts-count").textContent = String(conflicts.length);
      document.getElementById("conflict-status-summary").textContent =
        activeCount + " active · " + resolvedCount + " resolved · " + dismissedCount + " dismissed";

      const briefBanner = document.getElementById("brief-conflicts-summary");
      const briefSummaryText = document.getElementById("brief-conflicts-summary-text");
      if (conflicts.length === 0) {
        briefBanner.className = "notice-banner";
        briefSummaryText.textContent = "Requirement consistency check: no contradictory requirements detected.";
      } else if (activeCount > 0) {
        briefBanner.className = "notice-banner notice-warning";
        briefSummaryText.textContent =
          activeCount + " active requirement conflict(s) detected (" + resolvedCount + " resolved, " + dismissedCount + " dismissed).";
      } else {
        briefBanner.className = "notice-banner notice-success";
        briefSummaryText.textContent =
          "All " + conflicts.length + " detected conflict(s) reviewed (" + resolvedCount + " resolved, " + dismissedCount + " dismissed).";
      }

      const list = document.getElementById("conflicts-list");
      list.textContent = "";

      if (conflicts.length === 0) {
        const emptyRow = el("div", "item-row");
        emptyRow.style.textAlign = "center";
        emptyRow.style.padding = "32px 20px";
        const emptyTitle = el("div", "", "No conflicts detected");
        emptyTitle.style.fontWeight = "600";
        emptyTitle.style.color = "var(--emerald)";
        emptyTitle.style.fontSize = "0.95rem";
        const emptySub = el(
          "p",
          "",
          "No genuine contradictory statements were found in the original client request."
        );
        emptySub.style.fontSize = "0.8125rem";
        emptySub.style.color = "var(--ink-muted)";
        emptySub.style.marginTop = "6px";
        emptyRow.appendChild(emptyTitle);
        emptyRow.appendChild(emptySub);
        list.appendChild(emptyRow);
        return;
      }

      const filtered = conflicts.filter(function (c) {
        return conflictFilter === "All" || c.status === conflictFilter;
      });

      if (filtered.length === 0) {
        list.appendChild(el("div", "item-row", "No conflicts match the selected filter."));
        return;
      }

      filtered.forEach(function (conflict) {
        const row = el("div", "item-row");
        row.style.display = "flex";
        row.style.flexDirection = "column";
        row.style.gap = "12px";

        const top = el("div", "item-meta-line");
        const left = el("div", "item-meta-left");
        const sevClass =
          conflict.severity === "High"
            ? "semantic-tag tag-missing"
            : conflict.severity === "Medium"
              ? "semantic-tag tag-unclear"
              : "semantic-tag tag-info";
        left.appendChild(el("span", sevClass, conflict.severity + " Severity"));
        left.appendChild(el("span", "font-mono", conflict.id));
        left.appendChild(el("span", "", "·"));
        left.appendChild(el("span", "", conflict.category));
        left.appendChild(el("span", "", "·"));
        const stClass =
          conflict.status === "Active"
            ? "semantic-tag tag-unclear"
            : conflict.status === "Resolved"
              ? "semantic-tag tag-confirmed"
              : "semantic-tag tag-neutral";
        left.appendChild(el("span", stClass, conflict.status));
        if (conflict.userEdited) {
          left.appendChild(el("span", "text-cobalt", "Edited"));
        }
        top.appendChild(left);

        const actions = el("div", "override-group");
        const isEditing = editingConflictId === conflict.id;
        const editBtn = el("button", "mini-btn" + (isEditing ? " is-active" : ""), isEditing ? "Done" : "Edit");
        editBtn.type = "button";
        editBtn.addEventListener("click", function () {
          editingConflictId = isEditing ? null : conflict.id;
          renderConflicts();
        });
        actions.appendChild(editBtn);

        if (conflict.status !== "Resolved") {
          const resBtn = el("button", "mini-btn", "Mark Resolved");
          resBtn.type = "button";
          resBtn.addEventListener("click", function () {
            conflict.status = "Resolved";
            conflict.userEdited = true;
            persistLocal();
            renderHeaderAndCounts();
            renderConflicts();
            showToast(conflict.id + " marked as resolved.");
          });
          actions.appendChild(resBtn);
        }

        if (conflict.status !== "Dismissed") {
          const disBtn = el("button", "mini-btn", "Dismiss");
          disBtn.type = "button";
          disBtn.addEventListener("click", function () {
            conflict.status = "Dismissed";
            conflict.userEdited = true;
            persistLocal();
            renderHeaderAndCounts();
            renderConflicts();
            showToast(conflict.id + " dismissed.");
          });
          actions.appendChild(disBtn);
        }

        if (conflict.status !== "Active") {
          const reopenBtn = el("button", "mini-btn", "Reopen");
          reopenBtn.type = "button";
          reopenBtn.addEventListener("click", function () {
            conflict.status = "Active";
            conflict.userEdited = true;
            persistLocal();
            renderHeaderAndCounts();
            renderConflicts();
          });
          actions.appendChild(reopenBtn);
        }

        top.appendChild(actions);
        row.appendChild(top);

        if (isEditing) {
          const editGrid = el("div");
          editGrid.style.display = "flex";
          editGrid.style.flexDirection = "column";
          editGrid.style.gap = "10px";

          const sevCatRow = el("div", "conflict-detail-grid");
          const catWrap = el("div");
          catWrap.appendChild(el("label", "conflict-sublabel", "Conflict Category"));
          const catSel = el("select", "select-control");
          ["User Access", "Features", "Deadlines", "Budget", "Scope", "Platform", "Expectations"].forEach(function (opt) {
            const o = document.createElement("option");
            o.value = opt;
            o.textContent = opt;
            o.selected = conflict.category === opt;
            catSel.appendChild(o);
          });
          catSel.addEventListener("change", function () {
            conflict.category = catSel.value;
            conflict.userEdited = true;
            persistLocal();
          });
          catWrap.appendChild(catSel);

          const sevWrap = el("div");
          sevWrap.appendChild(el("label", "conflict-sublabel", "Severity"));
          const sevSel = el("select", "select-control");
          ["High", "Medium", "Low"].forEach(function (opt) {
            const o = document.createElement("option");
            o.value = opt;
            o.textContent = opt;
            o.selected = conflict.severity === opt;
            sevSel.appendChild(o);
          });
          sevSel.addEventListener("change", function () {
            conflict.severity = sevSel.value;
            conflict.userEdited = true;
            persistLocal();
          });
          sevWrap.appendChild(sevSel);
          sevCatRow.appendChild(catWrap);
          sevCatRow.appendChild(sevWrap);
          editGrid.appendChild(sevCatRow);

          const descWrap = el("div");
          descWrap.appendChild(el("label", "conflict-sublabel", "Conflict Description"));
          const descInp = el("input", "input-control");
          descInp.type = "text";
          descInp.value = conflict.description || "";
          descInp.addEventListener("input", function () {
            conflict.description = descInp.value;
            conflict.userEdited = true;
            persistLocal();
          });
          descWrap.appendChild(descInp);
          editGrid.appendChild(descWrap);

          const expWrap = el("div");
          expWrap.appendChild(el("label", "conflict-sublabel", "Why Requirements May Contradict"));
          const expInp = el("textarea", "textarea-control");
          expInp.rows = 2;
          expInp.value = conflict.explanation || "";
          expInp.addEventListener("input", function () {
            conflict.explanation = expInp.value;
            conflict.userEdited = true;
            persistLocal();
          });
          expWrap.appendChild(expInp);
          editGrid.appendChild(expWrap);

          const qWrap = el("div");
          qWrap.appendChild(el("label", "conflict-sublabel", "Suggested Clarification Question"));
          const qInp = el("input", "input-control");
          qInp.type = "text";
          qInp.value = conflict.clarificationQuestion || "";
          qInp.addEventListener("input", function () {
            conflict.clarificationQuestion = qInp.value;
            conflict.userEdited = true;
            persistLocal();
          });
          qWrap.appendChild(qInp);
          editGrid.appendChild(qWrap);

          const resWrap = el("div");
          resWrap.appendChild(el("label", "conflict-sublabel", "AI Suggestion — Possible Resolution (Editable)"));
          const resInp = el("textarea", "textarea-control");
          resInp.rows = 2;
          resInp.value = conflict.possibleResolution || "";
          resInp.addEventListener("input", function () {
            conflict.possibleResolution = resInp.value;
            conflict.userEdited = true;
            persistLocal();
          });
          resWrap.appendChild(resInp);
          editGrid.appendChild(resWrap);

          row.appendChild(editGrid);
        } else {
          const title = el("h3", "", conflict.description);
          title.style.fontSize = "0.95rem";
          title.style.fontWeight = "600";
          if (conflict.status === "Dismissed") {
            title.classList.add("is-done-text");
          }
          row.appendChild(title);

          const evBox = el("div", "conflict-evidence-box");
          evBox.appendChild(el("div", "conflict-sublabel", "Supporting Original Statements"));
          (conflict.supportingStatements || []).forEach(function (stmt) {
            evBox.appendChild(el("p", "conflict-quote-item", '"' + stmt + '"'));
          });
          row.appendChild(evBox);

          const expDiv = el("div");
          expDiv.appendChild(el("div", "conflict-sublabel", "Why This May Contradict"));
          const expP = el("p", "", conflict.explanation);
          expP.style.fontSize = "0.85rem";
          expP.style.lineHeight = "1.55";
          expP.style.color = "var(--ink-secondary)";
          expDiv.appendChild(expP);
          row.appendChild(expDiv);

          const detailsGrid = el("div", "conflict-detail-grid");
          const qCard = el("div");
          qCard.appendChild(el("div", "conflict-sublabel", "Suggested Clarification Question"));
          const qText = el("p", "", conflict.clarificationQuestion || "None provided.");
          qText.style.fontSize = "0.8125rem";
          qText.style.lineHeight = "1.5";
          qCard.appendChild(qText);

          const resCard = el("div");
          resCard.appendChild(el("div", "conflict-sublabel", "AI Suggestion — Possible Resolution"));
          const resText = el("p", "", conflict.possibleResolution || "Review with client to confirm priority.");
          resText.style.fontSize = "0.8125rem";
          resText.style.lineHeight = "1.5";
          resCard.appendChild(resText);

          detailsGrid.appendChild(qCard);
          detailsGrid.appendChild(resCard);
          row.appendChild(detailsGrid);
        }

        list.appendChild(row);
      });
    }

    function renderQuestions() {
      const list = document.getElementById("questions-list");
      const refineBtn = document.getElementById("refine-brief-btn");
      const questions = analysis.questions || [];
      list.textContent = "";

      const answeredCount = questions.filter(function (q) {
        return q.clientResponse && q.clientResponse.trim().length > 0;
      }).length;
      refineBtn.classList.toggle("hidden", answeredCount === 0);

      questions.forEach(function (q) {
        const row = el("div", "item-row");
        row.style.display = "flex";
        row.style.flexDirection = "column";
        row.style.gap = "8px";

        const top = el("div", "meta-row");
        const left = el("div", "item-meta-left");
        left.appendChild(el("span", "font-mono", q.id));
        left.appendChild(el("span", "", "·"));
        left.appendChild(el("span", "", q.targetCategory));
        left.appendChild(el("span", "", "·"));
        left.appendChild(el("span", q.priority === "High" ? "text-rose" : "", q.priority + " priority"));
        top.appendChild(left);

        const resolvedLabel = el("label");
        resolvedLabel.style.display = "inline-flex";
        resolvedLabel.style.alignItems = "center";
        resolvedLabel.style.gap = "6px";
        resolvedLabel.style.cursor = "pointer";
        const chk = document.createElement("input");
        chk.type = "checkbox";
        chk.checked = Boolean(q.resolved);
        chk.addEventListener("change", function () {
          q.resolved = chk.checked;
          persistLocal();
          renderQuestions();
        });
        resolvedLabel.appendChild(chk);
        resolvedLabel.appendChild(document.createTextNode("Resolved"));
        top.appendChild(resolvedLabel);
        row.appendChild(top);

        const qInput = el("input", "input-control");
        qInput.type = "text";
        qInput.value = q.question;
        qInput.addEventListener("input", function () {
          q.question = qInput.value;
          persistLocal();
        });
        row.appendChild(qInput);

        row.appendChild(el("p", "", "Why it matters: " + (q.whyItMatters || "")));

        const ansBox = el("textarea", "textarea-control");
        ansBox.rows = 2;
        ansBox.placeholder = "Record client's answer here...";
        ansBox.value = q.clientResponse || "";
        ansBox.addEventListener("input", function () {
          q.clientResponse = ansBox.value;
          if (ansBox.value.trim().length > 0) q.resolved = true;
          persistLocal();
          const cnt = (analysis.questions || []).filter(function (item) {
            return item.clientResponse && item.clientResponse.trim().length > 0;
          }).length;
          refineBtn.classList.toggle("hidden", cnt === 0);
        });
        row.appendChild(ansBox);

        list.appendChild(row);
      });
    }

    function renderRisks() {
      const list = document.getElementById("risks-list");
      const count = document.getElementById("risk-count");
      const risks = analysis.risks || [];
      count.textContent = risks.length + " flagged";
      list.textContent = "";

      risks.forEach(function (r) {
        const row = el("div", "item-row");
        row.style.display = "flex";
        row.style.flexDirection = "column";
        row.style.gap = "8px";

        const top = el("div", "meta-row");
        const left = el("div", "item-meta-left");
        left.appendChild(
          el(
            "span",
            r.severity === "High"
              ? "semantic-tag tag-missing"
              : r.severity === "Medium"
                ? "semantic-tag tag-unclear"
                : "semantic-tag tag-info",
            r.severity + " Severity"
          )
        );
        left.appendChild(el("span", "font-mono", r.id));
        left.appendChild(el("span", "", "·"));
        left.appendChild(el("span", "", r.category));
        top.appendChild(left);

        const ackBtn = el("button", "mini-btn" + (r.acknowledged ? " is-active" : ""), r.acknowledged ? "Reviewed" : "Mark reviewed");
        ackBtn.type = "button";
        ackBtn.addEventListener("click", function () {
          r.acknowledged = !r.acknowledged;
          persistLocal();
          renderRisks();
        });
        top.appendChild(ackBtn);
        row.appendChild(top);

        const titleInput = el("input", "input-control");
        titleInput.type = "text";
        titleInput.value = r.title;
        titleInput.style.fontWeight = "600";
        titleInput.addEventListener("input", function () {
          r.title = titleInput.value;
          persistLocal();
        });
        row.appendChild(titleInput);

        const descInput = el("textarea", "textarea-control");
        descInput.rows = 2;
        descInput.value = r.description;
        descInput.addEventListener("input", function () {
          r.description = descInput.value;
          persistLocal();
        });
        row.appendChild(descInput);

        const mitInput = el("input", "input-control");
        mitInput.type = "text";
        mitInput.value = r.mitigation;
        mitInput.placeholder = "Mitigation prompt...";
        mitInput.addEventListener("input", function () {
          r.mitigation = mitInput.value;
          persistLocal();
        });
        row.appendChild(mitInput);

        list.appendChild(row);
      });
    }

    function renderBriefAndPlan() {
      document.getElementById("edit-project-title").value = analysis.projectTitle || "";
      document.getElementById("edit-project-summary").value = analysis.summary || "";
      document.getElementById("edit-reviewer-notes").value = analysis.reviewerNotes || "";
      document.getElementById("chk-human-reviewed").checked = Boolean(analysis.humanReviewed);
      document.getElementById("chk-estimates-approved").checked = Boolean(analysis.estimatesApproved);

      document.getElementById("planner-approval-note").textContent = analysis.estimatesApproved
        ? "Tentative estimates approved by reviewer"
        : "Time estimates are tentative and require user approval";

      const container = document.getElementById("brief-sections-container");
      container.textContent = "";

      BRIEF_SECTIONS.forEach(function (sec, secIdx) {
        const secDiv = el("div", "brief-section");
        const header = el("div", "meta-row");
        const titles = el("div");
        const h3 = el("h3", "", (secIdx + 1) + ". " + sec.title);
        h3.style.fontSize = "0.9375rem";
        h3.style.fontWeight = "600";
        h3.style.color = "var(--ink-navy)";
        titles.appendChild(h3);
        titles.appendChild(el("p", "", sec.subtitle));
        header.appendChild(titles);

        analysis.brief = analysis.brief || {};
        if (!Array.isArray(analysis.brief[sec.key])) analysis.brief[sec.key] = [];
        const items = analysis.brief[sec.key];
        header.appendChild(el("span", "tabular-nums", items.length + " items"));
        secDiv.appendChild(header);

        items.forEach(function (val, idx) {
          const itemRow = el("div", "brief-item-row");
          const inp = el("input", "input-control");
          inp.type = "text";
          inp.value = val;
          inp.addEventListener("input", function () {
            analysis.brief[sec.key][idx] = inp.value;
            persistLocal();
          });
          const rmBtn = el("button", "btn btn-ghost btn-sm", "Remove");
          rmBtn.type = "button";
          rmBtn.addEventListener("click", function () {
            analysis.brief[sec.key].splice(idx, 1);
            persistLocal();
            renderBriefAndPlan();
          });
          itemRow.appendChild(inp);
          itemRow.appendChild(rmBtn);
          secDiv.appendChild(itemRow);
        });

        const addRow = el("div", "brief-item-row");
        const newInp = el("input", "input-control");
        newInp.type = "text";
        newInp.placeholder = "Add item to " + sec.title.toLowerCase() + "...";
        const addBtn = el("button", "btn btn-secondary btn-sm", "Add");
        addBtn.type = "button";
        function commitNew() {
          const txt = newInp.value.trim();
          if (!txt) return;
          analysis.brief = analysis.brief || {};
          if (!Array.isArray(analysis.brief[sec.key])) analysis.brief[sec.key] = [];
          analysis.brief[sec.key].push(txt);
          persistLocal();
          renderBriefAndPlan();
        }
        addBtn.addEventListener("click", commitNew);
        newInp.addEventListener("keydown", function (e) {
          if (e.key === "Enter") {
            e.preventDefault();
            commitNew();
          }
        });
        addRow.appendChild(newInp);
        addRow.appendChild(addBtn);
        secDiv.appendChild(addRow);

        container.appendChild(secDiv);
      });

      renderDeliverables();
      renderPhases();
    }

    function renderDeliverables() {
      const list = document.getElementById("deliverables-list");
      const count = document.getElementById("deliverables-count");
      const deliverables = analysis.deliverables || [];
      const doneCount = deliverables.filter(function (d) { return Boolean(d.completed); }).length;
      count.textContent = doneCount + "/" + deliverables.length + " completed";
      list.textContent = "";

      if (deliverables.length === 0) {
        list.appendChild(el("div", "item-row", "No deliverables added yet."));
        return;
      }

      deliverables.forEach(function (d, idx) {
        const row = el("div", "checklist-row");
        const chk = document.createElement("input");
        chk.type = "checkbox";
        chk.checked = Boolean(d.completed);
        chk.style.marginTop = "4px";
        chk.addEventListener("change", function () {
          d.completed = chk.checked;
          persistLocal();
          renderDeliverables();
        });

        const content = el("div");
        content.style.flex = "1";
        const titleInput = el("input", "input-control" + (d.completed ? " is-done-text" : ""));
        titleInput.type = "text";
        titleInput.value = d.title;
        titleInput.addEventListener("input", function () {
          d.title = titleInput.value;
          persistLocal();
        });
        content.appendChild(titleInput);
        if (d.description) {
          const desc = el("p", "", d.description);
          desc.style.fontSize = "0.75rem";
          desc.style.color = "var(--ink-muted)";
          desc.style.marginTop = "4px";
          content.appendChild(desc);
        }

        const rmBtn = el("button", "btn btn-ghost btn-sm", "Remove");
        rmBtn.type = "button";
        rmBtn.addEventListener("click", function () {
          analysis.deliverables.splice(idx, 1);
          persistLocal();
          renderDeliverables();
        });

        row.appendChild(chk);
        row.appendChild(content);
        row.appendChild(rmBtn);
        list.appendChild(row);
      });
    }

    function renderPhases() {
      const container = document.getElementById("phases-container");
      container.textContent = "";

      (analysis.phases || []).forEach(function (phase) {
        const box = el("div", "item-list");

        const header = el("div", "item-row");
        header.style.background = "var(--bg-canvas)";
        const title = el("div", "", phase.name);
        title.style.fontWeight = "600";
        title.style.fontSize = "0.875rem";
        header.appendChild(title);
        const sub = el("div", "", phase.tentativeDuration + " · " + phase.priority);
        sub.style.fontSize = "0.75rem";
        sub.style.color = "var(--ink-muted)";
        sub.style.marginTop = "2px";
        header.appendChild(sub);
        box.appendChild(header);

        (phase.tasks || []).forEach(function (task) {
          const row = el("label", "checklist-row");
          row.style.cursor = "pointer";
          const chk = document.createElement("input");
          chk.type = "checkbox";
          chk.checked = Boolean(task.completed);
          chk.style.marginTop = "3px";
          chk.addEventListener("change", function () {
            task.completed = chk.checked;
            persistLocal();
            renderPhases();
          });

          const textWrap = el("div");
          const taskTitle = el("div", task.completed ? "is-done-text" : "", task.title);
          taskTitle.style.fontSize = "0.8125rem";
          taskTitle.style.fontWeight = "500";
          textWrap.appendChild(taskTitle);

          const metaTxt =
            task.priority +
            " · " +
            task.tentativeEstimate +
            (task.dependsOnClarification ? " · Awaits clarification" : "");
          const taskMeta = el("div", "tabular-nums", metaTxt);
          taskMeta.style.fontSize = "0.7rem";
          taskMeta.style.color = task.dependsOnClarification ? "var(--amber)" : "var(--ink-muted)";
          taskMeta.style.marginTop = "2px";
          textWrap.appendChild(taskMeta);

          row.appendChild(chk);
          row.appendChild(textWrap);
          box.appendChild(row);
        });

        container.appendChild(box);
      });
    }

    bootstrap();
  }

  // =========================================================================
  // PAGE 3: SAVED PROJECTS HISTORY (history.html)
  // =========================================================================
  function initHistoryPage() {
    const loadingEl = document.getElementById("history-loading");
    const errorEl = document.getElementById("history-error");
    const emptyEl = document.getElementById("history-empty");
    const emptyTitleEl = document.getElementById("history-empty-title");
    const emptySubEl = document.getElementById("history-empty-subtitle");
    const emptyCtaEl = document.getElementById("history-empty-cta");
    const clearSearchBtn = document.getElementById("history-clear-search-btn");
    const listEl = document.getElementById("history-list");
    const searchInput = document.getElementById("history-search-input");
    const totalCountEl = document.getElementById("history-total-count");

    let pendingDeleteId = null;
    let activeQuery = "";

    function formatShortDate(isoStr) {
      if (!isoStr) return "N/A";
      const d = new Date(isoStr);
      if (isNaN(d.getTime())) return isoStr;
      return d.toLocaleDateString() + " " + d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    }

    async function loadProjects(query) {
      activeQuery = (query || "").trim();
      loadingEl.classList.remove("hidden");
      errorEl.classList.add("hidden");
      emptyEl.classList.add("hidden");
      listEl.classList.add("hidden");

      try {
        const url = "/api/projects" + (activeQuery ? "?q=" + encodeURIComponent(activeQuery) : "");
        const res = await apiFetch(url);
        const data = await parseJsonSafe(res);
        if (!res.ok) throw new Error(data.error || "Failed to load saved projects.");
        renderProjects(data.projects || []);
      } catch (err) {
        loadingEl.classList.add("hidden");
        errorEl.textContent = err.message || "Error loading saved projects.";
        errorEl.classList.remove("hidden");
      }
    }

    clearSearchBtn.addEventListener("click", function () {
      searchInput.value = "";
      loadProjects("");
      searchInput.focus();
    });

    function renderProjects(projects) {
      loadingEl.classList.add("hidden");
      listEl.textContent = "";
      totalCountEl.textContent = projects.length + (projects.length === 1 ? " brief" : " briefs");

      if (projects.length === 0) {
        if (activeQuery) {
          emptyTitleEl.textContent = 'No briefs match "' + activeQuery + '"';
          emptySubEl.textContent = "Try a different keyword or clear the search filter.";
          emptyCtaEl.classList.add("hidden");
          clearSearchBtn.classList.remove("hidden");
        } else {
          emptyTitleEl.textContent = "No saved project briefs yet";
          emptySubEl.textContent = 'Analyze a client request and click "Save to PostgreSQL" to store and manage it here.';
          emptyCtaEl.classList.remove("hidden");
          clearSearchBtn.classList.add("hidden");
        }
        emptyEl.classList.remove("hidden");
        return;
      }

      listEl.classList.remove("hidden");
      projects.forEach(function (proj) {
        const row = el("div", "item-row");
        row.style.display = "flex";
        row.style.flexWrap = "wrap";
        row.style.alignItems = "center";
        row.style.justifyContent = "space-between";
        row.style.gap = "16px";

        const info = el("div");
        info.style.flex = "1";
        info.style.minWidth = "260px";

        const meta = el("div", "item-meta-left tabular-nums");
        meta.style.fontSize = "0.75rem";
        meta.style.color = "var(--ink-muted)";
        meta.appendChild(
          el(
            "span",
            proj.humanReviewed ? "semantic-tag tag-confirmed" : "semantic-tag tag-unclear",
            proj.humanReviewed ? "Human Reviewed" : "Draft"
          )
        );
        meta.appendChild(el("span", "font-mono", "#" + proj.id));
        meta.appendChild(el("span", "", "·"));
        meta.appendChild(el("span", "", proj.targetRole));
        meta.appendChild(el("span", "", "·"));
        meta.appendChild(el("span", "", "Created " + formatShortDate(proj.createdAt)));
        meta.appendChild(el("span", "", "·"));
        meta.appendChild(el("span", "", "Updated " + formatShortDate(proj.updatedAt)));
        info.appendChild(meta);

        const title = el("h2", "", proj.projectTitle);
        title.style.fontSize = "1.0625rem";
        title.style.fontWeight = "600";
        title.style.color = "var(--ink-navy)";
        title.style.marginTop = "6px";
        info.appendChild(title);

        const summary = el("p", "", proj.summary);
        summary.style.fontSize = "0.8125rem";
        summary.style.color = "var(--ink-secondary)";
        summary.style.marginTop = "4px";
        summary.style.lineHeight = "1.55";
        info.appendChild(summary);

        const conflictSummary =
          proj.conflictCount > 0
            ? " · " + proj.conflictCount + " Conflicts (" + proj.activeConflictCount + " Active)"
            : " · No conflicts detected";
        const countsLine = el(
          "div",
          "tabular-nums",
          proj.confirmedCount +
            " Confirmed · " +
            proj.unclearCount +
            " Unclear · " +
            proj.missingCount +
            " Missing" +
            conflictSummary
        );
        countsLine.style.fontSize = "0.75rem";
        countsLine.style.color = "var(--ink-muted)";
        countsLine.style.marginTop = "8px";
        info.appendChild(countsLine);

        const actions = el("div");
        actions.style.display = "flex";
        actions.style.flexWrap = "wrap";
        actions.style.gap = "8px";

        const openLink = el("a", "btn btn-primary btn-sm", "Open & Edit");
        openLink.href = "/results/" + proj.id;

        const pdfBtn = el("button", "btn btn-secondary btn-sm", "Download PDF");
        pdfBtn.type = "button";
        pdfBtn.addEventListener("click", async function () {
          pdfBtn.disabled = true;
          pdfBtn.textContent = "Generating...";
          try {
            const res = await apiFetch("/api/projects/" + proj.id + "/pdf");
            if (!res.ok) {
              const errData = await parseJsonSafe(res);
              throw new Error(errData.error || "PDF export failed.");
            }
            const blob = await res.blob();
            const blobUrl = URL.createObjectURL(blob);
            const link = document.createElement("a");
            link.href = blobUrl;
            const slug = (proj.projectTitle || "project-brief")
              .toLowerCase()
              .replace(/[^a-z0-9]+/g, "-")
              .replace(/^-|-$/g, "");
            link.download = (slug || "project-brief") + "-briefwise.pdf";
            document.body.appendChild(link);
            link.click();
            document.body.removeChild(link);
            setTimeout(function () { URL.revokeObjectURL(blobUrl); }, 1000);
            showToast("ReportLab PDF downloaded.");
          } catch (err) {
            showToast(err.message || "Unable to export PDF.", true);
          } finally {
            pdfBtn.disabled = false;
            pdfBtn.textContent = "Download PDF";
          }
        });

        actions.appendChild(openLink);
        actions.appendChild(pdfBtn);

        if (pendingDeleteId === proj.id) {
          const confirmBtn = el("button", "btn btn-danger-outline btn-sm", "Confirm Delete");
          confirmBtn.type = "button";
          const cancelBtn = el("button", "btn btn-ghost btn-sm", "Cancel");
          cancelBtn.type = "button";

          confirmBtn.addEventListener("click", async function () {
            confirmBtn.disabled = true;
            cancelBtn.disabled = true;
            confirmBtn.textContent = "Deleting...";
            try {
              const res = await apiFetch("/api/projects/" + proj.id, { method: "DELETE" });
              const data = await parseJsonSafe(res);
              if (!res.ok) throw new Error(data.error || "Delete failed.");
              pendingDeleteId = null;
              showToast("Deleted project #" + proj.id + " from PostgreSQL.");
              loadProjects(searchInput.value);
            } catch (err) {
              confirmBtn.disabled = false;
              cancelBtn.disabled = false;
              confirmBtn.textContent = "Confirm Delete";
              showToast(err.message || "Unable to delete project.", true);
            }
          });
          cancelBtn.addEventListener("click", function () {
            pendingDeleteId = null;
            renderProjects(projects);
          });
          actions.appendChild(confirmBtn);
          actions.appendChild(cancelBtn);
        } else {
          const delBtn = el("button", "btn btn-danger-outline btn-sm", "Delete");
          delBtn.type = "button";
          delBtn.addEventListener("click", function () {
            pendingDeleteId = proj.id;
            renderProjects(projects);
          });
          actions.appendChild(delBtn);
        }

        row.appendChild(info);
        row.appendChild(actions);
        listEl.appendChild(row);
      });
    }

    let searchTimer = null;
    searchInput.addEventListener("input", function () {
      if (searchTimer) clearTimeout(searchTimer);
      searchTimer = setTimeout(function () {
        loadProjects(searchInput.value);
      }, 200);
    });

    loadProjects("");
    return {
      reload: function () {
        loadProjects(searchInput.value);
      },
    };
  }

  // Router
  document.addEventListener("DOMContentLoaded", function () {
    const page = document.body.dataset.page;
    let historyApi = null;
    if (page === "intake") initIntakePage();
    else if (page === "results") initResultsPage();
    else if (page === "history") historyApi = initHistoryPage();

    initAuthControls(function () {
      if (historyApi && typeof historyApi.reload === "function") {
        historyApi.reload();
      } else if (page === "results" && document.body.dataset.projectId) {
        window.location.reload();
      }
    });
  });
})();
