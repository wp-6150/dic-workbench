'use strict';
/* handout.js 拆分第 4/6 片（原文件第 695–881 行，逐字节搬过来）：拍照面板、照片分组与文件列表的 HTML。
   外壳仍是一个 IIFE —— 拆前这些名字都在同一个闭包里，拆后经 window.HDINT 一片递一片。 */
(function () {
  'use strict';
  /* 从 I 取回前面几片定义的名字（拆前它们就在同一个闭包里）。 */
  var I = window.HDINT;
  var $ = I.$, esc = I.esc, LAB_TITLE = I.LAB_TITLE;
  function capturePanelHTML(lab, labId) {
    var dis = lab ? '' : ' disabled';
    return '<div class="card"><div class="card-h"><h2>照片</h2>'
      + '<span class="spacer"></span><span class="badge muted">单机手动拍照</span></div>'
      + '<div class="card-b">'
      + '<p class="tiny muted" style="margin:0 0 10px">这一页只做两件事：建空文件夹、按目录数张数。'
      + '<b>它不控制相机，也不能标定</b> —— 真正的拍照与数据处理在旁边的「双目采集台」里，'
      + '下面直接嵌进来了，不用另开窗口。</p>'
      /* 建组前必须先说清棋盘格规格：标定程序要靠它把像素换算成毫米，
         没规格的照片拍得再多也解不出尺度。三样缺一不可（后端也会拦）。 */
      + '<div class="row" style="margin:0 0 8px;flex-wrap:wrap;align-items:center">'
      + '<span class="tiny">列方向内角点</span><input class="input mono" id="cap-bc-' + labId + '" placeholder="11" style="width:64px">'
      + '<span class="tiny">行方向内角点</span><input class="input mono" id="cap-br-' + labId + '" placeholder="8" style="width:64px">'
      + '<span class="tiny">方格边长 mm</span><input class="input mono" id="cap-sq-' + labId + '" placeholder="8" style="width:80px">'
      + '<span class="tiny muted">三样都要填 —— 内角点 = 格数减一</span></div>'
      + '<div class="row" style="margin:0 0 10px">'
      + '<button class="btn primary" id="cap-new-' + labId + '"' + dis + '>＋ 新建一组空文件夹</button>'
      + '<a class="btn" id="cap-goto-' + labId + '" target="_blank" rel="noopener">打开拍照（新窗口）</a>'
      + '<a class="btn" id="cap-proc-' + labId + '" target="_blank" rel="noopener">打数据处理（新窗口）</a>'
      + '<span class="tiny muted" id="cap-new-msg-' + labId + '">新建后两个文件夹里各写一份 board.json</span></div>'
      /* 一条实验的全部照片打包：发给同学用（共享方式：发 exe + 发 zip） */
      + (lab ? '<div class="row" style="margin:0 0 10px;flex-wrap:wrap;align-items:center">'
        + '<a class="btn" href="/api/labs/' + labId + '/captures/export">导出这条实验的全部照片（zip）</a>'
        + '<span class="tiny muted">包里含：左右照片原图、棋盘格规格、采集台数据、实验记录，解压即可看</span></div>'
        : '')
      + '<div class="row" style="margin:0 0 10px;flex-wrap:wrap;align-items:center">'
      + '<button class="btn sm primary" id="cap-svc-start-' + labId + '">启动采集台</button>'
      + '<button class="btn sm" id="cap-svc-reload-' + labId + '">重新加载画面</button>'
      + '<span class="tiny" id="cap-svc-state-' + labId + '">正在查采集台在不在跑…</span></div>'
      + '<p class="tiny muted" id="cap-svc-msg-' + labId + '" style="margin:0 0 10px"></p>'
      + '<div class="card-b" style="padding:0">'
      + '<div class="row" style="margin:0 0 8px">'
      + '<button class="btn sm primary" id="cap-tab-cap-' + labId + '">① 拍照</button>'
      + '<button class="btn sm" id="cap-tab-proc-' + labId + '">② 数据处理</button>'
      + '<span class="tiny muted">先拍照 → 再在这里做单目标定（左、右各一次）→ 最后才做双目</span></div>'
      + '<iframe id="cap-frame-' + labId + '" style="width:100%;height:760px;border:1px solid #e3e6ea;border-radius:8px;background:#fff"'
      + ' loading="lazy" title="双目采集台"></iframe>'
      + '<p class="tiny muted" style="margin:6px 0 0">上面这块嵌的是采集台（端口 8321）。'
      + '如果它是空白：说明采集台没在跑 —— <b>点上面的「启动采集台」</b>，由工作台在后台把它拉起来，'
      + '起来后点「重新加载画面」。原来的办法也还管用：直接双击 '
      + '<span class="mono">交付\\双目采集台-20261124\\0-启动-拍照与处理.bat</span>。</p>'
      + '</div>'
      + '</div></div>';
  }

  /* 采集台（另一进程、8321）的开关。三个接口只回同一套键：
     running / port_busy / url / pid / error / log_tail / ok / already / started。
     状态文字要讲人话，error 一律原样显示 —— 吞掉它就又变成"点了没反应"。 */
  function wireCaptureService(labId, host) {
    var stEl = $('#cap-svc-state-' + labId, host);
    var msgEl = $('#cap-svc-msg-' + labId, host);
    var btnStart = $('#cap-svc-start-' + labId, host);
    var btnReload = $('#cap-svc-reload-' + labId, host);
    var frame = $('#cap-frame-' + labId, host);
    var url = 'http://' + location.hostname + ':8321';

    function say(text, kind) {
      if (!stEl) return;
      stEl.textContent = text;
      stEl.className = 'tiny ' + (kind || 'muted');
    }
    function detail(text) {
      if (msgEl) msgEl.textContent = text || '';
    }
    function setBusy(busy) {
      if (btnStart) btnStart.disabled = !!busy;
      if (btnReload) btnReload.disabled = !!busy;
    }
    /* 重设 src 才真的重连（浏览器不会自己重试被拒绝的连接）；
       带上 ?t=时间戳 是躲缓存。停在「数据处理」页重载后还停在那一页。 */
    function reloadFrame() {
      if (!frame) return;
      var path = '/';
      try { path = (new URL(frame.src, location.href)).pathname || '/'; } catch (e) { path = '/'; }
      frame.src = url + path + '?t=' + Date.now();
    }
    function paint(d) {
      if (d.running && d.port_busy) say('采集台在跑（端口 8321，进程 ' + (d.pid || '?') + '）', 'muted');
      else if (d.running) say('采集台进程在跑，但端口 8321 还没起来 —— 多半是相机没就绪', 'warn');
      else if (d.port_busy) say('采集台已经在跑（端口 8321，不是工作台拉起的那个）—— 画面可以正常用', 'muted');
      else say('采集台没在跑 —— 点「启动采集台」把它拉起来', 'warn');
      if (btnStart) btnStart.disabled = !!(d.running || d.port_busy);
      detail('');
    }
    function askStatus() {
      return fetch('/api/capture/status').then(function (r) { return r.json(); })
        .then(function (d) {
          paint(d);
          /* 进页面时采集台已经在跑，直接把画面接上（重设 src 是为了拿掉上次留下的死连接）。 */
          if (d.running) reloadFrame();
        })
        .catch(function () { say('查不到采集台状态 —— 工作台自己可能出问题了，刷新一次页面试试', 'warn'); });
    }

    if (btnReload) btnReload.addEventListener('click', function () {
      reloadFrame();
      say('画面已重新加载 —— 还白就说明采集台没在跑，点「启动采集台」', 'muted');
    });
    if (btnStart) btnStart.addEventListener('click', function () {
      setBusy(true);
      say('正在启动采集台…（要扫相机，等几秒）', 'muted');
      detail('');
      fetch('/api/capture/start', { method: 'POST' }).then(function (r) { return r.json(); })
        .then(function (d) {
          setBusy(false);
          if (d.ok) {
            reloadFrame();
            say(d.already ? '采集台本来就在跑（端口 8321），画面已重新加载'
                          : '已启动 —— 采集台在 8321 上跑起来了，画面已重新加载', 'muted');
            if (btnStart) btnStart.disabled = true;   // 起来了就别让人再点一次
            /* 成功时不贴后台日志尾巴：那行是给排查失败用的（例如 "Press CTRL+C to quit"），
               正常人看了只会以为出错了。 */
            detail('');
          } else {
            say('采集台没起来', 'warn');
            detail((d.error || '服务没给原因') +
                   (d.log_tail && d.log_tail.length ? ' ｜ 最后一行：' + d.log_tail[d.log_tail.length - 1] : ''));
            if (btnStart) btnStart.disabled = false;
          }
        })
        .catch(function (e) {
          setBusy(false);
          say('启动请求没送到 —— 工作台自己可能出问题了，刷新一次页面再试', 'warn');
          detail(e && e.message ? e.message : '');
          if (btnStart) btnStart.disabled = false;
        });
    });
    /* 采集台起来之前 iframe 是一次被拒绝的连接；每次切到照片页重新问一遍，
       省得用户"明明点过按钮还是白的"。 */
    var tabBtn = $('#lab-tab-shots-' + labId, host);
    if (tabBtn) tabBtn.addEventListener('click', function () { askStatus(); });
    askStatus();
  }

  /* 一组照片：会话名 / 棋盘格规格 / 左右真实张数 / 左右各一个打开按钮 / 删组。
     张数由后端递归数（raw\\left、raw\\right 这类子目录里的也算），这里只显示。 */
  function boardText(c) {
    var cols = c.board_cols | 0, rows = c.board_rows | 0, sq = Number(c.square_mm || 0);
    if (!cols || !rows || !sq) return '这批没记棋盘格规格（页面改造前建的组）';
    return '棋盘格 ' + cols + ' × ' + rows + ' 内角点 · 方格 ' + sq + ' mm';
  }

  function capturesHTML(items) {
    if (!items || !items.length) {
      return '<div class="empty sm">还没有照片文件夹：上面填好棋盘格规格，点「＋ 新建一组空文件夹」，'
        + '程序会建好 L / R 两个空目录</div>';
    }
    return '<div class="lab-caps">' + items.map(function (c) {
      return '<div class="lab-cap"><div class="hd mono">' + esc(c.session) + '</div>'
        + '<div class="n">' + esc(boardText(c)) + '</div>'
        + '<div class="n">左 ' + (c.shots_l || 0) + ' 张 · 右 ' + (c.shots_r || 0) + ' 张</div>'
        + '<div class="row tight">'
        + '<button class="btn sm" data-copen="' + esc(c.id) + '" data-side="L">打开左文件夹</button>'
        + '<button class="btn sm" data-copen="' + esc(c.id) + '" data-side="R">打开右文件夹</button>'
        /* 直接指后端接口：浏览器看到 zip 会自己下载，不必再写一遍请求代码 */
        + '<a class="btn sm primary" href="/api/labs/captures/' + esc(c.id)
        + '/export">导出 zip（照片 + 数据）</a>'
        + '<button class="btn sm ghost" data-cdel="' + esc(c.id) + '">删除组</button></div>'
        + '<div class="tiny muted" style="word-break:break-all">' + esc(c.dir_l) + '</div>'
        + '<div class="tiny muted" style="word-break:break-all">' + esc(c.dir_r) + '</div></div>';
    }).join('') + '</div>';
  }

  function filesHTML(items) {
    if (!items || !items.length) {
      return '<div class="empty sm">还没有上传过方案：点上面的「选择文件」就能传（PDF / Word / Excel / 图片 / Markdown，单个 ≤ 50 MB）</div>';
    }
    return '<div class="lab-files">' + items.map(function (f) {
      var kb = Math.max(1, Math.round((f.bytes || 0) / 1024));
      return '<div class="lab-file"><a class="nm" href="/api/lab-files/' + esc(f.id) + '/download">'
        + esc(f.name) + '</a><span class="tiny muted">' + kb + ' KB · ' + esc(f.created_at || '') + '</span>'
        + '<span class="spacer"></span>'
        + '<button class="btn sm ghost" data-fdel="' + esc(f.id) + '">删除</button></div>';
    }).join('') + '</div>';
  }

  /* 标题写页面名（相机标定），记录自己的名字放小字 —— 合并后不该再按「实验一 / 实验二」
     分两套说法，但用户当年起的名字是数据，得让人认得出这是哪一条记录。 */
  function adminHTML(labId, lab, arch) {
    var h = '<div class="lab-head"><h2>' + esc(LAB_TITLE[labId] || '相机标定') + '</h2>'
      + '<span class="badge ' + (lab ? 'muted' : 'warn') + '">'
      + (lab ? '记录 + 照片 + 方案' : (arch ? '已归档' : '还没建记录')) + '</span>'
      + (lab ? '<span class="tiny muted">记录：' + esc(lab.name) + '</span>' : '')
      + '<span class="spacer"></span><div class="row tight">';
    if (lab) {
      h += '<button class="btn sm" id="lab-edit-' + labId + '">编辑</button>'
        + '<button class="btn sm ghost" id="lab-arch-' + labId + '">删除</button>';
    } else if (arch) {
      h += '<button class="btn sm primary" id="lab-restore-' + labId + '">恢复这条实验</button>';
    } else {
      h += '<button class="btn sm primary" id="lab-new-' + labId + '">＋ 新建实验</button>';
    }
    return h + '</div></div>';
  }

  /* 交出本片定义的名字。 */
  Object.assign(I, {
    capturePanelHTML: capturePanelHTML, wireCaptureService: wireCaptureService, boardText: boardText, capturesHTML: capturesHTML,
    filesHTML: filesHTML, adminHTML: adminHTML
  });
})();
