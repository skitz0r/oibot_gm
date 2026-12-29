"""Shared fixtures: a Registry + RaidStore on a throw-away copy of the public demo fixtures (a git repo of its own,
push off), the `forever` profile and a seeded test bench. Nothing here touches the real data repo.

Solver-backed tests carry `@pytest.mark.slow`; `scripts/check_commands.py` runs `pytest -m "not slow"`.
Web tests call as if from this machine: TestClient's default client is the made-up host "testclient", and the MCP
owner token is local-only by default (OIBOT_MCP_LOCAL_ONLY), so the default client is loopback here; the tunnel tests
pass their own client and headers."""
from __future__ import annotations

import itertools
import os
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path

import pytest
import yaml

import starlette.testclient as _testclient

from oibot_gm import raidcycle as rc
from oibot_gm.profiles import GameProfile
from oibot_gm.registry import Registry

# git in the suite reads none of the host's git config: a machine that signs every commit (commit.gpgsign, an ssh or
# gpg signer) or runs filters would pay that on each of the ~75 commits a test's data repo takes, and a signer that
# fails under load fails the test. Every test commit is by "t" <t@t>, unsigned.
os.environ.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
                   "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})

# the suite reads none of the host's bot setup either: on the machine that runs the bot, the checkout's .env (a model
# override such as OIBOT_MODEL_HELP, the API key, OIBOT_GUILD_DIR) and the sibling oibot_gm-data checkout (real guild
# names) would otherwise reach tests that expect the fixtures — cli and mcp_server load .env at import, the answer probe
# at main(). A .env a test writes itself still loads; this checkout's (and the one above it) never does.
_HOST_ENVS = {(Path(__file__).resolve().parents[1] / ".env").resolve(), (Path(__file__).resolve().parents[2] / ".env").resolve()}


def _guard_dotenv() -> None:
    import dotenv
    import dotenv.main

    real = dotenv.main.load_dotenv

    def load_dotenv(dotenv_path=None, *args, **kwargs):
        if dotenv_path is None or Path(dotenv_path).resolve() in _HOST_ENVS:
            return False
        return real(dotenv_path, *args, **kwargs)

    dotenv.load_dotenv = dotenv.main.load_dotenv = load_dotenv


