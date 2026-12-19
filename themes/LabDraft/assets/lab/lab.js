(() => {
  'use strict';
  const themeButton = document.querySelector('.theme-button');
  const applyTheme = (theme) => {
    document.documentElement.dataset.theme = theme;
    themeButton?.setAttribute('aria-label', `Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`);
    document.dispatchEvent(new CustomEvent('lab-theme', { detail: theme }));
  };
  try { const saved = localStorage.getItem('vramlab-draft-theme'); if (saved === 'light' || saved === 'dark') applyTheme(saved); } catch { /* Private mode does not disable theme switching. */ }
  if (themeButton) {
    themeButton.hidden = false;
    themeButton.addEventListener('click', () => {
      const theme = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
      applyTheme(theme);
      try { localStorage.setItem('vramlab-draft-theme', theme); } catch { /* Optional preference only. */ }
    });
  }
  document.querySelectorAll('.post-content table').forEach((table, index) => {
    const wrapper = document.createElement('div');
    wrapper.className = 'table-scroll';
    wrapper.tabIndex = 0;
    wrapper.setAttribute('role', 'region');
    wrapper.setAttribute('aria-label', table.caption?.textContent || `Report table ${index + 1}, scroll horizontally if needed`);
    table.before(wrapper);
    wrapper.append(table);
  });
  if (navigator.clipboard?.writeText) {
    document.querySelectorAll('.highlight').forEach((block) => {
      const code = block.querySelector('pre code');
      if (!code) return;
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'copy-button';
      button.textContent = 'Copy';
      button.setAttribute('aria-label', 'Copy code block');
      button.addEventListener('click', async () => {
        try { await navigator.clipboard.writeText(code.textContent); button.textContent = 'Copied'; }
        catch { button.textContent = 'Select to copy'; }
        window.setTimeout(() => { button.textContent = 'Copy'; }, 2000);
      });
      block.append(button);
    });
  }
})();

(() => {
  const container = document.querySelector('.site-header');
  const nav = document.querySelector('.main-nav');
  if (!container || !nav) return;
  const button = container.querySelector('.nav-toggle');
  const small = window.matchMedia('(max-width: 900px)');
  function reveal(open) {
    nav.hidden = small.matches && !open;
    button.setAttribute('aria-expanded', String(!nav.hidden));
    button.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
    container.classList.toggle('nav-open', small.matches && open);
  }
  function resize(){
    button.hidden = !small.matches;
    reveal(false);
  }
  button.addEventListener('click',()=>reveal(nav.hidden));
  container.addEventListener('keydown',event=>{
    if(event.key==='Escape' && small.matches && !nav.hidden) {
      reveal(false);
      button.focus();
    }
  });
  container.addEventListener('focusout',event=>{
    if (small.matches && event.relatedTarget && !container.contains(event.relatedTarget)) reveal(false);
  });
  document.addEventListener('click',event=>{
    if (small.matches && !nav.hidden && !container.contains(event.target)) reveal(false);
  });
  small.addEventListener('change',resize);
  resize();
})();


/* Progressively enhance Hugo's existing in-page navigation. */
;(() => {
  'use strict';
  const toc = document.querySelector('.is-inner .article-aside > #TableOfContents');
  if (!toc) return;
  const links = [...toc.querySelectorAll('a[href^="#"]')];
  if (!links.length || !window.matchMedia) return;

  const aside = toc.parentElement;
  const heading = aside.querySelector('.eyebrow');
  const narrow = window.matchMedia('(max-width: 860px)');
  const toggle = document.createElement('button');
  toggle.type = 'button';
  toggle.className = 'reader-toggle';
  toggle.textContent = 'In this report';
  toggle.setAttribute('aria-controls', toc.id);
  toc.setAttribute('aria-label', toggle.textContent);
  toc.before(toggle);

  function setOpen(open) {
    toggle.setAttribute('aria-expanded', String(open));
    toc.hidden = !open;
  }
  function adapt() {
    const focused = document.activeElement;
    toggle.hidden = !narrow.matches;
    if (heading) heading.hidden = narrow.matches;
    setOpen(!narrow.matches);
    if (narrow.matches && toc.contains(focused)) toggle.focus({ preventScroll: true });
    if (!narrow.matches && focused === toggle) {
      (toc.querySelector('[aria-current="location"]') || links[0]).focus({ preventScroll: true });
    }
  }
  function markLocation() {
    for (const link of links) {
      if (link.hash === window.location.hash) link.setAttribute('aria-current', 'location');
      else link.removeAttribute('aria-current');
    }
  }
  toggle.addEventListener('click', () => setOpen(toc.hidden));
  aside.addEventListener('keydown', event => {
    if (event.key === 'Escape' && narrow.matches && !toc.hidden) {
      setOpen(false);
      toggle.focus();
    }
  });
  toc.addEventListener('click', event => {
    if (!narrow.matches || event.defaultPrevented || event.button !== 0 ||
        event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    const anchor = event.target.closest('a[href^="#"]');
    if (!anchor || !anchor.hash) return;
    const target = document.getElementById(decodeURIComponent(anchor.hash.slice(1)));
    if (!target) return;
    // Close before native fragment scrolling. Move keyboard focus to the destination.
    setOpen(false);
    if (!target.hasAttribute('tabindex')) {
      target.tabIndex = -1;
      target.addEventListener('blur', () => target.removeAttribute('tabindex'), { once: true });
    }
    target.focus({ preventScroll: true });
  });
  narrow.addEventListener('change', adapt);
  window.addEventListener('hashchange', markLocation);
  markLocation();
  adapt();
})();
