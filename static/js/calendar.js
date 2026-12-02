// UIMS calendar (DESIGN.md §3.7): month + list views from the JSON feed. Vanilla JS, no library.
(function () {
    'use strict';
    var root = document.getElementById('calendar');
    if (!root) { return; }
    var body = root.querySelector('[data-cal-body]');
    var title = root.querySelector('[data-cal-title]');
    var feed = root.dataset.feed;
    var view = window.matchMedia('(max-width: 767.98px)').matches ? 'list' : 'month';
    var cursor = new Date();
    cursor.setDate(1);
    var DOW = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

    function pad(n) { return (n < 10 ? '0' : '') + n; }
    function iso(d) { return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()); }
    function gridStart(month) {
        var d = new Date(month.getFullYear(), month.getMonth(), 1);
        var shift = (d.getDay() + 6) % 7;
        d.setDate(d.getDate() - shift);
        return d;
    }
    function el(tag, cls, text) {
        var node = document.createElement(tag);
        if (cls) { node.className = cls; }
        if (text !== undefined) { node.textContent = text; }
        return node;
    }
    function eventLink(ev) {
        var a = el(ev.url ? 'a' : 'span', 'uims-cal__event' + (ev.type === 'DEADLINE' ? ' uims-cal__event--deadline' : ''));
        if (ev.url) { a.href = ev.url; }
        var t = new Date(ev.start);
        a.textContent = pad(t.getHours()) + ':' + pad(t.getMinutes()) + ' ' + ev.title;
        a.title = ev.title + (ev.status ? ' (' + ev.status + ')' : '');
        return a;
    }

    function render(events) {
        body.innerHTML = '';
        title.textContent = cursor.toLocaleDateString(undefined, { month: 'long', year: 'numeric' });
        root.querySelectorAll('[data-view]').forEach(function (b) {
            b.classList.toggle('active', b.dataset.view === view);
            b.setAttribute('aria-pressed', b.dataset.view === view ? 'true' : 'false');
        });
        var byDay = {};
        events.forEach(function (ev) {
            var key = iso(new Date(ev.start));
            (byDay[key] = byDay[key] || []).push(ev);
        });
        if (view === 'list') {
            var month = cursor.getMonth();
            var list = el('ul', 'uims-list');
            Object.keys(byDay).sort().forEach(function (key) {
                var day = new Date(key + 'T00:00:00');
                if (day.getMonth() !== month) { return; }
                var li = el('li', 'd-block');
                li.appendChild(el('div', 'small fw-semibold mb-1', day.toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'short' })));
                byDay[key].forEach(function (ev) { li.appendChild(eventLink(ev)); });
                list.appendChild(li);
            });
            if (!list.children.length) {
                list.appendChild(el('li', 'text-muted small', 'No meetings or deadlines this month.'));
            }
            body.appendChild(list);
            return;
        }
        var grid = el('div', 'uims-cal');
        grid.setAttribute('role', 'grid');
        DOW.forEach(function (d) { grid.appendChild(el('div', 'uims-cal__dow', d)); });
        var day = gridStart(cursor);
        var today = iso(new Date());
        for (var i = 0; i < 42; i++) {
            var key = iso(day);
            var cell = el('div', 'uims-cal__day' + (day.getMonth() !== cursor.getMonth() ? ' is-other' : '') + (key === today ? ' is-today' : ''));
            cell.setAttribute('role', 'gridcell');
            cell.appendChild(el('div', 'uims-cal__num', String(day.getDate())));
            (byDay[key] || []).forEach(function (ev) { cell.appendChild(eventLink(ev)); });
            grid.appendChild(cell);
            day.setDate(day.getDate() + 1);
        }
        body.appendChild(grid);
    }

    function load() {
        body.innerHTML = '<div class="uims-skeleton" style="height:28px"></div><div class="uims-skeleton" style="height:320px"></div>';
        var start = gridStart(cursor);
        var end = new Date(start);
        end.setDate(end.getDate() + 42);
        fetch(feed + '?start=' + iso(start) + '&end=' + iso(end), { credentials: 'same-origin' })
            .then(function (r) { return r.json(); })
            .then(function (res) { render(res.ok ? res.data : []); })
            .catch(function () {
                body.innerHTML = '';
                body.appendChild(el('p', 'text-danger-uims small', 'The calendar could not be loaded. Please refresh the page.'));
            });
    }

    root.addEventListener('click', function (e) {
        var nav = e.target.closest('[data-cal]');
        var v = e.target.closest('[data-view]');
        if (nav) {
            if (nav.dataset.cal === 'prev') { cursor.setMonth(cursor.getMonth() - 1); }
            if (nav.dataset.cal === 'next') { cursor.setMonth(cursor.getMonth() + 1); }
            if (nav.dataset.cal === 'today') { cursor = new Date(); cursor.setDate(1); }
            load();
        } else if (v) {
            view = v.dataset.view;
            load();
        }
    });
    load();
})();
