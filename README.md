# aramhelper · LOL 海克斯大乱斗本地小助手

> 开源仓库：<https://github.com/Ypchng/hextech-master> · MIT License · 欢迎 Issue / PR

国服、只读。不读内存、不注入、不改游戏文件、不模拟键鼠。

## 它能做什么

| 功能 | 实现方式 | 状态 |
| --- | --- | --- |
| 三选一海克斯评分 + 是否重随 | 截卡面标题带 → Windows OCR → 同行聚类 → 匹配海克斯名 → AramMeta 英雄/轮次数据打分 | 已用真实对局验证（4 帧 12/12 全中） |
| 三选一时的英雄流派 | 卡面出现时左侧列出 2~3 个出装/玩法流派（AramMeta `itemClusters.groups`）：主流/备选/偏弱 + 选取率、胜率、核心装、成型顺序；三套面板皮肤 `hextech`（默认）/ `glass` / `hud`；行高/字号/间距放大、面板加宽，设置页预览放大到 276×266 不再挤成一团 | 已实现（`archetypes` 命令可离线查看；`logs/draft/style_options.png` 三风格对比图） |
| 配装建议 | Live Client API (`127.0.0.1:2999`) 读自己英雄与已购装备 → AramMeta 出装统计过滤 → 阵亡时显示流派/核心/下一件/鞋子/敌方伤害构成 | 逻辑已实现，按真实对局数据离线验证 |
| 选人阶段组合推荐 | 读 LCU 选人 session（自己+长凳+队友）→ AramMeta tier-list → 每个候选英雄一套「英雄+三档本命海克斯+核心两件+队友搭配」，按粗估胜率排序 | 已实现，离线验证；LCU 选人字段待下一局实测（字段不对会自动落 `logs/draft/select_*.json`） |
| 本人已选海克斯（三选一点击推断） | 后台线程 `ClickWatcher` 约 12ms 采样左键，记录每次「按下瞬间」的 `(时间, 光标屏幕坐标)`；三选一界面 OCR 出 ≥2 张卡 → 按卡面 bbox 换算屏幕 3 格 → 用时间窗回查：按下时间在 [建卡位前 9s, 建卡位后 6s] 内、落点在卡面区间即记为该海克斯（点卡下方空白/刷新区不算、单卡不记录；OCR 跑完前就点了也能回查到） | 已实现（`aramhelper/selfpick.py` + `winapi.ClickWatcher`）。接口/聊天均无「本人已选」字段，此为 UI 推断并标注来源「三选一点击」；另保留接口窄信号 `Augment_ARAM_*`（`source=api`）与聊天广播（`source=chat`）作补充 |
| 核心玩法与后续优先 | 已选海克斯命中知识库 `cores.json`（本英雄专属条目或通用条目）→ 给出玩法标题/为什么适合/后续优先海克斯（逐个校验本英雄池子 + 适配度 lift/fit）/出装方向/要点；三选一卡面属「后续搭档」自动加分并标 `★核心玩法后续搭档` | 已实现（`aramhelper/coreplan.py`）；例：易 + 秘术冲拳 → 后续优先 虚幻武器（池可刷）/物法皆修/珠光护手，出装 鬼索/破败/无尽 |
| 强组合预警（敌方/本人） | `COMBO_RULES` 规则表（秘术冲拳+虚幻武器=无限技能循环、虚幻武器+踢踏舞=全自动叠移速）→ 凑齐弹 toast（本人绿 / 敌方橙红，带应对提醒「别抱团」）；另 `check_combos` 标记已成型组合 | 规则与链路已实现并有测试；**敌方海克斯无任何本地来源**，只有聊天/接口真出现敌方信号时才会触发（国服当前不会），详见下文 |
| 特殊联动（1+1>2）+ 高燃台词 | `combos.py` 8 组经机制确认的「双倍收益」联动：**台风+物法皆修=双倍双修**（台风额外导弹同样附加命中效果，一次普攻双倍叠层，已重点标注）、台风+秘术冲拳=双倍刷 CD、双刀流+物法皆修=一箭双修、双刀流+秘术冲拳=双箭刷 CD、秘术冲拳+虚幻武器=无限技能循环、虚幻武器+踢踏舞=全自动叠移速、小蜜蜂+秘术冲拳=蜂巢刷 CD、台风+缩小射线=群体缩小；每条带一句话玩法介绍 + 英雄专属台词（剑圣「无敌斩准备就绪！」、剑姬「天外飞仙准备就绪！」、贾克斯「灯一甩，台风一吹，双修叠满！」…）。图鉴详情/英雄流派页新增「特殊联动（拿到就爽）」区块，实时页已成型联动用金色 `comboCard` 高亮，三选一评分加 `combo_bonus` 并优先展示橙色 `{短名}！{台词}` 徽章与 `★特殊联动` 行 | 已实现（`tests/test_combos.py`），台风+物法皆修按机制定性为有效 |
| 开箱即用（给别的玩家） | 单文件 exe 内置全部数据（海克斯 239 / 英雄 173 / 流派详情 173 / 知识库 76+5 / 图标 239 / 原画 173）+ 默认比例直接可用，**不需要先试玩校准、不需要跑 probe/采集一局**；首次打开自动弹「开箱即用 · 首次使用引导」并做 6 项开箱自检（内置数据 / Windows 中文 OCR（语言标签自动回退 zh-Hans-CN/zh-CN）/ 后台助手 / 浮窗与侧边栏开关 / 游戏进程 / 显示模式），首页顶部常驻自检条、设置页可随时「开箱自检 / 首次使用引导」；通过后写入 `home.guided` 不再打扰 | 已实现（`preflight.py`、`ocr.self_check`、`FirstRunDialog`，测试覆盖） |
| 对局内可折叠「流派侧边栏」 | 游戏右侧常驻小竖条（英雄首字 + 竖排「流派」+ 展开箭头），**点击展开/收起且不抢游戏焦点**（`WS_EX_NOACTIVATE` + 无焦点，点击不切出游戏）：一句话玩法爽点（有专属联动台词优先，如剑圣「无敌斩准备就绪！」、卡莎「台风一吹，电浆双修叠满！」；否则按流派/核心装生成）+ 可切换的流派推荐出装（核心 → 后续/鞋）+ 推荐海克斯（本命 lift、已选 ✓、★联动标签）+ 已选与下一步（如已拿台风 → 下一步 物法皆修「特殊联动 · 双倍双修」）；展开状态写入 `overlay.sidebar_expanded` 持久化，下一局/重启保持；设置里可开关（`overlay.sidebar`） | 已实现（`sidebar.py`、`champguide.py`、worker `sidebar` 状态、`tests/test_sidebar.py`） |
| 体验优化：异步刷新/简体/视觉 | 对局实时改为后台线程轮询（urllib3 连接池复用，1.5s/次；HTTP 不再占用 UI 线程）+ 视图签名去重（数据没变不重建控件，仅游戏时钟变化不重绘）+ 切页先显示缓存；新增海克斯符文样式图标（`data/augment_icons` 239 张）与英雄流派页顶部原画横幅（`data/champions_splash` 173 张 880×320 裁切，渐变遮罩叠字）；全界面强制简体：打包 `--collect-all zhconv` + 显式打入 `zhcdict.json`，并内置 4056 字繁→简兜底表（`t2s_fallback.py`），冻结后不再出现「暴擊/混傷」等繁体 | 已实现并重打包自检（79 passed） |
| 对局实时 · 本英雄可刷海克斯 & 强势流派 | 「对局实时」页在本人卡片下方固定显示当前英雄的海克斯适配榜（按 lift 降序、`can_roll` 校验池子、标「已选/本英雄可刷/池子未确认」）与 AramMeta 强势流派（选取率/胜率/核心海克斯/后续装） | 已实现（`coreplan.champion_augments` + `gameinfo.build_live_view`）；CLI `live` 文本同步输出 |
| 知识库提醒 + 评分降权 | 社区攻略/实测整理成 `data/knowledge/`（76 条 issue：无效 20 / 注意 34 / 绝配 22 + 5 个核心玩法）；三选一卡面在评分徽章上方显示 `⚠ 无效/注意`、`★ 绝配` 提醒条，英雄专属无效/注意项在评分里降权（默认 -6% / -1.5%） | 已实现（`tests/test_knowledge.py`） |
| 海克斯×英雄适配挖掘 | AramMeta `augment-stats.json` 全矩阵（239 海克斯 × 173 英雄）：本命 lift、适应度 fit（百分位）、低档高配（如黄金「小蜜蜂」对卡莎 +12.3%） | 已实现（`aramhelper/synergy.py`） |
| 主页面 GUI + exe | PySide6 主页面（5 页签）：首页（启停助手/状态/低档高配榜）、对局实时（本人血量/法力/14 项属性/装备/技能 + 双方 10 人装备/等级/召唤师技能/KDA/阵亡倒计时）、海克斯图鉴（棱彩/黄金/白银 + 搜索 + 17 类属性标签多选）、英雄流派（定位 + 近战/远程筛选 + 流派装备/最佳海克斯/核心玩法/避坑）、设置（三选一流派面板风格真实预览，写入 config 立即生效）；已打包单文件 `dist/海克斯大乱斗助手.exe` | 已实现（`aramhelper/home.py`，exe 自检通过） |
| 对局实时（不读内存） | 只读官方 Live Client API（`127.0.0.1:2999/liveclientdata/allgamedata`）：本人实时血量/法力/属性/技能/金币；双方 10 人英雄/等级/装备/召唤师技能/KDA/补刀/阵亡复活倒计时；击杀/团灭/大小龙/推塔等事件。**不可获取**：队友与敌方的实时血条蓝条、符文、他人技能冷却 | 已实现并用真实对局样本验证（`aramhelper/gameinfo.py`，`cli live`） |
| 海克斯属性筛选 | 239 个海克斯打 17 类属性标签（攻速/暴击/物理/法术/技能急速/生命防御/治疗护盾/移速/普攻射程/技能触发/大招/召唤符文/经济装备/任务成长/真伤穿透/控制/随机质变），图鉴页可多选（同时满足=交集），也可搜索标签名 | 已实现（`scripts/build_tags.py` → `data/knowledge/tags.json`） |
| 英雄定位筛选 | Data Dragon `tags` 映射为坦克/战士/刺客/法师/射手/辅助（多选=并集，兼顾双定位英雄，如婕拉=法师/辅助）；另可按近战/远程筛选（攻击距离 ≤300 近战，>300 远程） | 已实现（`Champion.attack_range`） |
| 敌方强化预警 | 截左下聊天框 OCR「某玩家 (英雄) 已选择了XX」 | **实测不可用（见下）** |

