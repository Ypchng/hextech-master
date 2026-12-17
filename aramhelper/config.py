"""config.json 的默认值与读取（自动补齐新增字段）。"""
from __future__ import annotations

import copy
import json
from typing import Any

from .paths import CONFIG_FILE

DEFAULTS: dict[str, Any] = {
    # 屏幕坐标全部用比例（相对游戏窗口客户区），单位 [x, y, w, h]，取值 0..1
    "regions": {
        # 海克斯三选一搜索区域：只截三张卡牌的标题/说明上半部分（避开下方 tooltip 与聊天框）
        # 实测 2560x1440：标题在 y≈0.40，x≈0.28~0.72；裁小后 OCR 明显更稳更快
        "cards": [0.17, 0.15, 0.66, 0.40],
        # 左下聊天框（0.57~0.72 为聊天文字区；商店打开时会被商店面板遮住）
        "chat": [0.00, 0.53, 0.34, 0.27],
    },
    "ocr": {
        "lang": "zh-Hans",
        "upscale": 2.0,          # 截取区域先放大再 OCR，小字更稳
    },
    "thresholds": {
        "reroll_if_best_below": -0.01,   # 三张里最好的一张也低于 -1% 时建议重随
        "enemy_strong_lift": 0.025,      # 敌方拿到全局胜率提升 >= 2.5% 的强化 → 预警
        "enemy_strong_games": 3000,      # 且样本数足够
        "enemy_strong_champ_lift": 0.04, # 或该英雄专属胜率提升 >= 4%
        "build_hint": True,              # 阵亡/开商店时显示下一件装备提示
    },
    "overlay": {
        "enabled": True,
        "toast_seconds": 7,
        "show_when_game_not_focused": False,
        "tray": True,             # 系统托盘图标（右键退出）；关掉后无控制台模式下只能任务管理器结束
        "sidebar": True,          # 对局内右侧可折叠「流派侧边栏」（推荐出装/海克斯/一句话爽点）
        "sidebar_expanded": False,  # 侧边栏展开状态（点开后持久记住，下一局/重启仍保持）
    },
    # 神卡高光时刻（三选一拿到「命定神卡 / 封神时刻」的短暂庆祝 + 侧边栏本局高光）
    "celebration": {
        "enabled": True,          # 高光动效总开关（落章/粒子/边缘光/组合进度）
        "sound": True,            # 提示音开关（短促合成音，独立于动效）
        "min_games": 300,         # 判定「神卡」所需的英雄×海克斯最低样本
        "t2_fit": 95.0,           # T2 命定神卡：适配度下限（百分位）
        "t2_lift": 0.04,          # T2 命定神卡：本命 lift 下限（+4.0%）
        "core_fit": 85.0,         # 知识库核心玩法条目的放宽适配度
        "core_lift": 0.02,        # 知识库核心玩法条目的放宽 lift
        "t3_fit": 98.0,           # T3 天选之子：适配度下限
        "t3_lift": 0.06,          # T3 天选之子：本命 lift 下限（+6.0%）
    },
    "auto": {
        "poll_seconds": 3.0,      # 随游戏启停守护的检查间隔
    },
    "probe": {
        "interval": 1.5,
        "max_card_frames": 20,
        "max_chat_frames": 25,
    },
    # 对局中三选一时列出的英雄流派（AramMeta itemClusters 的出装/玩法分组）
    "archetypes": {
        "max": 3,               # 最多列出几个流派（按选取率排序）
        "min_group_games": 500, # 流派最低样本
        "style": "hextech",     # 面板风格：hextech（海克斯切角）/ glass（极光琉璃）/ hud（斜切条）
    },
    # 选人阶段「组合推荐」：粗估胜率 = 基础胜率 + ceiling_weight×海克斯上限 + pair_weight×队友搭配
    "draft": {
        "ceiling_weight": 0.25,
        "aug_shrink_games": 500.0,
        "min_aug_games": 500,
        "pair_weight": 0.5,
        "pair_min_games": 1000,
        "min_champ_games": 1000,
        "core_items": 2,
        "min_item_pick": 0.08,
        "overlay_rows": 5,
    },
    # 海克斯知识库（无效/避坑提醒 + 核心玩法）
    "knowledge": {
        "card_notes": True,       # 三选一卡面显示 ⚠无效/注意、★绝配 提醒条
        "penalize_invalid": True, # 英雄专属无效/注意项在评分里降权
        "invalid_penalty": 0.06,  # 明确无效 -6%
        "caution_penalty": 0.015, # 注意项 -1.5%
    },
    # 自动更新（GitHub Releases，见 aramhelper/updater.py）
    "update": {
        "enabled": True,          # 检查更新总开关
        "check_on_start": True,   # 打开主页面后后台检查（24 小时至多一次）
        "interval_hours": 24,     # 自动检查间隔（小时）
    },
    # 界面主题（主页面 / 侧边栏 / 浮窗共用）
    "ui": {
        "theme": "aurora",      # aurora=极光玻璃 / lol=海克斯金（LOL 风格）
    },
    # 主页面
    "home": {
        "auto_start": True,     # 打开主页面时自动启动助手
        "guided": False,        # 首次使用引导卡是否已收起（false=首次打开时展示开箱自检）
    },
    # 国服 OCR 识别不出来的海克斯名，可以在这里手工补别名：{"识别文本": 海克斯id}
    "augment_aliases": {},
}


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(path=None) -> dict:
    """读取 config.json；不存在时写出默认配置。字段缺失时用默认值补齐。"""
    path = path or CONFIG_FILE
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            raw = {}
        cfg = _merge(DEFAULTS, raw)
    else:
        cfg = copy.deepcopy(DEFAULTS)
    try:
        if not path.exists() or path.read_text(encoding="utf-8") != json.dumps(cfg, ensure_ascii=False, indent=2) + "\n":
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception:
        pass
    return cfg


def save_config(cfg: dict, path=None) -> bool:
    """把配置写回 config.json（主页面「保存设置」用）。"""
    path = path or CONFIG_FILE
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return True
    except Exception:
        return False
