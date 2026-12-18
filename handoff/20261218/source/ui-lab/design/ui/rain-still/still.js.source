(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const ref = $('reference');
  const refNote = $('detailNote').textContent;
  const modes = document.querySelectorAll('[data-view]');
  const starts = {left: 64, right: 608};
  // Coordinates on the wide plate. These are staging marks, not detected features.
  const spots = {eyes: [920, 230], hands: [860, 490]};
  let image = ref, view = 'wide';

  // Crop once before taking either 16:9 aperture. Do not round the sampling box.
  function crop() {
    const fraction = Number($('pan').value) / 100;
    const {width, height} = image;
    const w = Math.min(width, height * 8 / 3), h = w * 3 / 8;
    return {x: (width - w) * fraction, y: (height - h) * fraction, w, h};
  }

  function guides(ctx, side) {
    ctx.save();
    ctx.lineWidth = 2;
    ctx.strokeStyle = '#fff4de';
    ctx.shadowColor = '#17111d';
    ctx.shadowBlur = 5;
    ctx.font = '500 26px sans-serif';
    function label(text, x, y) {
      ctx.fillStyle = '#211928ec';
      ctx.fillRect(x, y, ctx.measureText(text).width + 28, 46);
      ctx.fillStyle = '#fff4de';
      ctx.fillText(text, x + 14, y + 32);
    }
    ctx.fillStyle = '#1914238c';
    ctx.setLineDash([12, 8]);
    if (side === 'wide') {
      const l = starts.left + 568, r = starts.right + 712;
      ctx.fillRect(0, 0, l, 720);
      ctx.fillRect(r, 0, 1920 - r, 720);
      ctx.beginPath();
      ctx.moveTo(l, 0); ctx.lineTo(l, 720);
      ctx.moveTo(r, 0); ctx.lineTo(r, 720);
      ctx.moveTo(l, 625); ctx.lineTo(r, 625);
      ctx.stroke();
      label('左侧面板止于 632', l - 256, 32);
      label('右侧面板始于 1320', r + 22, 32);
      label('输入上沿 625', 865, 643);
    } else {
      const left = side === 'left', panel = left ? 16 : 712;
      for (const box of [[panel, 78, 552, 626], [348, 625, 584, 59]]) {
        ctx.fillRect(...box);
        ctx.strokeRect(...box);
      }
      label(left ? '左停靠' : '右停靠', panel + 22, 98);
      label('单行输入', 573, 632);
      // Same head and book envelopes as Shot.boxes in the master shot.
      ctx.setLineDash([]);
      ctx.lineWidth = 3;
      for (const [x, y, w, h] of [[748, 38, 392, 368], [610, 337, 425, 270]]) {
        for (const dx of [0, w]) for (const dy of [0, h]) {
          const a = x + starts.left - starts[side] + dx, b = y + dy;
          ctx.beginPath();
          ctx.moveTo(a + (dx ? -26 : 26), b);
          ctx.lineTo(a, b); ctx.lineTo(a, b + (dy ? -26 : 26));
          ctx.stroke();
        }
      }
    }
    ctx.restore();
  }

  function show() {
    const {width, height} = image, {x, y, w, h} = crop();
    const wide = $('wide'), line = $('guide').checked;
    const ctx = wide.getContext('2d');
    ctx.clearRect(0, 0, 1920, 720);
    ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(image, x, y, w, h, 0, 0, 1920, 720);
    wide.hidden = view !== 'wide';
    $('stage').classList.toggle('pair', view === 'pair');
    for (const [side, start] of Object.entries(starts)) {
      const canvas = $(side), c = canvas.getContext('2d');
      canvas.hidden = view !== side && view !== 'pair';
      c.clearRect(0, 0, 1280, 720);
      c.drawImage(wide, start, 0, 1280, 720, 0, 0, 1280, 720);
      if (line) guides(c, side);
    }
    for (const [id, [cx, cy]] of Object.entries(spots)) {
      const {width: dw, height: dh} = $(id), c = $(id).getContext('2d');
      c.clearRect(0, 0, dw, dh);
      c.drawImage(wide, cx - dw/2, cy - dh/2, dw, dh, 0, 0, dw, dh);
    }
    if (line && !wide.hidden) guides(ctx, 'wide');
    for (const button of modes) button.setAttribute('aria-pressed', button.dataset.view === view);
    const excess = width !== w || height !== h;
    $('adjust').hidden = !excess;
    $('axis').textContent = height > h ? '上下取景' : '左右取景';
    $('reset').hidden = image === ref;
    $('source').textContent = image === ref ? '构图示意' : '本机样片';
    $('detailNote').textContent = image === ref ? refNote :
      '局部按预定位置截取，不自动识别眼睛和手。位置有偏差时，点「看原大」滚动查看。';
    const rect = [x, y, w, h].map(n => Number(n.toFixed(1)));
    $('cut').textContent = `${width} × ${height}` + (excess ?
      `　取 ${rect[2]} × ${rect[3]}，左 ${rect[0]}、上 ${rect[1]} px` : '') +
      (w < 1920 ? '　预览有放大，清晰度看原图。' : '');
    const clean = {
      wide: image === ref ? '只看取景和光向，不照搬画风、脸和手势。' : '先看眼神和托书的手，再切到左右对照。',
      pair: '先左停靠，后右停靠。看同一条红丝带有没有被裁掉。',
      left: '左停靠取底片横坐标 64 至 1344，人物在右。',
      right: '右停靠取底片横坐标 608 至 1888，人物在左。'
    };
    $('hint').textContent = !line ? clean[view] : view === 'wide' ?
      '头、手、书和灯罩留在中间，丝带在横线上方。切到左右对照看实际遮挡。' :
      '虚线框是面板和单行输入，四角短线标出头部、双手和书的位置。注意右停靠时的灯罩边缘。';
  }

  for (const button of modes) button.onclick = () => { view = button.dataset.view; show(); };
  $('guide').onchange = show;
  $('pan').oninput = show;
  $('centre').onclick = () => { $('pan').value = 50; show(); };
  function replace(next) {
    if (image !== ref) image.close();
    image = next;
    $('error').hidden = true;
    $('centre').click();
  }
  $('reset').onclick = () => replace(ref);
  $('pick').onclick = () => $('file').click();
  $('file').onchange = async () => {
    const file = $('file').files[0];
    $('file').value = '';
    if (!file) return;
    $('pick').disabled = $('reset').disabled = $('zoom').disabled = true;
    try {
      if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type)) throw new Error();
      if (file.size > 32 * 1024 * 1024) throw new RangeError();
      const bitmap = await createImageBitmap(file);
      if (bitmap.width * bitmap.height > 24000000 || Math.max(bitmap.width, bitmap.height) > 8192) {
        bitmap.close();
        throw new RangeError();
      }
      replace(bitmap);
    } catch (e) {
      $('error').textContent = e instanceof RangeError ?
        '图片过大。请用 32 MB、2400 万像素以内且长边不超过 8192 像素的副本。' :
        '未能打开这张图。请改选有效的 PNG、JPEG 或 WebP 静帧，当前画面未替换。';
      $('error').hidden = false;
    } finally {
      $('pick').disabled = $('reset').disabled = $('zoom').disabled = false;
    }
  };

  function centreOn([cx, cy]) {
    const box = $('scroll'), {x, y, w, h} = crop();
    box.scrollLeft = x + cx * w / 1920 - box.clientWidth / 2;
    box.scrollTop = y + cy * h / 720 - box.clientHeight / 2;
  }
  $('eyeSpot').onclick = () => centreOn(spots.eyes);
  $('handSpot').onclick = () => centreOn(spots.hands);
  $('zoom').onclick = () => {
    const original = $('original');
    original.width = image.width;
    original.height = image.height;
    original.getContext('2d').drawImage(image, 0, 0);
    $('original-title').textContent = `原图　${image.width} × ${image.height}`;
    $('loupe').showModal();
    centreOn(spots.eyes);
  };
  $('close').onclick = () => $('loupe').close();
  $('loupe').onclose = () => { $('original').width = $('original').height = 1; };

  const versions = {
    wide: [$('framing').textContent, $('proportion').textContent],
    cinema: ['一张横向 21:9 的写实电影剧照，单一连续空间，画面铺满。发顶在画高约 16% 处，眼睛在上三分之一附近，红丝带末端在画高约 78% 处。上下各多留一小条环境。',
      '例如 1680 × 720 会取中间的 1680 × 630。可以上下移，发顶和丝带都要留住。'],
    normal: ['一张横向 16:9 的写实电影剧照，单一连续空间，画面铺满。镜头退远，发顶在画高约 24% 处，眼睛约 38%，红丝带末端约 71%。发顶上方留约四分之一画高，丝带下方留近三成，不拍近景。',
      '例如 1920 × 1080 只取中间的 1920 × 720。发顶到丝带超过全高的三分之二就要退远重构。']
  };
  $('ratio').onchange = () => {
    [$('framing').textContent, $('proportion').textContent] = versions[$('ratio').value];
    $('copyStatus').textContent = '';
  };
  $('copy').onclick = async () => {
    const text = [...$('prompt').children].map(p => p.textContent).join('\n\n');
    try {
      await navigator.clipboard.writeText(text);
      $('copyStatus').textContent = '已复制这组提示词。';
    } catch {
      window.getSelection().selectAllChildren($('prompt'));
      $('copyStatus').textContent = '已选中提示词，用 Ctrl+C 或系统复制菜单复制。';
    }
  };

  $('save').href = ref.src;
  ref.decode().then(() => {
    ref.hidden = true;
    show();
    document.body.dataset.ready = 'yes';
  }).catch(() => {
    $('error').textContent = '未能加载构图。请打开离线单文件，或让构图 PNG 与本页在同一目录。';
    $('error').hidden = false;
  });
})();
