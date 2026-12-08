(() => {
  const root = document.documentElement;
  const meta = document.querySelector('meta[name="theme-color"]');
  const systemTheme = matchMedia('(prefers-color-scheme: dark)');
  const storageKey = 'mbta-theme';
  let savedTheme;
  try {
    const stored = localStorage.getItem(storageKey);
    if (stored === 'light' || stored === 'dark') savedTheme = stored;
  } catch {
    // Use the system preference when browser storage is unavailable.
  }

  function applyTheme(theme) {
    root.dataset.theme = theme;
    meta.content = theme === 'dark' ? '#111b22' : '#172833';
  }

  applyTheme(savedTheme || (systemTheme.matches ? 'dark' : 'light'));
  systemTheme.addEventListener('change', event => {
    if (!savedTheme) applyTheme(event.matches ? 'dark' : 'light');
  });

  document.addEventListener('DOMContentLoaded', () => {
    document.getElementById('theme-toggle').addEventListener('click', () => {
      savedTheme = root.dataset.theme === 'dark' ? 'light' : 'dark';
      applyTheme(savedTheme);
      try {
        localStorage.setItem(storageKey, savedTheme);
      } catch {
        // Keep the selection for the current visit.
      }
    });
  });
})();
