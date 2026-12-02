// UIMS shared scripts (DESIGN.md §11.8): toasts, count-up, rail, confirm dialog,
// double-submit guard and AI draft/summary buttons. Vanilla JS, no libraries.
(function () {
    'use strict';

    var reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    function getCookie(name) {
        var match = document.cookie.match(new RegExp('(?:^|; )' + name + '=([^;]*)'));
        return match ? decodeURIComponent(match[1]) : '';
    }

    // Toasts: success/info hide after 5 s; warning/error stay until dismissed.
    function dismissToast(toast) {
        toast.classList.add('is-leaving');
        window.setTimeout(function () { toast.remove(); }, 260);
    }
    document.querySelectorAll('.uims-toast').forEach(function (toast) {
        var close = toast.querySelector('.uims-toast__close');
        if (close) { close.addEventListener('click', function () { dismissToast(toast); }); }
        if (toast.dataset.autohide === 'true') {
            window.setTimeout(function () { dismissToast(toast); }, 5000);
        }
    });

    // KPI count-up, 800 ms ease-out cubic. The server already renders the real number; the animation only
    // runs in a visible tab, never starts from a wrong value, and a timer always restores the exact figure
    // (FB-004 R1: throttled animation frames used to leave "0" or a partial number on screen).
    document.querySelectorAll('[data-count-up]').forEach(function (el) {
        var target = parseInt(el.dataset.countUp, 10);
        var finalText = isNaN(target) ? el.textContent : target.toLocaleString();
        if (isNaN(target) || reduceMotion || target < 2 || document.visibilityState !== 'visible') { return; }
        var done = false;
        var start = null;
        function finish() { done = true; el.textContent = finalText; }
        function frame(ts) {
            if (done) { return; }
            if (start === null) { start = ts; }
            var p = Math.min((ts - start) / 800, 1);
            el.textContent = Math.round(target * (1 - Math.pow(1 - p, 3))).toLocaleString();
            if (p < 1) { window.requestAnimationFrame(frame); } else { finish(); }
        }
        window.requestAnimationFrame(function (ts) { if (!done) { el.textContent = '0'; frame(ts); } });
        window.setTimeout(finish, 1000);
    });

    // Scroll reveal for [data-reveal] blocks below the fold (public pages). Above-the-fold content never hides.
    var revealTargets = document.querySelectorAll('[data-reveal]');
    if (revealTargets.length && 'IntersectionObserver' in window && !reduceMotion) {
        var observer = new IntersectionObserver(function (entries) {
            entries.forEach(function (entry) {
                if (entry.isIntersecting) {
                    entry.target.classList.remove('is-pending');
                    observer.unobserve(entry.target);
                }
            });
        }, { rootMargin: '0px 0px -40px 0px' });
        revealTargets.forEach(function (el) {
            if (el.getBoundingClientRect().top > window.innerHeight) {
                el.classList.add('is-pending');
                observer.observe(el);
            }
        });
    }

    // Journey Rail: animate once on first paint.
    document.querySelectorAll('.uims-rail--full').forEach(function (rail) {
        if (!reduceMotion) { rail.classList.add('is-animated'); }
    });

    // Confirm dialog for destructive/irreversible actions: <button data-confirm="...">.
    var modalEl = document.getElementById('uimsConfirm');
    var pendingForm = null;
    var pendingSubmitter = null;
    document.addEventListener('click', function (event) {
        var trigger = event.target.closest('[data-confirm]');
        if (!trigger || !modalEl || !window.bootstrap) { return; }
        var form = trigger.form || trigger.closest('form');
        if (!form || trigger.dataset.confirmed === 'yes') { return; }
        if (typeof form.reportValidity === 'function' && !form.reportValidity()) { return; }
        event.preventDefault();
        pendingForm = form;
        pendingSubmitter = trigger;
        modalEl.querySelector('[data-confirm-text]').textContent = trigger.dataset.confirm;
        var ok = modalEl.querySelector('[data-confirm-ok]');
        ok.textContent = trigger.dataset.confirmLabel || trigger.textContent.trim() || 'Confirm';
        ok.className = 'btn ' + (trigger.classList.contains('btn-danger') || trigger.classList.contains('btn-outline-danger')
            ? 'btn-danger' : 'btn-primary');
        window.bootstrap.Modal.getOrCreateInstance(modalEl).show();
    });
    if (modalEl) {
        modalEl.querySelector('[data-confirm-ok]').addEventListener('click', function () {
            if (!pendingForm) { return; }
            pendingSubmitter.dataset.confirmed = 'yes';
            window.bootstrap.Modal.getOrCreateInstance(modalEl).hide();
            if (typeof pendingForm.requestSubmit === 'function') {
                pendingForm.requestSubmit(pendingSubmitter);
            } else {
                pendingSubmitter.click();
            }
        });
    }

    // Double-submit guard: disable the submit button once the form is sent.
    document.addEventListener('submit', function (event) {
        var form = event.target;
        if (form.method && form.method.toLowerCase() === 'get') { return; }
        var btn = event.submitter;
        if (btn) {
            if (btn.name) {
                var hidden = document.createElement('input');
                hidden.type = 'hidden'; hidden.name = btn.name; hidden.value = btn.value;
                form.appendChild(hidden);
            }
            window.setTimeout(function () { btn.disabled = true; btn.classList.add('is-busy'); }, 0);
        }
    });

    // AI draft buttons: <button data-ai-draft="url" data-ai-target="#id" data-ai-flag="#flagId" data-ai-source="#form">.
    function postJSON(url, payload) {
        return fetch(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCookie('csrftoken') },
            body: JSON.stringify(payload || {}),
            credentials: 'same-origin'
        }).then(function (resp) {
            return resp.json().then(function (data) { return { status: resp.status, data: data }; });
        });
    }

    function collectForm(selector) {
        var payload = {};
        var form = selector ? document.querySelector(selector) : null;
        if (!form) { return payload; }
        new FormData(form).forEach(function (value, key) {
            if (typeof value === 'string' && key !== 'csrfmiddlewaretoken') { payload[key] = value; }
        });
        return payload;
    }

    document.querySelectorAll('[data-ai-draft]').forEach(function (btn) {
        btn.addEventListener('click', function () {
            var status = document.querySelector(btn.dataset.aiStatus || '#ai-status');
            btn.disabled = true;
            btn.classList.add('is-busy');
            if (status) { status.textContent = 'Drafting…'; }
            postJSON(btn.dataset.aiDraft, collectForm(btn.dataset.aiSource)).then(function (res) {
                if (!res.data.ok) { throw new Error(res.data.error || 'AI suggestion unavailable.'); }
                var fields = res.data.data;
                Object.keys(fields).forEach(function (name) {
                    var target = document.querySelector('[name="' + name + '"]');
                    if (target) { target.value = fields[name]; target.dispatchEvent(new Event('input')); }
                });
                var flag = btn.dataset.aiFlag ? document.querySelector(btn.dataset.aiFlag) : null;
                if (flag) { flag.value = 'true'; }
                if (status) { status.textContent = 'AI draft added. Check and edit it before saving.'; }
            }).catch(function (err) {
                if (status) { status.textContent = err.message || 'AI suggestion unavailable.'; }
            }).finally(function () {
                btn.disabled = false;
                btn.classList.remove('is-busy');
            });
        });
    });

    // AI summary panels: <div data-ai-summary="url"> with a [data-ai-run] button inside.
    document.querySelectorAll('[data-ai-summary]').forEach(function (panel) {
        var run = panel.querySelector('[data-ai-run]');
        var body = panel.querySelector('[data-ai-body]');
        if (!run || !body) { return; }
        run.addEventListener('click', function () {
            run.disabled = true;
            body.innerHTML = '';
            ['90%', '75%', '60%'].forEach(function (w) {
                var line = document.createElement('div');
                line.className = 'uims-skeleton';
                line.style.width = w;
                body.appendChild(line);
            });
            postJSON(panel.dataset.aiSummary, collectForm(panel.dataset.aiSource)).then(function (res) {
                body.innerHTML = '';
                if (!res.data.ok) { throw new Error(res.data.error || 'AI summary unavailable.'); }
                res.data.data.summary.split('\n').forEach(function (line) {
                    if (!line.trim()) { return; }
                    var p = document.createElement('p');
                    p.textContent = line;
                    body.appendChild(p);
                });
                panel.hidden = false;
            }).catch(function (err) {
                body.innerHTML = '';
                var p = document.createElement('p');
                p.className = 'text-danger-uims mb-0';
                p.textContent = err.message || 'AI summary unavailable.';
                body.appendChild(p);
            }).finally(function () { run.disabled = false; });
        });
    });

    // Live grade preview (BR6) and weight total (BR5): <input data-grade-input> / [data-weight-input].
    var bands = [[90, 'Excellent', 'success'], [80, 'Good', 'success'], [70, 'Satisfactory', 'attention'],
        [60, 'Need Improvement', 'attention'], [0, 'Poor', 'negative']];
    document.querySelectorAll('[data-grade-input]').forEach(function (input) {
        var out = document.querySelector(input.dataset.gradeInput);
        function update() {
            var v = parseFloat(input.value);
            if (!out) { return; }
            out.hidden = isNaN(v);
            if (isNaN(v)) { return; }
            if (v < 0 || v > 100) { out.textContent = 'Out of range'; out.className = 'uims-pill uims-pill--negative'; return; }
            for (var i = 0; i < bands.length; i++) {
                if (v >= bands[i][0]) { out.textContent = bands[i][1]; out.className = 'uims-pill uims-pill--' + bands[i][2]; return; }
            }
        }
        input.addEventListener('input', update);
        update();
    });
    var weightInputs = document.querySelectorAll('[data-weight-input]');
    if (weightInputs.length) {
        var totalEl = document.querySelector('[data-weight-total]');
        var barEl = document.querySelector('[data-weight-bar]');
        var updateWeights = function () {
            var total = 0;
            weightInputs.forEach(function (i) { total += parseFloat(i.value) || 0; });
            if (totalEl) { totalEl.textContent = total.toFixed(2).replace(/\.00$/, '') + ' / 100'; }
            if (barEl) {
                barEl.style.width = Math.min(total, 100) + '%';
                barEl.parentElement.classList.toggle('uims-progress--danger', Math.abs(total - 100) > 0.001);
            }
        };
        weightInputs.forEach(function (i) { i.addEventListener('input', updateWeights); });
        updateWeights();
    }
})();