_guard_dotenv()
for _k in [k for k in os.environ if k.startswith("OIBOT_MODEL_") or k in ("OIBOT_GUILD_DIR", "OIBOT_MOCK_GUILD", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")]:
    del os.environ[_k]

import oibot_gm.store as _store  # noqa: E402

_real_data_root = _store.resolve_data_root


def _fixture_data_root(code_root: Path) -> Path:
    """Never the sibling real data repo: OIBOT_DATA_DIR when a test sets it, else the in-repo fixtures."""
    return _real_data_root(code_root) if os.environ.get("OIBOT_DATA_DIR") else code_root / "fixtures"


_store.resolve_data_root = _fixture_data_root

_tc_init = _testclient.TestClient.__init__


def _loopback_init(self, app, *args, client=("127.0.0.1", 50000), **kwargs):
    _tc_init(self, app, *args, client=client, **kwargs)


_testclient.TestClient.__init__ = _loopback_init  # fastapi.testclient.TestClient is the same class
from oibot_gm.store import GitStore

ROOT = Path(__file__).resolve().parents[1]
GUILD = "demo"  # the fixture guild's key: data lives under <data>/demo (the demo fixtures + a guild.yaml written here)
OWNER = 100_000_000_000_000_001
OFFICER_ROLE = 200_000_000_000_000_001  # the fixture guild's officer role id (officer roles are stored by id, not name)
TEST_MEMBERS = 16  # 2 tanks, 5 healers, 9 dps from Registry.TEST_MIX


@pytest.fixture(autouse=True)
def _dm_ok_only_where_marked(request, monkeypatch):
    """The bot holds every DM it would send on its own until an officer says OK (dm_ok_post.DmOkMixin.DM_OK, Jon
    2026-12-14). The suite's send paths were written before that and test what each DM does once sent, so the OK is off
    for them; a test marked `dm_ok` (tests/test_dm_ok.py) keeps it on, as the bot runs."""
    if request.node.get_closest_marker("dm_ok") is None:
        from oibot_gm.dm_ok_post import DmOkMixin

        monkeypatch.setattr(DmOkMixin, "DM_OK", False)


@pytest.fixture(autouse=True)
def _no_reference_price_reads(monkeypatch):
    """price_reference.fetch_text is the network (a public price file read once a day): no test reaches it."""
    from oibot_gm import price_reference

    def refuse(url):
        raise OSError("no network in tests")

    monkeypatch.setattr(price_reference, "fetch_text", refuse)


@pytest.fixture(scope="session", autouse=True)
def _no_host_auction_files(tmp_path_factory):
    """discord_auctions.OUT is the bot's own out/auctions (items.json: the live item names the hourly naming writes).
    Every test reads a folder of its worker's instead, so a checkout that runs the bot passes the same as a clean one;
    a test that needs its own folder still points OUT there itself."""
    from oibot_gm import discord_auctions, prices

    real = discord_auctions.OUT
    discord_auctions.OUT = tmp_path_factory.mktemp("auctions-out")
    prices.reset_names()
    yield
    discord_auctions.OUT = real


@pytest.fixture(scope="session")
def _answers_logs(tmp_path_factory) -> Path:
    """One folder for every test's answers log (a session's, per xdist worker): no temp folder made per test for it."""
    return tmp_path_factory.mktemp("answers")


_ANSWERS_LOG_SEQ = itertools.count(1)


@pytest.fixture(autouse=True)
def _no_host_env(monkeypatch, _answers_logs):
    """A host's .env must not reach the suite: the site address and the per-workload budget caps are unset, the
    answer tools' switch is off and their answers log is the test's own (a fresh file name in the session's folder).
    A test that wants one sets it itself."""
    monkeypatch.delenv("OIBOT_WEB_URL", raising=False)
    monkeypatch.delenv("OIBOT_WEB_FRONT", raising=False)
    monkeypatch.delenv("OIBOT_WEB_OLD", raising=False)
    monkeypatch.delenv("OIBOT_ANSWER_TOOLS", raising=False)
    monkeypatch.setenv("OIBOT_ANSWERS_LOG", str(_answers_logs / f"{next(_ANSWERS_LOG_SEQ)}" / "answers.jsonl"))
    for name in list(os.environ):
        if name.startswith("OIBOT_BUDGET_USD_"):
            monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def _no_conversation_memory():
    """conversation's rings are process-wide (plain-text memory, design §5.51): every test starts and ends without one."""
    from oibot_gm import conversation

    conversation.forget()
    yield
    conversation.forget()


@pytest.fixture(autouse=True)
def _no_kept_solver_answers():
    """solver keeps one answer per model, process-wide: every test starts and ends without one (a test that breaks
    the search on purpose must not be handed an answer another test's identical model got)."""
    from oibot_gm.roster import solver

    solver.forget_answers()
    yield
    solver.forget_answers()


@pytest.fixture(autouse=True)
def _no_pending_policy_edits():
    """policy.PENDING is process-wide (one pending edit per guild and doc): every test starts and ends without one."""
    from oibot_gm import policy

    policy.PENDING.clear()
    yield
    policy.PENDING.clear()


@pytest.fixture(autouse=True)
def _no_real_agents_out_or_mcp_default(tmp_path, monkeypatch):
    """The agents' status files and transcripts (agents.OUT, read at call time) live in this test's tmp dir, never the
    real out/agents the Agents page reads; and an OIBOT_MCP_GUILD from the real .env (mcp_server loads it) never
    picks a guild for a test."""
    from oibot_gm import agents

    monkeypatch.setattr(agents, "OUT", tmp_path / "agents-out")
    monkeypatch.delenv("OIBOT_MCP_GUILD", raising=False)


@pytest.fixture(scope="session")
def profile() -> GameProfile:
    return GameProfile.load(ROOT / "profiles" / "forever")


@pytest.fixture
def data_root(tmp_path: Path) -> Path:
    """<tmp>/data/demo = fixtures/demo + a minimal guild.yaml, committed once so every change is a commit on top."""
    root = tmp_path / "data"
    shutil.copytree(ROOT / "fixtures" / "demo", root / GUILD)
    (root / GUILD / "guild.yaml").write_text(yaml.safe_dump({
        "key": GUILD, "name": "Demo Guild", "game_profile": "forever", "discord_guild_id": 1, "owner_discord_id": OWNER,
        "timezone": "America/Los_Angeles", "officer_role_ids": [OFFICER_ROLE],
    }, sort_keys=False))
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "seed"], cwd=root, check=True)
    return root