关于本人与敌方海克斯的可得性（2026-12-16 实测结论）：

- **本人已选**：Live Client API 的 `activePlayer` 没有已选海克斯字段（`fullRunes` 空对象）、`allPlayers[].runes=null`；1518 条聊天 OCR 行里也没有「已选择了XX」。**可行方案是三选一界面 + 鼠标点击位置推断**：截卡面标题 → OCR 定位每张卡 bbox → 换算屏幕横向 3 格；后台线程 `ClickWatcher`（约 12ms 一次）记录每次左键「按下瞬间」的时间戳与光标坐标（主循环卡面 OCR 要几百毫秒到几秒，等下一轮再读光标玩家早就移开鼠标了，所以必须按下时就记），卡位建立后用时间窗回查：建卡位前 9 秒内（OCR 还没跑完就点了卡）到建卡位后 6 秒内、落点在卡面区间的点击即判为选卡（`source=click`，页面标「三选一点击」）。前提：助手在跑、用鼠标左键点卡（键盘 1/2/3 或点太靠下不保证命中）、无边框/窗口化。识别为推断性质，不冒充官方数据。另：`summonerSpells.*.rawDisplayName` 只在海克斯「授予召唤师技能」时可能残留 `Augment_ARAM_<key>`，作为 `source=api` 补充信号。
- **敌方海克斯**：官方本地接口（Live Client API / LCU）都不提供，HUD 图标模板匹配也已验证不可行（社区图标库与本机 HUD 图标风格不一致，灰度/彩色相关最高仅 0.43~0.68 且 top 全错）。因此「敌方强组合提醒」的规则引擎（`coreplan.COMBO_RULES` / `check_combos` / `_enemy_picks` 攒集 / `combo` 橙色 toast）已就绪，但**国服当前没有任何触发源，实际不会弹出**；一旦聊天广播或接口出现敌方海克斯钥匙会自动生效。

