// 比较三种无框处理。以同一动画为底，避免把不同动作相位当作造型差异。
const marks = new Map();
function logo(name, version = 'soft') {
  const key = `${name}/${version}`;
  if (marks.has(key)) return marks.get(key);
  const doc = new DOMParser().parseFromString(art.icons[name], 'image/svg+xml');
  if (version !== 'v7') doc.querySelector('#bare rect:not([filter])').remove();
  if (version === 'soft') {
    const ns = 'http://www.w3.org/2000/svg';
    const arc = doc.querySelector('path[d^="M56 17"][stroke="#FFF"]');
    const gradient = doc.createElementNS(ns,'linearGradient');
    gradient.id = 'lunar-rim';
    gradient.setAttribute('x2','0'); gradient.setAttribute('y2','1');
    for (const [offset, opacity] of [[0,0],[.38,.68],[.72,.37],[1,0]]) {
      const stop = doc.createElementNS(ns,'stop');
      stop.setAttribute('offset',offset);
      stop.setAttribute('stop-color',name.startsWith('night') ? '#ffeaf3' : '#fff3df');
      stop.setAttribute('stop-opacity',opacity); gradient.append(stop);
    }
    doc.querySelector('defs').append(gradient);
    arc.setAttribute('stroke','url(#lunar-rim)');
    const outer = doc.querySelector('g[mask="url(#bare)"]');
    const scene = doc.getElementById(outer.querySelector('use').getAttribute('href').slice(1));
    const moon = scene.querySelector('use[href="#cres"]');
    // 保留层叠顺序，月亮前后的星尘、云、极光仍各自淡出到原来的边界。
    outer.removeAttribute('mask');
    let layer = null;
    for (const node of [...scene.children]) {
      if (node.contains(moon) || node.contains(arc) || node.localName.startsWith('animate')) {
        layer = null; continue;
      }
      if (!layer) {
        layer = doc.createElementNS(ns,'g'); layer.setAttribute('mask','url(#bare)');
        scene.insertBefore(layer,node);
      }
      layer.append(node);
    }
  }
  const url = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(new XMLSerializer().serializeToString(doc));
  marks.set(key,url);
  return url;
}
