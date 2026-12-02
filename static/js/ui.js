// UIMS UI components (FB-005): themed dropdowns for every <select>, light/dark theme toggle,
// semester term -> standard dates. Vanilla JS, no library; the native <select> stays in the form.
(function () {
    'use strict';

    // ---------------------------------------------------------------------------------------------
    // Theme toggle (the initial theme is set by a tiny script in <head> to avoid a flash)
    // ---------------------------------------------------------------------------------------------
    var root = document.documentElement;
    function applyTheme(theme) {
        root.setAttribute('data-theme', theme);
        root.setAttribute('data-bs-theme', theme);
        document.querySelectorAll('[data-theme-toggle]').forEach(function (btn) {
            var dark = theme === 'dark';
            btn.setAttribute('aria-pressed', dark ? 'true' : 'false');
            btn.setAttribute('aria-label', dark ? 'Switch to light mode' : 'Switch to dark mode');
            btn.title = dark ? 'Light mode' : 'Dark mode';
        });
    }
    applyTheme(root.getAttribute('data-theme') || 'light');
    document.addEventListener('click', function (e) {
        var btn = e.target.closest('[data-theme-toggle]');
        if (!btn) { return; }
        var next = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
        try { localStorage.setItem('uims-theme', next); } catch (err) { /* private mode */ }
        applyTheme(next);
    });
    if (window.matchMedia) {
        window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', function (e) {
            var saved = null;
            try { saved = localStorage.getItem('uims-theme'); } catch (err) { /* ignore */ }
            if (!saved) { applyTheme(e.matches ? 'dark' : 'light'); }
        });
    }

    // ---------------------------------------------------------------------------------------------
    // Themed select
    // ---------------------------------------------------------------------------------------------
    var openSelect = null;
    var uid = 0;

    function closeOpen(focusButton) {
        if (openSelect) { openSelect.close(focusButton); }
    }

    function UISelect(select) {
        var self = this;
        uid += 1;
        this.select = select;
        this.id = 'uims-select-' + uid;
        this.wrapper = document.createElement('div');
        this.wrapper.className = 'uims-select';
        this.button = document.createElement('button');
        this.button.type = 'button';
        this.button.className = 'uims-select__button ' + select.className.replace('uims-select-native', '');
        this.button.setAttribute('aria-haspopup', 'listbox');
        this.button.setAttribute('aria-expanded', 'false');
        this.button.setAttribute('aria-controls', this.id + '-list');
        this.label = document.createElement('span');
        this.label.className = 'uims-select__value';
        this.button.appendChild(this.label);

        var labelEl = select.id ? document.querySelector('label[for="' + select.id + '"]') : null;
        if (labelEl) {
            if (!labelEl.id) { labelEl.id = select.id + '-label'; }
            this.button.setAttribute('aria-labelledby', labelEl.id + ' ' + this.id + '-value');
            this.label.id = this.id + '-value';
            labelEl.addEventListener('click', function (e) { e.preventDefault(); self.button.focus(); });
        } else if (select.getAttribute('aria-label')) {
            this.button.setAttribute('aria-label', select.getAttribute('aria-label'));
        }

        select.parentNode.insertBefore(this.wrapper, select);
        this.wrapper.appendChild(select);
        this.wrapper.appendChild(this.button);
        select.classList.add('uims-select-native');
        select.tabIndex = -1;
        select.setAttribute('aria-hidden', 'true');
        select.uimsSelect = this;

        this.menu = null;
        this.active = -1;
        this.typed = '';
        this.typedAt = 0;
        this.sync();

        this.button.addEventListener('click', function () { self.isOpen() ? self.close(true) : self.open(); });
        this.button.addEventListener('keydown', function (e) { self.onButtonKey(e); });
        select.addEventListener('change', function () { self.sync(); });
        if (select.form) { select.form.addEventListener('reset', function () { setTimeout(function () { self.sync(); }, 0); }); }
    }

    UISelect.prototype.options = function () {
        return Array.prototype.filter.call(this.select.options, function (o) { return !o.hidden; });
    };

    UISelect.prototype.sync = function () {
        var opt = this.select.options[this.select.selectedIndex];
        this.label.textContent = opt ? opt.textContent : '';
        this.button.disabled = this.select.disabled;
        this.button.classList.toggle('is-invalid', this.select.classList.contains('is-invalid'));
        this.button.classList.toggle('is-placeholder', !!opt && opt.value === '');
    };

    UISelect.prototype.isOpen = function () { return this.menu !== null; };

    UISelect.prototype.open = function () {
        var self = this;
        closeOpen(false);
        var opts = this.options();
        this.menu = document.createElement('div');
        this.menu.className = 'uims-select__menu';
        if (opts.length > 10) {
            this.search = document.createElement('input');
            this.search.type = 'search';
            this.search.className = 'form-control form-control-sm uims-select__search';
            this.search.placeholder = 'Type to filter';
            this.search.setAttribute('aria-label', 'Filter options');
            this.search.addEventListener('input', function () { self.filter(self.search.value); });
            this.search.addEventListener('keydown', function (e) { self.onListKey(e); });
            this.menu.appendChild(this.search);
        } else {
            this.search = null;
        }
        this.list = document.createElement('ul');
        this.list.className = 'uims-select__list';
        this.list.id = this.id + '-list';
        this.list.setAttribute('role', 'listbox');
        this.list.tabIndex = -1;
        this.items = [];
        opts.forEach(function (o, i) {
            var li = document.createElement('li');
            li.className = 'uims-select__option';
            li.id = self.id + '-opt-' + i;
            li.setAttribute('role', 'option');
            li.setAttribute('aria-selected', o.selected ? 'true' : 'false');
            if (o.disabled) { li.setAttribute('aria-disabled', 'true'); }
            li.dataset.value = o.value;
            var text = document.createElement('span');
            text.textContent = o.textContent;
            li.appendChild(text);
            li.insertAdjacentHTML('beforeend', '<svg class="uims-icon uims-select__check" aria-hidden="true"><use href="#i-check-small"></use></svg>');
            li.addEventListener('mousedown', function (e) { e.preventDefault(); });
            li.addEventListener('click', function () { if (!o.disabled) { self.choose(i); } });
            li.addEventListener('mousemove', function () { self.highlight(i, false); });
            self.list.appendChild(li);
            self.items.push({ el: li, option: o, visible: true });
        });
        this.list.addEventListener('keydown', function (e) { self.onListKey(e); });
        this.menu.appendChild(this.list);
        document.body.appendChild(this.menu);
        this.button.setAttribute('aria-expanded', 'true');
        this.wrapper.classList.add('is-open');
        openSelect = this;
        this.position();
        var selected = this.items.findIndex(function (it) { return it.option.selected; });
        this.highlight(selected >= 0 ? selected : 0, true);
        (this.search || this.list).focus({ preventScroll: true });
        this.reposition = function () { self.position(); };
        window.addEventListener('resize', this.reposition);
        window.addEventListener('scroll', this.reposition, true);
    };

    UISelect.prototype.position = function () {
        if (!this.menu) { return; }
        var r = this.button.getBoundingClientRect();
        var below = window.innerHeight - r.bottom;
        var height = Math.min(this.menu.scrollHeight, 320);
        var up = below < height + 12 && r.top > below;
        this.menu.style.minWidth = r.width + 'px';
        this.menu.style.left = Math.max(8, Math.min(r.left, window.innerWidth - this.menu.offsetWidth - 8)) + 'px';
        this.menu.style.top = up ? Math.max(8, r.top - height - 6) + 'px' : (r.bottom + 6) + 'px';
        this.menu.classList.toggle('is-up', up);
    };

    UISelect.prototype.close = function (focusButton) {
        if (!this.menu) { return; }
        window.removeEventListener('resize', this.reposition);
        window.removeEventListener('scroll', this.reposition, true);
        this.menu.remove();
        this.menu = null;
        this.button.setAttribute('aria-expanded', 'false');
        this.button.removeAttribute('aria-activedescendant');
        this.wrapper.classList.remove('is-open');
        if (openSelect === this) { openSelect = null; }
        if (focusButton) { this.button.focus(); }
    };

    UISelect.prototype.visibleIndexes = function () {
        var out = [];
        this.items.forEach(function (it, i) {
            if (it.visible && it.el.getAttribute('aria-disabled') !== 'true') { out.push(i); }
        });
        return out;
    };

    UISelect.prototype.highlight = function (index, scroll) {
        if (!this.items || index < 0 || index >= this.items.length) { return; }
        if (this.active >= 0 && this.items[this.active]) { this.items[this.active].el.classList.remove('is-active'); }
        this.active = index;
        var el = this.items[index].el;
        el.classList.add('is-active');
        this.list.setAttribute('aria-activedescendant', el.id);
        if (scroll) { el.scrollIntoView({ block: 'nearest' }); }
    };

    UISelect.prototype.move = function (step) {
        var vis = this.visibleIndexes();
        if (!vis.length) { return; }
        var pos = vis.indexOf(this.active);
        var next = pos === -1 ? vis[0] : vis[Math.max(0, Math.min(vis.length - 1, pos + step))];
        this.highlight(next, true);
    };

    UISelect.prototype.choose = function (index) {
        var opt = this.items[index].option;
        var changed = this.select.value !== opt.value;
        this.select.value = opt.value;
        this.sync();
        this.close(true);
        if (changed) {
            this.select.dispatchEvent(new Event('input', { bubbles: true }));
            this.select.dispatchEvent(new Event('change', { bubbles: true }));
        }
    };

    UISelect.prototype.filter = function (text) {
        var q = text.trim().toLowerCase();
        this.items.forEach(function (it) {
            it.visible = !q || it.option.textContent.toLowerCase().indexOf(q) !== -1;
            it.el.hidden = !it.visible;
        });
        var vis = this.visibleIndexes();
        if (vis.length) { this.highlight(vis[0], true); }
    };

    UISelect.prototype.typeahead = function (ch) {
        var now = Date.now();
        this.typed = (now - this.typedAt > 700 ? '' : this.typed) + ch.toLowerCase();
        this.typedAt = now;
        var typed = this.typed;
        var match = this.options().findIndex(function (o) { return o.textContent.trim().toLowerCase().indexOf(typed) === 0; });
        return match;
    };

    UISelect.prototype.onButtonKey = function (e) {
        if (['ArrowDown', 'ArrowUp', 'Enter', ' '].indexOf(e.key) !== -1) {
            e.preventDefault();
            this.open();
        } else if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
            var match = this.typeahead(e.key);
            if (match >= 0) {
                var opt = this.options()[match];
                if (this.select.value !== opt.value) {
                    this.select.value = opt.value;
                    this.sync();
                    this.select.dispatchEvent(new Event('change', { bubbles: true }));
                }
            }
        }
    };

    UISelect.prototype.onListKey = function (e) {
        switch (e.key) {
        case 'ArrowDown': e.preventDefault(); this.move(1); break;
        case 'ArrowUp': e.preventDefault(); this.move(-1); break;
        case 'Home': if (!this.search) { e.preventDefault(); this.highlight(this.visibleIndexes()[0], true); } break;
        case 'End': if (!this.search) { e.preventDefault(); var v = this.visibleIndexes(); this.highlight(v[v.length - 1], true); } break;
        case 'PageDown': e.preventDefault(); this.move(8); break;
        case 'PageUp': e.preventDefault(); this.move(-8); break;
        case 'Enter': e.preventDefault(); if (this.active >= 0 && this.items[this.active].visible) { this.choose(this.active); } break;
        case 'Escape': e.preventDefault(); this.close(true); break;
        case 'Tab': this.close(false); break;
        default:
            if (!this.search && e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
                var match = this.typeahead(e.key);
                if (match >= 0) { this.highlight(match, true); }
            }
        }
    };

    document.addEventListener('mousedown', function (e) {
        if (openSelect && !openSelect.menu.contains(e.target) && !openSelect.wrapper.contains(e.target)) { closeOpen(false); }
    });

    function enhance(scope) {
        (scope || document).querySelectorAll('select:not([multiple]):not([data-native]):not(.uims-select-native)').forEach(function (s) {
            if (s.size > 1) { return; }
            new UISelect(s); // eslint-disable-line no-new
        });
    }
    enhance(document);
    window.UIMS = window.UIMS || {};
    window.UIMS.enhanceSelects = enhance;

    // ---------------------------------------------------------------------------------------------
    // Semester form: picking term + year fills the standard dates (Spring Jan-Apr, Summer May-Aug, Fall Sep-Dec)
    // ---------------------------------------------------------------------------------------------
    var termSelect = document.querySelector('[data-term-select]');
    var yearInput = document.querySelector('[data-term-year]');
    var startInput = document.querySelector('[data-term-start]');
    var endInput = document.querySelector('[data-term-end]');
    if (termSelect && yearInput && startInput && endInput) {
        var dates = { SPRING: ['01-01', '04-30'], SUMMER: ['05-01', '08-31'], FALL: ['09-01', '12-31'] };
        var fill = function () {
            var d = dates[termSelect.value];
            var y = parseInt(yearInput.value, 10);
            if (!d || isNaN(y) || y < 2000 || y > 2100) { return; }
            startInput.value = y + '-' + d[0];
            endInput.value = y + '-' + d[1];
        };
        termSelect.addEventListener('change', fill);
        yearInput.addEventListener('change', fill);
    }
})();
