/* 海克斯大乱斗助手 · UI 风格提案：共用示意内容（主界面「对局实时」+ 选人阶段浮窗） */
(function () {
  const STYLES = [
    {
      id: "a", letter: "A", name: "暗金精工", en: "HEXTECH ATELIER",
      line: "沿用现在的深蓝 + 鎏金基因，但把材质、描边、排版层级全部做厚：玻璃感卡片、细金线、衬线小标、沉稳的香槟金主按钮。",
      tags: ["深墨蓝底", "鎏金渐变", "六边暗纹", "衬线小标"],
      pros: "最稳，和「海克斯」世界观一致，老用户零陌生感",
      cons: "仍是深色系，和现在变化幅度最小",
      draft: "浮窗做成金线包边的暗色玻璃牌，标题衬线感，关闭/收起按钮金线描边。",
      swatch: ["#0b111b", "#18233a", "#e6c27a", "#ffe9b8", "#5fe0a6"]
    },
    {
      id: "b", letter: "B", name: "海图手账", en: "FIELD ATLAS",
      line: "暖象牙纸 + 墨蓝字 + 朱砂印章，像一本会实时更新的瓦洛兰冒险手帐 / 攻略书：宋体标题、纸张纹理、细线框卡片。",
      tags: ["纸张质感", "宋体标题", "朱砂印章", "编辑排版"],
      pros: "亮色耐看、像正经攻略书；和图鉴/流派天然契合",
      cons: "和游戏深色画面反差大，浮窗需要配套的「夜读版」深墨蓝",
      draft: "浮窗用夜读版：深墨蓝纸面 + 米色字 + 金线；关闭/收起做成书签式小方钮，朱砂色强调当前英雄。",
      swatch: ["#f6f0e3", "#e4d3b8", "#24323f", "#b23a26", "#2c7252"]
    },
    {
      id: "c", letter: "C", name: "极光玻璃", en: "AURORA GLASS",
      line: "深青底 + 毛玻璃卡片 + 冷青到天蓝的极光渐变，大圆角、柔和光晕、克制的暖橘只留给关键按钮。",
      tags: ["毛玻璃", "18px 大圆角", "极光渐变", "冷青主色"],
      pros: "最现代通透，界面显轻、显高级，长时间看不累",
      cons: "游戏味儿淡一点；毛玻璃在低配机上要用近似底色模拟",
      draft: "浮窗是磨砂玻璃圆角牌 + 青色呼吸描边，顶部胶囊「跟随我」指示当前正在跟的英雄。",
      swatch: ["#07141d", "#0e2836", "#6fe6d6", "#7fb9ff", "#ffb86b"]
    },
    {
      id: "d", letter: "D", name: "街头电玩", en: "ARCADE NEON",
      line: "近黑紫底 + 荧光青 / 品红 / 黄绿撞色 + 切角卡片与角标，像街机 HUD：粗黑体标题、扫描线、硬投影按钮。",
      tags: ["荧光撞色", "HUD 角标", "扫描线", "硬阴影"],
      pros: "个性最强、最有电竞/直播感，一眼记住",
      cons: "容易显得吵；荧光色只适合做点缀，大面积会刺眼",
      draft: "浮窗是 HUD 终端板：四角青色角标、斜切标签页、黄绿高亮当前行，关闭键做成「ABORT」式小方块。",
      swatch: ["#0a0814", "#121023", "#3ef2ff", "#d4ff4f", "#ff4d9d"]
    }
  ];

  const ico = {
    grid: '<svg viewBox="0 0 15 15" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="2" y="2" width="4.4" height="4.4" rx="1"/><rect x="8.6" y="2" width="4.4" height="4.4" rx="1"/><rect x="2" y="8.6" width="4.4" height="4.4" rx="1"/><rect x="8.6" y="8.6" width="4.4" height="4.4" rx="1"/></svg>',
    pulse: '<svg viewBox="0 0 15 15" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M1 8h3l1.6-4.5L8.2 12l2-6 1.2 2H14"/></svg>',
    book: '<svg viewBox="0 0 15 15" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"><path d="M2 3c1.7-.6 3.6-.6 5.5 0v8.4c-1.9-.6-3.8-.6-5.5 0zM13 3c-1.7-.6-3.6-.6-5.5 0v8.4c1.9-.6 3.8-.6 5.5 0z"/></svg>',
    shield: '<svg viewBox="0 0 15 15" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"><path d="M7.5 1.6l4.6 1.8v3.3c0 2.8-1.9 4.7-4.6 5.9-2.7-1.2-4.6-3.1-4.6-5.9V3.4z"/><path d="M5.4 7.4l1.5 1.5 2.8-2.9" stroke-linecap="round"/></svg>',
    gear: '<svg viewBox="0 0 15 15" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><circle cx="7.5" cy="7.5" r="2.2"/><path d="M7.5 1.4v2M7.5 11.6v2M1.4 7.5h2M11.6 7.5h2M3.2 3.2l1.4 1.4M10.4 10.4l1.4 1.4M11.8 3.2l-1.4 1.4M4.6 10.4l-1.4 1.4"/></svg>'
  };

  function stat(label, value) {
    return `<div class="stat"><span>${label}</span><b>${value}</b></div>`;
  }

  /* ---------------- 主窗口：对局实时（内容取自真实对局截图示意） ---------------- */
  function windowHTML() {
    return `
<div class="appwin">
  <aside class="sb">
    <div class="brand">
      <div class="logo">海</div>
      <div>
        <div class="bt">海克斯大乱斗助手</div>
        <div class="bs">AramMeta 16.24 · 本地版</div>
      </div>
    </div>
    <nav class="nav">
      <a href="javascript:void(0)">${ico.grid}<span>总览</span></a>
      <a href="javascript:void(0)" class="on">${ico.pulse}<span>对局实时</span></a>
      <a href="javascript:void(0)">${ico.book}<span>海克斯图鉴</span></a>
      <a href="javascript:void(0)">${ico.shield}<span>英雄流派</span></a>
      <a href="javascript:void(0)">${ico.gear}<span>设置</span></a>
    </nav>
    <div class="sb-foot">知识库 2026-12-16<br>只读 · 不读内存 · 不注入</div>
  </aside>

  <main class="main">
    <header class="pghead">
      <div>
        <span class="eyebrow">LIVE · 对局中</span>
        <div class="h1">对局实时</div>
        <p>海克斯大乱斗 · 00:48 · 对局中 · 每 1.5 秒自动刷新（只读官方本地接口）</p>
      </div>
      <button class="btn">立即刷新</button>
    </header>

    <section class="card hero">
      <div class="hero-top">
        <div class="hero-id">
          <span class="me">我</span>
          <span class="hname">塔姆</span>
          <span class="tag">坦克</span>
          <span class="tag">辅助</span>
          <span class="tag">Lv.3</span>
          <span class="plain">KDA 0/0/0 · 补刀 0</span>
        </div>
        <div class="gold">金币<b>1400</b></div>
      </div>
      <div class="hero-body">
        <div class="borrow">
          <div class="barrow"><span>生命</span><div class="bar hp"><i style="width:100%"></i></div><b>880 / 880</b></div>
          <div class="barrow"><span>法力</span><div class="bar mp"><i style="width:100%"></i></div><b>399 / 399</b></div>
          <div class="kit">装备：<span style="color:var(--muted)">无</span></div>
          <div class="kit muted">召唤师技能：闪现 / 标记</div>
          <div class="kit muted">技能：<b>Q</b>巨舌鞭笞 Lv.0 · <b>W</b>深渊潜航 Lv.0 · <b>E</b>厚实表皮 Lv.0 · <b>R</b>大快朵颐 Lv.0</div>
        </div>
        <div class="stats">
          ${stat("攻击力", "61")}${stat("法术强度", "0")}${stat("护甲", "61")}${stat("魔法抗性", "50")}
          ${stat("攻击速度", "0.68")}${stat("技能急速", "0")}${stat("暴击率", "0%")}${stat("暴击伤害", "200%")}
          ${stat("移动速度", "335")}${stat("攻击距离", "175")}${stat("全能吸血", "0%")}${stat("生命回复", "1.5")}
        </div>
      </div>
    </section>

    <section class="card picks">
      <div class="sec-head">
        <span class="h2">本局海克斯 · 已选与核心玩法</span>
        <span class="hint">来源如实标注 · 只读</span>
      </div>
      <div class="picked">
        <span>已选（识别错了？点卡片上的「移除」）：</span>
        <span class="pill">虚幻武器 <em>三选一点击</em> <i>移除</i></span>
      </div>
      <div class="plan">
        <div class="plan-t"><b>核心玩法：虚幻武器核心</b><span class="tag ok">已选 虚幻武器</span></div>
        <p class="why">技能施加攻击特效（每目标 1 秒 CD）—— 技能即可叠心之钢并触发被动，钢完出黄昏与黎明伤害可观。</p>
        <div class="lab">后续优先（拿到就选 / 后续三选一优先找）：</div>
        <div class="chips">
          <span class="chip star">★ 秘术冲拳 <em class="prism">棱彩</em> <em>特殊联动 · 无限技能循环</em></span>
          <span class="chip">物法皆修 <em class="prism">棱彩</em> <em>-5.0% · 核心挡板</em></span>
          <span class="chip">钢化你心 <em class="gold">黄金</em> <em>+6.2% · 核心挡板</em></span>
        </div>
        <div class="lab">出装方向：</div>
        <div class="chips">
          <span class="chip">心之钢</span><span class="chip">狂徒铠甲</span><span class="chip">黄昏与黎明</span>
          <span class="chip">裂隙制造者</span><span class="chip">灭世者的死亡之帽</span>
        </div>
        <div class="lab">其他高适配：</div>
        <div class="chips">
          <span class="chip">小蜜蜂！！！ <em class="gold">黄金 +8.8%</em></span>
          <span class="chip">坦克引擎 <em class="gold">黄金 +7.3%</em></span>
          <span class="chip">厄运 <em class="gold">黄金 +7.3%</em></span>
          <span class="chip">巫师大脑 <em>白银 +6.2%</em></span>
        </div>
      </div>
    </section>
  </main>
</div>`;
  }

  /* ---------------- 选人阶段浮窗（改版：可关闭 / 可收起 / 拖动 / 换英雄看推荐） ---------------- */
  const GRIP = '<span class="dp-grip"><i></i><i></i><i></i><i></i><i></i><i></i></span>';

  function draftRow(r) {
    return `
<div class="dp-row${r.on ? " on" : ""}">
  <div class="dp-r1">
    <span class="dp-rank">#${r.rank}</span>
    <span class="dp-name">${r.name}</span>
    ${r.you ? '<span class="dp-you">你</span>' : ""}
    <span class="dp-score">${r.base}<i>→</i><b>${r.est}</b></span>
  </div>
  <div class="dp-r2">
    ${r.augs.map(a => `<span class="dp-aug ${a[0]}"><b>${a[1]}</b>${a[2]} ${a[3]}</span>`).join("")}
  </div>
  <div class="dp-r3">
    <span>核心装 <b>${r.items}</b></span>
    <span class="syn">搭配 ${r.syn}</span>
  </div>
</div>`;
  }

  function draftHTML() {
    const rows = [
      { rank: 1, name: "塔姆", you: true, on: true, base: "48.2%", est: "53.6%",
        augs: [["prism", "棱彩", "钢化你心", "+6.2%"], ["gold", "黄金", "小蜜蜂！！！", "+8.8%"], ["silver", "白银", "坦克引擎", "+3.7%"]],
        items: "心之钢 + 狂徒铠甲", syn: "瑟提 +2.1%" },
      { rank: 2, name: "卡莎", base: "47.9%", est: "52.4%",
        augs: [["prism", "棱彩", "台风", "+5.1%"], ["gold", "黄金", "物法皆修", "+2.8%"], ["silver", "白银", "灵巧", "+1.9%"]],
        items: "界弓 + 纳什之牙", syn: "露露 +1.6%" },
      { rank: 3, name: "凯尔", base: "46.8%", est: "51.2%",
        augs: [["prism", "棱彩", "虚幻武器", "+4.6%"], ["gold", "黄金", "秘术冲拳", "+3.2%"], ["silver", "白银", "巫师式思考", "+1.4%"]],
        items: "纳什之牙 + 灭世者的死亡之帽", syn: "塔里克 +1.2%" }
    ];
    return `
<div class="draftwrap">
  <span class="scene-tag">游戏画面示意</span>
  <div class="dp">
    <div class="dp-head">
      ${GRIP}
      <span class="dp-title">选人组合推荐<span>· 海克斯大乱斗 16.24 · 可选 3 个英雄</span></span>
      <div class="dp-actions">
        <span class="dp-follow"><i></i>跟随我</span>
        <button class="dp-btn" title="收起">–</button>
        <button class="dp-btn x" title="关闭">×</button>
      </div>
    </div>
    <div class="dp-herotabs">
      <span class="lab">换英雄看推荐</span>
      <span class="dp-hero on">塔姆<small>你</small></span>
      <span class="dp-hero">卡莎</span>
      <span class="dp-hero">凯尔</span>
      <span class="dp-tip">拖标题可移动 · 点别人先预览</span>
    </div>
    <div class="dp-rows">${rows.map(draftRow).join("")}</div>
    <div class="dp-foot">粗估 = 英雄胜率 + 25%×三档海克斯上限 + 50%×队友搭配 · <b>AramMeta 16.24</b> · 非精确预测</div>
  </div>
</div>`;
  }

  function setTheme(el, cls) {
    el.classList.remove("theme-a", "theme-b", "theme-c", "theme-d");
    el.classList.add(cls);
  }

  function render(themeId, winEl, draftEl) {
    const cls = "theme-" + themeId;
    if (winEl) {
      setTheme(winEl, cls);
      winEl.innerHTML = windowHTML();
    }
    if (draftEl) {
      setTheme(draftEl, cls);
      draftEl.innerHTML = draftHTML();
    }
  }

  window.MOCK = { STYLES, windowHTML, draftHTML, render };
})();
