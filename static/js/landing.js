/* Landing page behaviour: sticky nav state, mobile menu, the two small demos, phone action bar.
   Scroll reveals and count-up numbers are handled by main.js ([data-reveal], [data-count-up]). */
(function () {
    'use strict';
    var $ = function (s, r) { return (r || document).querySelector(s); };
    var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };

    /* Nav shadow once scrolled */
    var nav = $('#lpNav');
    if (nav) {
        var onScroll = function () { nav.classList.toggle('is-scrolled', window.scrollY > 8); };
        onScroll();
        window.addEventListener('scroll', onScroll, { passive: true });
    }

    /* Mobile menu */
    var drawer = $('#lpDrawer'), openBtn = $('#lpOpen'), closeBtn = $('#lpClose');
    function setDrawer(open) {
        if (!drawer) { return; }
        drawer.classList.toggle('is-open', open);
        document.body.style.overflow = open ? 'hidden' : '';
        if (openBtn) { openBtn.setAttribute('aria-expanded', open ? 'true' : 'false'); }
    }
    if (openBtn) { openBtn.addEventListener('click', function () { setDrawer(true); }); }
    if (closeBtn) { closeBtn.addEventListener('click', function () { setDrawer(false); }); }
    $$('.lp-drawer__link').forEach(function (a) { a.addEventListener('click', function () { setDrawer(false); }); });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape') { setDrawer(false); } });

    /* Back to top */
    var top = $('#lpTop');
    if (top) { top.addEventListener('click', function (e) { e.preventDefault(); window.scrollTo({ top: 0, behavior: 'smooth' }); }); }

    /* Demo 1: pick a listing, see the match, apply */
    var demo = $('#lpDemo');
    if (demo) {
        var offers = $$('.lp-offer', demo), steps = $$('#lpSteps li');
        var score = $('#lpScore'), meter = $('#lpMeter'), tags = $('#lpTags');
        var action = $('#lpAction'), text = $('#lpActionText'), apply = $('#lpApply');
        var picked = null, done = false;
        var registerUrl = document.querySelector('.lp-nav__cta') ? document.querySelector('.lp-nav__cta').getAttribute('href') : '#';
        var clockIcon = text.innerHTML;

        function paintSteps() {
            var stage = done ? 2 : (picked ? 1 : 0);
            steps.forEach(function (li, i) {
                li.classList.toggle('is-done', stage > i);
                li.classList.toggle('is-dim', stage > 0 && stage <= i);
                var n = li.querySelector('.lp-steps__n');
                if (n) { n.textContent = stage > i ? '✓' : String(i + 1); }
            });
        }
        offers.forEach(function (o) {
            o.addEventListener('click', function () {
                picked = o; done = false;
                offers.forEach(function (x) { x.setAttribute('aria-checked', x === o ? 'true' : 'false'); });
                var hits = o.dataset.hits.split(','), all = o.dataset.all.split(',');
                score.textContent = o.dataset.score + '% match';
                meter.style.width = o.dataset.score + '%';
                tags.innerHTML = '';
                all.forEach(function (t) {
                    var s = document.createElement('span');
                    s.className = 'lp-tag' + (hits.indexOf(t) > -1 ? ' is-hit' : '');
                    s.textContent = (hits.indexOf(t) > -1 ? '✓ ' : '') + t;
                    tags.appendChild(s);
                });
                action.classList.remove('is-done');
                text.textContent = o.dataset.name + ' · ready to apply';
                apply.hidden = false; apply.disabled = false;
                paintSteps();
            });
        });
        apply.addEventListener('click', function () {
            if (!picked) { return; }
            done = true;
            action.classList.add('is-done');
            apply.hidden = true;
            text.innerHTML = '';
            text.appendChild(document.createTextNode('Application for ' + picked.dataset.name + ' is ready. '));
            var a = document.createElement('a');
            a.className = 'lp-link'; a.href = registerUrl; a.textContent = 'Create an account to send it';
            text.appendChild(a);
            paintSteps();
        });
        void clockIcon;
    }

    /* Demo 2: weekly task status */
    var opts = $('#lpCheckOpts'), msg = $('#lpCheckMsg');
    if (opts && msg) {
        var replies = {
            track: 'Saved as <b>on track</b>. Your supervisor sees it when they review the week.',
            help: 'Saved as <b>need help</b>. Your supervisor is asked to reach out before the next meeting.',
            late: 'Saved as <b>running late</b>. You can also request an extension from the portal.'
        };
        $$('button', opts).forEach(function (b) {
            b.addEventListener('click', function () {
                $$('button', opts).forEach(function (x) { x.setAttribute('aria-checked', x === b ? 'true' : 'false'); });
                opts.classList.add('has-pick');
                msg.innerHTML = '<span>' + replies[b.dataset.k] + '</span>';
            });
        });
    }

    /* App window: bars grow when it scrolls into view */
    var app = $('#lpApp');
    if (app && 'IntersectionObserver' in window) {
        var io = new IntersectionObserver(function (entries) {
            entries.forEach(function (e) { if (e.isIntersecting) { app.classList.add('is-in'); io.disconnect(); } });
        }, { threshold: 0.3 });
        io.observe(app);
    } else if (app) { app.classList.add('is-in'); }

    /* Phone action bar: shows once the hero has scrolled away */
    var bar = $('#lpPhoneBar'), hero = $('#lpHero');
    if (bar && hero && 'IntersectionObserver' in window) {
        var link = bar.querySelector('a');
        new IntersectionObserver(function (entries) {
            var show = !entries[0].isIntersecting;
            bar.classList.toggle('is-show', show);
            bar.setAttribute('aria-hidden', show ? 'false' : 'true');
            if (link) { link.tabIndex = show ? 0 : -1; }
        }, { threshold: 0 }).observe(hero);
    }
})();
