// Bottom menu on phones: the "More" sheet, and which item is highlighted on the home page.
(() => {
    const button = document.getElementById('mnavMore');
    const sheet = document.getElementById('mnavSheet');
    const backdrop = document.getElementById('mnavBackdrop');

    function toggle(open) {
        sheet.hidden = backdrop.hidden = !open;
        button.setAttribute('aria-expanded', String(open));
        if (open) sheet.querySelector('a').focus({ preventScroll: true });
    }
    button.addEventListener('click', () => toggle(sheet.hidden));
    backdrop.addEventListener('click', () => toggle(false));
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && !sheet.hidden) { toggle(false); button.focus(); }
    });
    sheet.addEventListener('click', (e) => { if (e.target.closest('a')) toggle(false); });

    if (location.pathname !== '/') return;
    // Home keeps its sections on one page: /#borrowing, /#contact…
    const inSheet = new Set([...sheet.querySelectorAll('a')].map(a => a.hash.slice(1)).filter(Boolean));
    function mark() {
        const tab = location.hash.slice(1);
        const name = inSheet.has(tab) ? 'more' : tab === 'search' ? 'search' : 'home';
        document.querySelectorAll('[data-mnav]').forEach(n => n.classList.toggle('active', n.dataset.mnav === name));
    }
    document.querySelector('[data-mnav="home"]').addEventListener('click', (e) => {
        e.preventDefault();
        history.pushState(null, '', '/');
        window.dispatchEvent(new PopStateEvent('popstate'));
        window.scrollTo(0, 0);
    });
    window.addEventListener('popstate', () => {
        mark();
        if (inSheet.has(location.hash.slice(1))) requestAnimationFrame(() => window.scrollTo(0, 0));
    });
    mark();
    // Opened from another page: the browser jumps to the section and hides its title under the header.
    if (inSheet.has(location.hash.slice(1))) {
        window.addEventListener('load', () => setTimeout(() => window.scrollTo({ top: 0, behavior: 'instant' }), 50));
    }
})();
