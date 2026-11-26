const search = document.querySelector('#filter');
const version = document.querySelector('#dotnet-version');
if (search && version) {
  const rows = document.querySelectorAll('tbody tr[data-search]');
  const grids = document.querySelectorAll('.compatibility-grid');

  function filterResults() {
    const query = search.value.toLowerCase().trim();
    const major = version.value;
    rows.forEach(row => {
      const rowMajor = row.dataset.dotnetMajor;
      row.hidden = !row.dataset.search.includes(query) || Boolean(major && rowMajor && rowMajor !== major);
    });
    grids.forEach(grid => {
      grid.querySelectorAll('[data-dotnet-major]').forEach(cell => {
        cell.hidden = Boolean(major && cell.dataset.dotnetMajor !== major);
      });
      const hasMatch = grid.querySelector('thead [data-dotnet-major]:not([hidden])')
        && grid.querySelector('tbody tr:not([hidden])');
      const wrapper = grid.parentElement;
      wrapper.hidden = !hasMatch;
      wrapper.nextElementSibling.hidden = Boolean(hasMatch);
    });
  }

  search.addEventListener('input', filterResults);
  version.addEventListener('change', filterResults);
  filterResults();
}

const tabList = document.querySelector('.setup-tabs');
if (tabList) {
  const tabs = [...tabList.querySelectorAll('[role="tab"]')];
  const panels = tabs.map(tab => document.getElementById(tab.getAttribute('aria-controls')));

  function selectTab(index, focus = false) {
    tabs.forEach((tab, i) => {
      const selected = i === index;
      tab.setAttribute('aria-selected', String(selected));
      tab.tabIndex = selected ? 0 : -1;
      panels[i].hidden = !selected;
    });
    if (focus) tabs[index].focus();
  }

  tabs.forEach((tab, index) => {
    panels[index].setAttribute('role', 'tabpanel');
    panels[index].setAttribute('aria-labelledby', tab.id);
    panels[index].tabIndex = 0;
    tab.addEventListener('click', () => selectTab(index));
    tab.addEventListener('keydown', event => {
      let next;
      switch (event.key) {
        case 'ArrowLeft': next = (index + tabs.length - 1) % tabs.length; break;
        case 'ArrowRight': next = (index + 1) % tabs.length; break;
        case 'Home': next = 0; break;
        case 'End': next = tabs.length - 1; break;
        default: return;
      }
      event.preventDefault();
      selectTab(next, true);
    });
  });
  selectTab(0);
  tabList.hidden = false;

  const terms = document.getElementById('apt-terms');
  const accepted = document.getElementById('apt-terms-accepted');
  const instructions = document.getElementById('apt-instructions');
  if (terms && accepted && instructions) {
    accepted.checked = false;
    accepted.disabled = false;
    accepted.addEventListener('change', () => {
      if (!accepted.checked) return;
      instructions.hidden = false;
      selectTab(0, true);
      terms.remove();
    });
  }
}

if (navigator.clipboard?.writeText) {
  document.querySelectorAll('.home pre > code').forEach(code => {
    const pre = code.parentElement;
    const block = document.createElement('div');
    block.className = 'copy-block';
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'copy-button';
    button.setAttribute('aria-label', 'Copy code');
    button.title = 'Copy code';
    const status = document.createElement('span');
    status.className = 'copy-status';
    status.setAttribute('role', 'status');

    pre.before(block);
    block.append(pre, button, status);
    let resetStatus;
    button.addEventListener('click', async () => {
      clearTimeout(resetStatus);
      status.textContent = '';
      try {
        await navigator.clipboard.writeText(code.textContent);
        status.textContent = 'Copied';
      } catch {
        status.textContent = 'Copy failed. Select the text to copy it.';
      }
      resetStatus = setTimeout(() => { status.textContent = ''; }, 3500);
    });
  });
}
