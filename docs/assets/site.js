// docs/assets/site.js — shared bootstrap for every page
//
// Responsibilities:
//   1. Initialise Mermaid with a dark theme that matches the site's palette.
//   2. Mark the current page in the sidebar so the user always knows where
//      they are.
//   3. Open external links in a new tab (cosmetic).

(function () {
  // ── 1. Mermaid ──────────────────────────────────────────────────────────
  if (window.mermaid) {
    mermaid.initialize({
      startOnLoad: true,
      theme: 'base',
      themeVariables: {
        // Palette pulled from styles.css :root
        background:        '#1a1d27',
        primaryColor:      '#1f2331',
        primaryTextColor:  '#e5e7eb',
        primaryBorderColor:'#2a2d3a',
        lineColor:         '#6366f1',
        secondaryColor:    '#0e0f14',
        tertiaryColor:     '#20232f',
        tertiaryTextColor: '#9ca3af',
        textColor:         '#e5e7eb',
        fontFamily:        'Inter, sans-serif',
        fontSize:          '15px',
        // sequence diagram tweaks
        actorBorder:       '#6366f1',
        actorBkg:          '#1a1d27',
        actorTextColor:    '#e5e7eb',
        actorLineColor:    '#6b7280',
        signalColor:       '#9ca3af',
        signalTextColor:   '#e5e7eb',
        loopTextColor:     '#e5e7eb',
        labelBoxBkgColor:  '#1f2331',
        noteBkgColor:      '#3a2c0e',
        noteTextColor:     '#fbbf24',
        noteBorderColor:   '#7a5a1e',
      },
      flowchart: {
        curve: 'basis',
        useMaxWidth: true,
        htmlLabels: true,
        nodeSpacing: 60,
        rankSpacing: 70,
        padding: 18,
      },
      sequence: {
        actorMargin: 60,
        messageMargin: 40,
        mirrorActors: false,
        useMaxWidth: true,
      },
      themeCSS: `
        .node rect, .node circle, .node polygon { stroke-width: 1.5px; }
        .node .label { font-size: 14px !important; }
        .cluster .label { font-size: 13px !important; font-weight: 600 !important; }
        .edgeLabel rect { fill: #1a1d27 !important; }
        .edgeLabel { font-size: 12.5px !important; }
        .messageText { fill: #e5e7eb !important; font-size: 13px !important; }
      `,
    });
  }

  // ── 2. Sidebar active link ──────────────────────────────────────────────
  document.addEventListener('DOMContentLoaded', () => {
    const here = location.pathname.split('/').pop() || 'index.html';
    document.querySelectorAll('.sidebar nav a').forEach((a) => {
      const href = a.getAttribute('href');
      if (href && href.endsWith(here)) a.classList.add('active');
    });

    // Open externals in a new tab.
    document.querySelectorAll('a[href^="http"]').forEach((a) => {
      a.setAttribute('target', '_blank');
      a.setAttribute('rel', 'noopener');
    });
  });
})();