@pytest.fixture
def store(data_root: Path) -> GitStore:
    return GitStore(data_root, push=False)


@pytest.fixture
def reg(store: GitStore, profile: GameProfile) -> Registry:
    r = Registry(store, GUILD, profile)
    r.seed_test_members(TEST_MEMBERS, "t")
    return r


@pytest.fixture
def rs(store: GitStore) -> rc.RaidStore:
    return rc.RaidStore(store, GUILD)


# ---- helpers (imported by the test modules)

_ROSTER_READ: set[str] = set()  # the guild keys whose in-game roster a test calls read (mark_raiders)


@pytest.fixture(autouse=True)
def _guild_rosters_read(monkeypatch):
    """mark_raiders' half of the armory: a marked guild's roster counts as read (and holds nobody)."""
    from oibot_gm import discord_armory
    real = discord_armory._load_snapshot
    nobody = discord_armory._Snapshot(rows=[], taken_at="2026-12-12T00:00:00", modified=None, guild_id=1)
    monkeypatch.setattr(discord_armory, "_load_snapshot", lambda r: nobody if r.key in _ROSTER_READ else real(r))
    yield
    _ROSTER_READ.clear()


def mark_raiders(reg: Registry, *uids: int) -> None:
    """The guild's roster is read and exactly these members are raiders, by an officer's mark (nobody is on the roster,
    so everyone else is a guest). With no uids: the bot can tell, and nobody is a raider."""
    _ROSTER_READ.add(reg.key)
    new = [u for u in uids if not reg.members[u].always_raider]
    if new:
        reg.set_raiders(new, True, "t")


def unmark_raiders(reg: Registry, *uids: int) -> None:
    """These members' marks come off (mark_raiders' way back): guests again, not raiders."""
    reg.set_raiders(list(uids), False, "t")


def role_of(reg: Registry, m) -> str:
    return reg.profile.spec(m.main.cls, m.main.spec).role


def by_role(reg: Registry, members=None) -> dict[str, list]:
    pool = members if members is not None else reg.test_members()
    return {r: [m for m in pool if role_of(reg, m) == r] for r in ("tank", "healer", "melee", "ranged")}


def open_test_run(reg: Registry, rs: rc.RaidStore, instance: str = "barrow_deeps", days: float = 3, **cutoffs) -> rc.RaidEvent:
    """A run a few days out, opened with test cutoffs (so its pool is the test bench only)."""
    start = (reg.now_local() + timedelta(days=days, hours=3)).replace(second=0, microsecond=0)
    return rc.open_run(reg, rs, instance, start, by="t", cutoffs={"soft": 2, "hard": 1.5, "confirm": 1, **cutoffs})


def first_slot(reg: Registry, instance: str, horizon_days: float = 21, min_lead_hours: float = 24):
    """The soonest scheduled start at least `min_lead_hours` away: a test that locks, confirms and fills a run must
    not depend on the hour it runs at (the next Tuesday 19:30 is half an hour away on a Tuesday evening, its confirm
    and fill deadlines already past)."""
    now = reg.now_local()
    return next(t for _, t in rc.upcoming(reg, instance, now, 24 * horizon_days) if t - now >= timedelta(hours=min_lead_hours))


# A schedule the suite makes turns the lock's extras on, as every guild schedule saved before 2026-12-14 holds them:
# Jon's rule (the lock only closes signups) made them OFF by default, and tests/test_lock_defaults.py pins that. The
# tests of confirmations, fill requests and the auto-fill lock exercise a schedule that chose them. The Signup Reminder
# joined them the same day (no DM without a switch, tests/test_dm_gates.py).
SWITCHES_ON = {"confirm": True, "autofill": True, "auto_lock_fill": True, "nudge": True}


def weekly(reg: Registry, raid: str = "barrow_deeps", slots="Tue 19:30", sid: str | None = None) -> str:
    """A weekly schedule of `raid` at `slots` (phase 3: a raid has no run times of its own) → its id: `sid`, else the
    raid's id the way an older file's own run times are lifted ('barrow-deeps'), made unique across the guild; named
    as the lift names a raid's own run times (DEFAULT_SCHEDULE_NAME, "Raid nights")."""
    from oibot_gm.registry import DEFAULT_SCHEDULE_NAME, lifted_schedule_id

    sid = sid or lifted_schedule_id(raid, {s["id"] for s in reg.all_schedules()})
    reg.set_schedule(sid, {"kind": "weekly", "slots": slots, "name": DEFAULT_SCHEDULE_NAME, **SWITCHES_ON}, "t", raid=raid)
    return sid


