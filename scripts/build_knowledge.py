"""把 scripts/knowledge_source.py 编译为 data/knowledge/{bugs,cores}.json。

- 英雄名 / 海克斯名 / 装备名 全部解析成 id 或校验存在；
- 解析失败会列出并返回非 0，避免知识库悄悄丢条目。

用法: python scripts/build_knowledge.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from aramhelper.data import DataStore  # noqa: E402
import knowledge_source as src  # noqa: E402


def main() -> int:
    store = DataStore().load()
    aug_by_name = {a.name: a.id for a in store.augments.values()}
    aug_by_name.update({a.name_tw: a.id for a in store.augments.values()})
    champ_by_name = {}
    for cid, c in store.champions.items():
        for nm in (c.name, c.title, c.alias, c.name_en):
            if nm:
                champ_by_name.setdefault(nm, cid)
    item_names = {str(v.get("name") or ""): k for k, v in store.items.items()}
    errors: list[str] = []

    def resolve_aug(name: str) -> int | None:
        if name in aug_by_name:
            return aug_by_name[name]
        # 去掉标点/空白再试
        key = name.replace("！", "!").replace("，", ",").strip()
        for nm, aid in aug_by_name.items():
            if nm.replace("！", "!").replace("，", ",").strip() == key:
                return aid
        errors.append(f"未知海克斯: {name}")
        return None

    def resolve_champ(name: str) -> int | None:
        if name in champ_by_name:
            return champ_by_name[name]
        cid = store.match_champion(name)
        if cid is None:
            errors.append(f"未知英雄: {name}")
        return cid

    issues_out: list[dict] = []
    seen_ids: set[str] = set()
    for raw in list(src.GLOBAL_NOTES) + list(src.ISSUES):
        iid = raw["id"]
        if iid in seen_ids:
            errors.append(f"重复条目 id: {iid}")
            continue
        seen_ids.add(iid)
        aids = [resolve_aug(n) for n in raw.get("augments") or []]
        cids = [resolve_champ(n) for n in raw.get("champions") or []]
        if any(x is None for x in aids) or any(x is None for x in cids):
            continue
        if not aids:
            errors.append(f"条目 {iid} 没有海克斯")
            continue
        issues_out.append({
            "id": iid,
            "augments": aids,
            "augment_names": [store.augments[a].name for a in aids],
            "champions": cids,
            "champion_names": [store.champions[c].name for c in cids],
            "severity": raw.get("severity", "caution"),
            "short": raw.get("short", ""),
            "title": raw.get("title", ""),
            "detail": raw.get("detail", ""),
            "source": raw.get("source", ""),
            "date": raw.get("date", ""),
        })

    bugs = {
        "version": 1,
        "updated": src.UPDATED,
        "game_patch": store.patch,
        "disclaimer": "玩家社区实测与攻略汇总，海克斯版本更新频繁，部分结论可能随版本变动；以游戏内实际为准。",
        "issues": issues_out,
    }

    cores_out: list[dict] = []
    for core in src.CORES:
        aid = resolve_aug(core["augment"])
        if aid is None:
            continue
        champs = []
        for c in core.get("champions") or []:
            cid = resolve_champ(c["champion"])
            if cid is None:
                continue
            items = []
            for it in c.get("items") or []:
                if it not in item_names:
                    errors.append(f"未知装备: {c['champion']} / {it}")
                else:
                    items.append(it)
            fus = []
            for f in c.get("followups") or []:
                if f not in aug_by_name and f.replace("！", "!") not in {k.replace("！", "!") for k in aug_by_name}:
                    errors.append(f"未知后续海克斯: {c['champion']} / {f}")
                else:
                    fus.append(f)
            champs.append({
                "champion": cid,
                "champion_name": store.champions[cid].name,
                "why": c.get("why", ""),
                "items": items,
                "followups": fus,
                "tip": c.get("tip", ""),
            })
        cores_out.append({
            "augment": aid,
            "augment_name": store.augments[aid].name,
            "title": core.get("title", ""),
            "tagline": core.get("tagline", ""),
            "summary": core.get("summary", ""),
            "champions": champs,
        })
    cores = {"version": 1, "updated": src.UPDATED, "cores": cores_out}

    if errors:
        print("解析错误：")
        for e in errors:
            print("  -", e)
        return 1

    out_dir = ROOT / "data" / "knowledge"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "bugs.json").write_text(json.dumps(bugs, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "cores.json").write_text(json.dumps(cores, ensure_ascii=False, indent=1), encoding="utf-8")
    n_inv = sum(1 for i in issues_out if i["severity"] == "invalid")
    n_cau = sum(1 for i in issues_out if i["severity"] == "caution")
    n_syn = sum(1 for i in issues_out if i["severity"] == "synergy")
    print(f"issues {len(issues_out)} (invalid {n_inv} / caution {n_cau} / synergy {n_syn})")
    print(f"cores {len(cores_out)} -> entries {sum(len(c['champions']) for c in cores_out)}")
    print("written:", out_dir / "bugs.json", out_dir / "cores.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
