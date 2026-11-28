(() => {
  const cards = [...document.querySelectorAll('[data-card]')];
  const search = document.querySelector('#catalog-search');
  const pills = [...document.querySelectorAll('[data-filter]')];
  const empty = document.querySelector('#no-results');
  const benchToggle = document.querySelector('#catalog-show-bench');
  if (!cards.length || !search || !pills.length) return;

  let filter = 'all';
  const matchesStatus = card => filter === 'all' ||
    (filter === 'ready' && card.dataset.ready === 'true') ||
    (filter === 'tested' && card.dataset.status === 'tested') ||
    (filter === 'native' && card.dataset.native === 'true') ||
    (filter === 'experimental' && card.dataset.status === 'experimental') ||
    (filter === 'wip' && ['wip', 'blocked'].includes(card.dataset.status));

  const update = () => {
    const query = search.value.trim().toLocaleLowerCase();
    const showBench = benchToggle ? benchToggle.checked : false;
    let shown = 0, available = 0, installable = 0;
    for (const card of cards) {
      const allowed = showBench || card.dataset.audience !== 'bench';
      if (allowed) {
        available++;
        if (card.dataset.ready === 'true') installable++;
      }
      const matchesText = (card.dataset.search || '').includes(query);
      card.hidden = !(allowed && matchesText && matchesStatus(card));
      if (!card.hidden) shown++;
    }
    empty.hidden = shown !== 0;
    const visibleCount = document.querySelector('#catalog-visible-count');
    const allCount = document.querySelector('#catalog-all-count');
    const installableCount = document.querySelector('#catalog-installable-count');
    if (visibleCount) visibleCount.textContent = String(available);
    if (allCount) allCount.textContent = String(available);
    if (installableCount) installableCount.textContent = String(installable);
  };

  search.addEventListener('input', update);
  if (benchToggle) benchToggle.addEventListener('change', update);
  pills.forEach(pill => pill.addEventListener('click', () => {
    filter = pill.dataset.filter;
    pills.forEach(item => {
      const active = item === pill;
      item.classList.toggle('active', active);
      item.setAttribute('aria-pressed', String(active));
    });
    update();
  }));
  update();
})();