## 环境

- Windows 10/11，已装 `.venv`（Python 3.12：`PySide6-Essentials` `mss` `pillow` `requests` `psutil` `zhconv` `winocr` `pytest`）
- 游戏用**无边框**或**窗口化**（独占全屏下浮窗盖不上去，截屏也拿不到）
- 不需要管理员权限

## 一键启动（推荐：exe）

- 打包好的单文件程序：`dist\海克斯大乱斗助手.exe`（约 56MB，无控制台黑窗口，已内置全部数据与 OCR 依赖）
- 双击后直接打开**主页面**：首页 / 对局实时 / 海克斯图鉴 / 英雄流派 / 设置；主页面会自动启动助手（可在设置里关），关闭窗口时最小化到托盘，右键托盘可退出
- 桌面「海克斯大乱斗助手」图标已指向这个 exe（重建 exe 后运行 `.venv\Scripts\python.exe scripts\update_desktop_shortcut.py` 刷新）
- exe 的配置/日志/可写数据放在 `%APPDATA%\AramHelper\`（保持 exe 所在目录干净），兼容命令行参数：
  ```text
  dist\海克斯大乱斗助手.exe                    # 打开主页面（等同 home）
  dist\海克斯大乱斗助手.exe home --smoke out.png  # 自检：渲染主页面截图 + OCR/数据/助手导入检查后退出
  dist\海克斯大乱斗助手.exe app                 # 只开浮窗（旧方式）
  dist\海克斯大乱斗助手.exe draft --champions 卡莎
  dist\海克斯大乱斗助手.exe live --watch          # 终端看对局实时数据（--json 输出 JSON）
  ```
- 重新打包：`.venv\Scripts\python.exe scripts\build_exe.py`（PyInstaller onefile + windowed，打包后自动跑一次 exe 自检；`--skip-smoke` 只打包）

## 一键启动（源码方式）

```powershell
# 主页面（源码模式）
.\.venv\Scripts\python.exe -m aramhelper.cli home

# 只启动浮窗（无主页面）
.\.venv\Scripts\python.exe -m aramhelper.cli app

# 桌面图标（源码模式下指向 pythonw -m aramhelper.cli home）
.\.venv\Scripts\python.exe -m aramhelper.cli shortcut
#   删除桌面图标：... shortcut --remove
```

- 图标：`scripts/make_icon.py all` 重新生成三款候选与 `logs/draft/icon_options.png` 预览；`scripts/make_icon.py install A|B|C` 安装成 `assets/aramhelper.ico`（16~256 多尺寸）。
- 开机自启没装（用户不需要，已移除）；`auto` 守护与 `autostart` 子命令仍保留，想用再手动执行 `autostart` 即可。
- 管理命令：
  ```powershell
  .\.venv\Scripts\python.exe -m aramhelper.cli auto --status    # 看助手进程是否在跑、游戏进程是否在
  .\.venv\Scripts\python.exe -m aramhelper.cli auto --stop      # 停掉所有助手进程（守护 + 托盘）
  ```

## 使用步骤（手动/调试）

在项目根目录（`C:\Users\37264\WorkBuddy\2026-12-16-06-40-44`）打开终端：

```powershell
# 0. 离线看效果（不依赖游戏）：评分 / 出装 / 敌方评估示例
.\.venv\Scripts\python.exe -m aramhelper.cli demo

# 1. 更新数据（可选，新版本/新海克斯时）
.\.venv\Scripts\python.exe -m aramhelper.cli fetch-data

# 2. 第一步先跑探针：进入一局海克斯大乱斗后执行，正常玩一局，打完 Ctrl+C
.\.venv\Scripts\python.exe -m aramhelper.cli probe --watch

# 3. 选人阶段（开局选英雄时）：终端里看可选英雄的组合排行
.\.venv\Scripts\python.exe -m aramhelper.cli draft

#    离线模拟选人 / 全英雄最强组合榜（不用等选人）
.\.venv\Scripts\python.exe -m aramhelper.cli draft --champions 塔姆,凯尔,艾希 --team 斯莫德,厄运小姐
.\.venv\Scripts\python.exe -m aramhelper.cli draft --top 15

# 4. 开助手。先控制台模式看识别准不准：
.\.venv\Scripts\python.exe -m aramhelper.cli app --console

# 5. 控制台没问题了，开透明浮窗（点击穿透、不抢焦点）：
.\.venv\Scripts\python.exe -m aramhelper.cli app

