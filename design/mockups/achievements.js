(() => {
  const badges = [
    {name:'Reliable',tier:'Bronze',mark:'R',unlocked:true,progress:100,detail:'Three-month contribution streak. Unlocked Apr 2024.'},
    {name:'Baptism by Fire',tier:'Bronze',mark:'B',unlocked:true,progress:100,detail:'Portfolio drawdown exceeded 10%; no withdrawal was made. Unlocked Mar 2024.'},
    {name:'Committed',tier:'Bronze',mark:'C',unlocked:true,progress:100,detail:'Monthly goal reached three months in a row. Unlocked May 2025.'},
    {name:'The Long Game',tier:'Silver',mark:'L',unlocked:false,progress:58,detail:'Requires a 12-month deposit streak. Progress: 7 of 12 months.'},
    {name:'Weekly Habit',tier:'Bronze',mark:'W',unlocked:false,progress:38,detail:'Requires a 90 trading-day check-in streak. Progress: 34 of 90 days.'},
    {name:'Untouched',tier:'Silver',mark:'U',unlocked:false,progress:39,detail:'Requires a 36-month withdrawal-free streak. Progress: 14 of 36 months.'},
    {name:'On Track',tier:'Silver',mark:'T',unlocked:false,progress:33,detail:'Requires a 12-month goal streak. Progress: 4 of 12 months.'},
    {name:'Institutionalized',tier:'Gold',mark:'I',unlocked:false,progress:19,detail:'Requires a 36-month contribution streak. Progress: 7 of 36 months.'},
    {name:'Market Witness',tier:'Silver',mark:'M',unlocked:false,progress:44,detail:'Stay invested through a full market cycle.'},
  ];
  const grid = document.getElementById('badge-grid');
  const dialog = document.getElementById('achievement-detail');
  const color = tier => tier === 'Gold' ? 'var(--color-warning)' : tier === 'Silver' ? 'var(--accent-primary)' : 'var(--color-success)';

  function renderBadges(filter = 'all') {
    const visible = badges.filter(badge => filter === 'all' || (filter === 'unlocked' ? badge.unlocked : !badge.unlocked));
    grid.replaceChildren(...visible.map(badge => {
      const button = document.createElement('button');
      button.className = `badge${badge.unlocked ? '' : ' locked'}`;
      button.type = 'button';
      button.style.setProperty('--badge-color', color(badge.tier));
      button.setAttribute('aria-label', `${badge.name}, ${badge.unlocked ? 'unlocked' : `${badge.progress}% complete`}`);
      button.innerHTML = `<span class="badge-mark" aria-hidden="true">${badge.mark}</span><span class="badge-name"></span><span class="badge-tier"></span>${badge.unlocked ? '' : '<span class="badge-progress"><span><i></i></span></span>'}`;
      button.querySelector('.badge-name').textContent = badge.name;
      button.querySelector('.badge-tier').textContent = badge.unlocked ? `${badge.tier} · unlocked` : badge.tier;
      const progressFill = button.querySelector('.badge-progress i');
      if (progressFill) progressFill.style.width = `${badge.progress}%`;
      button.addEventListener('click', () => openBadge(badge));
      return button;
    }));
    document.getElementById('badge-count').textContent = `${badges.filter(b => b.unlocked).length} / ${badges.length}`;
  }

  function openBadge(badge) {
    document.getElementById('detail-kicker').textContent = badge.unlocked ? `${badge.tier.toUpperCase()} BADGE` : `${badge.tier.toUpperCase()} · IN PROGRESS`;
    document.getElementById('detail-title').textContent = badge.name;
    document.getElementById('detail-copy').textContent = badge.detail;
    document.getElementById('detail-progress').style.width = `${badge.progress}%`;
    document.getElementById('detail-status').textContent = badge.unlocked ? 'Unlocked achievement' : `${badge.progress}% complete`;
    dialog.showModal();
  }

  document.querySelectorAll('[data-filter]').forEach(button => button.addEventListener('click', () => {
    document.querySelectorAll('[data-filter]').forEach(option => {
      const active = option === button;
      option.classList.toggle('active', active);
      option.setAttribute('aria-pressed', String(active));
    });
    renderBadges(button.dataset.filter);
  }));
  document.querySelectorAll('.streak').forEach(button => button.addEventListener('click', () => openBadge({
    name:button.dataset.name,tier:'STREAK',unlocked:true,progress:100,detail:`${button.dataset.detail} ${button.dataset.next}`
  })));
  document.querySelectorAll('.dialog-close').forEach(button => button.addEventListener('click', () => button.closest('dialog').close()));
  document.querySelectorAll('dialog').forEach(element => element.addEventListener('click', event => { if (event.target === element) element.close(); }));
  document.querySelector('[data-field="theme-switch"]').addEventListener('click', () => {
    document.documentElement.dataset.theme = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
  });
  document.getElementById('xp-open').addEventListener('click', () => document.getElementById('xp-detail').showModal());
  document.querySelector('[data-field="nav-retirement"]').classList.remove('active');
  const activeNav = document.createElement('a');
  activeNav.className = 'active';
  activeNav.href = 'achievements.html';
  activeNav.textContent = 'Achievements';
  document.querySelector('[data-field="nav-guide"]').before(activeNav);
  renderBadges();
})();