def at_schedule(reg: Registry, start, raid: str = "barrow_deeps") -> str:
    """The id of a weekly schedule of `raid` with a run at `start`'s minute, made when there is none (phase 3: a
    recurring run comes from a schedule — a raid has no run times of its own). Pass it as `schedule=`."""
    slot = start.astimezone(reg.tz).strftime("%a %H:%M")
    hit = next((s["id"] for s in reg.schedules(raid) if s["kind"] == "weekly" and slot in s["slots"]), None)
    if hit:
        return hit
    from oibot_gm.registry import lifted_schedule_id

    sid = lifted_schedule_id(raid, {s["id"] for s in reg.all_schedules()})
    reg.set_schedule(sid, {"kind": "weekly", "slots": slot, **SWITCHES_ON}, "t", raid=raid)
    return sid


@pytest.fixture
def old_store_with(data_root: Path):
    """A data repo as an older bot left it: `old_store_with(cfg, members={uid: rosters}, applicants={uid: schedules})`
    writes conftest's guild.yaml with `cfg` on top, one member file per uid (a main whose regular spots are `rosters`)
    and one applicant file per uid, commits it and returns its GitStore."""
    import json

    def make(cfg: dict, members: dict | None = None, applicants: dict | None = None) -> GitStore:
        doc = yaml.safe_load((data_root / GUILD / "guild.yaml").read_text())
        (data_root / GUILD / "guild.yaml").write_text(yaml.safe_dump({**doc, **cfg}, sort_keys=False))
        for uid, (name, rosters) in (members or {}).items():
            (data_root / GUILD / "members").mkdir(exist_ok=True)
            m = {"discord_id": uid, "display_name": name, "characters": [{"name": name, "cls": "Priest", "spec": "Holy", "is_main": True,
                                                                         "rosters": list(rosters)}]}
            (data_root / GUILD / "members" / f"{uid}.json").write_text(json.dumps(m))
        for uid, (name, schedules) in (applicants or {}).items():
            (data_root / GUILD / "applicants").mkdir(exist_ok=True)
            a = {"discord_id": uid, "display_name": name, "name": name, "cls": "Priest", "spec": "Holy", "schedules": list(schedules)}
            (data_root / GUILD / "applicants" / f"{uid}.json").write_text(json.dumps(a))
        subprocess.run(["git", "add", "-A"], cwd=data_root, check=True)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "old file"], cwd=data_root, check=True)
        return GitStore(data_root, push=False)

    return make


def join(reg: Registry, rs: rc.RaidStore, ev: rc.RaidEvent, members, status: str = "in") -> None:
    for m in members:
        rc.set_signup(reg, rs, ev, m, None, status, source="test")


def lock_with_board(reg: Registry, rs: rc.RaidStore, ev: rc.RaidEvent, names: list[str], hours_to_confirm: float = 1) -> rc.RaidEvent:
    """Lock the sheet around a hand-picked roster (no solver): groups of `group_size` in the given order."""
    size = rc.run_size(reg, ev)
    g = int(reg.profile.comp_rules["group_size"])
    layout = [names[i:i + g] for i in range(0, len(names), g)]
    ev.rosters = rc.board_rosters(reg, ev, layout, size)
    ev.state, ev.locked_at = "locked", rc.now()
    ev.confirmations_sent_at = ev.locked_at  # a lock whose Confirm / Can't fan-out finished (the recovery step leaves it alone)
    ev.confirm_by = (ev.start - timedelta(hours=hours_to_confirm)).isoformat()
    rs.save(ev, "locked (test board)")
    return ev


# ---- two guilds in one process (design §5.32): `demo` (Discord server 1, the fixtures above) and `duo` (server 2, its
# own owner, officer role and members). Every isolation test is built on a run key that exists in BOTH guilds.
GUILD2 = "duo"
DUO_SERVER = 2
OWNER2 = 100_000_000_000_000_002
OFFICER_ROLE2 = 200_000_000_000_000_002
DUO_MEMBERS = 12


