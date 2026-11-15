'use strict';
(() => {
  let groups = [];
  const $ = id => document.getElementById(id);
  function render() {
    const term = $('toolSearch').value.trim().toLowerCase();
    const host = $('toolGroups'); host.replaceChildren(); let shown = 0;
    for (const group of groups) {
      const tools = group.tools.filter(t => [group.title, t.name, t.description, t.path].join(' ').toLowerCase().includes(term));
      if (!tools.length) continue;
      shown += tools.length;
      const card = document.createElement('section'); card.className = 'card';
      const number = document.createElement('div'); number.className = 'number'; number.textContent = group.id;
      const heading = document.createElement('h3'); heading.textContent = group.title;
      const description = document.createElement('p'); description.className = 'hint'; description.textContent = group.description;
      const list = document.createElement('ul');
      for (const tool of tools) {
        const row = document.createElement('li'), link = document.createElement('a'), detail = document.createElement('span');
        link.className = 'tool-name'; link.href = '/view/' + tool.path; link.textContent = tool.name;
        detail.className = 'tool-detail'; detail.textContent = tool.description + ' · ' + tool.path;
        row.append(link, detail); list.appendChild(row);
      }
      card.append(number, heading, description, list); host.appendChild(card);
    }
    $('noTools').hidden = shown > 0;
  }
  async function init() {
    try {
      const replies = await Promise.all([fetch('/api/bootstrap'), fetch('/api/toolkit')]);
      if (replies.some(r => !r.ok)) throw Error('无法读取本地工具目录。');
      const [boot, catalog] = await Promise.all(replies.map(r => r.json()));
      groups = catalog.groups; $('toolCount').textContent = groups.reduce((n, g) => n + g.tools.length, 0);
      $('groupCount').textContent = groups.length; $('projectPath').textContent = boot.project_root;
      const model = boot.model_api, connected = model.connection.state === 'ok';
      $('modelStatus').textContent = connected ? '最近调用成功 · ' + model.model : model.has_key ? '已配置 · 尚未验证连接' : '模型 API 未配置';
      $('modelStatus').className = 'badge' + (connected ? ' ok' : '');
      render();
    } catch (error) { $('hubError').textContent = error.message; }
  }
  $('toolSearch').addEventListener('input', render); init();
})();

