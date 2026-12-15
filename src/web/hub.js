'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const cards = Array.from($('toolGroups').children);
  function render() {
    const term = $('toolSearch').value.trim().toLowerCase();
    let shown = 0;
    for (const card of cards) {
      const text = card.textContent + ' ' + (card.dataset.keywords || '');
      card.hidden = !text.toLowerCase().includes(term);
      if (!card.hidden) shown++;
    }
    $('noTools').hidden = shown > 0;
    $('searchSummary').hidden = !term;
    $('searchSummary').textContent = term ? '找到 ' + shown + ' 项功能' : '';
  }
  $('toolSearch').addEventListener('input', render);
  $('clearSearch').addEventListener('click', () => {
    $('toolSearch').value = '';
    render();
    $('toolSearch').focus();
  });
  $('toolSearchBox').hidden = false;
  render();
})();

