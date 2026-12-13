document.addEventListener('DOMContentLoaded', () => {
    const list = document.getElementById('dashboard-followup-list');
    if (!list) return;

    const tasks = Array.from(list.querySelectorAll('[data-followup-task]'));
    const filters = Array.from(document.querySelectorAll('[data-followup-filter]'));
    const search = document.getElementById('dashboard-followup-search');
    const noResults = document.getElementById('dashboard-followup-no-results');
    let activeFilter = 'all';

    const updateTasks = () => {
        const searchTerm = search ? search.value.trim().toLocaleLowerCase() : '';
        let visibleTasks = 0;

        tasks.forEach((task) => {
            const matchesFilter = activeFilter === 'all' || task.dataset.status === activeFilter;
            const matchesSearch = !searchTerm || task.dataset.search.includes(searchTerm);
            const visible = matchesFilter && matchesSearch;

            task.hidden = !visible;
            if (visible) visibleTasks += 1;
        });

        if (noResults) noResults.hidden = visibleTasks > 0;
    };

    filters.forEach((button) => {
        button.addEventListener('click', () => {
            activeFilter = button.dataset.followupFilter || 'all';
            filters.forEach((filter) => {
                const active = filter === button;
                filter.classList.toggle('is-active', active);
                filter.setAttribute('aria-pressed', String(active));
            });
            updateTasks();
        });
    });

    if (search) search.addEventListener('input', updateTasks);
});
