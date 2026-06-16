// ---- DOM References ----
const preflightPanel = document.getElementById('preflight');
const preflightChecks = document.getElementById('preflight-checks');
const preflightActions = document.getElementById('preflight-actions');
const mainArea = document.getElementById('main-area');
const progressPanel = document.getElementById('progress-panel');
const resultsPanel = document.getElementById('results-panel');
const companyInput = document.getElementById('company-input');
const btnGenerate = document.getElementById('btn-generate');
const btnRestart = document.getElementById('btn-restart');
const btnRecheck = document.getElementById('btn-recheck');
const btnContinue = document.getElementById('btn-continue');
const inputError = document.getElementById('input-error');
const progressBar = document.getElementById('progress-bar');
const progressText = document.getElementById('progress-text');
const progressSteps = document.getElementById('progress-steps');
const downloadButtons = document.getElementById('download-buttons');
const errorsDisplay = document.getElementById('errors-display');

let sessionId = null;
let hasBlocker = false;

// ---- Preflight ----
async function runPreflight() {
  preflightChecks.innerHTML = '<p>Checking...</p>';
  preflightActions.style.display = 'none';
  hasBlocker = false;

  try {
    const res = await fetch('/api/preflight');
    const results = await res.json();
    renderPreflight(results);
  } catch (e) {
    preflightChecks.innerHTML = '<p class="error-msg">Failed to check: ' + e.message + '</p>';
  }
}

function renderPreflight(results) {
  preflightChecks.innerHTML = '';

  results.forEach(r => {
    const div = document.createElement('div');
    div.className = 'check-item ' + r.level;

    const icons = { pass: '✅', info: 'ℹ️', warn: '⚠️', block: '❌' };
    const iconSpan = document.createElement('span');
    iconSpan.className = 'icon';
    iconSpan.textContent = icons[r.level] || '?';

    const bodyDiv = document.createElement('div');
    bodyDiv.className = 'body';
    bodyDiv.innerHTML = '<span class="name">' + r.name + '</span> <span class="detail">' + r.detail + '</span>';

    div.appendChild(iconSpan);
    div.appendChild(bodyDiv);

    if (r.fix && r.level === 'block') {
      hasBlocker = true;
      const fixBtn = document.createElement('button');
      fixBtn.className = 'fix-btn';
      fixBtn.textContent = 'How to fix';
      fixBtn.onclick = function() { alert('Fix:\n' + r.fix); };
      div.appendChild(fixBtn);
    }

    preflightChecks.appendChild(div);
  });

  preflightActions.style.display = 'block';

  if (!hasBlocker) {
    showMainArea();
  }
}

btnRecheck.onclick = runPreflight;

btnContinue.onclick = function() {
  if (hasBlocker) {
    if (!confirm('Blockers detected. Continue anyway?')) return;
  }
  showMainArea();
};

function showMainArea() {
  preflightPanel.style.display = 'none';
  mainArea.style.display = 'block';
}

// ---- Generate ----
btnGenerate.onclick = startGeneration;
companyInput.onkeydown = function(e) { if (e.key === 'Enter') startGeneration(); };

async function startGeneration() {
  const company = companyInput.value.trim();

  if (!company) {
    showError('Please enter a company name');
    return;
  }

  btnGenerate.disabled = true;
  inputError.style.display = 'none';
  progressPanel.style.display = 'block';
  resultsPanel.style.display = 'none';
  progressBar.style.width = '0%';
  progressText.textContent = 'Starting...';
  progressSteps.innerHTML = '';

  try {
    const res = await fetch('/api/generate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ company: company }),
    });

    if (!res.ok) {
      const err = await res.json();
      showError(err.detail || 'Request failed');
      return;
    }

    const data = await res.json();
    sessionId = data.session_id;
    listenToSSE(sessionId);
  } catch (e) {
    showError('Network error: ' + e.message);
  }
}

function listenToSSE(sid) {
  const evtSource = new EventSource('/api/generate/' + sid + '/stream');
  const seenSteps = new Set();

  evtSource.onmessage = function(event) {
    const msg = JSON.parse(event.data);

    if (msg.step === 'error') {
      progressText.textContent = msg.message;
      progressText.style.color = '#e74c3c';
      evtSource.close();
      btnGenerate.disabled = false;
      return;
    }

    if (msg.step === 'done') {
      progressBar.style.width = '100%';
      progressText.textContent = msg.message;
      evtSource.close();
      showResults(msg);
      return;
    }

    progressBar.style.width = msg.progress + '%';
    progressText.textContent = msg.message;

    if (!seenSteps.has(msg.step)) {
      seenSteps.add(msg.step);
      const li = document.createElement('li');
      li.textContent = msg.message;
      li.className = 'done';
      progressSteps.appendChild(li);
    }
  };

  evtSource.onerror = function() {
    evtSource.close();
    if (!resultsPanel.style.display || resultsPanel.style.display === 'none') {
      showError('Connection lost. Please try again.');
    }
  };
}

function showResults(msg) {
  progressPanel.style.display = 'none';
  resultsPanel.style.display = 'block';
  downloadButtons.innerHTML = '';

  if (msg.files && msg.files.length > 0) {
    msg.files.forEach(function(f) {
      const a = document.createElement('a');
      a.className = 'download-btn';
      a.href = '/api/download/' + f.filename;
      a.download = f.filename;
      a.textContent = f.label;
      downloadButtons.appendChild(a);
    });
  }

  if (msg.errors && msg.errors.length > 0) {
    errorsDisplay.style.display = 'block';
    errorsDisplay.textContent = 'Warning: ' + msg.errors.join('; ');
  }

  btnGenerate.disabled = false;
}

function showError(msg) {
  inputError.textContent = msg;
  inputError.style.display = 'block';
  btnGenerate.disabled = false;
  progressPanel.style.display = 'none';
}

// ---- Restart ----
btnRestart.onclick = function() {
  resultsPanel.style.display = 'none';
  mainArea.style.display = 'block';
  companyInput.value = '';
  inputError.style.display = 'none';
  progressPanel.style.display = 'none';
  progressBar.style.width = '0%';
  progressSteps.innerHTML = '';
  sessionId = null;
};

// ---- Init ----
runPreflight();