# 6. 对局中想看双方装备/状态（终端）：单次 / 持续刷新 / JSON
.\.venv\Scripts\python.exe -m aramhelper.cli live
.\.venv\Scripts\python.exe -m aramhelper.cli live --watch
.\.venv\Scripts\python.exe -m aramhelper.cli live --json
```

`app` 会自己切换：选人阶段（前台是客户端窗口）显示左侧「选人组合推荐」面板，进入对局后自动切回卡面徽章/出装面板。

对局中每 10 秒会滚动写一次 `watch_summary_*.json`（直接关终端也不会丢），按 Ctrl+C 会正常收尾。`frames_*/` 里除了 `cards_*.jpg` 还会在每次选完卡时存一张 `post_pick_*.jpg`。

## 浮窗显示什么

- **选人阶段（左侧面板）**：可选英雄组合排行，每人 3 行——`#1 塔姆 54.0% → 61.3%`（基础胜率 → 粗估）／`棱彩 回归基本功 +5.8% · 黄金 小蜜蜂！！！ +8.8% · 白银 巫妖大脑 +6.2%`／`核心 心之钢 + 狂徒铠甲`（有队友搭配时右侧黄字 `搭配 斯莫德 +2.3%`）；当前自己的英雄标【你】
- **对局三选一（左侧面板）**：`塔姆 · 本局流派`，2~3 个流派（按选取率降序），每个 3 行——`#1 混伤命中 / 坦克 · 主流`（右对齐 `选 67%` / `胜 55.1%`）／`核心 心之钢 + 狂徒铠甲`／`后续 黄昏与黎明 → 裂隙制造者 → 轻灵之靴`；其余标 `备选` / `偏弱`。面板只占左侧且不挡中间三张卡
- **对局内（右侧常驻·可折叠）流派侧边栏**：收起时是 44×138 小竖条（英雄首字 + 竖排「流派」+ 展开箭头），点开后是 344px 宽面板——★ 一句话爽点（金色卡，如「无敌斩准备就绪！」）→ 流派标签可切换 + 核心/后续出装 → 推荐海克斯（本命 lift、已选 ✓、★联动）→ 已选 / 下一步 → 底部「收起 ›」。展开状态写 config 持久化；点击不会把游戏切到后台
  - 三套皮肤由 `config.json` 的 `archetypes.style` 切换（改完重启助手）：
    - `hextech`（默认）海克斯金：深蓝切角卡 + 双层金线 + 菱形排名徽章 + 金色高亮首选
    - `glass` 琉璃卡：每行独立玻璃卡片 + 青绿→蓝渐变描边 + 奖牌圆徽 + 选率/胜率数据胶囊
    - `hud` 斜切 HUD：无大底板、平行四边形斜带 + 大号金色编号，最轻量、最不挡画面
  - 对比预览：`logs/draft/style_options.png`；图标候选预览：`logs/draft/icon_options.png`
- **卡牌上方**：`#1 推荐 +4.9%`（绿）、`#2 +1.2%`（灰）、`#3 -6.3%`（红）；三张最高分低于阈值时底部黄条「三张偏弱，可重随（同稀有度）」
  - 评分徽章正上方是**知识库提醒条**（矢量图标，不依赖字体）：红三角「无效」（如嘉文四世 × 全凭身法：EQ 不算位移、仅 R 触发，评分降权 -6%）、琥珀三角「注意」（部分不触发/版本波动）、青绿四角星「绝配」（核心玩法联动，如卡莎 × 小蜜蜂）。可在设置或 `config.json` 的 `knowledge.card_notes` 关掉
- **右下角**：阵亡时显示出装——`核心 / 下一件 / 鞋子 / 敌方伤害构成`
- **顶部居中 toast**：按类型配色并自动折行——本人选到核心海克斯（绿色 `core`）：「已选 X → 核心玩法「…」；后续优先：…；出装方向：…」；已成型/敌方凑齐强组合（橙色 `combo`）：「组合成型：…」／「敌方 易（无极剑圣）凑齐 无限技能循环：秘术冲拳 + 虚幻武器！…别抱团…」；敌方强化（红色 `enemy`）仅聊天出现广播时才会弹（当前国服不会触发）
- 切换到其他窗口时浮窗隐藏；只在游戏窗口前台时出现

## 开源与自动更新（GitHub Releases）

仓库：<https://github.com/Ypchng/hextech-master>。发版与客户端更新全部基于 GitHub Releases，**不需要自建更新服务器**。

**客户端怎么检查更新**
- 打开主页面 4 秒后，后台线程（`update-check`，不阻塞界面）拉取更新清单 `update.json`，24 小时内至多成功检查一次（记录在 `%APPDATA%\AramHelper\update_state.json`）；失败静默，下次启动/手动可立即重试。
- 清单地址按顺序探测，任一可用即停（国内网络优先走镜像）：
  1. `https://github.com/Ypchng/hextech-master/releases/latest/download/update.json`
  2. `https://cdn.jsdelivr.net/gh/Ypchng/hextech-master@main/update.json`
  3. `https://raw.githubusercontent.com/Ypchng/hextech-master/main/update.json`
  4. GitHub API `/releases/latest`（读取 `update.json` 附件；没有附件时用 tag + exe 附件兜底）
