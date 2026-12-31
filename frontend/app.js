/*const API = 'https://fair-assessment.onrender.com';*/
/*const API = 'http://localhost:8000';*/


const API = window.location.hostname === 'localhost' || 
            window.location.hostname === '127.0.0.1'
    ? 'http://localhost:8000'
    : 'https://fair-assessment.onrender.com';


function getLocalHistory() {
    try {
        return JSON.parse(localStorage.getItem('fair_history') || '[]');
    } catch(e) {
        return [];
    }
}

function saveLocalHistory(history) {
    localStorage.setItem('fair_history', JSON.stringify(history));
}

function addToLocalHistory(report, profileSnapshot) {
    const history = getLocalHistory();
    const entry = {
        id: Date.now(),
        doi: report.doi,
        profile_name: report.profile_name,
        overall_score: report.overall_score,
        f_score: report.f_score,
        a_score: report.a_score,
        i_score: report.i_score,
        r_score: report.r_score,
        maturity_level: report.maturity_level || '',
        maturity_description: report.maturity_description || '',
        results: report.results,
        profile_snapshot: profileSnapshot || {},
        created_at: new Date().toISOString()
    };
    history.unshift(entry); // newest first
    saveLocalHistory(history);
    return entry;
}

function getLocalHistoryByDoi(doi) {
    return getLocalHistory().filter(h => h.doi === doi);
}

function deleteLocalHistoryRun(id) {
    const history = getLocalHistory().filter(h => h.id !== id);
    saveLocalHistory(history);
}

function clearLocalHistory() {
    localStorage.removeItem('fair_history');
}

// ── Utility functions ──────────────────────────────────────

async function apiFetch(path, options = {}) {
    const res = await fetch(API + path, {
        headers: { 'Content-Type': 'application/json' },
        ...options
    });
    if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || res.statusText);
    }
    return res.json();
}

function formatScore(score) {
    return Math.round(score) + '%';
}

// Same limits and colours as the maturity levels
function scoreColor(score) {
    if (score >= 80) return 'var(--good-text)';
    if (score >= 60) return 'var(--accent-strong)';
    if (score >= 40) return 'var(--warn-text)';
    return 'var(--bad-text)';
}

// Short description on each card, taken from the profile settings
function profileHint(p) {
    if (p.domain === 'fuji_equivalent') return 'Approximates the F\u2011UJI checks';
    if (p.domain === 'fairchecker_equivalent') return 'Approximates the FAIR\u2011Checker checks';
    const names = [p.required_vocabulary]
        .concat((p.custom_vocabularies || []).map(v => v.name))
        .filter(Boolean);
    const seen = [];
    const unique = names.filter(n => {
        const key = n.trim().toLowerCase();
        if (seen.includes(key)) return false;
        seen.push(key);
        return true;
    });
    return unique.length ? 'Checks for ' + unique.join(', ') : 'No required vocabulary';
}

function formatDate(dateStr) {
    if (!dateStr) return '';
    const d = new Date(dateStr);
    return d.toLocaleDateString() + ' ' + d.toLocaleTimeString();
}

function showError(id, msg) {
    document.getElementById(id).innerHTML =
        '<div class="error">' + msg + '</div>';
}

function showSuccess(id, msg) {
    document.getElementById(id).innerHTML =
        '<div class="success">' + msg + '</div>';
}

function esc(value) {
    return String(value ?? '').replace(/[&<>"']/g, c =>
        ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

// ── Theme ──────────────────────────────────────────────────

function cssVar(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

// Charts are drawn as pictures, so they do not follow the theme by themselves
function applyChartTheme() {
    if (typeof Chart === 'undefined') return;
    Object.values(Chart.instances).forEach(chart => {
        // New objects, because Chart.js keeps using the colours of the old ones
        chart.data.datasets = chart.data.datasets.map(d => {
            const color = cssVar(d.colorVar);
            return {
                label: d.label, data: d.data, colorVar: d.colorVar, fillVar: d.fillVar,
                borderRadius: d.borderRadius, borderWidth: d.borderWidth, tension: d.tension,
                pointRadius: d.pointRadius, fill: d.fill,
                backgroundColor: d.fillVar ? cssVar(d.fillVar) : color,
                borderColor: color,
                pointBackgroundColor: color
            };
        });
        Object.values(chart.options.scales).forEach(scale => {
            scale.ticks.color = cssVar('--text-muted');
            scale.grid.color = cssVar('--grid');
        });
        chart.options.plugins.title.color = cssVar('--text');
        chart.options.plugins.legend.labels.color = cssVar('--text-soft');
        chart.update('none');
    });
}

function setTheme(theme) {
    document.documentElement.dataset.theme = theme;
    const button = document.getElementById('theme-btn');
    if (button) button.textContent = theme === 'light' ? 'Dark mode' : 'Light mode';
    applyChartTheme();
}

function currentTheme() {
    return document.documentElement.dataset.theme === 'light' ? 'light' : 'dark';
}

function toggleTheme() {
    const next = currentTheme() === 'light' ? 'dark' : 'light';
    try { localStorage.setItem('theme', next); } catch (e) { /* not saved */ }
    setTheme(next);
}

setTheme(currentTheme());

// Reports are always printed on white paper
let themeBeforePrint = null;
window.addEventListener('beforeprint', () => {
    themeBeforePrint = currentTheme();
    setTheme('light');
});
window.addEventListener('afterprint', () => {
    if (themeBeforePrint) setTheme(themeBeforePrint);
    themeBeforePrint = null;
});
