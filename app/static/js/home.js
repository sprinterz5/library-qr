// Home page: book search and the "Open until…" line.
document.addEventListener('DOMContentLoaded', () => {
    const form = document.getElementById('bookSearch');
    const input = document.getElementById('bookQuery');
    const status = document.getElementById('bookStatus');
    const list = document.getElementById('bookResults');
    const more = document.getElementById('bookMore');
    const clear = document.getElementById('bookClear');
    let current = { q: '', page: 1, id: 0 };

    function el(tag, className, text) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text) node.textContent = text;
        return node;
    }

    function bookRow(book) {
        const row = el('li', 'book-row');
        const main = el('div', 'book-main');
        const title = el('a', 'book-title', book.title || 'Untitled');
        title.href = book.url;
        title.target = '_blank';
        title.rel = 'noopener';
        main.append(title, el('p', 'book-meta', [book.author, book.year].filter(Boolean).join(', ')));
        if (book.classification_number) main.append(el('p', 'book-shelf', 'Shelf number: ' + book.classification_number));
        const n = book.available_count;
        const badge = n > 0 ? el('span', 'book-badge yes', n === 1 ? '1 copy available' : n + ' copies available')
            : n === 0 ? el('span', 'book-badge no', 'All copies on loan')
            : el('span', 'book-badge', 'Ask at the desk');
        row.append(main, badge);
        return row;
    }

    async function load(q, page) {
        const id = ++current.id;
        current.q = q;
        current.page = page;
        more.hidden = true;
        clear.hidden = false;
        if (page === 1) list.replaceChildren();
        status.textContent = 'Searching…';
        try {
            const res = await fetch('/api/catalog/search?' + new URLSearchParams({ q, page }));
            const data = await res.json();
            if (id !== current.id) return; // a newer search is already running
            if (!data.ok) throw new Error(data.error);
            list.append(...data.books.map(bookRow));
            current.q = data.used;
            more.hidden = !data.more;
            if (!list.children.length) {
                status.textContent = `Nothing found for “${q}”. Try fewer words, the author’s surname or an English title.`;
            } else if (data.used !== q && page === 1) {
                status.textContent = `Nothing found for “${q}”. Showing books for “${data.used}”.`;
            } else {
                status.textContent = `Books for “${data.used}”`;
                if (data.also) {
                    const also = el('button', 'book-also', `Search “${data.also}” too`);
                    also.type = 'button';
                    also.addEventListener('click', () => { input.value = data.also; load(data.also, 1); });
                    status.append(' ', also);
                }
            }
        } catch (e) {
            if (id !== current.id) return;
            status.textContent = e instanceof TypeError || e instanceof SyntaxError || !e.message
                ? 'The search did not work. Check your connection and try again.' : e.message;
        }
    }

    form.addEventListener('submit', (e) => {
        e.preventDefault();
        const q = input.value.trim();
        if (q.length < 2) {
            status.textContent = 'Type at least 2 letters.';
            input.focus();
            return;
        }
        input.blur(); // hides the phone keyboard so the results are visible
        load(q, 1);
    });
    more.addEventListener('click', () => load(current.q, current.page + 1));
    clear.addEventListener('click', () => {
        current.id++;
        input.value = '';
        status.textContent = '';
        list.replaceChildren();
        more.hidden = clear.hidden = true;
        input.focus();
    });

    // "Search" in the phone menu leads to /#search from any page.
    const openSearch = () => {
        if (location.hash !== '#search') return;
        window.scrollTo(0, 0);
        input.focus({ preventScroll: true });
    };
    window.addEventListener('popstate', openSearch);
    document.querySelectorAll('a[href="/#search"]').forEach(a => a.addEventListener('click', () => setTimeout(openSearch)));
    openSearch();

    // Refresh the opening status when it changes, or when the tab is shown again.
    const hours = document.getElementById('openStatus');
    let timer;
    const plan = (seconds) => { clearTimeout(timer); timer = setTimeout(refresh, Math.min(seconds, 86400) * 1000); };
    async function refresh() {
        try {
            const s = await (await fetch('/api/hours')).json();
            hours.classList.toggle('is-open', s.open);
            hours.querySelector('span').textContent = s.text;
            plan(s.changes_in);
        } catch (e) {
            plan(300);
        }
    }
    plan(Number(hours.dataset.changesIn));
    document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
});
