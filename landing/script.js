// FabriCare AI landing page: the care label, the screens tabs, the APK size and the demo video fallback.
(() => {
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)');

  // ---------------------------------------------------------------- care label
  // Drying, ironing and fabric tips are the app's own default wording (care_model.py),
  // shown when no care label has been entered. The symbols follow ISO 3758.
  const FABRICS = {
    cotton: {
      name: 'Cotton', symbols: ['tumbleLow', 'iron3'],
      dry: 'Line dry it or tumble dry on low.',
      iron: 'Iron on medium to high while slightly damp.',
      tip: 'Skip high-heat drying; cotton can shrink with heat.',
    },
    denim: {
      name: 'Denim', symbols: ['line', 'iron2'],
      dry: 'Hang it to dry instead of using the dryer.',
      iron: 'Iron on medium if needed.',
      tip: 'Wash denim less often and inside out to keep its colour.',
    },
    linen: {
      name: 'Linen', symbols: ['line', 'iron3'],
      dry: 'Hang it to dry.',
      iron: 'Iron while it is still slightly damp.',
      tip: 'Give linen room in the machine and hang it promptly; it creases easily.',
    },
    polyester: {
      name: 'Polyester', symbols: ['line', 'iron1'],
      dry: 'Line dry it.',
      iron: 'Iron on low only if needed.',
      tip: 'Keep heat low when washing, drying and ironing; polyester softens with heat.',
    },
    silk: {
      name: 'Silk', symbols: ['shadeLine', 'iron1'],
      dry: 'Dry it flat or hang it in the shade.',
      iron: 'Iron on low from the reverse side.',
      tip: 'Never wring silk; roll it in a towel to press the water out.',
    },
    wool: {
      name: 'Wool', symbols: ['flat', 'noTumble'],
      dry: 'Dry it flat on a towel, away from direct heat.',
      iron: 'Steam rather than iron it.',
      tip: 'Keep it away from heat and rubbing, which make wool felt and shrink.',
    },
  };

  const SQUARE = '<rect x="6" y="6" width="36" height="36" rx="2"/>';
  const dot = (x, y) => `<circle cx="${x}" cy="${y}" r="2.4" fill="currentColor" stroke="none"/>`;
  const iron = (dots) => {
    const xs = { 1: [26], 2: [21, 31], 3: [17, 26, 35] }[dots];
    return '<path d="M5 37h38l-3-17H17c-6 0-10.5 7-12 17z"/><path d="M20 20c0-4 2-6 6-6h12l2 6"/>' +
      xs.map((x) => dot(x, 30)).join('');
  };
  const SYMBOLS = {
    tumbleLow: ['Tumble dry at low heat', SQUARE + '<circle cx="24" cy="24" r="12"/>' + dot(24, 24)],
    noTumble: ['Do not tumble dry', SQUARE + '<circle cx="24" cy="24" r="12"/><path d="M7 7l34 34M41 7 7 41"/>'],
    line: ['Line dry', SQUARE + '<path d="M24 7v27"/>'],
    flat: ['Dry flat', SQUARE + '<path d="M12 24h24"/>'],
    shadeLine: ['Line dry in the shade', SQUARE + '<path d="M24 7v27M7 16l9-9M7 23l16-16"/>'],
    iron1: ['Iron at a low temperature', iron(1)],
    iron2: ['Iron at a medium temperature', iron(2)],
    iron3: ['Iron at a high temperature', iron(3)],
  };
  const symbolSvg = (id) => {
    const [label, body] = SYMBOLS[id];
    return `<svg viewBox="0 0 48 48" role="img" aria-label="${label}" fill="none" stroke="currentColor" ` +
      `stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><title>${label}</title>${body}</svg>`;
  };

  const label = document.getElementById('care-label');
  const chips = document.querySelectorAll('.chip[data-fabric]');

  const showFabric = (key, animate) => {
    const fabric = FABRICS[key];
    if (!label || !fabric) return;
    label.querySelector('[data-field="name"]').textContent = fabric.name;
    label.querySelector('[data-field="dry"]').textContent = fabric.dry;
    label.querySelector('[data-field="iron"]').textContent = fabric.iron;
    label.querySelector('[data-field="tip"]').textContent = fabric.tip;
    label.querySelector('[data-field="symbols"]').innerHTML = fabric.symbols.map(symbolSvg).join('');
    chips.forEach((chip) => chip.setAttribute('aria-pressed', String(chip.dataset.fabric === key)));
    if (animate && !reduceMotion.matches) {
      label.classList.remove('is-swinging');
      void label.offsetWidth; // restart the animation
      label.classList.add('is-swinging');
    }
  };

  chips.forEach((chip) => chip.addEventListener('click', () => showFabric(chip.dataset.fabric, true)));
  label?.addEventListener('animationend', () => label.classList.remove('is-swinging'));
  showFabric('cotton', false);

  // ---------------------------------------------------------------- screens tabs
  const tabs = [...document.querySelectorAll('[role="tab"]')];
  const selectTab = (tab, focus) => {
    tabs.forEach((other) => {
      const selected = other === tab;
      other.setAttribute('aria-selected', String(selected));
      other.tabIndex = selected ? 0 : -1;
      document.getElementById(other.getAttribute('aria-controls')).hidden = !selected;
    });
    if (focus) tab.focus();
  };
  tabs.forEach((tab, index) => {
    tab.addEventListener('click', () => selectTab(tab, false));
    tab.addEventListener('keydown', (event) => {
      const moves = { ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: tabs.length - 1 };
      if (!(event.key in moves)) return;
      event.preventDefault();
      selectTab(tabs[(moves[event.key] + tabs.length) % tabs.length], true);
    });
  });

  // ---------------------------------------------------------------- APK size
  // Only for an APK served from this site: other hosts don't expose the size to scripts.
  const apk = document.querySelector('a[data-apk]');
  const sizeSlot = document.querySelector('[data-apk-size]');
  if (apk && sizeSlot && new URL(apk.href, location.href).origin === location.origin) {
    fetch(apk.href, { method: 'HEAD' })
      .then((response) => {
        const bytes = Number(response.headers.get('content-length'));
        if (response.ok && bytes > 0) sizeSlot.textContent = `, ${(bytes / 1048576).toFixed(1)} MB download`;
      })
      .catch(() => {});
  }

  // ---------------------------------------------------------------- demo video
  const video = document.querySelector('.demo__player video');
  const source = video?.querySelector('source');
  const missing = document.querySelector('.demo__missing');
  source?.addEventListener('error', () => {
    video.removeAttribute('controls');
    if (missing) missing.hidden = false;
    document.querySelector('.demo__chapters')?.remove();
  });
  document.querySelectorAll('[data-seek]').forEach((button) => button.addEventListener('click', () => {
    video.currentTime = Number(button.dataset.seek);
    video.play().catch(() => {});
  }));
})();
