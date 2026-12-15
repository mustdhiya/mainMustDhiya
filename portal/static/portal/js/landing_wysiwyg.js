/**
 * PT Mustdhiya Teknologi Indonesia (MDT)
 * True Inline WYSIWYG Editor for Public Landing Page (/) — Admin Only
 */
(function () {
  'use strict';

  const bootEl = document.getElementById('landing-wysiwyg-bootstrap');
  if (!bootEl) return;

  let boot = {};
  try {
    boot = JSON.parse(bootEl.textContent || '{}');
  } catch (e) {
    return;
  }

  const state = {
    blocks: Object.assign({}, boot.blocks || {}),
    hiddenSections: Array.isArray(boot.hiddenSections) ? boot.hiddenSections.slice() : [],
    active: false,
    previewMode: false,
    saveUrl: boot.saveUrl || '/api/v1/landing/wysiwyg/save/',
    resetConfirmArmed: false,
  };

  const undoStack = [];
  const redoStack = [];
  let toastTimer = null;
  let resetTimer = null;

  function getCookie(name) {
    const cookies = document.cookie ? document.cookie.split(';') : [];
    for (const raw of cookies) {
      const c = raw.trim();
      if (c.startsWith(name + '=')) return decodeURIComponent(c.slice(name.length + 1));
    }
    return '';
  }

  function showLpToast(msg) {
    const wrap = document.getElementById('lpWysiwygToast');
    const txt = document.getElementById('lpWysiwygToastText');
    if (!wrap || !txt) return;
    txt.textContent = msg;
    wrap.classList.remove('translate-y-6', 'opacity-0');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      wrap.classList.add('translate-y-6', 'opacity-0');
    }, 3000);
  }

  function snapshotState() {
    return JSON.stringify({
      blocks: state.blocks,
      hiddenSections: state.hiddenSections,
    });
  }

  function pushUndo() {
    const snap = snapshotState();
    if (undoStack[undoStack.length - 1] !== snap) {
      undoStack.push(snap);
      if (undoStack.length > 20) undoStack.shift();
    }
    redoStack.length = 0;
    syncHistoryButtons();
  }

  function applySnapshot(snapStr) {
    try {
      const parsed = JSON.parse(snapStr);
      state.blocks = Object.assign({}, parsed.blocks || {});
      state.hiddenSections = Array.isArray(parsed.hiddenSections) ? parsed.hiddenSections.slice() : [];
      document.querySelectorAll('[data-lp-key]').forEach((el) => {
        const key = el.dataset.lpKey;
        if (key && Object.prototype.hasOwnProperty.call(state.blocks, key)) {
          el.textContent = state.blocks[key];
        } else if (el.dataset.lpDefaultText) {
          el.textContent = el.dataset.lpDefaultText;
        }
      });
      syncSectionVisibility();
      syncSectionCheckboxes();
    } catch (e) {
      // ignore malformed snapshot
    }
  }

  function syncHistoryButtons() {
    const u = document.getElementById('btnLpUndo');
    const r = document.getElementById('btnLpRedo');
    if (u) u.disabled = undoStack.length === 0;
    if (r) r.disabled = redoStack.length === 0;
  }

  function syncSectionCheckboxes() {
    document.querySelectorAll('.lp-sec-toggle').forEach((chk) => {
      const sec = chk.dataset.secToggle;
      chk.checked = !state.hiddenSections.includes(sec);
    });
  }

  function syncSectionVisibility() {
    const isEditing = state.active && !state.previewMode;
    document.querySelectorAll('[data-lp-section]').forEach((secEl) => {
      const key = secEl.dataset.lpSection;
      const isHidden = state.hiddenSections.includes(key);
      if (isEditing) {
        secEl.classList.remove('hidden');
        secEl.classList.toggle('lp-section-hidden-preview', isHidden);
      } else {
        secEl.classList.remove('lp-section-hidden-preview');
        secEl.classList.toggle('hidden', isHidden);
      }
    });
  }

  function setEditableFields(enabled) {
    document.querySelectorAll('[data-lp-key]').forEach((el) => {
      if (!el.dataset.lpDefaultText) {
        el.dataset.lpDefaultText = (el.innerText || '').trim();
      }
      if (enabled) {
        el.setAttribute('contenteditable', 'true');
        el.setAttribute('spellcheck', 'false');
      } else {
        el.removeAttribute('contenteditable');
        el.removeAttribute('spellcheck');
      }
    });
  }

  function syncToolbarUI() {
    const bar = document.getElementById('lpWysiwygBar');
    const trigger = document.getElementById('lpWysiwygTrigger');
    const btnPrev = document.getElementById('btnLpPreview');
    const isEditing = state.active && !state.previewMode;

    document.body.classList.toggle('lp-wysiwyg-active', isEditing);
    if (bar) {
      bar.classList.toggle('hidden', !state.active);
      bar.classList.toggle('flex', state.active);
    }
    if (trigger) {
      trigger.classList.toggle('hidden', state.active);
    }
    if (btnPrev) {
      btnPrev.classList.toggle('!bg-charcoal', state.previewMode);
      btnPrev.classList.toggle('!text-sand-50', state.previewMode);
      const span = btnPrev.querySelector('span');
      if (span) span.textContent = state.previewMode ? 'Kembali Edit' : 'Preview';
    }
    setEditableFields(isEditing);
    syncSectionVisibility();
    syncSectionCheckboxes();
    syncHistoryButtons();
  }

  window.openLandingWysiwyg = function () {
    state.active = true;
    state.previewMode = false;
    syncToolbarUI();
    showLpToast('Mode WYSIWYG aktif: klik teks mana saja untuk mengedit langsung.');
  };

  window.closeLandingWysiwyg = function () {
    state.active = false;
    state.previewMode = false;
    syncToolbarUI();
  };

  window.toggleLandingPreviewMode = function () {
    if (!state.active) return;
    state.previewMode = !state.previewMode;
    syncToolbarUI();
    showLpToast(
      state.previewMode
        ? 'Preview Bersih aktif: melihat tampilan persis seperti pengunjung.'
        : 'Kembali ke mode edit WYSIWYG.'
    );
  };

  window.lpWysiwygUndo = function () {
    if (!undoStack.length) return;
    redoStack.push(snapshotState());
    const prev = undoStack.pop();
    applySnapshot(prev);
    syncHistoryButtons();
  };

  window.lpWysiwygRedo = function () {
    if (!redoStack.length) return;
    undoStack.push(snapshotState());
    const next = redoStack.pop();
    applySnapshot(next);
    syncHistoryButtons();
  };

  window.saveLandingWysiwyg = async function () {
    const btn = document.getElementById('btnLpSave');
    if (btn) btn.disabled = true;
    try {
      const res = await fetch(state.saveUrl, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': getCookie('csrftoken'),
        },
        body: JSON.stringify({
          blocks: state.blocks,
          hidden_sections: state.hiddenSections,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok && data.ok) {
        showLpToast('Perubahan Landing Page tersimpan permanen.');
      } else {
        showLpToast(data.error || 'Gagal menyimpan perubahan.');
      }
    } catch (e) {
      showLpToast('Koneksi terganggu saat menyimpan.');
    } finally {
      if (btn) btn.disabled = false;
    }
  };

  window.resetLandingWysiwyg = async function () {
    const btn = document.getElementById('btnLpReset');
    if (!state.resetConfirmArmed) {
      state.resetConfirmArmed = true;
      if (btn) btn.textContent = 'Klik Lagi Reset';
      clearTimeout(resetTimer);
      resetTimer = setTimeout(() => {
        state.resetConfirmArmed = false;
        if (btn) btn.textContent = 'Reset';
      }, 3000);
      return;
    }
    state.resetConfirmArmed = false;
    if (btn) btn.textContent = 'Reset';
    try {
      const res = await fetch(state.saveUrl, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': getCookie('csrftoken'),
        },
        body: JSON.stringify({ action: 'reset' }),
      });
      if (res.ok) {
        window.location.reload();
      } else {
        showLpToast('Gagal mereset tampilan.');
      }
    } catch (e) {
      showLpToast('Koneksi terganggu saat mereset.');
    }
  };

  document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('[data-lp-key]').forEach((el) => {
      el.dataset.lpDefaultText = (el.innerText || '').trim();
    });

    document.addEventListener('focusin', (e) => {
      if (!state.active || state.previewMode) return;
      const ed = e.target.closest('[data-lp-key]');
      if (!ed) return;
      if (!ed.dataset.lpUndoCaptured) {
        pushUndo();
        ed.dataset.lpUndoCaptured = '1';
      }
    });

    document.addEventListener('focusout', (e) => {
      const ed = e.target.closest('[data-lp-key]');
      if (ed) delete ed.dataset.lpUndoCaptured;
    });

    document.addEventListener('input', (e) => {
      if (!state.active || state.previewMode) return;
      const ed = e.target.closest('[data-lp-key]');
      if (!ed) return;
      const key = ed.dataset.lpKey;
      if (!key) return;
      state.blocks[key] = (ed.innerText || '').replace(/\s+/g, ' ').trim();
    });

    document.addEventListener('click', (e) => {
      if (!state.active || state.previewMode) return;
      const ed = e.target.closest('[data-lp-key]');
      if (ed && ed.closest('button, a')) {
        e.preventDefault();
        e.stopPropagation();
      }
    }, true);

    document.addEventListener('paste', (e) => {
      if (!state.active || state.previewMode) return;
      const ed = e.target.closest('[data-lp-key]');
      if (!ed) return;
      e.preventDefault();
      const plain = ((e.clipboardData || window.clipboardData).getData('text/plain') || '').replace(/\r?\n+/g, ' ');
      document.execCommand('insertText', false, plain);
    });

    document.querySelectorAll('.lp-sec-toggle').forEach((chk) => {
      chk.addEventListener('change', () => {
        pushUndo();
        const sec = chk.dataset.secToggle;
        if (!sec) return;
        if (chk.checked) {
          state.hiddenSections = state.hiddenSections.filter((s) => s !== sec);
        } else if (!state.hiddenSections.includes(sec)) {
          state.hiddenSections.push(sec);
        }
        syncSectionVisibility();
      });
    });

    document.addEventListener('keydown', (e) => {
      if (!state.active || state.previewMode || !(e.ctrlKey || e.metaKey)) return;
      const active = document.activeElement;
      if (active && active.isContentEditable) return;
      if (e.key.toLowerCase() === 'z' && !e.shiftKey) {
        e.preventDefault();
        window.lpWysiwygUndo();
      } else if (e.key.toLowerCase() === 'y' || (e.key.toLowerCase() === 'z' && e.shiftKey)) {
        e.preventDefault();
        window.lpWysiwygRedo();
      }
    });
  });
})();