def add_duo(data_root: Path) -> None:
    """<data>/duo/guild.yaml committed on top of the demo guild (no fixture files: a fresh guild)."""
    (data_root / GUILD2).mkdir()
    (data_root / GUILD2 / "guild.yaml").write_text(yaml.safe_dump({
        "key": GUILD2, "name": "Duo Guild", "game_profile": "forever", "discord_guild_id": DUO_SERVER, "owner_discord_id": OWNER2,
        "timezone": "America/Los_Angeles", "officer_role_ids": [OFFICER_ROLE2],
    }, sort_keys=False))
    subprocess.run(["git", "add", "-A"], cwd=data_root, check=True)
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "duo"], cwd=data_root, check=True)


def two_guilds(data_root: Path, store: GitStore):
    """(guilds, reg_demo, reg_duo) through the real loader (discord_registry.Guilds). The duo guild gets its own test
    members — the same puppet names as demo's, so a name shared by two guilds is part of every isolation test."""
    from oibot_gm.discord_registry import Guilds

    if not (data_root / GUILD2).exists():
        add_duo(data_root)
    guilds = Guilds(store, ROOT)
    a, b = guilds.by_key[GUILD], guilds.by_key[GUILD2]
    if not b.test_members():
        b.seed_test_members(DUO_MEMBERS, "t")
    return guilds, a, b


@pytest.fixture
def duo(data_root: Path, store: GitStore, reg: Registry):
    """Two configured guilds: SimpleNamespace(guilds, a=demo registry, b=duo registry, rs_a, rs_b). `reg` is requested
    first so demo's test bench is seeded on disk before the loader reads it."""
    from types import SimpleNamespace

    guilds, a, b = two_guilds(data_root, store)
    return SimpleNamespace(guilds=guilds, a=a, b=b, rs_a=rc.RaidStore(store, GUILD), rs_b=rc.RaidStore(store, GUILD2))


def same_run(reg_a: Registry, rs_a: rc.RaidStore, reg_b: Registry, rs_b: rc.RaidStore, instance: str = "barrow_deeps",
             days: float = 3, schedule: str | None = None) -> tuple[rc.RaidEvent, rc.RaidEvent]:
    """The same instance opened at the same local start in both guilds (same timezone), so the run keys COLLIDE.
    `schedule`: both guilds hold a weekly schedule with that id (the collision most likely in practice, K20)."""
    start = (reg_a.now_local() + timedelta(days=days, hours=3)).replace(second=0, microsecond=0)
    if schedule:
        slot = start.strftime("%a %H:%M")
        for r in (reg_a, reg_b):
            r.set_schedule(schedule, {"kind": "weekly", "slots": slot, "name": "Fridays"}, "t", raid=instance)
    cut = {"soft": 2, "hard": 1.5, "confirm": 1}
    ev_a = rc.open_run(reg_a, rs_a, instance, start, by="t", cutoffs=cut, schedule=schedule)
    with pytest.MonkeyPatch.context() as mp:  # phase 3: a new key is random — the second guild is handed the first's on purpose
        mp.setattr(rc, "new_run_key", lambda reg, rs, inst: ev_a.key)
        ev_b = rc.open_run(reg_b, rs_b, instance, start, by="t", cutoffs=cut, schedule=schedule)
    assert ev_a.key == ev_b.key and ev_a.team == ev_b.team, "the fixture's premise: one run key in both guilds"
    return ev_a, ev_b


class MemberDirectory:
    """A `cached_member` double for routing tests: {(discord server id, uid): member}; `flaky` = (server, uid) pairs
    whose lookup fails transiently (unknown), everything else absent is Discord's own 404 (recorded in _member_gone)."""

    def __init__(self, members: dict | None = None, flaky: set | None = None):
        self.members, self.flaky = dict(members or {}), set(flaky or ())

    def install(self, bot, servers=(1, 2)) -> None:
        guilds = {sid: __import__("types").SimpleNamespace(id=sid, name=f"Server {sid}", owner_id=None) for sid in servers}
        bot.get_guild = lambda gid: guilds.get(gid)
        bot.__dict__.setdefault("_member_gone", set())
        directory = self

        async def cached_member(guild, uid, max_age=300):
            key = (guild.id, uid)
            if key in directory.flaky:
                bot._member_gone.discard(key)
                return None
            m = directory.members.get(key)
            if m is None:
                bot._member_gone.add(key)
            return m
        bot.cached_member = cached_member