- 发现新版本 → 首页顶部金色横幅「发现新版本 vX（当前 vY）· 日期 · 大小」+ 托盘通知：**更新内容 / 立即更新 / 忽略此版本**；设置页新增「关于与更新」（当前版本、上次检查、检查更新、打开发布页、启动自动检查开关）。
- 点「立即更新」→ 下载到 `%APPDATA%\AramHelper\updates\` 并强制校验 SHA256（清单缺校验值或校验失败一律拒绝）→ 确认后启动隐藏的替换脚本：等旧进程退出 → 覆盖当前 exe（失败重试 30s，失败保留旧版）→ 重新启动 → 清理临时文件。
- 下载地址只接受 https 且命中 GitHub / jsDelivr 域名；忽略版本只跳过该版本，出下一个版本会重新提示；清单里 `min_version` 高于当前版本时为强制更新（不显示忽略）。

**怎么发一个新版本**（维护者）
```bash
# 1) 改 aramhelper/__init__.py 的 __version__（如 1.1.0），提交并推送到 main
git add aramhelper/__init__.py && git commit -m "release: v1.1.0" && git push
# 2) 打 tag 并推送 → GitHub Actions 自动跑测试、打包 exe、算 SHA256、生成 update.json、创建 Release、把 update.json 提交回 main
git tag v1.1.0 && git push origin v1.1.0
```
之后所有 ≥v1.0.0 的客户端（自带更新器的版本）开机会自动提示。更早的旧版本没有更新器代码，需要手动发一次包；「联网更新数据」按钮只更新海克斯/胜率数据，不替换程序。

**版本与依赖**
- 版本号单一来源：`aramhelper/__init__.py` 的 `__version__`；Release 工作流会校验 tag（去掉 `v`）与之一致。
- **发版提交信息会写成客户端「更新内容」**（`update.json` 的 `notes`），请用玩家看得懂的话，例如 `feat: v1.1.0 新增×××、修复×××`。
- `requirements.txt` 运行依赖、`requirements-dev.txt` 测试/打包依赖；`.github/workflows/ci.yml` 在 push/PR 时跑测试，`release.yml` 在推 `v*` tag 时发版。
- 本地离线生成清单：`python scripts/make_update_manifest.py --exe release/HextechMaster.exe --tag v1.1.0 --out update.json`。

**开源许可与声明**
- 代码以 **MIT License** 开源（见 `LICENSE`）。
- 非 Riot Games 官方产品，未获 Riot 认可；仅用于学习交流、请勿商用。使用请遵守 Riot 的 Legal Jibber Jabber 政策与游戏用户协议。
- 海克斯图标、英雄原画来自 Riot 公开数据资源（CommunityDragon / Data Dragon），版权归 Riot Games 所有，仅作辅助展示；统计数据来自 AramMeta 等公开来源，详见「数据来源」。仓库不包含任何游戏内存读取、注入或破解内容。

## 配置（`config.json`）

首次运行生成，改完后重启生效。

```jsonc
{
  "regions": {
    // 相对游戏客户区的比例 [x, y, 宽, 高]，总宽高为 1
    "cards": [0.17, 0.15, 0.66, 0.40],   // 只截卡牌标题带（到 y=0.55 为止，避开 tooltip/聊天）
    "chat":  [0.00, 0.53, 0.34, 0.27]    // 左下聊天框区域（0.57~0.72 为聊天文字）
  },
  "ocr": { "lang": "zh-Hans", "upscale": 2.0 },
  "thresholds": {
    "reroll_if_best_below": -0.01,  // 最佳一张的评分低于它 -> 建议重随
    "enemy_strong_lift": 0.025,     // 敌方强化：全局 lift 阈值
    "enemy_strong_games": 3000,     // 敌方强化：全局样本下限
    "enemy_strong_champ_lift": 0.04,// 敌方强化：本命英雄 lift 阈值
    "build_hint": true              // 阵亡时是否算出装
  },
  "overlay": { "enabled": true, "toast_seconds": 7, "show_when_game_not_focused": false, "tray": true,
               "sidebar": true, "sidebar_expanded": false },  // 游戏内可折叠流派侧边栏 + 展开状态（点开/收起自动写入）
  "update": { "enabled": true, "check_on_start": true, "interval_hours": 24 },  // 启动后后台检查 GitHub Releases（24h 至多一次）
  "auto": { "poll_seconds": 3.0 },  // 随游戏启停守护的进程检查间隔
  "archetypes": { "max": 3, "min_group_games": 500, "style": "hextech" },  // 流派面板：个数/最低样本/皮肤（hextech | glass | hud）
  "knowledge": {                    // 海克斯知识库（无效/避坑/绝配提醒 + 核心玩法）
    "card_notes": true,             // 三选一卡面显示提醒条
    "penalize_invalid": true,       // 英雄专属无效/注意项在评分里降权
    "invalid_penalty": 0.06,        // 明确无效 -6%
    "caution_penalty": 0.015,       // 注意项 -1.5%
    "core_bonus": 0.03              // 属于「已选核心玩法后续优先」的海克斯加分 +3%（并标 ★核心玩法后续搭档）
  },
  "home": { "auto_start": true, "guided": false },   // 自动启动助手；guided=首次使用引导是否已收起（点「开始使用」后为 true）
  "probe": { "interval": 1.5, "max_card_frames": 20, "max_chat_frames": 25 },
  "draft": {                        // 选人组合推荐
    "ceiling_weight": 0.25,         // 海克斯上限折算权重（上限 = 三档首选 lift 各按 g/(g+500) 收缩后相加）
    "aug_shrink_games": 500.0,      // lift 小样本收缩常数
    "min_aug_games": 500,           // 首选海克斯最低样本（不够时仍取第 1 名兜底）
    "pair_weight": 0.5,             // 队友搭配 lift 折算权重
    "pair_min_games": 1000,         // 队友搭配最低共同样本（且 z >= 2）
    "min_champ_games": 1000,        // 英雄进入排行/榜单的最低样本
    "core_items": 2,                // 核心装件数
    "min_item_pick": 0.08,          // 核心装最低选取率
    "overlay_rows": 5               // 选人浮窗最多显示几个候选
  },
  "augment_aliases": {}             // 手动补 OCR 易错名：{ "识别出来的错字": 海克斯id }
}
```

区域就是踩坑踩出来的：最早 `cards` 取到 0.90 高，把下方 tooltip 和聊天框都卷进来，Windows OCR 反而会漏卡名（实测漏过「快步」）。裁到标题带 `[0.17, 0.15, 0.66, 0.40]` 后，同一批截图 4 帧 12 张卡全部 `score=1.0` 命中，聊天里的「伤不过三」也不会再被误当卡牌。

调区域时不用改代码：先跑 `probe` 并在 `frames_*/` 里看截出来的 `cards_*.jpg`，判断框偏了就改这四个比例数。

## 评分口径

- 轮次按「三选一出现了第几次」推进（第 1 次=开局，之后每次卡面消失算一轮结束），不依赖聊天记录已选
- 每张卡：`score = 0.75 × 本命英雄轮次 lift + 0.25 × 全局 lift`
- 本命样本 < 30 局用本命英雄整体；仍不足退到全局榜前 3；再不足直接用全局 lift（此时 score = 全局 lift）
- 输出里同时给 `本命/轮次 lift（局数）` 和 `全局 lift`，方便自己判断样本够不够
- 敌方强化只有已缓存过详情页的英雄才有本命数据，否则按全局阈值判定

## 选人组合怎么算的（draft）

- 候选 = 自己当前预选/已选英雄 + LCU `benchChampions` 长凳里还能换的英雄；队友 = `myTeam` 里其他人的已选/预选（用于搭配加成）
- 三档海克斯 = 该英雄 tier-list `top` 里棱彩/黄金/白银各自收益最高的第 1 名（样本 < 500 时跳过，若全都不够仍取第 1 名）
- 核心两件 = `destinyItem.items` 里 `lift>0 且 pick>=8%` 的成装（排除鞋、散件），按 `lift × pick` 取前 2；不够再放宽到 `lift>0`，仍不够才按选率兜底；佛耶戈/洛/约里克没有出装统计，显示「样本不足」
- 队友搭配 = `pairs` 里与该队友英雄的协同 `lift`（样本 >= 1000 且 z >= 2）
- `粗估胜率 = 英雄基础胜率 + 0.25 × Σ(三档 lift × g/(g+500)) + 0.5 × Σ队友搭配 lift`
- **这是折价估算不是预测**：英雄基础胜率样本 1.7 万~20 万局最可信；lift 是条件统计（选这些海克斯/装备的人本来就更容易赢、也不一定拿得到），所以只按 25%/50% 折算。权重都能在 `config.json` 的 `draft` 里改
- 下一局进选人时如果 `draft` 报「没解析到可选英雄」，把 `logs/draft/select_*.json` 发我，按里面真实字段（`benchChampions` / `myTeam` / `actions`）校准

## 知识库与适配度（口径与来源）

**知识库** `scripts/knowledge_source.py`（人工整理的可读源，中文名）→ `scripts/build_knowledge.py` 解析成 id →
`data/knowledge/bugs.json`（issues：id / augments[] / champions[] / severity / short / title / detail / source / date；champions 为空=通用机制）
与 `data/knowledge/cores.json`（核心玩法：海克斯 + 英雄条目 why / items / followups / tip）。修改源后重跑
`.venv\Scripts\python.exe scripts\build_knowledge.py` 即可重建并校验名字。

- `invalid`（20 条）：明确对某英雄无效/0 收益/负收益 → 卡面红三角提醒 + 评分 -6%（`invalid_penalty`）。例：嘉文四世 EQ 二连不算位移，全凭身法/大地苏醒/狂徒豪气等只被 R 触发；图奇被动/E/W 都不触发虚幻武器；乐芙兰用不了回归基本功（大招）等
- `caution`（34 条）：部分技能不触发、机制注意、版本波动（已修复/待确认）→ 琥珀三角 + 评分 -1.5%。例：锤石 QWER 都吃不到全凭身法；派克/千珏/卑尔维斯同；虚幻武器对普朗克 Q、希维尔 W、克格莫 W 等不触发
- `synergy`（22 条）：正向绝配 / 核心玩法联动 → 青绿四角星，不降权
- 通用机制条目（champions 为空）：如「位移标签」「虚幻武器只复制命中特效」「神射法师只认普攻」「炼狱导管不叠面具/火炬」等，会在对应海克斯图鉴里展示，但**不会**给单个英雄扣分（避免误伤）
- 来源：NGA 坑点/避雷/bug 讨论帖、lol.qq.com 不适配总结、apexlol wiki、海斗小助手攻略等，条目里带来源与日期；社区结论随版本会变，仅作提醒，以实测为准
- 口径：只有**英雄专属**的 invalid/caution 才参与评分降权（`knowledge.penalty`），避免通用说明误伤

**适配度** `aramhelper/synergy.py`（数据 `data/arammeta/augment-stats.json`，约 9MB，173 英雄 × 三档；共 23,728 条）：

- `lift`（本命收益）= 该英雄拿该海克斯的胜率 − 该英雄整体胜率（AramMeta 条件统计）
- `fit`（适应度 0~99）= 该英雄 lift 在「所有拿过该海克斯的英雄」中的百分位（样本 < 200 的英雄不参与排名）。回答「这件海克斯是否特别适合他」，而不是「海克斯本身强不强」
- `outliers` 低档高配 = 非棱彩、fit ≥ 85 且 lift ≥ +2%（样本 ≥ 500），首页榜单用 gems（lift ≥ +3%、fit ≥ 90、样本 ≥ 800）。例：小蜜蜂（黄金）× 卡莎 lift +12.3% / fit 100；鼓声暴起（黄金）× 赫卡里姆 +12.5%
- `avoid` = lift ≤ -2.5%（样本 ≥ 1500）用于英雄流派页的「本命收益为负」列表
- 英雄详情 `data/cache/champions/*.json`（173 个已全部缓存）里的 `poolAugments` 可判断当前版本池子能否刷到（`synergy.can_roll`）

## 对局实时：不读内存能拿到什么

数据来源只有官方 Live Client API：`GET https://127.0.0.1:2999/liveclientdata/allgamedata`（国服实测 `gameMode=KIWI`、`mapName=Map12`，自签证书仅本机回环，只读）。主页面「对局实时」页由后台线程每 1.5 秒轮询一次（`urllib3.PoolManager` 复用连接，首次约 48ms、后续约 5ms；界面线程只在数据签名变化时重建页面），`cli live [--json] [--watch]` 是它的命令行版。

**能拿到（实测 `logs/probe/live_*.json`）**

- **本人**：实时 `currentHealth/maxHealth`、`resourceValue/resourceMax`（法力/能量/怒气）、14 项属性（攻击力、法术强度、护甲、魔抗、攻速、技能急速、暴击率/暴击伤害、移速、攻击距离、全能吸血、生命回复、韧性、治疗护盾强度）、当前金币、等级、Q/W/E/R + 被动技能等级、装备栏、召唤师技能
- **双方 10 人**（`allPlayers`，队友与敌方同样可见，属记分板公开信息）：英雄（国服 `championName` 是称号如“河流之王”，用 `rawChampionName` 英文别名 + 数据索引反查中文名）、等级、6 格装备 + 饰品位（魄罗佳肴等消耗品自动排除）、召唤师技能（国服本地化名“闪现/标记/清晰术/幽灵疾步”）、KDA、补刀、阵亡状态与复活倒计时
- **事件流**：击杀（含助攻）、团灭、大小龙（含抢龙）、推塔、水晶、一血、游戏开始，翻成中文按时间倒序列出最近 8 条
- **本人已选海克斯（推断）**：「对局实时」页通过 `self_pick_records()` 取本局记录（来源 `click`/`api`/`chat`，页面标注「三选一点击 / 接口信号 / 聊天广播」），据此显示：
  - 「本局海克斯 · 已选与核心玩法」卡片：已选 chips → 命中知识库核心玩法时的标题/为什么适合/后续优先（逐项标「本英雄池可刷 / 池子未确认 / 当前池子不在列表 · ±x%」）/出装方向/其他高适配/要点；已成型强组合另起一行
  - 三选一卡面上，属于已选玩法后续优先的海克斯自动 `★核心玩法后续搭档` 并加分
  - 「{英雄} · 可刷海克斯 & 强势流派」卡片：本英雄可刷海克斯榜（按 lift 降序、g≥300、池子校验，标「已选/本英雄可刷/池子未确认」）+ 当前版本强势流派（选取率/胜率/核心海克斯/后续装）；无样本时给说明不编造

**拿不到（官方接口限制，界面如实说明，不编造）**

- 非本人（队友/敌方）的实时血条、蓝条、当前属性 —— `allPlayers` 里没有这些字段，只有 `scores` / `items` / `level` / `isDead`
- 符文（`runes` 在 KIWI 下为 `null`、`fullRunes` 为空对象）
- 他人技能等级/冷却
- 敌方强化/敌方已选海克斯（见上文可得性说明；本人已选为点击推断而非官方字段）

**口径细节**：`championName` 用 `store.match_champion` 反查，失败再走 `rawChampionName` 的 `game_character_displayname_Xxx` 英文别名；装备名优先用本地 Data Dragon 中文名（接口会给“暴风大剑”，本地是“暴风之剑”）；百分比属性 `tenacity` 等 ≤1 按小数 ×100，>1 直接按百分数（实测韧性 5.0 显示 5%）。

## 海克斯图鉴筛选：17 类属性标签

`scripts/build_tags.py` 给 239 个海克斯全部打标 → `data/knowledge/tags.json`（`{updated, source, tags:[{key,name,desc}], by_augment:{id:[keys]}}`），`KnowledgeBase` 加载后提供 `tag_defs()/tags_for_augment()/augments_with_tags(keys, match_all)`。

- 17 类：`atkspd` 攻速、`crit` 暴击、`physical` 物理输出、`magic` 法术输出、`haste` 技能急速、`tank` 生命/防御、`heal` 治疗/护盾、`ms` 移速、`onhit` 普攻/射程、`skill` 技能/触发、`ult` 大招、`summoner` 召唤/符文、`econ` 经济/装备、`quest` 任务/成长、`pen` 真伤/穿透、`cc` 控制、`random` 随机/质变
- 打法：AramMeta `cats` 类别 + 中文描述关键词规则自动打标，再用 `OVERRIDES` 人工校正易误判条目（如 `虚幻武器=[onhit, skill]` 不带急速、`易损=[crit, skill]`、`灵巧=[atkspd]`、`狂热者=[atkspd, crit]`、`珠光护手=[crit]`、`渴血=[heal]`、`终极刷新=[ult]`、`史上最大雪球=[summoner]`、`冰寒=[cc]`、`穿针引线=[pen]`）
- 图鉴页标签条可多选：**多选 = 同时满足（交集）**，例如「攻速 ∩ 暴击」= 同时带两个标签的海克斯；也可在搜索框直接搜标签中文名
- 改标签规则后重跑 `.venv\Scripts\python.exe scripts\build_tags.py` 重建并打印每类计数（当前：生命防御 77 / 技能触发 70 / 法术 62 / 治疗护盾 57 / 普攻射程 44 / 急速 43 / 物理 36 / 移速 30 / 召唤 26 / 控制 24 / 经济 22 / 任务 22 / 攻速 18 / 真伤穿透 16 / 暴击 15 / 大招 14 / 随机 11）

## 英雄流派筛选：游戏定位 + 攻击距离

- 定位来自 Data Dragon 英雄 `tags`，映射为 坦克 / 战士 / 刺客 / 法师 / 射手 / 辅助（`ROLE_ORDER`）；**多选 = 并集**（匹配任一），保留英雄的多重定位 —— 例如婕拉 `tags=["Mage","Support"]` → 「法师/辅助」
- 攻击距离取 Data Dragon `stats.attackrange`（`Champion.attack_range`）：≤300 近战，>300 远程（婕拉 575、卡莎 525、锤石 450 为远程；嘉文、塔姆 175 为近战）
- 可与搜索、定位、近战/远程任意组合；列表行显示 `英雄名 · 法师/辅助`，详情标题旁显示定位 chips 与「远程 · 攻击距离 575」
- 仅作用于「英雄流派」页签；选人推荐与对局评分仍用全量英雄

## 测试

`.venv\Scripts\python.exe -m pytest -q` → **98 passed**（数据/评分/卡面识别/选人/浮窗流派皮肤/守护/知识库/适配度/主页面 offscreen/海克斯标签/英雄定位筛选/对局实时解析与视图/点击选卡与核心玩法（含「OCR 跑完前先点卡」「点完移开鼠标」「点击被后台线程按按下瞬间记录」等用例）/特殊联动与高燃台词/繁简兜底等；`tests/test_live.py` 用真实对局采集样本验证解析、`tests/test_tags.py` 校验 239 条全打标与人工校正项、`tests/test_selfpick.py` 覆盖 `ClickPickTracker` / `coreplan` / `rating` 后续搭档加成 / worker 记录与组合 toast / 实时视图新字段、`tests/test_combos.py` 覆盖 8 组特殊联动/专属台词/评分加分/实时视图/简体兜底、`tests/test_sidebar.py` 覆盖侧边栏模型/worker 下发缓存/点击展开收起与持久化/流派切换/开箱自检/首次引导/OCR 语言回退、`tests/test_updater.py` 覆盖版本比较/多源清单回退/24h 节流/忽略与强制更新/SHA256 下载校验/自替换脚本与 UI 横幅）。

## 数据来源

- AramMeta（`https://arammeta.com/`，MIT）—— 海克斯/英雄/出装统计（`tier-list.json`）与海克斯×英雄全矩阵（`augment-stats.json`），当前 16.24 版本
- CommunityDragon `cherry-augments.json`（zh_cn）—— 海克斯国服名称
- Data Dragon `zh_CN` —— 英雄名、装备名与价格
- 知识库：社区攻略/实测人工整理（见上）
- 数据只读缓存在 `data/`，`data/cache/champions/` 是按需拉取的英雄详情（现已全部缓存并随 exe 打包）
- `fetch-data` 会下载 `augment-stats.json`（`DATA_URLS["augment_stats"]`，版本变化或 `--force` 时重下）；主页面「设置 → 联网更新数据」也可触发

## 封号与边界（实话）

- 不做：读游戏内存、注入 DLL、hook、自动点选/自动走位、改皮肤、改客户端、多开、自动脚本。腾讯游戏安全中心公告打击的是这些。
- 做：读本地 `2999` 和 LCU 进程命令行里的端口/token、截游戏画面做 OCR、普通权限置顶透明窗。等同于录屏/直播软件 + 数据网站查表。
- 但它是第三方非官方工具，理论上没有"官方许可"这回事；最坏情况按"使用第三方辅助软件"处理也并非零可能。所以：**只自用、不发布、不传播、不收费**，先用 `--console` 和 `probe` 看行为是否正常。
- LCU token 读取走进程命令行（`psutil`），在国服 WeGame 启动路径下端口/命令行可能取不到；取不到只影响选人阶段兜底，对局中我方英雄靠 Live API 的英文名匹配，不影响主功能。

## 目录

```
aramhelper/
  cli.py        命令行入口
  config.py     默认配置 + config.json 读写
  data.py       海克斯/英雄/装备数据索引与模糊匹配
  fetch_data.py 下载数据
  rating.py     三选一评分、重随判断、敌方强化判定
  archetypes.py 英雄流派（itemClusters.groups：选取率/胜率/核心装/成型顺序）
  build.py      出装建议
  chat.py       聊天广播解析、玩家归属、去重
  ocr.py        Windows OCR 封装
  vision.py     卡面文字识别为海克斯
  capture.py mss 抓屏 + 区域换算
  winapi.py     窗口/DPI 工具
  liveclient.py Live Client API（原始快照解析：本人属性/双方装备/事件流）
  gameinfo.py   对局实时视图模型（中文转换、事件翻译、已选海克斯/核心玩法/本英雄可刷榜/流派、纯文本/JSON 输出）
  coreplan.py   核心玩法规划（已选→后续优先海克斯/出装/要点、强组合规则 COMBO_RULES、本英雄可刷海克斯、特殊联动搭档优先）
  combos.py     特殊联动（8 组 1+1>2 组合：台风+物法皆修等，含英雄专属高燃台词、搭档/成型查询）
  champguide.py 流派侧边栏数据模型 + 一句话玩法爽点（专属联动台词优先，否则按流派/核心装生成）
  sidebar.py    游戏内右侧可折叠流派侧边栏窗口（点击展开/收起、切流派、不抢焦点、状态持久化）
  preflight.py  开箱自检（内置数据 / OCR / 后台助手 / 浮窗与侧边栏 / 游戏进程 / 显示模式）
  updater.py    自动更新（多源 update.json、版本比较/节流/忽略、SHA256 下载校验、退出自替换脚本）
  t2s_fallback.py 内置 4056 字繁→简兜底表（冻结环境缺 zhconv 数据时不泄漏繁体）
  selfpick.py   本人已选海克斯推断（三选一点击位置映射 + 来源标注 + 接口信号解析）
  lcu.py        LCU API（选人 session / 兜底）
  draft.py      选人阶段组合推荐（候选英雄 + 三档海克斯 + 核心装 + 队友搭配）
  overlay.py    PySide6 透明点击穿透浮窗 + 系统托盘图标 + 卡面提醒条
  home.py       主页面 GUI（首页 / 对局实时 / 海克斯图鉴 / 英雄流派 / 设置 / 托盘 / 助手启停）
  knowledge.py  知识库读取（无效/注意/绝配提醒、评分降权、核心玩法、海克斯属性标签）
  synergy.py    海克斯×英雄适配度（lift / fit / 低档高配 / 避坑 / 池子判断）
  app.py        主循环（HelperWorker）
  auto.py       随游戏启停守护（等游戏进程出现 -> 拉起 app -> 游戏退出后关闭）
  shortcut.py   桌面图标 / 启动文件夹自启快捷方式
  probe.py      环境探针 / 对局采集
  demo.py       离线演示
  paths.py      路径与格式化
scripts/
  make_icon.py     图标生成（三候选 A/B/C：`all` 出预览图，`install A|B|C` 安装并重写 ico/png）
  render_styles.py 离线渲染三种流派面板皮肤并叠加真实截图（出 logs/draft/style_options.png）
  knowledge_source.py 知识库人工整理源（中文名，可读可改）
  build_knowledge.py  把源编译成 data/knowledge/bugs.json + cores.json 并校验名字
  build_tags.py      给 239 个海克斯打 17 类属性标签 → data/knowledge/tags.json
  render_card_notes.py 离屏渲染卡面徽章 + 提醒条预览（logs/draft/card_notes_preview.png）
  fetch_splashes.py 下载英雄原画并裁切为 880×320 横幅 → data/champions_splash/<alias>.jpg
  make_update_manifest.py 生成 update.json（exe 的 sha256/size/notes/下载地址，CI 与本地发版共用）
  render_home.py   离屏渲染主页面各页签截图（logs/draft/home_*.png）
  build_exe.py     打包单文件 exe（PyInstaller）+ 自动自检
  update_desktop_shortcut.py 把桌面快捷方式指向打包好的 exe
main.py           exe 入口（无参数默认打开主页面，其余透传 CLI）
assets/          应用图标（aramhelper.ico / .png，浮窗、托盘、桌面图标共用；候选在 assets/candidates/）
tests/           单元测试（pytest；含 test_live.py 实时解析、test_tags.py 标签完整性、test_updater.py 自动更新）
.github/workflows/  ci.yml（push/PR 跑测试）、release.yml（推 v* tag 自动打包发 Release）
update.json      最新版本清单（发版 CI 自动更新；Release 附件与 main 镜像）
data/            内置数据（arammeta / cdragon / ddragon / cache / knowledge / augment_icons 239 张海克斯符文图标 / champions_splash 173 张英雄原画横幅，随 exe 打包）
logs/            运行日志与探针输出（auto.log 为守护日志，不入库）
```
