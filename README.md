# 海克斯大乱斗助手 · LOL 海克斯大乱斗本地小工具

> 一个装在自己电脑上的免费开源小助手：**三选一的时候告诉你选哪张，对局里告诉你出什么装。**
> 不读内存、不注入、不改游戏文件、不抢鼠标键盘。

[**⬇ 下载最新版 HextechMaster.exe**](https://github.com/Ypchng/hextech-master/releases/latest/download/HextechMaster.exe) · [Releases 全部版本](https://github.com/Ypchng/hextech-master/releases) · [提 Issue / 反馈](https://github.com/Ypchng/hextech-master/issues) · [MIT 许可](LICENSE)

使用中遇到问题、有想法、发现哪个英雄出装/海克斯标注不对，都欢迎来 [Issues](https://github.com/Ypchng/hextech-master/issues) 说一声——**不会写代码也能帮忙**。

---

## 先看图：它长什么样

### 游戏里三选一的时候
![游戏内效果](docs/screenshots/sidebar_on_game.png)

游戏右侧会多出一栏：推荐流派、已出的核心装、**下一件该出什么**、这局推荐拿哪些海克斯，还会提示「敌方偏物理 / 偏法系，优先出什么」。不挡卡牌，不占中间。

### 点开看详细推荐
![侧边栏展开](docs/screenshots/sidebar_expanded.png)

- **已出√** = 你已经买了这件；**（已出）** = 核心装已经出了
- 推荐海克斯里会标 **★双倍双修 / ★无限技能循环** —— 跟你已选的海克斯能凑成「1+1>2」的组合
- 底部直接告诉你：**下一步拿什么、备选是什么**

### 主页面
![主页面](docs/screenshots/home_overview.png)

### 对局实时（已选海克斯识别错了，点「移除」就行）
![对局实时](docs/screenshots/home_live_picks.png)

### 海克斯图鉴（239 个，按颜色 + 17 类属性筛选）
![海克斯图鉴](docs/screenshots/home_augments.png)

### 英雄流派与出装（173 个英雄）
![英雄流派](docs/screenshots/home_champions.png)

### 设置（三套流派面板皮肤可切换）
![设置](docs/screenshots/home_settings.png)

---

## 三步上手（不用懂代码）

**第 1 步：下载**

点这里下载 → [**HextechMaster.exe**](https://github.com/Ypchng/hextech-master/releases/latest/download/HextechMaster.exe)（约 60MB 的单文件，数据都打在里面，不用装 Python，也不用装其他东西）

也可以打开 [Releases 页面](https://github.com/Ypchng/hextech-master/releases/latest) 自己选版本下载。

**第 2 步：双击打开**

- 第一次打开会自动做一次「开箱自检」（检查系统 OCR、内置数据、助手能不能跑起来），然后带你过一遍怎么用。
- 主页面打开后，助手会在后台自己启动（也可以点「启动助手」/「停止助手」）。
- 关闭主页面会最小化到右下角托盘，右键托盘图标可以退出。

**第 3 步：进游戏**

1. 把游戏设成 **无边框** 或 **窗口化**（独占全屏的时候，任何浮窗都盖不上去，这是 Windows 的限制）。
2. 进入海克斯大乱斗：
   - **选英雄时**：屏幕左侧会列出可选英雄和搭配推荐
   - **三选一时**：三张卡上方有评分（`+4.9%` 就是选它更赚），右侧是流派和出装栏，三张都不行会提示「可以重随」
   - **对局里**：右侧常驻一条小竖条，点一下展开看推荐，再点「收起」收回去
3. 就这样，不需要管理员权限，不需要先打一局「校准」，打开就能用。

> 小提示：不想看右侧栏？在「设置」里把「对局内流派侧边栏」关掉就行；主页面「对局实时」里一样能看。

---

## 它都能干什么（人话版）

| 你遇到的问题 | 它能帮你做的 |
| --- | --- |
| 三张海克斯不知道选哪张 | 给三张卡打分（结合你的英雄、第几轮、全局胜率），并告诉你「这轮值得重随吗」 |
| 不知道这英雄这局出什么 | 按你**实际已经买了的装备**动态推荐：标出已出的核心、下一件、鞋子、成型顺序；没出装时给主流/备选/偏弱三套流派 |
| 海克斯不知道和谁配合 | 结合你已选的海克斯、英雄、流派来推荐；能凑组合的会直接标出来（比如拿了「台风」就推荐「物法皆修」凑双倍双修） |
| 哪些组合特别强 | 内置 8 组「1+1>2」的特殊联动：台风 + 物法皆修、秘术冲拳 + 虚幻武器、小蜜蜂 + 秘术冲拳……凑齐有提示，还有英雄专属台词 |
| 想查某个海克斯 | 「海克斯图鉴」239 个全部可搜，可按棱彩/黄金/白银 + 攻速/暴击/物理/法系…17 类属性筛选，带胜率、选取率、坑点提醒 |
| 想抄某英雄的作业 | 「英雄流派」173 个英雄：主流出装顺序、各档最佳海克斯、核心玩法、避坑提醒 |
| 对局中想看双方在出什么 | 「对局实时」：双方 10 人的装备/等级/KDA/召唤师技能，自己的血蓝、属性、金币、已选海克斯 |
| 觉得推荐不准 | 「对局实时」页里每个已选海克斯后面都有「移除」按钮，点一下就能删掉识别错的（只影响推荐） |
| 软件更新麻烦 | 打开主页面会自动检查 GitHub 新版本，点「立即更新」自动替换，不用手动下载 |

数据内置当前版本（AramMeta 16.24），不用自己抓；以后版本变了可以点「联网更新数据」或等新版发布。

---

## 常见问题

**Q：会不会封号？**
说人话：它只做三件事——**截游戏画面认字**、**读游戏自己开在本地的只读数据接口**、**显示一个透明小浮窗**。不读内存、不注入、不 hook、不改游戏文件、不自动点鼠标/自动放技能，和你开个录屏软件、再开个网页查数据差不多。
但实话实说：它没有官方许可，任何第三方工具理论上都有被当作「第三方软件」处理的风险。所以代码全部开源（MIT），你可以自己看、自己打包，风险自己判断要不要用。

**Q：为什么右侧侧边栏没出来？**
按顺序检查：① 游戏是不是无边框/窗口化；② 主页面右上角助手是不是在运行（不是就点「启动助手」）；③ 「设置」里「对局内流派侧边栏」开了没有；④ 它只在游戏窗口处于前台时显示。

**Q：为什么「已选海克斯」会识别错？**
官方不提供这个数据，助手是靠「三选一时你点的是哪张卡」来推断的：键盘 1/2/3 选卡、点太快、点到卡太靠下的位置都可能漏或错。识别错了直接去「对局实时」页点「移除」即可，只影响推荐，不影响游戏。

**Q：能看敌方的海克斯吗？**
不能，官方本地接口不给，软件也不会编造。对局实时里能看到的是双方公开的装备、等级、KDA 这类信息。

**Q：会偷偷上传我的数据吗？**
不会。所有数据都在你电脑上，不注册、不登录。只有检查软件更新、以及你手动点「联网更新数据」时会去 GitHub / 公开数据源下载东西。

**Q：要装 Python 吗？要管理员权限吗？**
都不用。下载 exe 双击就行。

**Q：我只想反馈/贡献力量，不会写代码怎么办？**
一样有用：发现某个英雄的流派/出装不对、海克斯属性标错了、截图里哪里字显示成方框了、用着哪里别扭，直接去 [Issues](https://github.com/Ypchng/hextech-master/issues) 提，带上截图或说明就行。会写代码的话，PR 更欢迎（改代码、补数据、修错别字都算）。

---

## 如果觉得好用，点个 Star ⭐

这个项目是业余时间用爱发电做的，没收费、没广告。如果它帮你多赢了几把、少纠结了几次三选一：

- **点个 Star** 让更多玩海克斯大乱斗的朋友看到它（右上角 Star 按钮，点一下就成）
- 告诉你的开黑队友
- 发现问题提 Issue，有想法提 PR

你的 Star 和反馈，就是这个工具继续更新的动力。

---

## 更新记录

### v1.1.0（当前版本）
- **修复：三选一「已选海克斯」误判** —— 只认卡面的 3 个固定卡位，没认出来的卡位算「死区」，不再张冠李戴到旁边的卡；卡面渐隐时不会重复记录；过期点击不会算到下一轮；点卡下方空白/重随按钮也不误触。
- **新增：已选错了可以手动移除** —— 「对局实时」页每个已选海克斯都有「移除」按钮。
- **新增：出装 / 海克斯搭配更灵活** —— 根据你已出的装备和已选的海克斯动态变：已出的核心装标「已出」、下一件跟着装备变、可选的流派件也排进来；海克斯推荐会优先「能和你已选凑成组合」的，并写清楚推荐思路（如「可凑 双倍双修（拿 物法皆修）· 优先 物理输出 / 攻速」）。
- **新增：敌方倾向提示** —— 根据对面阵容提示「敌方偏物理 / 偏法系，优先护甲 / 魔抗」。
- **界面 & 文档** —— 修复部分符号显示成方框的问题；README 改成更面向玩家的版本并加入界面截图。
- 详细技术内容见下方「给开发者」。

### v1.0.0
- 首个公开版本：三选一评分、流派与出装、海克斯图鉴、英雄流派、对局实时、游戏内可折叠侧边栏、自动更新。

---

## 安全和边界（实话）

- **不做**：读游戏内存、注入 DLL、hook、自动点技能/自动走位、改皮肤、改客户端、多开、脚本代练。腾讯游戏安全中心公告打击的是这些。
- **做**：截游戏画面做 OCR；读游戏本地开在 `127.0.0.1:2999` 的只读对局接口和选人接口；显示一个普通权限的透明置顶小窗。等同于录屏软件 + 查数据网站。
- **声明**：本项目是非 Riot 官方产品，未获 Riot Games 认可，仅用于学习交流，请勿商用。使用时请遵守 Riot 的 Legal Jibber Jabber 政策与游戏用户协议。
- **版权**：海克斯图标、英雄原画来自 Riot 公开数据资源（CommunityDragon / Data Dragon），版权归 Riot Games 所有，仅作展示；统计数据来自 AramMeta 等公开来源。
- 更早版本（< v1.0.0）没有自动更新器，需要手动下载一次新版；「联网更新数据」只更新统计数据，不替换程序。

---

## 给开发者

<details>
<summary>技术细节、项目结构、命令与发版流程（点开看）</summary>

### 环境

- Windows 10/11，游戏设为**无边框**或**窗口化**（独占全屏截屏和浮窗都不工作）
- 源码运行需要 Python 3.12：`.venv` 内有 `PySide6-Essentials` `mss` `pillow` `requests` `psutil` `zhconv` `winocr` `pytest`；不需要管理员权限
- 运行数据放在 `%APPDATA%\AramHelper\`（日志、配置、更新缓存），保持 exe 所在目录干净

### 源码运行 / 打包

```powershell
# 打开主页面（exe 的源码等价物）
.\.venv\Scripts\python.exe -m aramhelper.cli home
# 只启动浮窗
.\.venv\Scripts\python.exe -m aramhelper.cli app --console
# 离线示例 / 更新数据 / 终端看对局实时
.\.venv\Scripts\python.exe -m aramhelper.cli demo
.\.venv\Scripts\python.exe -m aramhelper.cli fetch-data
.\.venv\Scripts\python.exe -m aramhelper.cli live --watch

# 离屏渲染截图（README 里的图就是这两个脚本出的）
.\.venv\Scripts\python.exe scripts\render_home.py
.\.venv\Scripts\python.exe scripts\render_screenshots.py

# 打包单文件 exe（PyInstaller onefile + windowed，打包后自动自检）
.\.venv\Scripts\python.exe scripts\build_exe.py
```

符号说明：界面按钮统一用文字（如「移除」）、状态标记用 `√`，避免打包环境字体缺字显示成方框；`logs/draft/` 里有各页签的离屏预览图。

### 目录

```
aramhelper/        核心包
  cli.py           命令行入口
  config.py        默认配置 + config.json 读写
  data.py          海克斯/英雄/装备索引与模糊匹配
  fetch_data.py    数据下载（AramMeta / Data Dragon / CommunityDragon）
  rating.py        三选一评分、重随判断、敌方强化判定
  archetypes.py    英雄流派（itemClusters.groups：选取率/胜率/核心装/成型顺序/可选件）
  build.py         出装建议
  chat.py          聊天广播解析
  ocr.py / vision.py / capture.py / winapi.py   截屏、Windows OCR、卡名匹配、窗口/DPI 工具
  selfpick.py      本人已选海克斯推断（三选一固定卡位映射 + 左键按下瞬间位置回查 + 渐隐去重 + 手动移除支持）
  coreplan.py      核心玩法规划（已选→后续优先海克斯/出装/要点、组合规则、本英雄可刷榜）
  combos.py        8 组特殊联动（台风+物法皆修=双倍双修 等，含英雄专属台词）
  champguide.py    侧边栏数据模型：流派动态排序、已出核心标出、下一件/后续、海克斯打分（组合/标签契合/补短板）、思路 advice、敌方倾向
  sidebar.py       游戏内右侧可折叠侧边栏窗口（点击展开/收起、切流派、不抢焦点、状态持久化）
  overlay.py       PySide6 透明点击穿透浮窗 + 托盘图标 + 卡面提醒条
  home.py          主页面 GUI（总览 / 对局实时 / 海克斯图鉴 / 英雄流派 / 设置）
  liveclient.py / gameinfo.py   Live Client API 解析与视图
  knowledge.py / synergy.py     知识库（无效/注意/绝配 + 属性标签）与适配度（lift/fit/池子）
  preflight.py     开箱自检（内置数据 / OCR / 助手 / 浮窗 / 游戏进程 / 显示模式）
  updater.py       自动更新（多源 update.json、节流/忽略/强制、SHA256 校验、自替换脚本）
  app.py           助手主循环（HelperWorker：OCR、点击追踪、侧边栏下发、已选记录与移除）
  auto.py / shortcut.py / probe.py / demo.py / t2s_fallback.py / paths.py
scripts/           图标/截图/知识库编译/标签构建/更新清单/打包等脚本
data/              内置数据（arammeta / cdragon / ddragon / cache / knowledge / augment_icons / champions_splash）
tests/             pytest 单元测试
```

### 测试

```powershell
.\.venv\Scripts\python.exe -m pytest -q     # 全量测试
```

测试覆盖数据/评分/卡面识别/选人/侧边栏/知识库/适配度/主页面 offscreen/实时解析/点击选卡推断/联动组合/自动更新等。

### 发版（维护者）

```bash
# 1) 改 aramhelper/__init__.py 的 __version__，提交并推送 main（提交信息会作为客户端「更新内容」）
git add -A && git commit -m "feat: v1.1.0 ..." && git push
# 2) 推 tag → GitHub Actions 自动跑测试、打包 HextechMaster.exe、算 SHA256、生成 update.json、发布 Release
git tag v1.1.0 && git push origin v1.1.0
```

- 客户端更新只依赖 GitHub Releases：启动后后台拉 `update.json`（依次尝试 Release 附件、jsDelivr、raw.githubusercontent、GitHub API），SHA256 校验通过才替换
- `update.json` 会由 CI 同步回 main；本地可用 `scripts/make_update_manifest.py` 生成
- `.github/workflows/ci.yml`（push/PR 跑测试）、`release.yml`（推 `v*` tag 发版）
- 版本号单一来源：`aramhelper/__init__.py` 的 `__version__`，tag 去掉 `v` 必须与之一致

### 关键口径速查

- 三选一评分：`score = 0.75 × 本命英雄轮次 lift + 0.25 × 全局 lift`；样本不足逐级降级到英雄整体/全局榜
- 适配度：`lift`（本命收益）、`fit`（0~99 百分位）、低档高配（非棱彩、fit≥85、lift≥2%）
- 本人已选：三选一 3 张卡固定卡位（中心 0.3125 / 0.5 / 0.6875），OCR 识别到的卡拟合平移/间距后按左键「按下瞬间」位置回查；未识别卡位为死区；`FADE_GUARD_SECONDS=3.0` 内同组卡不重复绑定；`worker.remove_pick(aug_id)` 支持人工纠正
- 海克斯标签：AramMeta `cats` + 关键词规则 + 人工校正，17 类，图鉴多选为交集；英雄定位多选为并集
- 兼容性边界：Live Client API 没有非本人血蓝/符文，也没有敌方海克斯；这些不做猜测、不编造

</details>
