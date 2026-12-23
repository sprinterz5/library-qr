// Tab switching navigation
document.addEventListener('DOMContentLoaded', () => {
    const navLinks = document.querySelectorAll('.header-nav-link');
    const sidebarLinks = document.querySelectorAll('.sidebar-link');
    const sidebar = document.getElementById('sidebar');
    const sections = document.querySelectorAll('.section');
    const subsections = document.querySelectorAll('.subsection');
    const homeSection = document.getElementById('home');
    const mainContent = document.querySelector('.main-content');
    // "Upcoming events" belongs to the Home tab only.
    const eventsSection = document.querySelector('.events-preview');
    const tabIds = new Set([...navLinks].map(link => link.dataset.tab).filter(Boolean));

    // Switch to a specific tab
    function switchTab(tabId) {
        // Update nav links
        navLinks.forEach(link => link.classList.toggle('active', link.dataset.tab === tabId));

        // Handle home vs other sections
        if (tabId === 'home') {
            homeSection.style.display = '';
            mainContent.style.display = 'none';
            if (eventsSection) eventsSection.style.display = 'block';
        } else {
            homeSection.style.display = 'none';
            mainContent.style.display = ''; // CSS decides: sidebar + text side by side, stacked on phones
            if (eventsSection) eventsSection.style.display = 'none';

            // Show/hide sections
            sections.forEach(section => section.classList.toggle('active', section.id === tabId));

            // The side menu, for sections split into parts
            const group = document.getElementById('sidebar-' + tabId);
            sidebar.classList.toggle('visible', Boolean(group));
            document.querySelectorAll('.sidebar-group').forEach(g => { g.style.display = g === group ? 'block' : 'none'; });
            if (group && !document.querySelector(`#${tabId} .subsection.active`)) {
                switchSubsection(group.querySelector('.sidebar-link').getAttribute('href').slice(1));
            }
        }
    }

    // Tabs are in-page (#borrowing…); links without data-tab (Events → /events) navigate normally.
    navLinks.forEach(link => {
        if (!link.dataset.tab) return;
        link.addEventListener('click', (e) => {
            e.preventDefault();
            switchTab(link.dataset.tab);
            history.pushState(null, '', link.dataset.tab === 'home' ? location.pathname : '#' + link.dataset.tab);
        });
    });

    // Switch to a specific subsection within borrowing/referencing/resources
    function switchSubsection(subsectionId) {
        // Find the target element to identify its parent section
        const targetEl = document.getElementById(subsectionId);
        if (!targetEl) return;

        const parentSection = targetEl.closest('.section');
        if (!parentSection) return;

        // Toggle only subsections within this parent section
        const sectionSubsections = parentSection.querySelectorAll('.subsection');
        sectionSubsections.forEach(sub => {
            sub.classList.toggle('active', sub.id === subsectionId);
        });
        // Mark the link in this section's own menu; other sections keep theirs.
        document.querySelectorAll(`#sidebar-${parentSection.id} .sidebar-link`).forEach(link => {
            link.classList.toggle('active', link.getAttribute('href') === '#' + subsectionId);
        });
    }

    // Sidebar link click handlers (switch subsections)
    sidebarLinks.forEach(link => {
        link.addEventListener('click', (e) => {
            e.preventDefault();
            const targetId = link.getAttribute('href').substring(1);
            switchSubsection(targetId);
            history.replaceState(null, '', '#' + targetId); // so the open part can be shared as a link
            window.scrollTo(0, 0);
        });
    });

    // Open what the address names: a tab (/#borrowing) or a part of one (/#learning-to-learn); Home otherwise.
    function openFromHash() {
        const id = location.hash.slice(1);
        if (tabIds.has(id)) return switchTab(id);
        const part = [...subsections].find(sub => sub.id && sub.id === id);
        if (!part) return switchTab('home');
        switchTab(part.closest('.section').id);
        switchSubsection(id);
    }
    window.addEventListener('popstate', openFromHash);
    openFromHash();
});
