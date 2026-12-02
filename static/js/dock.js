/* Top dock menu: touch and keyboard support on top of the CSS hover behaviour.
   - Click or tap on the thin strip toggles the menu (devices without hover).
   - Escape or a click outside closes it. */
(function () {
    'use strict';
    var dock = document.querySelector('.uims-sidebar');
    if (!dock) { return; }

    function close() { dock.classList.remove('is-open'); }

    // A click that lands on the dock element itself (not on a link inside it) is a click on the strip.
    dock.addEventListener('click', function (e) {
        if (e.target === dock) { dock.classList.toggle('is-open'); }
    });
    document.addEventListener('click', function (e) {
        if (!dock.contains(e.target)) { close(); }
    });
    document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape') {
            close();
            if (dock.contains(document.activeElement)) { document.activeElement.blur(); }
        }
    });
})();
