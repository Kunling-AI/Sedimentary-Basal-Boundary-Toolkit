'use strict';
(() => {
  const $ = id => document.getElementById(id);
  let token = '', providers = [], working = false, canRemember = false;
  const buttons = ['saveSettings', 'testConnection', 'clearSettings', 'sendTrial'];
  function notice(label, detail = '', error = false) {
    $('connectionLabel').textContent = label; $('connectionDetail').textContent = detail;
    $('connectionBox').className = 'status-box' + (error ? ' error' : '');
  }
  function busy(value) {
    working = value;
    for (const id of buttons) $(id).disabled = value;
  }
  async function api(url, data) {
    const options = {headers: {'X-App-Token': token}};
    if (data !== undefined) {
      options.method = 'POST'; options.headers['Content-Type'] = 'application/json'; options.body = JSON.stringify(data);
    }
    const response = await fetch(url, options);
    let result; try { result = await response.json(); } catch { throw Error('本地服务没有返回有效结果。'); }
    if (!response.ok) throw Error(result.error || '本地请求失败。');
    return result;
  }
  function preset() { return providers.find(p => p.id === $('provider').value); }
  function providerNote() {
    const p = preset(); $('providerNote').textContent = p?.note || '';
    $('providerDocs').hidden = !p?.docs;
    if (p?.docs) $('providerDocs').href = p.docs;
  }
  function showKeyStatus(settings) {
    $('keyStatus').textContent = settings.has_key ?
      settings.remember_key ? '密钥已由当前 Windows 账户加密保存。留空可沿用此服务商和地址的密钥。' :
        '密钥保留在本次服务内存中。留空可沿用；重启服务后需重新输入。' : '尚未保存密钥。';
  }
  function showConnection(s) {
    const labels = {unconfigured: '模型 API 未配置', untested: '配置已保存 · 尚未测试', ok: '最近调用成功', error: '最近调用未成功'};
    notice(labels[s.connection.state] || '状态待确认', s.load_warning || s.connection.message, s.connection.state === 'error');
    showKeyStatus(s);
  }
  function apply(s) {
    $('provider').value = s.provider; providerNote();
    $('baseUrl').value = s.base_url; $('model').value = s.model || preset()?.model || '';
    $('protocol').value = s.protocol; $('timeout').value = s.timeout_seconds;
    $('maxTokens').value = s.max_output_tokens; $('rememberKey').checked = s.remember_key;
    canRemember = s.can_remember_key; $('rememberKey').disabled = !canRemember;
    $('apiKey').value = ''; showConnection(s);
  }
  function config() {
    return {provider: $('provider').value, base_url: $('baseUrl').value.trim(), model: $('model').value.trim(),
      protocol: $('protocol').value, api_key: $('apiKey').value.trim(), remember_key: canRemember && $('rememberKey').checked,
      timeout_seconds: Number($('timeout').value), max_output_tokens: Number($('maxTokens').value)};
  }
  async function save() {
    const s = await api('/api/model/settings', config()); $('apiKey').value = '';
    showConnection(s); return s;
  }
  async function action(label, fn) {
    if (working) return; busy(true); notice(label);
    try { await fn(); } catch (error) { notice('操作未完成', error.message, true); }
    finally { busy(false); }
  }
  function showResult(result) {
    $('trialOutput').textContent = result.answer;
    $('usage').textContent = '返回模型：' + result.model + ' · 用时 ' + (result.elapsed_ms / 1000).toFixed(2) + ' 秒' +
      (Object.keys(result.usage).length ? ' · Token 记录 ' + JSON.stringify(result.usage) : '');
    showConnection(result.settings);
  }
  function encode(file) {
    if (!file) return Promise.resolve(null);
    if (file.size > 10_000_000) return Promise.reject(Error('试用图片不能超过 10MB。'));
    return new Promise((resolve, reject) => {
      const reader = new FileReader(); reader.onerror = () => reject(Error('图片读取失败。'));
      reader.onload = () => resolve({name: file.name, data: String(reader.result).split(',')[1]});
      reader.readAsDataURL(file);
    });
  }
  $('settingsForm').addEventListener('submit', event => {
    event.preventDefault(); action('正在保存配置…', save);
  });
  $('provider').addEventListener('change', () => {
    const p = preset(); $('baseUrl').value = p.base_url; $('model').value = p.model;
    $('protocol').value = p.protocol; $('apiKey').value = ''; $('rememberKey').checked = false;
    providerNote(); $('keyStatus').textContent = '更换服务商或地址后，需要输入对应的密钥。';
    notice('配置尚未保存', '请填写当前服务商的模型与密钥。');
  });
  $('testConnection').addEventListener('click', () => action('正在测试连接…', async () => {
    await save(); notice('正在发送短文本测试…');
    showResult(await api('/api/model/test', {}));
  }));
  $('sendTrial').addEventListener('click', () => action('正在准备图文试用…', async () => {
    const prompt = $('trialPrompt').value.trim();
    if (!prompt) throw Error('请先填写试用问题。');
    const image = await encode($('trialImage').files[0]);
    await save(); notice('模型正在处理试用问题…', '本次只发送此处填写的文字和选择的图片。');
    showResult(await api('/api/model/message', {prompt, image}));
  }));
  $('clearSettings').addEventListener('click', () => action('正在清除密钥…', async () => {
    const s = await api('/api/model/clear', {}); apply(s);
    $('trialOutput').textContent = '已断开连接。'; $('usage').textContent = '';
  }));
  async function init() {
    busy(true);
    try {
      const boot = await api('/api/bootstrap'); token = boot.token;
      const [p, s] = await Promise.all([api('/api/model/providers'), api('/api/model/settings')]);
      providers = p.providers;
      for (const item of providers) { const option = document.createElement('option'); option.value = item.id; option.textContent = item.name; $('provider').appendChild(option); }
      apply(s);
    } catch (error) { notice('无法读取配置', error.message, true); }
    finally { busy(false); }
  }
  init();
})();

