(() => {
    const root = document.documentElement;
    let saved = null;
    try {
        saved = localStorage.getItem("tema");
    } catch (error) {
        // Continue with the system preference when storage is unavailable.
    }

    const systemPrefersDark = window.matchMedia(
        "(prefers-color-scheme: dark)"
    ).matches;
    root.dataset.bsTheme = saved || (systemPrefersDark ? "dark" : "light");

    document.addEventListener("click", (event) => {
        if (!(event.target instanceof Element)) {
            return;
        }
        if (!event.target.closest("[data-theme-toggle]")) {
            return;
        }

        root.dataset.bsTheme = root.dataset.bsTheme === "dark" ? "light" : "dark";
        try {
            localStorage.setItem("tema", root.dataset.bsTheme);
        } catch (error) {
            // The theme still changes for the current page.
        }
    });
})();
