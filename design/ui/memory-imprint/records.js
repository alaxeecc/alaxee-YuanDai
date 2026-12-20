// 纯读取投影；tasks 由调用方提供，不反查全量对话。
(() => {
  const groups = {episode:'聊过的事',self:'她自己',lesson:'她学到的',knowledge:'网上学会的'};
  const group = m => groups[m.kind] || '关于你';
  const state = m => m.info?.state || (m.status === 'active' ? 'active' : 'denied');
  const guess = m => group(m) === '关于你' && m.source === 'agent_inferred';
  function project({memories, speakers = {}, tasks = []}) {
    const byId = new Map(memories.map(m => [m.id,m]));
    const active = memories.filter(m => state(m) === 'active');
    const turns = tasks.flatMap(task => {
      const ids = task.events?.find(e => e.type === 'task.started')?.data?.memories;
      return Array.isArray(ids) ? [{...task, ids}] : [];
    });
    function chapters(id) {
      const current = byId.get(id);
      if (!current || state(current) !== 'active') return [];
      const chain = [], seen = new Set();
      let m = current;
      while (m && !seen.has(m.id)) {
        seen.add(m.id);
        chain.unshift({m, speaker: m.evidence && speakers[m.id], old:m !== current});
        const prev = byId.get(m.replaces);
        if (!prev || state(prev) !== 'corrected' || prev.info.into !== m.id) break;
        m = prev;
      }
      chain.forEach((step,i) => step.label = i ? '更正' : step.old ? '初记' : '记下');
      for (const turn of turns) if (turn.ids.includes(id)) chain.push({m:current,turn,label:'这次回答'});
      return chain;
    }
    function match(id, search) {
      const words = search.trim().toLowerCase().split(/\s+/);
      return chapters(id).findIndex(({m,turn}) => {
        const text = (turn ? [turn.question,turn.reply] : [m.content,m.evidence,...m.tags||[]]).join(' ').toLowerCase();
        return words.every(w => text.includes(w));
      });
    }
    return {active,byId,chapters,match};
  }
  window.ImprintRecords = {project, state, group, guess};
})();
