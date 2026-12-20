// 状态文案回归：明确区分“失败”“未确认”“待同步”和“已生效”，全部用页面内 mock，不连接真实服务。
// 由 run_isolated_layout.py --interaction-audit 驱动；每个用例 finally 恢复替换过的全局函数和 DOM。

async function runSuite(page, width, name, fn) {
  try {
    const problems = await page.evaluate(fn);
    return (problems || []).map((p) => `${width}px：${name}：${p}`);
  } catch (e) {
    return [`${width}px：${name} 检查未能执行：${e.message}`];
  }
}

export async function auditStatusCopy(page, width) {
  await page.waitForFunction(() => typeof api === 'function' && typeof toast === 'function'
    && typeof postJson === 'function' && typeof fillSettings === 'function'
    && document.querySelector('#test-btn') && document.querySelector('#model-switch-check')
    && document.querySelector('#pi-sync') && document.querySelector('#pi-status')
    && document.querySelector('#v-preview') && document.querySelector('#v-result')
    && document.querySelector('#voice-install-check') && document.querySelector('#voice-install-text')
    && document.querySelector('#memory-add-status') && document.querySelector('#memory-action-status')
    && document.querySelector('#memory-submit'), { timeout: 20000 });
  const issues = [];

  issues.push(...await runSuite(page, width, '测试连接状态分类', async () => {
    const old = { api, probeBody };
    const btn = document.querySelector('#test-btn'), out = document.querySelector('#test-result');
    const oldOut = { text: out.textContent, cls: out.className };
    const pending = [], problems = [];
    const tick = () => new Promise((r) => setTimeout(r, 0));
    const settle = async () => { await tick(); await tick(); };
    const fire = (err) => { while (pending.length) pending.shift().reject(err); };
    const check = async (error, expected, label, definite) => {
      fillSettings(true);
      probeBody = () => ({ provider: state.settings.provider, name: 'Mock', base_url: 'https://mock.invalid/v1', model: 'mock-model', api_key: '' });
      btn.click(); await tick();
      if (out.textContent !== '正在测试…') problems.push(`${label}：等待时显示“${out.textContent}”（应为“正在测试…”）`);
      fire(error); await settle();
      if (!out.textContent.includes(expected)) problems.push(`${label}：显示“${out.textContent}”（应包含“${expected}”）`);
      if (!out.textContent.includes(error.message)) problems.push(`${label}：显示“${out.textContent}”（应保留失败原因）`);
      if (definite && !out.className.includes('err')) problems.push(`${label}：明确失败没有使用错误样式`);
      if (!definite && (out.className.includes('err') || out.className.includes('neg'))) problems.push(`${label}：未确认结果不应使用确定失败样式`);
    };
    api = (path, body, ...args) => path === '/api/test'
      ? new Promise((resolve, reject) => { pending.push({ resolve, reject }); })
      : old.api(path, body, ...args);
    try {
      const clientErr = new Error('模拟参数错误'); clientErr.status = 400;
      await check(clientErr, '✗ 模拟参数错误', '4xx', true);
      const serverErr = new Error('模拟服务错误'); serverErr.status = 500;
      await check(serverErr, '未确认', '5xx', false);
      const networkErr = new Error('模拟断线'); networkErr.unknown = true;
      await check(networkErr, '未确认', '断线', false);
      return problems;
    } finally {
      fire(new Error('模拟：测试结束')); await tick();
      api = old.api; probeBody = old.probeBody; invalidateModelTest();
      out.textContent = oldOut.text; out.className = oldOut.cls;
    }
  }));

  issues.push(...await runSuite(page, width, '模型切换复核状态', async () => {
    const old = { api, toast, state };
    const btn = document.querySelector('#model-switch-check'), out = document.querySelector('#model-switch-status');
    const feedback = document.querySelector('#model-switch-feedback');
    const oldState = { text: out.textContent, hidden: feedback.hidden, uncertain: modelSwitchUncertain, pending: modelSwitchPending };
    const pending = [], toasts = [], problems = [];
    const tick = () => new Promise((r) => setTimeout(r, 0));
    const settle = async () => { await tick(); await tick(); };
    api = (path, body, ...args) => path === '/api/state'
      ? new Promise((resolve, reject) => { pending.push({ resolve, reject }); })
      : old.api(path, body, ...args);
    toast = (text, isErr) => { toasts.push({ text, isErr }); };
    try {
      modelSwitchUncertain = true; modelSwitchPending = false; modelSwitchControls();
      btn.click(); await tick();
      if (out.textContent !== '正在读取模型状态…') problems.push(`等待时显示“${out.textContent}”（应为“正在读取模型状态…”）`);
      const err = new Error('模拟状态读取失败'); err.status = 500;
      while (pending.length) pending.shift().reject(err);
      await settle();
      if (!out.textContent.includes('模拟状态读取失败')) problems.push(`读取失败后显示“${out.textContent}”（应保留失败原因）`);
      if (!out.textContent.includes('仍未确认')) problems.push(`读取失败后显示“${out.textContent}”（应说明仍未确认）`);
      if (!modelSwitchUncertain) problems.push('读取失败后丢失了未确认状态');
      if (!toasts.some((t) => t.isErr && t.text.includes('模拟状态读取失败'))) problems.push('读取失败后没有提示原因');
      return problems;
    } finally {
      while (pending.length) pending.shift().reject(new Error('模拟：测试结束'));
      await tick();
      api = old.api; toast = old.toast; state = old.state;
      modelSwitchUncertain = oldState.uncertain; modelSwitchPending = oldState.pending;
      out.textContent = oldState.text; feedback.hidden = oldState.hidden; modelSwitchControls();
    }
  }));

  issues.push(...await runSuite(page, width, '模型设置保存失败分类', async () => {
    const old = { api, fetchModels, toast, operation: modelSettingsOperation, previous: modelSettingsPreviousProviders };
    const btn = document.querySelector('#save-btn'), status = document.querySelector('#model-save-status');
    const feedback = document.querySelector('#model-save-feedback');
    const oldStatus = status.textContent, oldHidden = feedback.hidden;
    const pending = [], toasts = [], problems = [];
    const tick = () => new Promise((r) => setTimeout(r, 0));
    const settle = async () => { await tick(); await tick(); await tick(); };
    api = (path, body, ...args) => path === '/api/settings'
      ? new Promise((resolve, reject) => { pending.push({ resolve, reject }); })
      : old.api(path, body, ...args);
    fetchModels = () => {};
    toast = (text, isErr) => { toasts.push({ text, isErr }); };
    try {
      fillSettings(true); selectProvider('custom', false);
      for (const [id, value] of Object.entries({ '#f-base-url': 'https://mock.invalid/v1', '#f-name': '模拟接口', '#f-model': 'mock-model', '#f-api-key': '模拟密钥' })) {
        const el = document.querySelector(id); el.value = value; el.dispatchEvent(new Event('input', { bubbles: true }));
      }
      btn.click(); await tick();
      const err = new Error('模拟参数被拒绝'); err.status = 400;
      while (pending.length) pending.shift().reject(err);
      await settle();
      if (!status.textContent.includes('模拟参数被拒绝')) problems.push(`确定失败后显示“${status.textContent}”（应保留失败原因）`);
      if (!feedback.hidden) problems.push('确定失败后仍显示未确认状态的重新读取框');
      if (document.querySelector('#save-btn').disabled) problems.push('确定失败后仍禁止直接重试');
      if (!toasts.some((t) => t.isErr && t.text.includes('模拟参数被拒绝'))) problems.push('确定失败后没有提示原因');
      return problems;
    } finally {
      while (pending.length) pending.shift().reject(new Error('模拟：测试结束'));
      await tick();
      api = old.api; fetchModels = old.fetchModels; toast = old.toast;
      modelSettingsOperation = old.operation; modelSettingsPreviousProviders = old.previous;
      modelSettingsPending = false; modelSettingsUncertain = false; modelSettingsChecked = false;
      fillSettings(true); updateSidebar(); modelSettingsControls();
      status.textContent = oldStatus; feedback.hidden = oldHidden;
    }
  }));

  issues.push(...await runSuite(page, width, '云端账号状态', async () => {
    const old = { api, toast, renderPI, loadPI };
    const realLoadPI = loadPI;
    const status = document.querySelector('#pi-status'), result = document.querySelector('#pi-sync-result');
    const btn = document.querySelector('#pi-sync');
    const oldStatus = { text: status.textContent, cls: status.className };
    const oldResult = { text: result.textContent, cls: result.className };
    const pending = [], toasts = [], problems = [];
    const tick = () => new Promise((r) => setTimeout(r, 0));
    const settle = async () => { await tick(); await tick(); };
    api = (path, body, ...args) => path === '/api/pi/sync'
      ? new Promise((resolve, reject) => { pending.push({ resolve, reject }); })
      : path === '/api/pi' ? Promise.reject(new Error('模拟账号读取失败')) : old.api(path, body, ...args);
    toast = (text, isErr) => { toasts.push({ text, isErr }); };
    renderPI = () => {}; loadPI = () => {};
    try {
      status.className = 'pi-status ok'; status.textContent = '已经成功';
      await realLoadPI();
      if (status.className.includes('ok')) problems.push('读取失败后仍保留绿色成功样式');
      if (!status.textContent.includes('模拟账号读取失败')) problems.push(`读取失败后显示“${status.textContent}”（应保留失败原因）`);

      btn.disabled = false;
      btn.click(); await tick();
      if (result.textContent !== '请稍候…') problems.push(`同步等待时显示“${result.textContent}”（应为“请稍候…”）`);
      const err = new Error('模拟同步中断'); err.status = 500;
      while (pending.length) pending.shift().reject(err);
      await settle();
      if (!result.textContent.includes('未确认')) problems.push(`同步结果不明时显示“${result.textContent}”（应说明未确认）`);
      if (result.className.includes('neg')) problems.push('同步结果不明时使用了确定失败样式');
      if (!toasts.some((t) => t.isErr && t.text.includes('模拟同步中断'))) problems.push('同步结果不明时没有提示原因');

      result.textContent = ''; result.className = 'test-result'; btn.disabled = false;
      btn.click(); await tick();
      while (pending.length) pending.shift().resolve({ last_error: '模拟云端拒绝', pending: 2, tasks_unsent: 1 });
      await settle();
      if (!result.textContent.includes('失败') || !result.textContent.includes('模拟云端拒绝')) problems.push(`同步明确失败时显示“${result.textContent}”（应显示“同步失败：原因”）`);
      if (!result.className.includes('neg')) problems.push('同步明确失败时没有错误样式');

      result.textContent = ''; result.className = 'test-result'; btn.disabled = false;
      btn.click(); await tick();
      while (pending.length) pending.shift().resolve({ last_error: '', pending: 2, tasks_unsent: 1 });
      await settle();
      if (!result.textContent.includes('待同步')) problems.push(`还有 2 条记忆和 1 个任务待同步时显示“${result.textContent}”（不能说“已同步”）`);
      if (result.className.includes('ok')) problems.push('有待同步内容时不应显示成功样式');
      return problems;
    } finally {
      while (pending.length) pending.shift().reject(new Error('模拟：测试结束'));
      await tick();
      api = old.api; toast = old.toast; renderPI = old.renderPI; loadPI = old.loadPI;
      status.textContent = oldStatus.text; status.className = oldStatus.cls;
      result.textContent = oldResult.text; result.className = oldResult.cls; btn.disabled = false;
    }
  }));

  issues.push(...await runSuite(page, width, '工作文件夹状态', async () => {
    const old = { api, toast, wsUncertain };
    const msg = document.querySelector('#ws-msg');
    const oldMsg = { text: msg.textContent, cls: msg.className };
    const pending = [], toasts = [], problems = [];
    const tick = () => new Promise((r) => setTimeout(r, 0));
    const settle = async () => { await tick(); await tick(); };
    api = (path, body, ...args) => path === '/api/workspace'
      ? new Promise((resolve, reject) => { pending.push({ resolve, reject }); })
      : old.api(path, body, ...args);
    toast = (text, isErr) => { toasts.push({ text, isErr }); };
    try {
      msg.textContent = ''; msg.className = 'test-result';
      wsUncertain = true;
      $('#ws-check').click(); await tick();
      const err = new Error('模拟读取被拒绝'); err.status = 403;
      while (pending.length) pending.shift().reject(err);
      await settle();
      if (!msg.textContent.includes('模拟读取被拒绝')) problems.push(`复核失败后显示“${msg.textContent}”（应保留失败原因）`);
      if (!msg.textContent.includes('仍未确认')) problems.push(`复核失败后显示“${msg.textContent}”（应说明仍未确认）`);
      if (!toasts.some((t) => t.isErr && t.text.includes('模拟读取被拒绝'))) problems.push('复核失败后没有提示原因');
      return problems;
    } finally {
      while (pending.length) pending.shift().reject(new Error('模拟：测试结束'));
      await tick();
      api = old.api; toast = old.toast; wsUncertain = old.wsUncertain; wsChecking = false; wsTidyControls(false);
      msg.textContent = oldMsg.text; msg.className = oldMsg.cls;
    }
  }));

  issues.push(...await runSuite(page, width, '语音设置与通话状态', async () => {
    const old = { api, toast, fetch: window.fetch, saveVoice, operationUncertain: voiceOperationUncertain };
    const btn = document.querySelector('#v-preview'), result = document.querySelector('#v-result');
    const check = document.querySelector('#voice-install-check'), installText = document.querySelector('#voice-install-text');
    const oldResult = { text: result.textContent, cls: result.className };
    const oldInstall = installText.textContent;
    const pending = [], toasts = [], problems = [];
    const tick = () => new Promise((r) => setTimeout(r, 0));
    const settle = async () => { await tick(); await tick(); };
    const err = new Error('模拟组件状态读取失败'); err.unknown = true;
    api = (path, body, ...args) => path === '/api/voice' && args[1] === 15000
      ? Promise.reject(err)
      : old.api(path, body, ...args);
    const previewErr = new Error('模拟断线'); previewErr.unknown = true;
    window.fetch = (path, ...args) => String(path).startsWith('/api/voice/preview')
      ? Promise.reject(previewErr)
      : old.fetch(path, ...args);
    saveVoice = () => Promise.resolve({ problems: [], settings: {} });
    toast = (text, isErr) => { toasts.push({ text, isErr }); };
    try {
      voiceOperationUncertain = false;
      btn.disabled = false; btn.click(); await tick();
      if (!result.textContent.includes('未确认')) problems.push(`语音试听断线后显示“${result.textContent}”（应说明未确认）`);
      if (result.className.includes('neg')) problems.push('语音试听断线后使用了确定失败样式');
      if (!toasts.some((t) => t.isErr && t.text.includes('模拟断线'))) problems.push('语音试听断线后没有提示原因');

      voiceInstallUncertain = true; voiceInstallChecking = false; voiceInstallControls();
      check.click(); await settle();
      if (!installText.textContent.includes('模拟组件状态读取失败')) problems.push(`组件复核失败后显示“${installText.textContent}”（应保留失败原因）`);
      if (!installText.textContent.includes('仍未确认')) problems.push(`组件复核失败后显示“${installText.textContent}”（应说明仍未确认）`);
      return problems;
    } finally {
      await tick();
      api = old.api; window.fetch = old.fetch; toast = old.toast; saveVoice = old.saveVoice;
      btn.disabled = false; result.textContent = oldResult.text; result.className = oldResult.cls;
      voiceOperationUncertain = old.operationUncertain; voiceInstallUncertain = false; voiceInstallChecking = false;
      installText.textContent = oldInstall; voiceInstallControls();
    }
  }));

  issues.push(...await runSuite(page, width, '记忆状态', async () => {
    const old = { api, toast, postJson, loadMemories, memoryActionUncertain };
    const add = document.querySelector('#memory-submit'), addStatus = document.querySelector('#memory-add-status');
    const actionStatus = document.querySelector('#memory-action-status');
    const content = document.querySelector('#memory-content'), kind = document.querySelector('#memory-kind');
    const oldAdd = { text: addStatus.textContent, content: content.value, kind: kind.value };
    const oldAction = actionStatus.textContent;
    const pendingApi = [], pendingPost = [], toasts = [], problems = [];
    const tick = () => new Promise((r) => setTimeout(r, 0));
    const settle = async () => { await tick(); await tick(); };
    api = (path, body, ...args) => path === '/api/memories'
      ? new Promise((resolve, reject) => { pendingApi.push({ resolve, reject }); })
      : old.api(path, body, ...args);
    postJson = (path, body) => path === '/api/memories/mock/take-back'
      ? new Promise((resolve, reject) => { pendingPost.push({ resolve, reject }); })
      : old.postJson(path, body);
    loadMemories = () => Promise.resolve(true);
    toast = (text, isErr) => { toasts.push({ text, isErr }); };
    try {
      content.value = '模拟提交内容'; kind.value = 'note';
      add.click(); await tick();
      const bad = new Error('模拟请求缺少模型'); bad.status = 400;
      while (pendingApi.length) pendingApi.shift().reject(bad);
      await settle();
      if (!addStatus.textContent.includes('失败')) problems.push(`记忆提交确定失败时显示“${addStatus.textContent}”（应说明失败）`);
      if (addStatus.textContent.includes('未确认')) problems.push(`记忆提交确定失败时显示“${addStatus.textContent}”（不应说未确认）`);
      if (!addStatus.textContent.includes('模拟提交内容')) problems.push('记忆提交失败后没有保留提交内容');
      if (!toasts.some((t) => t.isErr && t.text.includes('模拟请求缺少模型'))) problems.push('记忆提交失败后没有提示原因');

      content.value = '模拟提交内容'; kind.value = 'note';
      memoryAddPending = false; memoryAddUncertain = false; addStatus.textContent = '';
      add.click(); await tick();
      const networkErr = new Error('模拟断线'); networkErr.unknown = true;
      while (pendingApi.length) pendingApi.shift().reject(networkErr);
      await settle();
      if (!addStatus.textContent.includes('未确认')) problems.push(`记忆提交结果不明时显示“${addStatus.textContent}”（应说明未确认）`);
      if (!addStatus.textContent.includes('模拟提交内容')) problems.push('记忆提交结果不明后没有保留提交内容');
      if (!toasts.some((t) => t.isErr && t.text.includes('模拟断线'))) problems.push('记忆提交结果不明时没有提示原因');

      memoryActionUncertain = false; memoryActionPending = false; actionStatus.textContent = '';
      const action = memoryRecordAction('找回', async () => {
        await postJson('/api/memories/mock/take-back', {});
        toast('已找回，记忆里又有这一条了');
      });
      await tick();
      const missing = new Error('记忆不存在'); missing.status = 404;
      while (pendingPost.length) pendingPost.shift().reject(missing);
      await action;
      await settle();
      if (!actionStatus.textContent.includes('失败')) problems.push(`记忆操作确定失败时显示“${actionStatus.textContent}”（应说明失败）`);
      if (!actionStatus.textContent.includes('记忆不存在')) problems.push(`记忆操作确定失败时显示“${actionStatus.textContent}”（应保留失败原因）`);
      if (memoryActionUncertain) problems.push('记忆操作确定失败后被误标为结果未确认');
      return problems;
    } finally {
      while (pendingApi.length) pendingApi.shift().reject(new Error('模拟：测试结束'));
      while (pendingPost.length) pendingPost.shift().reject(new Error('模拟：测试结束'));
      await tick();
      api = old.api; toast = old.toast; postJson = old.postJson; loadMemories = old.loadMemories;
      content.value = oldAdd.content; kind.value = oldAdd.kind; addStatus.textContent = oldAdd.text;
      actionStatus.textContent = oldAction;
      memoryAddPending = false; memoryAddUncertain = false; memoryAddControls();
      memoryActionPending = false; memoryActionUncertain = old.memoryActionUncertain; memoryActionControls();
    }
  }));

  return issues;
}
