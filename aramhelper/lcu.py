"""LCU（League Client Update）本地接口：只读，用于选人阶段与客户端状态。"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


@dataclass
class LcuInfo:
    port: int
    token: str
    region: str = ""


@dataclass
class SelectState:
    """选人阶段（LCU champ-select session）里对推荐有用的部分。"""
    phase: str = "ChampSelect"
    local_cell: int | None = None
    local_champion_id: int | None = None
    bench_ids: list[int] = field(default_factory=list)   # 长凳上还能换的英雄
    team_ids: list[int] = field(default_factory=list)    # 队友已选/预选英雄
    candidates: list[int] = field(default_factory=list)  # 自己当前 + 长凳（去重）
    signature: tuple = ()


def _pos_int(v) -> int:
    try:
        n = int(v)
        return n if n > 0 else 0
    except Exception:
        return 0


def parse_select_state(session: dict | None, phase: str = "ChampSelect") -> SelectState | None:
    """从 LCU 选人 session 提取自己英雄、长凳英雄、队友英雄。

    兼容性处理：
    - benchChampions 可能是 dict 列表（{championId, enabled, ...}）或 int 列表
    - myTeam 里英雄可能只在 championId（已锁）或 championPickIntent（悬停）
    - cellId 缺失时退化成「只列长凳」
    """
    if not isinstance(session, dict) or not session:
        return None
    cell_raw = session.get("localPlayerCellId")
    try:
        local_cell = int(cell_raw) if cell_raw is not None else None
    except Exception:
        local_cell = None

    local_cid = 0
    team_ids: list[int] = []
    for m in session.get("myTeam") or []:
        if not isinstance(m, dict):
            continue
        cid = _pos_int(m.get("championId")) or _pos_int(m.get("championPickIntent"))
        if not cid:
            continue
        is_local = local_cell is not None and _pos_int(m.get("cellId")) == local_cell
        if is_local:
            local_cid = cid
        elif cid not in team_ids:
            team_ids.append(cid)

    bench: list[int] = []
    for b in session.get("benchChampions") or []:
        if isinstance(b, dict):
            if b.get("enabled") is False:
                continue
            cid = _pos_int(b.get("championId"))
        else:
            cid = _pos_int(b)
        if cid and cid not in bench:
            bench.append(cid)

    candidates: list[int] = []
    if local_cid:
        candidates.append(local_cid)
    for cid in bench:
        if cid not in candidates:
            candidates.append(cid)
    if not candidates and not team_ids:
        return None
    return SelectState(
        phase=phase, local_cell=local_cell,
        local_champion_id=local_cid or None,
        bench_ids=bench, team_ids=team_ids, candidates=candidates,
        signature=(local_cid, tuple(sorted(bench)), tuple(sorted(team_ids))),
    )


def _parse_lockfile(path: Path) -> LcuInfo | None:
    try:
        parts = path.read_text(encoding="utf-8", errors="ignore").strip().split(":")
        if len(parts) >= 5:
            return LcuInfo(port=int(parts[2]), token=parts[3], region="")
    except Exception:
        pass
    return None


def discover() -> LcuInfo | None:
    """从 LeagueClientUx 进程命令行（WeGame 启动也可用）或 lockfile 找端口与 token。"""
    try:
        import psutil
    except Exception:
        psutil = None  # type: ignore

    if psutil is not None:
        for proc in psutil.process_iter(["name", "cmdline", "exe"]):
            try:
                name = (proc.info.get("name") or "").lower()
                if name not in ("leagueclientux.exe", "leagueclient.exe"):
                    continue
                cmd = proc.info.get("cmdline") or []
                port = token = None
                region = ""
                for arg in cmd:
                    if arg.startswith("--app-port="):
                        port = int(arg.split("=", 1)[1])
                    elif arg.startswith("--remoting-auth-token="):
                        token = arg.split("=", 1)[1]
                    elif arg.startswith("--region="):
                        region = arg.split("=", 1)[1]
                if port and token:
                    return LcuInfo(port=port, token=token, region=region)
                # 进程在但命令行没给全（权限等）：退回同目录 lockfile
                exe = proc.info.get("exe")
                if exe:
                    lf = _parse_lockfile(Path(exe).parent / "lockfile")
                    if lf:
                        return lf
            except Exception:
                continue

    # 最后的兜底：常见安装目录（只覆盖少数默认路径）
    for lf in (
        Path(r"C:\Program Files\Tencent\LeagueClient\lockfile"),
        Path(r"C:\WeGameApps\英雄联盟\LeagueClient\lockfile"),
    ):
        if lf.exists():
            info = _parse_lockfile(lf)
            if info:
                return info
    return None


class LcuClient:
    def __init__(self, info: LcuInfo):
        self.info = info
        self.base = f"https://127.0.0.1:{info.port}"
        self.last_error = ""
        self._session = requests.Session()
        self._session.auth = ("riot", info.token)
        self._session.verify = False

    @classmethod
    def connect(cls) -> "LcuClient | None":
        info = discover()
        return cls(info) if info else None

    def get(self, path: str, timeout: float = 2.0):
        try:
            r = self._session.get(self.base + path, timeout=timeout)
            if r.status_code != 200:
                self.last_error = f"{path} -> HTTP {r.status_code}"
                return None
            return r.json() if r.content else None
        except Exception as exc:
            self.last_error = f"{path} -> {exc}"
            return None

    def phase(self) -> str | None:
        """None / Lobby / ChampSelect / InProgress / ..."""
        val = self.get("/lol-gameflow/v1/gameflow-phase")
        return val if isinstance(val, str) else None

    def summoner(self) -> dict | None:
        return self.get("/lol-summoner/v1/current-summoner")

    def gameflow_session(self) -> dict | None:
        return self.get("/lol-gameflow/v1/session")

    def champ_select_session(self) -> dict | None:
        return self.get("/lol-champ-select/v1/session")

    def current_champion_id(self) -> int | None:
        """尽力从选人 session 取当前英雄 id（游戏中也可尝试；失败返回 None）。"""
        s = self.champ_select_session()
        if isinstance(s, dict):
            cell = s.get("localPlayerCellId")
            for m in s.get("myTeam") or []:
                if m.get("cellId") == cell and int(m.get("championId") or 0) > 0:
                    return int(m["championId"])
        sess = self.gameflow_session()
        if isinstance(sess, dict):
            gd = sess.get("gameData") or {}
            for key in ("playerChampionId", "championId"):
                try:
                    v = int(gd.get(key) or 0)
                    if v > 0:
                        return v
                except Exception:
                    pass
        return None

    def session_brief(self) -> dict:
        """给探针用的安全摘要（不含 token）。"""
        out: dict = {"phase": None, "queue_id": None, "game_mode": None,
                     "champion_id": None, "champ_select": None}
        try:
            out["phase"] = self.phase()
            sess = self.gameflow_session()
            if isinstance(sess, dict):
                gd = sess.get("gameData") or {}
                q = gd.get("queue") or {}
                out["queue_id"] = q.get("id")
                out["game_mode"] = q.get("gameMode") or gd.get("gameMode")
                out["gameData_keys"] = sorted(gd.keys())
            cs = self.champ_select_session()
            if isinstance(cs, dict):
                cell = cs.get("localPlayerCellId")
                my = None
                for m in cs.get("myTeam") or []:
                    if m.get("cellId") == cell:
                        my = {"championId": m.get("championId"), "assignedPosition": m.get("assignedPosition"),
                              "summonerId": m.get("summonerId")}
                out["champ_select"] = {
                    "localPlayerCellId": cell,
                    "my_pick": my,
                    "bench_count": len(cs.get("benchChampions") or []),
                }
                out["champion_id"] = self.current_champion_id()
        except Exception as exc:  # pragma: no cover
            out["error"] = str(exc)
        return out


def wait_for(pred, timeout: float = 1.0, step: float = 0.1):
    """小工具：在 timeout 内轮询 pred() 直到为真。"""
    end = time.time() + timeout
    while time.time() < end:
        v = pred()
        if v:
            return v
        time.sleep(step)
    return None
