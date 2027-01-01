// 设置页与写操作按钮的交互回归：等待中重复点击只提交一次、等待态禁用、失败保留编辑并提示。
// 所有写请求都在页面内用 mock 的 api() 截住，不连接真实服务；由 run_isolated_layout.py --interaction-audit 驱动。
// 每个用例只在页面里临时替换全局函数与标志，finally 中恢复，不改动真实数据。

async function runSuite(page, width, name, fn) {
  try {
    const problems = await page.evaluate(fn);
    return (problems || []).map((p) => `${width}px：${name}：${p}`);
  } catch (e) {
    return [`${width}px：${name} 检查未能执行：${e.message}`];
  }
}

export async function auditWriteInteractions(page, width) {
  await page.waitForFunction(() => typeof state !== 'undefined' && state && state.settings && Array.isArray(state.providers)
    && typeof api === 'function' && typeof probeBody === 'function' && typeof wsTidyControls === 'function'
    && typeof fillSettings === 'function' && document.querySelector('#messages .msg')
    && document.querySelector('#ws-open') && document.querySelector('#probe-service'), { timeout: 20000 });
  const issues = [];

  issues.push(...await runSuite(page, width, '工作文件夹“打开文件夹”', async () => {
    const old = { api, toast };
    const btn = document.querySelector('#ws-open');
    const calls = [], pending = [], toasts = [], problems = [];
    const tick = () => new Promise((r) => setTimeout(r, 0));
    const settle = async () => { await tick(); await tick(); };
    api = (path, body, ...args) => path === '/api/workspace/open'
      ? new Promise((resolve, reject) => { calls.push({ path, body }); pending.push({ resolve, reject }); })
      : old.api(path, body, ...args);
    toast = (text, isErr) => { toasts.push({ text, isErr }); };
    try {
      wsTidyControls(false);
      btn.click(); btn.click(); await tick();
      if (calls.length !== 1) problems.push(`等待中连续点击提交了 ${calls.length} 次（应为 1 次）`);
      if (!btn.disabled) problems.push('提交后按钮没有禁用，等待态缺失');
      btn.click(); await tick();
      if (calls.length !== 1) problems.push(`等待中再次点击后共提交 ${calls.length} 次（应为 1 次）`);
      while (pending.length) pending.shift().reject(new Error('模拟：打不开文件夹'));
      await settle();
      if (btn.disabled) problems.push('失败后按钮仍禁用，无法重试');
      if (!toasts.some((t) => t.isErr && t.text.includes('模拟：打不开文件夹'))) problems.push('失败后没有提示失败原因');
      const beforeRetry = calls.length;
      btn.click(); btn.click(); await tick();
      if (calls.length - beforeRetry !== 1) problems.push(`失败后重试的连续点击提交了 ${calls.length - beforeRetry} 次（应为 1 次）`);
      while (pending.length) pending.shift().resolve({ ok: false, path: 'C:/模拟/工作区' });
      await settle();
      if (btn.disabled) problems.push('返回打不开后按钮仍禁用');
      if (!toasts.some((t) => t.isErr && t.text.includes('打不开') && t.text.includes('C:/模拟/工作区'))) problems.push('打开失败后没有提示文件夹位置');
      return problems;
    } finally {
      while (pending.length) pending.shift().reject(new Error('模拟：测试结束'));
      await tick();
      api = old.api; toast = old.toast; wsTidyControls(wsTidying);
    }
  }));

  issues.push(...await runSuite(page, width, '模型页“测试连接”', async () => {
    const old = { api, probeBody };
    const btn = document.querySelector('#probe-service');
    const probeOut = document.querySelector('#probe-result');
    const testOut = document.querySelector('#test-result');
    const testBtn = document.querySelector('#test-btn');
    const calls = [], pending = [], problems = [];
    const tick = () => new Promise((r) => setTimeout(r, 0));
    const settle = async () => { await tick(); await tick(); };
    const oldProbe = { text: probeOut.textContent, cls: probeOut.className };
    api = (path, body, ...args) => path === '/api/test'
      ? new Promise((resolve, reject) => { calls.push({ path, body }); pending.push({ resolve, reject }); })
      : old.api(path, body, ...args);
    try {
      fillSettings(true);
      probeBody = () => ({ provider: state.settings.provider, name: 'DeepSeek', base_url: 'https://mock.invalid/v1', model: 'mock-model', api_key: '' });
      btn.click(); btn.click(); await tick();
      if (calls.length !== 1) problems.push(`等待中连续点击提交了 ${calls.length} 次（应为 1 次；0 次可能被“请核对”校验拦住）`);
      if (!btn.disabled) problems.push('提交后按钮没有禁用，等待态缺失');
      if (probeOut.textContent !== '正在测试…') problems.push(`等待时结果显示“${probeOut.textContent}”（应为“正在测试…”）`);
      if (!testBtn.disabled) problems.push('等待时下方测试按钮没有禁用');
      btn.click(); await tick();
      if (calls.length !== 1) problems.push(`等待中再次点击后共提交 ${calls.length} 次（应为 1 次）`);
      while (pending.length) pending.shift().reject(new Error('模拟连接失败'));
      await settle();
      if (probeOut.textContent !== '✗ 模拟连接失败') problems.push(`失败后结果显示“${probeOut.textContent}”（应为“✗ 模拟连接失败”）`);
      if (btn.disabled) problems.push('失败后按钮仍禁用，无法重试');
      if (testBtn.disabled) problems.push('失败后下方测试按钮仍禁用');
      return problems;
    } finally {
      while (pending.length) pending.shift().reject(new Error('模拟：测试结束'));
      await tick();
      api = old.api; probeBody = old.probeBody;
      invalidateModelTest();
      probeOut.textContent = oldProbe.text; probeOut.className = oldProbe.cls;
    }
  }));

  issues.push(...await runSuite(page, width, '本机模型扫描', async () => {
    const old = { api };
    const btn = document.querySelector('#scan-local');
    const out = document.querySelector('#scan-result');
    const calls = [], pending = [], problems = [];
    const tick = () => new Promise((r) => setTimeout(r, 0));
    const settle = async () => { await tick(); await tick(); };
    const oldOut = { text: out.textContent, cls: out.className };
    api = (path, body, ...args) => path === '/api/local/scan'
      ? new Promise((resolve, reject) => { calls.push({ path, body }); pending.push({ resolve, reject }); })
      : old.api(path, body, ...args);
    try {
      btn.click(); btn.click(); await tick();
      if (calls.length !== 1) problems.push(`等待中连续点击提交了 ${calls.length} 次（应为 1 次）`);
      if (!btn.disabled) problems.push('提交后按钮没有禁用，等待态缺失');
      if (out.textContent !== '正在查找…') problems.push(`等待时显示“${out.textContent}”（应为“正在查找…”）`);
      btn.click(); await tick();
      if (calls.length !== 1) problems.push(`等待中再次点击后共提交 ${calls.length} 次（应为 1 次）`);
      while (pending.length) pending.shift().reject(new Error('模拟扫描失败'));
      await settle();
      if (out.textContent !== '模拟扫描失败') problems.push(`失败后显示“${out.textContent}”（应为失败原因）`);
      if (!out.className.includes('err')) problems.push('失败后结果没有错误样式');
      if (btn.disabled) problems.push('失败后按钮仍禁用，无法重试');
      return problems;
    } finally {
      while (pending.length) pending.shift().reject(new Error('模拟：测试结束'));
      await tick();
      api = old.api; out.textContent = oldOut.text; out.className = oldOut.cls; btn.disabled = false;
    }
  }));

  issues.push(...await runSuite(page, width, '模型设置“保存”', async () => {
    const old = { api, fetchModels, toast, operation: modelSettingsOperation, previousProviders: modelSettingsPreviousProviders };
    const btn = document.querySelector('#save-btn');
    const saveOnly = document.querySelector('#save-only-btn');
    const status = document.querySelector('#model-save-status');
    const feedback = document.querySelector('#model-save-feedback');
    const oldStatus = status.textContent;
    const calls = [], pending = [], toasts = [], problems = [];
    const tick = () => new Promise((r) => setTimeout(r, 0));
    const settle = async () => { await tick(); await tick(); await tick(); };
    const edit = (id, value) => { const e = document.getElementById(id); e.value = value; e.dispatchEvent(new Event('input', { bubbles: true })); };
    api = (path, body, ...args) => path === '/api/settings'
      ? new Promise((resolve, reject) => { calls.push({ path, body }); pending.push({ resolve, reject }); })
      : old.api(path, body, ...args);
    fetchModels = () => {};
    toast = (text, isErr) => { toasts.push({ text, isErr }); };
    try {
      fillSettings(true); selectProvider('custom', false);
      edit('f-base-url', 'https://mock.example.invalid/v1'); edit('f-name', '模拟新接口'); edit('f-model', 'mock-model'); edit('f-api-key', '模拟密钥');
      btn.click(); btn.click(); await tick();
      if (calls.length !== 1) problems.push(`等待中连续点击提交了 ${calls.length} 次（应为 1 次）`);
      if (!modelSettingsPending) problems.push('提交后没有进入等待态');
      if (!btn.disabled) problems.push('等待时“保存”按钮没有禁用');
      if (!saveOnly.disabled) problems.push('等待时“仅保存”按钮没有禁用');
      btn.click(); await tick();
      if (calls.length !== 1) problems.push(`等待中再次点击后共提交 ${calls.length} 次（应为 1 次）`);
      while (pending.length) pending.shift().reject(new Error('模拟断线'));
      await settle();
      if (!modelSettingsUncertain) problems.push('保存失败后没有标记为“结果未确认”');
      if (!btn.disabled || !saveOnly.disabled) problems.push('保存失败后按钮没有保持禁用（避免未核对直接重提）');
      if (feedback.hidden) problems.push('保存失败后没有显示核对提示');
      if (!status.textContent.includes('未确认')) problems.push(`保存失败后状态文字为“${status.textContent}”（应说明结果未确认）`);
      if (!toasts.some((t) => t.isErr && t.text.includes('未确认'))) problems.push('保存失败后没有弹出失败提示');
      if (document.querySelector('#f-base-url').value !== 'https://mock.example.invalid/v1') problems.push('保存失败后接口地址草稿丢失');
      if (document.querySelector('#f-name').value !== '模拟新接口') problems.push('保存失败后接口名称草稿丢失');
      if (document.querySelector('#f-model').value !== 'mock-model') problems.push('保存失败后模型名草稿丢失');
      if (document.querySelector('#f-api-key').value !== '模拟密钥') problems.push('保存失败后 API Key 草稿丢失');
      btn.click(); await tick();
      if (calls.length !== 1) problems.push(`未确认状态下再次点击仍提交了请求（共 ${calls.length} 次）`);
      return problems;
    } finally {
      while (pending.length) pending.shift().reject(new Error('模拟：测试结束'));
      await tick();
      api = old.api; fetchModels = old.fetchModels; toast = old.toast;
      modelSettingsOperation = old.operation; modelSettingsPreviousProviders = old.previousProviders;
      modelSettingsPending = false; modelSettingsUncertain = false; modelSettingsChecked = false;
      fillSettings(true); updateSidebar(); modelSettingsControls();
      status.textContent = oldStatus;
    }
  }));

  issues.push(...await runSuite(page, width, '云端账号按钮', async () => {
    const old = { api };
    const specs = [
      { name: '保存 Key', btn: '#pi-save', result: '#pi-save-result', path: '/api/pi/config', fields: { '#pi-key': 'sb_publishable_mock' } },
      { name: '登录', btn: '#pi-signin', result: '#pi-login-result', path: '/api/pi/login', fields: { '#pi-email': 'mock@example.invalid', '#pi-password': 'mock-pass-123' } },
      { name: '注册', btn: '#pi-signup', result: '#pi-login-result', path: '/api/pi/signup', fields: { '#pi-email': 'mock@example.invalid', '#pi-password': 'mock-pass-123' } },
      { name: '同步', btn: '#pi-sync', result: '#pi-sync-result', path: '/api/pi/sync', fields: {} },
      { name: '退出登录', btn: '#pi-signout', result: '#pi-sync-result', path: '/api/pi/logout', fields: {} },
    ];
    const tick = () => new Promise((r) => setTimeout(r, 0));
    const settle = async () => { await tick(); await tick(); };
    const problems = [];
    const saved = specs.map((s) => ({
      fields: Object.fromEntries(Object.keys(s.fields).map((id) => [id, document.querySelector(id).value])),
      result: { text: document.querySelector(s.result).textContent, cls: document.querySelector(s.result).className },
    }));
    try {
      for (const [index, spec] of specs.entries()) {
        const btn = document.querySelector(spec.btn), res = document.querySelector(spec.result);
        const calls = [], pending = [];
        btn.disabled = false;
        api = (path, body, ...args) => path === spec.path
          ? new Promise((resolve, reject) => { calls.push({ path, body }); pending.push({ resolve, reject }); })
          : old.api(path, body, ...args);
        for (const [id, value] of Object.entries(spec.fields)) document.querySelector(id).value = value;
        btn.click(); btn.click(); await tick();
        if (calls.length !== 1) problems.push(`${spec.name}：等待中连续点击提交了 ${calls.length} 次（应为 1 次）`);
        if (!btn.disabled) problems.push(`${spec.name}：提交后按钮没有禁用，等待态缺失`);
        if (res.textContent !== '请稍候…') problems.push(`${spec.name}：等待时结果区显示“${res.textContent}”（应为“请稍候…”）`);
        btn.click(); await tick();
        if (calls.length !== 1) problems.push(`${spec.name}：等待中再次点击后共提交 ${calls.length} 次（应为 1 次）`);
        while (pending.length) pending.shift().reject(new Error('模拟失败'));
        await settle();
        if (res.textContent !== '模拟失败') problems.push(`${spec.name}：失败后结果区显示“${res.textContent}”（应为失败原因）`);
        if (!res.className.includes('neg')) problems.push(`${spec.name}：失败后结果区没有错误样式`);
        if (btn.disabled) problems.push(`${spec.name}：失败后按钮仍禁用`);
        for (const [id, value] of Object.entries(spec.fields)) {
          if (document.querySelector(id).value !== value) problems.push(`${spec.name}：失败后 ${id} 的输入被清空或改动`);
        }
        for (const [id, value] of Object.entries(saved[index].fields)) document.querySelector(id).value = value;
        res.textContent = saved[index].result.text; res.className = saved[index].result.cls;
      }
      return problems;
    } finally {
      api = old.api;
      for (const [index, spec] of specs.entries()) {
        for (const [id, value] of Object.entries(saved[index].fields)) document.querySelector(id).value = value;
        const res = document.querySelector(spec.result);
        res.textContent = saved[index].result.text; res.className = saved[index].result.cls;
      }
    }
  }));

  issues.push(...await runSuite(page, width, '试听语音', async () => {
    const old = { api, Audio: window.Audio };
    const btn = document.querySelector('#v-note-test');
    const res = document.querySelector('#v-note-result');
    const calls = [], pending = [], problems = [];
    const tick = () => new Promise((r) => setTimeout(r, 0));
    const settle = async () => { await tick(); await tick(); };
    const oldRes = { text: res.textContent, cls: res.className, busy: res.dataset.busy };
    window.Audio = class { async play() {} };
    api = (path, body, ...args) => path === '/api/voice/note-test'
      ? new Promise((resolve, reject) => { calls.push({ path, body }); pending.push({ resolve, reject }); })
      : old.api(path, body, ...args);
    try {
      btn.click(); btn.click(); await tick();
      if (calls.length !== 1) problems.push(`等待中连续点击提交了 ${calls.length} 次（应为 1 次）`);
      if (!btn.disabled) problems.push('提交后按钮没有禁用，等待态缺失');
      if (res.textContent !== '正在生成试听语音…') problems.push(`等待时显示“${res.textContent}”（应为“正在生成试听语音…”）`);
      if (res.dataset.busy !== '1') problems.push('等待时没有标记 busy');
      btn.click(); await tick();
      if (calls.length !== 1) problems.push(`等待中再次点击后共提交 ${calls.length} 次（应为 1 次）`);
      while (pending.length) pending.shift().reject(new Error('模拟录音失败'));
      await settle();
      if (res.textContent !== '没录成：模拟录音失败') problems.push(`失败后显示“${res.textContent}”（应为“没录成：模拟录音失败”）`);
      if (!res.className.includes('neg')) problems.push('失败后结果没有错误样式');
      if (btn.disabled) problems.push('失败后按钮仍禁用，无法重试');
      if (res.dataset.busy) problems.push('失败后 busy 标记没有清除');
      const beforeRetry = calls.length;
      btn.click(); btn.click(); await tick();
      if (calls.length - beforeRetry !== 1) problems.push(`重试的连续点击提交了 ${calls.length - beforeRetry} 次（应为 1 次）`);
      while (pending.length) pending.shift().resolve({ ok: true, seconds: 2, file: 'mock.wav' });
      await settle();
      if (res.textContent !== '已生成试听语音（2 秒）') problems.push(`成功后显示“${res.textContent}”（应为“已生成试听语音（2 秒）”）`);
      if (!res.className.includes('ok')) problems.push('成功后结果没有成功样式');
      if (btn.disabled) problems.push('成功后按钮仍禁用');
      if (res.dataset.busy) problems.push('成功后 busy 标记没有清除');
      window.Audio = class { async play() { throw new Error('模拟拒绝播放'); } };
      btn.click();
      pending.shift().resolve({ ok: true, seconds: 2, file: 'mock.wav' });
      await settle();
      if (!res.textContent.includes('播放失败') || !res.classList.contains('neg')) problems.push('播放被拒后未提示播放失败');
      return problems;
    } finally {
      while (pending.length) pending.shift().reject(new Error('模拟：测试结束'));
      await tick();
      api = old.api; window.Audio = old.Audio; btn.disabled = false;
      res.textContent = oldRes.text; res.className = oldRes.cls;
      if (oldRes.busy === undefined) delete res.dataset.busy; else res.dataset.busy = oldRes.busy;
    }
  }));

  issues.push(...await runSuite(page, width, '获取模型列表与下方测试按钮', async () => {
    const old = { api };
    const fetchBtn = document.querySelector('#fetch-models'), hint = document.querySelector('#models-hint');
    const testBtn = document.querySelector('#test-btn'), testRes = document.querySelector('#test-result');
    const baseInput = document.querySelector('#f-base-url'), modelInput = document.querySelector('#f-model');
    const oldFields = { base: baseInput.value, model: modelInput.value };
    const oldHint = { text: hint.textContent, cls: hint.className };
    const calls = [], pending = [], problems = [];
    const tick = () => new Promise((r) => setTimeout(r, 0));
    const settle = async () => { await tick(); await tick(); };
    const edit = (el, value) => { el.value = value; el.dispatchEvent(new Event('input', { bubbles: true })); };
    api = (path, body, ...args) => ['/api/models', '/api/test'].includes(path)
      ? new Promise((resolve, reject) => { calls.push({ path, body }); pending.push({ resolve, reject }); })
      : old.api(path, body, ...args);
    try {
      edit(baseInput, 'https://mock.example.invalid/v1'); edit(modelInput, 'mock-model');
      const beforeFetch = calls.filter((c) => c.path === '/api/models').length;
      fetchBtn.click(); fetchBtn.click(); await tick();
      const fetchCalls = calls.filter((c) => c.path === '/api/models').length - beforeFetch;
      if (fetchCalls !== 1) problems.push(`获取模型列表：等待中连续点击提交了 ${fetchCalls} 次（应为 1 次）`);
      if (!fetchBtn.disabled) problems.push('获取模型列表：提交后按钮没有禁用，等待态缺失');
      if (hint.textContent !== '正在获取模型列表…') problems.push(`获取模型列表：等待时显示“${hint.textContent}”（应为“正在获取模型列表…”）`);
      fetchBtn.click(); await tick();
      if (calls.filter((c) => c.path === '/api/models').length - beforeFetch !== 1) problems.push('获取模型列表：等待中再次点击又提交了请求');
      while (pending.length) pending.shift().reject(new Error('模拟获取失败'));
      await settle();
      if (hint.textContent !== '模拟获取失败') problems.push(`获取模型列表：失败后显示“${hint.textContent}”（应为失败原因）`);
      if (!hint.className.includes('err')) problems.push('获取模型列表：失败后没有错误样式');
      if (fetchBtn.disabled) problems.push('获取模型列表：失败后按钮仍禁用');
      const beforeTest = calls.filter((c) => c.path === '/api/test').length;
      testBtn.click(); testBtn.click(); await tick();
      const testCalls = calls.filter((c) => c.path === '/api/test').length - beforeTest;
      if (testCalls !== 1) problems.push(`下方测试连接：等待中连续点击提交了 ${testCalls} 次（应为 1 次）`);
      if (!testBtn.disabled) problems.push('下方测试连接：提交后按钮没有禁用，等待态缺失');
      if (testRes.textContent !== '正在测试…') problems.push(`下方测试连接：等待时显示“${testRes.textContent}”（应为“正在测试…”）`);
      testBtn.click(); await tick();
      if (calls.filter((c) => c.path === '/api/test').length - beforeTest !== 1) problems.push('下方测试连接：等待中再次点击又提交了请求');
      while (pending.length) pending.shift().reject(new Error('模拟测试失败'));
      await settle();
      if (testRes.textContent !== '✗ 模拟测试失败') problems.push(`下方测试连接：失败后显示“${testRes.textContent}”（应为“✗ 模拟测试失败”）`);
      if (!testRes.className.includes('err')) problems.push('下方测试连接：失败后没有错误样式');
      if (testBtn.disabled) problems.push('下方测试连接：失败后按钮仍禁用');
      return problems;
    } finally {
      while (pending.length) pending.shift().reject(new Error('模拟：测试结束'));
      await tick();
      api = old.api;
      invalidateModelList(); invalidateModelTest();
      baseInput.value = oldFields.base; modelInput.value = oldFields.model;
      hint.textContent = oldHint.text; hint.className = oldHint.cls;
    }
  }));

  return issues;
}
