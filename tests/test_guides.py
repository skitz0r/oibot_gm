"""Design §5.55: the leveling-guide tool. A member's RestedXP import string + the BattleTag it was issued to → their own
folder of outputs (the companion addon, the one-file explorer, readable text) on the Me page alone. The decoder round-trips
a string the inverse builds; the wrong key is a refusal in words; the routes resolve the folder from the session and never
from a parameter; MCP reads a status but never builds."""
from __future__ import annotations

import asyncio
import base64
import functools
import gzip
import importlib
import io
import json
import re
import time
import types
import zipfile

import pytest
from fastapi.testclient import TestClient
from itsdangerous import URLSafeSerializer
from test_mcp import TOKEN, FakeBot, bearer

from oibot_gm import guides as g
from oibot_gm.guides import rxp_decode
from oibot_gm.web import app as web

build_mod = importlib.import_module("oibot_gm.guides.build")  # the package exports build() the function under the same name
SECRET = "s" * 40
ME, OTHER = 320_000_000_000_000_001, 320_000_000_000_000_002
TAG = "Jon#1234"

GUIDE_A = """#name 1-6 Testwood
#displayname 1-6 Testwood
#group Test Alliance
#next 6-12 Testshore
<<Alliance
step
.goto 1429/0,-8949.95,-132.49
.accept 783 >>Accept |cRXP_FRIENDLY_A Threat Within|r
step
.goto 1429/0,-8900,-150
.turnin 783 >>Turn in A Threat Within
.xp 2
step
#optional
.dungeon DM
.goto Westfall,45,60 >>Walk to the farm
step
.goto 1429/0,-8800,-200
.fly Stormwind >>Fly to Stormwind
"""
GUIDE_B = """#name 6-12 Testshore
#displayname 6-12 Testshore
#group Test Alliance
step
.goto 1436/0,-10600,1030
.accept 1 >>Pick up the first quest
step
.goto 1436/0,-10620,1050
.turnin 1 >>Turn it in
step
.hs Sentinel Hill
"""
STARTER = """#name 1-5 Starter Isle
#displayname 1-5 Starter Isle
#group Free Starter
step
.goto 1429/0,-8949,-132
.accept 5 >>A free step
"""


def fixture_string(sections: int = 1) -> str:
    return rxp_decode.encode([GUIDE_A, GUIDE_B], TAG, sections=sections)


@pytest.fixture
def game(profile) -> g.GuideGame:
    return g.GuideGame.from_profile(profile.guides)


@pytest.fixture(autouse=True)
def _guides_out(tmp_path, monkeypatch):
    monkeypatch.setattr(build_mod, "OUT", tmp_path / "guides-out")
    monkeypatch.delenv(build_mod.ADDON_ENV, raising=False)


# ---------------------------------------------------------------- the decoder

def test_a_string_the_inverse_builds_decodes_back_to_the_same_guides():
    for sections in (1, 2):
        s = fixture_string(sections)
        assert s.startswith("2|") and s.count("%") == sections
        assert g.decode("  guide: " + s + "\n", TAG) == [GUIDE_A, GUIDE_B], "junk around the string is dropped, like the addon does"
    assert g.decode(fixture_string(), TAG.lower()) == [GUIDE_A, GUIDE_B], "the key is case-insensitive (the addon lowercases it)"


def test_the_wrong_key_and_a_non_string_are_refusals_in_words():
    with pytest.raises(g.GuideError, match="doesn't unlock"):
        g.decode(fixture_string(), "Jon#4321")
    with pytest.raises(g.GuideError, match="isn't a RestedXP import string"):
        g.decode("hello there", TAG)
    with pytest.raises(g.GuideError, match="isn't a RestedXP import string"):
        g.decode("2|", TAG)
    for bad, why in (("", "Enter the BattleTag"), ("Jon", "name, a # and 4 to 7 digits"), ("Jon#12", "name, a # and 4 to 7 digits"), ("Jo n#1234", "name, a # and")):
        with pytest.raises(g.GuideError, match=why):
            g.validate_battletag(bad)
    assert g.validate_battletag(" Jon#12345 ") == "Jon#12345"


# ---------------------------------------------------------------- the build

def test_build_writes_the_four_files_and_a_status_the_page_reads(tmp_path, game):
    folder = tmp_path / "me"
    assert g.status(folder) is None
    st = g.build(fixture_string(), TAG, folder, game)
    assert st["guides"] == 2 and st["steps"] == 7 and st["range"] == "1–12" and st["starter"] == 0
    assert set(g.FILES) <= {p.name for p in folder.iterdir()} and (folder / "guides.json").is_file() and (folder / "status.json").is_file()
    assert g.status(folder)["guides"] == 2 and set(st["sizes"]) == set(g.FILES)
    [row] = st["groups"]
    assert row["group"] == "Test Alliance" and row["guides"] == 2 and row["steps"] == 7 and (row["lo"], row["hi"]) == (1, 12)
    assert row["zones"][:2] == ["Elwynn Forest", "Westfall"] and row["dungeons"] == ["The Deadmines"] and row["km"] >= 0 and not row["starter"]

    html = (folder / "explorer.html").read_text()
    assert html.startswith("<!doctype html>") and "fetch('guides.txt')" in html, "the vendored page keeps its file mode for a served folder"
    m = re.search(r'<script type="text/plain" id="guides-data">([A-Za-z0-9+/=]+)</script>', html)
    assert m, "the dataset is inlined, so the one file works from file://"
    data = json.loads(gzip.decompress(base64.b64decode(m.group(1))))
    assert [x["name"] for x in data["guides"]] == ["1-6 Testwood", "6-12 Testshore"] and data["guides"][0]["src"] == "paid"
    assert data["guides"][0]["steps"][0]["pts"][0]["m"] == 1429 and data["zones"]["1429"]["name"] == "Elwynn Forest" if "1429" in data["zones"] else data["zones"][1429]["name"] == "Elwynn Forest"
    assert data["guides"][0]["steps"][2]["dungeon"] == [{"t": "DM", "cond": ""}] and data["guides"][0]["steps"][1]["xp"] == 2
    assert "GUIDES_DATA</script>" not in html

    with zipfile.ZipFile(folder / f"{build_mod.ADDON_NAME}.zip") as z:
        names = z.namelist()
        assert "RXPGuides_LocalGuides/RXPGuides_LocalGuides.toc" in names and "RXPGuides_LocalGuides/guides.xml" in names
        assert sorted(n for n in names if n.endswith(".lua")) == ["RXPGuides_LocalGuides/guides/1-6_Testwood.lua", "RXPGuides_LocalGuides/guides/6-12_Testshore.lua"]
        toc = z.read("RXPGuides_LocalGuides/RXPGuides_LocalGuides.toc").decode()
        assert "## Interface: 16001, 11509" in toc and "## Dependencies: RXPGuides" in toc
        lua = z.read("RXPGuides_LocalGuides/guides/1-6_Testwood.lua").decode()
        assert lua.startswith("RXPGuides.RegisterGuide([=[\n#name 1-6 Testwood") and lua.rstrip().endswith("]=])")
        assert '<Script file="guides/1-6_Testwood.lua"/>' in z.read("RXPGuides_LocalGuides/guides.xml").decode()
    with zipfile.ZipFile(folder / "guide-text.zip") as z:
        assert sorted(z.namelist()) == ["guides/Test Alliance.md", "summary/Test Alliance - summary.md"]
        md = z.read("guides/Test Alliance.md").decode()
        assert "## 1-6 Testwood" in md and "- Accept **A Threat Within**" in md and "📍 -8949.95, -132.49" in md and "*(only if: Alliance)*" not in md
        assert "**3.**\n   - Walk to the farm" in md and "<sub>optional</sub>" in md and "Fly to Stormwind" in md
        summary = z.read("summary/Test Alliance - summary.md").decode()
        assert "| 1-6 Testwood | 4 | Elwynn Forest (×2) → Westfall | The Deadmines |" in summary


def test_a_failed_build_keeps_the_previous_one_and_clear_removes_it(tmp_path, game):
    folder = tmp_path / "me"
    g.build(fixture_string(), TAG, folder, game)
    with pytest.raises(g.GuideError):
        g.build(fixture_string(), "Jon#9999", folder, game)
    assert g.status(folder)["guides"] == 2 and not folder.with_name("me.tmp").exists()
    with pytest.raises(g.GuideError, match="Paste the import string first"):
        g.build("   ", TAG, folder, game)
    with pytest.raises(g.GuideError, match="bigger than any guide export"):
        g.build("1|" + "A" * (g.TEXT_MAX + 1), TAG, folder, game)
    assert g.clear(folder) and g.status(folder) is None and not g.clear(folder)


def test_the_hosts_addon_zip_adds_the_free_starter_guides_to_the_explorer_only(tmp_path, game):
    zp = tmp_path / "RXPGuides.zip"
    with zipfile.ZipFile(zp, "w") as z:
        z.writestr("RXPGuides/Guides/forever/starter.lua", "RXPGuides.RegisterGuide([=[\n" + STARTER + "]=])\nRXPGuides.RegisterGuide([[\n#name 1-3 Other\n#group Free Starter\nstep\n.accept 2 >>x\n]])\n")
        z.writestr("RXPGuides/Guides/forever/dungeon/dm.lua", "RXPGuides.RegisterGuide([=[\n#name Deadmines\n#group Dungeons\nstep\n.goto 1436/0,-11200,1500\n]=])\n")
        z.writestr("RXPGuides/Guides/tbc/old.lua", "RXPGuides.RegisterGuide([=[\n#name 58-60 Old\n#group Old\nstep\n.accept 9 >>x\n]=])\n")
    assert len(build_mod.starter_guides(zp, "forever")) == 2, "the folder's own files, not the dungeon or another version's"
    folder = tmp_path / "me"
    st = g.build(fixture_string(), TAG, folder, game, addon_zip=zp)
    assert st["starter"] == 2 and st["guides"] == 2, "the paid count is the member's own"
    assert [r["group"] for r in st["groups"]] == ["Free Starter", "Test Alliance"] and st["groups"][0]["starter"]
    html = (folder / "explorer.html").read_text()
    data = json.loads(gzip.decompress(base64.b64decode(re.search(r'id="guides-data">([^<]+)<', html).group(1))))
    assert [x["src"] for x in data["guides"]] == ["starter", "starter", "paid", "paid"]
    with zipfile.ZipFile(folder / "RXPGuides_LocalGuides.zip") as z:
        assert not any("Starter" in n for n in z.namelist()), "the addon ships the free guides itself"
    assert build_mod.starter_guides(tmp_path / "missing.zip", "forever") == []


# ---------------------------------------------------------------- the routes

class FakeMember:
    def __init__(self, uid, name):
        self.id, self.display_name = uid, name


class FakeGuild:
    def __init__(self, gid):
        self.id, self.icon, self.roles = gid, None, []


class GuideBot(FakeBot):
    """FakeBot with a Discord guild and two members, so a session cookie resolves to a viewer."""

    def __init__(self, reg, rs):
        super().__init__(reg, rs)
        self.guild = FakeGuild(reg.config.discord_guild_id)
        self.people = {ME: FakeMember(ME, "Jon"), OTHER: FakeMember(OTHER, "Ash")}

    def get_guild(self, gid):
        return self.guild

    async def cached_member(self, guild, uid, max_age=300):
        return self.people.get(int(uid))


@pytest.fixture
def client(reg, rs, monkeypatch):
    monkeypatch.setenv(web.MCP_TOKEN_ENV, TOKEN)
    monkeypatch.setenv("OIBOT_WEB_SECRET", SECRET)
    monkeypatch.delenv("OIBOT_WEB_DEV", raising=False)
    return TestClient(web.create_app(GuideBot(reg, rs)))


def as_user(client, uid):
    client.cookies.set(web.COOKIE, URLSafeSerializer(SECRET, salt="session").dumps({"uid": str(uid), "name": "x", "iat": time.time()}))
    return {"X-Requested-With": "oibot"}


def test_a_member_builds_reads_and_clears_their_own_guide_and_nobody_elses(client, reg):
    h = as_user(client, ME)
    st = client.get("/api/me/guide", headers=h).json()
    assert st["available"] and not st["built"] and [f["name"] for f in st["files"]] == ["explorer.html", "RXPGuides_LocalGuides.zip", "guide-text.zip"] and not st["starter_pack"]
    assert client.get("/api/me/guide/explorer", headers=h).status_code == 404
    r = client.post("/api/me/guide", json={"text": "", "battletag": TAG}, headers=h)
    assert r.status_code == 400 and "Paste the import string first" in r.json()["error"]
    r = client.post("/api/me/guide", json={"text": fixture_string(), "battletag": "Jon#4321"}, headers=h)
    assert r.status_code == 400 and "doesn't unlock" in r.json()["error"]

    r = client.post("/api/me/guide", json={"text": fixture_string(), "battletag": TAG}, headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["message"] == "2 guides unlocked · 7 steps" and d["built"] and d["guides"] == 2 and d["range"] == "1–12"
    assert re.fullmatch(r"[A-Z][a-z]{2} \d{1,2} [A-Z][a-z]{2} \d{1,2}:\d\d [AP]M", d["built_when"]), d["built_when"]
    assert d["groups"][0]["group"] == "Test Alliance" and "built_at" not in d, "words, never the machine stamp"
    assert g.member_dir(reg.key, ME).is_dir()

    ex = client.get("/api/me/guide/explorer", headers=h)
    assert ex.status_code == 200 and ex.headers["content-type"].startswith("text/html") and 'id="guides-data"' in ex.text
    assert ex.headers["content-security-policy"].startswith("sandbox allow-scripts") and ex.headers["cache-control"] == "no-store"
    f = client.get("/api/me/guide/file/RXPGuides_LocalGuides.zip", headers=h)
    assert f.status_code == 200 and f.headers["content-type"] == "application/zip" and "RXPGuides_LocalGuides.zip" in f.headers["content-disposition"]
    assert "RXPGuides_LocalGuides/RXPGuides_LocalGuides.toc" in zipfile.ZipFile(io.BytesIO(f.content)).namelist()
    assert client.get("/api/me/guide/file/guides.json", headers=h).status_code == 404, "only the three downloads, never the folder"
    assert client.get("/api/me/guide/file/..%2Fstatus.json", headers=h).status_code == 404

    # someone else: their own (empty) folder, never this one
    h2 = as_user(client, OTHER)
    assert not client.get("/api/me/guide", headers=h2).json()["built"]
    assert client.get("/api/me/guide/explorer", headers=h2).status_code == 404
    assert client.get("/api/me/guide/file/explorer.html", headers=h2).status_code == 404

    # a second build while one runs is refused, not queued
    g.lock_for(reg.key, ME).acquire()
    try:
        r = client.post("/api/me/guide", json={"text": fixture_string(), "battletag": TAG}, headers=as_user(client, ME))
        assert r.status_code == 409 and "being built already" in r.json()["error"]
    finally:
        g.lock_for(reg.key, ME).release()

    r = client.post("/api/me/guide/clear", json={}, headers=as_user(client, ME))
    assert r.status_code == 200 and "gone" in r.json()["message"] and not r.json()["built"]
    assert client.get("/api/me/guide/explorer", headers=as_user(client, ME)).status_code == 404
    assert "Nothing is built yet" in client.post("/api/me/guide/clear", json={}, headers=as_user(client, ME)).json()["message"]


def test_mcp_reads_the_status_but_never_builds(client):
    assert client.get("/api/me/guide", headers=bearer()).json()["available"]
    r = client.post("/api/me/guide", json={"text": fixture_string(), "battletag": TAG}, headers=bearer())
    assert r.status_code == 403 and "transcripts" in r.json()["error"]


def test_a_game_version_without_the_tables_has_no_tool(client, reg, monkeypatch):
    monkeypatch.setattr(reg.profile, "guides", {})
    h = as_user(client, ME)
    assert not client.get("/api/me/guide", headers=h).json()["available"]
    r = client.post("/api/me/guide", json={"text": fixture_string(), "battletag": TAG}, headers=h)
    assert r.status_code == 400 and "no leveling-guide tool" in r.json()["error"]
    assert client.get("/api/meta", headers=h).json()["guides"] is False
    monkeypatch.undo()
    monkeypatch.setattr(build_mod, "OUT", build_mod.OUT)  # the autouse fixture's patch was undone with the rest; keep writes out of the real folder
    assert client.get("/api/meta", headers=h).json()["guides"] is True


def test_the_me_page_has_the_tab_and_the_component_renders_from_the_status_only():
    from pathlib import Path

    src = Path(__file__).resolve().parents[1] / "frontend" / "src"
    page = (src / "pages" / "LevelingGuide.tsx").read_text()  # the Me page's tab until 2026-12-16, a page in the rail's Tools now
    assert "<GuideLibrary />" in page and "<GuideTools meta={meta} />" in page
    app = (src / "App.tsx").read_text()
    assert '<Route path="/leveling-guide" element={meta.guides ?' in app and 'q.get("tab") !== "guide"' in app
    assert "...(meta.guides ? [LEVELING] : [])" in app
    comp = (src / "components" / "GuideTools.tsx").read_text()
    assert 'sandbox="allow-scripts allow-downloads"' in comp and "/api/me/guide/explorer" in comp
    assert "battletag: tag.trim()" in comp and "setText(\"\")" in comp and "setTag(\"\")" in comp, "the string and the key are dropped after the build"
    assert "localStorage" not in comp and "guides.json" not in comp


# ---------------------------------------------------------------- re-issue for the member's own other account

NEW_TAG = "Ash#5678"


def test_reissue_locks_the_same_guides_to_the_other_account_only():
    for sections in (1, 2):
        new = g.reissue(fixture_string(sections), TAG, NEW_TAG)
        assert g.decode(new, NEW_TAG) == [GUIDE_A, GUIDE_B], "the other account's tag opens the same texts"
        assert new.count("%") == sections, "as many sections as the string pasted"
        with pytest.raises(g.GuideError, match="doesn't unlock"):
            g.decode(new, TAG)
    assert g.decode(g.reissue("guide: " + fixture_string(), TAG.lower(), " Ash#5678 "), NEW_TAG) == [GUIDE_A, GUIDE_B]
    assert g.reissue_filename(NEW_TAG) == "RXPGuides-import-Ash.txt"
    assert g.reissue_filename("Jö n/x#1234") == "RXPGuides-import-Jö_n_x.txt", "the name part, safe for a file name"


def test_reissue_refusals_are_the_sites_words():
    cases = [
        (("", TAG, NEW_TAG), "Paste the import string first"),
        (("x" * (g.TEXT_MAX + 1), TAG, NEW_TAG), "bigger than any guide export"),
        (("hello there", TAG, NEW_TAG), "isn't a RestedXP import string"),
        ((fixture_string(), "Jon#4321", NEW_TAG), "doesn't unlock"),
        ((fixture_string(), "", NEW_TAG), "Enter the BattleTag the guide was issued to"),
        ((fixture_string(), TAG, ""), "your other account's BattleTag"),
        ((fixture_string(), TAG, "Ash"), "name, a # and 4 to 7 digits"),
        ((fixture_string(), TAG, "jon#1234"), "the same BattleTag"),
    ]
    for args, words in cases:
        with pytest.raises(g.GuideError, match=words):
            g.reissue(*args)


def test_the_convert_request_is_read_in_code():
    assert g.convert_request("when is the next raid?") is None
    assert g.convert_request("can you convert my guide?") is None, "a question about it goes to the help answer"
    r = g.convert_request("convert guide from Jon#1234 to Ash#5678")
    assert (r.tag, r.new_tag, r.text) == ("Jon#1234", "Ash#5678", "")
    r = g.convert_request("<@123> Convert Guide from Jon#1234 to Ash#5678 given " + fixture_string())
    assert (r.tag, r.new_tag, r.text) == ("Jon#1234", "Ash#5678", fixture_string())
    r = g.convert_request("convert guide to Ash#5678")
    assert (r.tag, r.new_tag) == ("", "Ash#5678"), "a request with a missing part is still the convert (refused in words, never a prompt)"


def test_a_member_downloads_a_reissued_string_and_nothing_is_kept(client, reg):
    h = as_user(client, ME)
    folder = g.member_dir(reg.key, ME)
    r = client.post("/api/me/guide/reissue", json={"text": fixture_string(), "battletag": TAG, "new_battletag": NEW_TAG}, headers=h)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/plain") and r.headers["cache-control"] == "no-store"
    assert 'filename="RXPGuides-import-Ash.txt"' in r.headers["content-disposition"] and r.headers["content-disposition"].startswith("attachment")
    assert g.decode(r.text, NEW_TAG) == [GUIDE_A, GUIDE_B]
    assert not folder.exists(), "a re-issue writes nothing"

    client.post("/api/me/guide", json={"text": fixture_string(), "battletag": TAG}, headers=h)
    before = {p.name: p.stat().st_mtime_ns for p in folder.iterdir()}
    assert client.post("/api/me/guide/reissue", json={"text": fixture_string(), "battletag": TAG, "new_battletag": NEW_TAG}, headers=h).status_code == 200
    assert {p.name: p.stat().st_mtime_ns for p in folder.iterdir()} == before, "the built folder is untouched"

    for body, words in (({"text": fixture_string(), "battletag": "Jon#4321", "new_battletag": NEW_TAG}, "doesn't unlock"),
                        ({"text": fixture_string(), "battletag": TAG, "new_battletag": "Ash"}, "name, a # and"),
                        ({"text": fixture_string(), "battletag": TAG, "new_battletag": TAG}, "the same BattleTag"),
                        ({"text": "hello", "battletag": TAG, "new_battletag": NEW_TAG}, "isn't a RestedXP import string"),
                        ({"text": "", "battletag": TAG, "new_battletag": NEW_TAG}, "Paste the import string first")):
        r = client.post("/api/me/guide/reissue", json=body, headers=h)
        assert r.status_code == 400 and words in r.json()["error"], (body, r.text)


def test_mcp_never_reissues(client):
    r = client.post("/api/me/guide/reissue", json={"text": fixture_string(), "battletag": TAG, "new_battletag": NEW_TAG}, headers=bearer())
    assert r.status_code == 403 and "transcripts" in r.json()["error"]


# ---------------------------------------------------------------- the Discord path: a DM, read in code

class Attachment:
    def __init__(self, filename, data: bytes):
        self.filename, self.data, self.size = filename, data, len(data)
        self.reads = 0

    async def read(self):
        self.reads += 1
        return self.data


class DmMessage:
    def __init__(self, content, uid, attachments=(), guild=None, channel_id=7):
        self.content, self.attachments, self.guild = content, list(attachments), guild
        self.author = types.SimpleNamespace(id=uid, bot=False, display_name="Jon")
        self.channel = types.SimpleNamespace(id=channel_id)
        self.mentions, self.replies = [], []

    async def reply(self, text=None, **kw):
        self.replies.append((text, kw))


def convert_bot(duo, members=None):
    """The real on_message over two guilds; every downstream path (the model, listening, the picker) is a tripwire."""
    from test_multiguild_dm import dm_bot

    from oibot_gm.discord_bot import OibotGM

    bot = dm_bot(duo, members=members)
    hit = []

    async def tripwire(*a, **kw):
        hit.append(a)
        return None

    async def no_news(message):
        return False
    bot.news_message, bot.plain_text, bot.dm_guild, bot.listen_message = no_news, tripwire, tripwire, tripwire
    bot.saw_member = lambda *a: None
    bot.user = types.SimpleNamespace(id=999)
    bot._addressed = lambda m: "<@999>" in (m.content or "")
    bot.event_for = lambda cid: None
    bot.listen_followup = types.MethodType(OibotGM.listen_followup, bot)  # the real one: no open question here, so it passes on
    return bot, hit, OibotGM


def test_a_dm_converts_an_attached_string_and_nothing_else_sees_it(duo, monkeypatch):
    from test_multiguild_dm import PUPPET

    from oibot_gm import conversation

    bot, hit, OibotGM = convert_bot(duo)
    remembered = []
    monkeypatch.setattr(conversation, "remember", lambda *a, **kw: remembered.append(a))
    att = Attachment("guide.txt", fixture_string().encode())
    m = DmMessage("convert guide from Jon#1234 to Ash#5678", PUPPET, [Attachment("pic.png", b"x"), att])
    asyncio.run(OibotGM.on_message(bot, m))
    [(line, kw)] = m.replies
    f = kw["file"]
    assert f.filename == "RXPGuides-import-Ash.txt" and "Ash#5678" in line
    assert g.decode(f.fp.read().decode(), NEW_TAG) == [GUIDE_A, GUIDE_B]
    assert hit == [] and remembered == [], "never the model, the picker, listening or the conversation ring"
    assert att.reads == 1


def test_a_dm_converts_an_inline_string_and_refuses_in_the_sites_words(duo):
    from test_multiguild_dm import PUPPET

    bot, hit, OibotGM = convert_bot(duo)
    m = DmMessage("convert guide from Jon#1234 to Ash#5678 given " + fixture_string(), PUPPET)
    asyncio.run(OibotGM.on_message(bot, m))
    assert m.replies[0][1]["file"].filename == "RXPGuides-import-Ash.txt"
    for content, att, words in (("convert guide from Jon#4321 to Ash#5678", Attachment("g.txt", fixture_string().encode()), "doesn't unlock"),
                                ("convert guide from Jon#1234 to Jon#1234", Attachment("g.txt", fixture_string().encode()), "the same BattleTag"),
                                ("convert guide from Jon#1234 to Ash", Attachment("g.txt", fixture_string().encode()), "name, a # and"),
                                ("convert guide from Jon#1234 to Ash#5678", None, "Paste the import string first"),
                                ("convert guide from Jon#1234 to Ash#5678", Attachment("g.txt", b"hello"), "isn't a RestedXP import string"),
                                ("convert guide to Ash#5678", Attachment("g.txt", fixture_string().encode()), "Enter the BattleTag the guide was issued to")):
        m = DmMessage(content, PUPPET, [att] if att else [])
        asyncio.run(OibotGM.on_message(bot, m))
        [(line, kw)] = m.replies
        assert words in line and "file" not in kw, (content, line)
    big = Attachment("g.txt", b"")
    big.size = g.TEXT_MAX + 1
    m = DmMessage("convert guide from Jon#1234 to Ash#5678", PUPPET, [big])
    asyncio.run(OibotGM.on_message(bot, m))
    assert "bigger than any guide export" in m.replies[0][0] and big.reads == 0, "an oversized file is never read"
    assert hit == []


def test_a_stranger_is_pointed_at_the_servers_and_nothing_is_converted(duo):
    from test_multiguild_dm import PUPPET

    bot, hit, OibotGM = convert_bot(duo, members={})
    m = DmMessage("convert guide from Jon#1234 to Ash#5678", PUPPET, [Attachment("g.txt", fixture_string().encode())])
    asyncio.run(OibotGM.on_message(bot, m))
    [(line, kw)] = m.replies
    from oibot_gm import guild_routing
    assert "file" not in kw and line == guild_routing.not_in_any(duo.guilds.ordered())
    assert hit == []


def test_in_a_channel_the_convert_is_refused_and_goes_nowhere(duo, monkeypatch):
    from test_multiguild_dm import PUPPET

    bot, hit, OibotGM = convert_bot(duo)
    guild = types.SimpleNamespace(id=duo.a.config.discord_guild_id, me=None)
    att = Attachment("g.txt", fixture_string().encode())
    m = DmMessage("<@999> convert guide from Jon#1234 to Ash#5678", PUPPET, [att], guild=guild)
    asyncio.run(OibotGM.on_message(bot, m))
    [(line, kw)] = m.replies
    assert line == g.CHANNEL_REFUSAL and "file" not in kw and att.reads == 0 and hit == []
    assert line.endswith("Delete your message here.")
    # a `reply` listening channel: the untagged request never reaches the decision model, and gets the one refusal
    monkeypatch.setattr(type(duo.a), "listen_mode", lambda self, cid: "reply")
    m = DmMessage("convert guide from Jon#1234 to Ash#5678 given " + fixture_string(), PUPPET, guild=guild)
    asyncio.run(OibotGM.on_message(bot, m))
    assert [r[0] for r in m.replies] == [g.CHANNEL_REFUSAL] and hit == []
    # a `watch` channel: the bot never talks there — swallowed in silence
    monkeypatch.setattr(type(duo.a), "listen_mode", lambda self, cid: "watch")
    m = DmMessage("convert guide from Jon#1234 to Ash#5678 given " + fixture_string(), PUPPET, guild=guild)
    asyncio.run(OibotGM.on_message(bot, m))
    assert m.replies == [] and hit == []
    # an import string without the command words is swallowed too: never the decision model
    m = DmMessage("look at my guide " + fixture_string(), PUPPET, guild=guild)
    asyncio.run(OibotGM.on_message(bot, m))
    assert m.replies == [] and hit == []
    # an @mention in a channel where plain text is ignored: silence
    monkeypatch.setattr(type(duo.a), "listen_mode", lambda self, cid: None)
    monkeypatch.setattr(type(duo.a), "plain_mode", lambda self, cid: "ignore")
    m = DmMessage("<@999> convert guide from Jon#1234 to Ash#5678", PUPPET, guild=guild)
    asyncio.run(OibotGM.on_message(bot, m))
    assert m.replies == [] and hit == []
    monkeypatch.undo()
    monkeypatch.setattr(type(duo.a), "listen_mode", lambda self, cid: "watch")
    # an ordinary listened message still reaches listening (the gate is untouched)
    m = DmMessage("anyone up for a dungeon?", PUPPET, guild=guild)
    asyncio.run(OibotGM.on_message(bot, m))
    assert len(hit) == 1 and m.replies == []


def test_a_string_that_unpacks_past_the_cap_is_refused_before_unpacking_more(monkeypatch):
    """A small crafted string can inflate to gigabytes: decode never asks zlib for more than the cap left."""
    monkeypatch.setattr(rxp_decode, "MAX_PLAIN", 10_000)
    bomb = rxp_decode.encode(["#name bomb\n" + "a" * 200_000], TAG)
    asked = []
    real = rxp_decode.zlib.decompressobj

    class Spy:
        def __init__(self):
            self.d = real()

        def decompress(self, data, max_length=0):
            out = self.d.decompress(data, max_length)
            asked.append((max_length, len(out)))
            return out

        @property
        def unconsumed_tail(self):
            return self.d.unconsumed_tail
    monkeypatch.setattr(rxp_decode.zlib, "decompressobj", Spy)
    with pytest.raises(g.GuideError, match="bigger than any guide export"):
        g.decode(bomb, TAG)
    assert asked and all(0 < cap <= 10_001 and n <= cap for cap, n in asked), asked
    with pytest.raises(g.GuideError, match="bigger than any guide export"):
        g.reissue(bomb, TAG, NEW_TAG)
    assert rxp_decode.MAX_PLAIN == 10_000 and g.decode(fixture_string(2), TAG) == [GUIDE_A, GUIDE_B], "a real guide fits"


def test_a_cap_spread_over_sections_counts_every_section(monkeypatch):
    monkeypatch.setattr(rxp_decode, "MAX_PLAIN", len(GUIDE_A) + 10)
    with pytest.raises(g.GuideError, match="bigger than any guide export"):
        g.decode(fixture_string(2), TAG)


def test_two_reissues_at_once_and_the_third_is_busy(client, duo):
    from test_multiguild_dm import PUPPET

    got = [g.REISSUE_SLOTS.acquire(blocking=False) for _ in range(2)]
    try:
        assert all(got)
        with pytest.raises(g.GuideError, match="being converted right now"):
            g.reissue_guarded(fixture_string(), TAG, NEW_TAG)
        r = client.post("/api/me/guide/reissue", json={"text": fixture_string(), "battletag": TAG, "new_battletag": NEW_TAG}, headers=as_user(client, ME))
        assert r.status_code == 400 and "being converted right now" in r.json()["error"]
        bot, hit, OibotGM = convert_bot(duo)
        m = DmMessage("convert guide from Jon#1234 to Ash#5678", PUPPET, [Attachment("g.txt", fixture_string().encode())])
        asyncio.run(OibotGM.on_message(bot, m))
        [(line, kw)] = m.replies
        assert "being converted right now" in line and "file" not in kw
    finally:
        for held in got:  # release exactly what was taken: a BoundedSemaphore raises on one release too many
            if held:
                g.REISSUE_SLOTS.release()
    assert g.reissue_guarded(fixture_string(), TAG, NEW_TAG), "the slots come back"


def test_tags_lose_trailing_punctuation_and_a_string_may_follow_the_tags():
    r = g.convert_request("convert guide from Jon#1234, to Ash#5678!")
    assert (r.tag, r.new_tag, r.text) == ("Jon#1234", "Ash#5678", "")
    r = g.convert_request("convert guide from Jon#1234 to Ash#5678.\n" + fixture_string())
    assert (r.tag, r.new_tag, r.text) == ("Jon#1234", "Ash#5678", fixture_string())
    assert g.looks_like_string("hi " + fixture_string()) and not g.looks_like_string("2|3 tanks tonight?")


def test_a_dm_with_an_import_string_but_no_command_is_swallowed(duo):
    from test_multiguild_dm import PUPPET

    bot, hit, OibotGM = convert_bot(duo)
    m = DmMessage("what is this? " + fixture_string(), PUPPET)
    asyncio.run(OibotGM.on_message(bot, m))
    assert m.replies == [] and hit == [], "never the model, never memory"


def test_a_long_dm_discord_turned_into_message_txt_is_read_from_the_file(duo):
    from test_multiguild_dm import PUPPET

    bot, hit, OibotGM = convert_bot(duo)
    att = Attachment("message.txt", ("convert guide from Jon#1234 to Ash#5678 given " + fixture_string()).encode())
    m = DmMessage("", PUPPET, [att])
    asyncio.run(OibotGM.on_message(bot, m))
    [(line, kw)] = m.replies
    assert kw["file"].filename == "RXPGuides-import-Ash.txt" and g.decode(kw["file"].fp.read().decode(), NEW_TAG) == [GUIDE_A, GUIDE_B]
    assert att.reads == 1 and hit == []
    # a message.txt that isn't the command is left alone (an empty DM gets no answer, as before)
    m = DmMessage("", PUPPET, [Attachment("message.txt", b"a long story about my week")])
    asyncio.run(OibotGM.on_message(bot, m))
    assert m.replies == [] and hit == []


def test_an_outage_is_not_membership(duo):
    """guilds_of counts 'unknown' as routable (so a blip asks); the convert needs a real yes or the owner."""
    from conftest import DUO_SERVER
    from oibot_gm import guild_routing
    from test_multiguild_dm import PUPPET

    bot, hit, OibotGM = convert_bot(duo, members={})
    from conftest import MemberDirectory
    MemberDirectory({}, {(1, PUPPET), (DUO_SERVER, PUPPET)}).install(bot)
    m = DmMessage("convert guide from Jon#1234 to Ash#5678", PUPPET, [Attachment("g.txt", fixture_string().encode())])
    asyncio.run(OibotGM.on_message(bot, m))
    [(line, kw)] = m.replies
    assert line == guild_routing.not_in_any(duo.guilds.ordered()) and "file" not in kw and hit == []


def test_the_shape_and_section_scans_are_linear_on_a_4_mb_digit_run():
    """A crafted paste (a 4 MB run of digits) must not freeze the bot: each scan is one pass, well under a second."""
    digits = "1" * 4_000_000
    for label, fn in (("looks_like_string", lambda: g.looks_like_string(digits)),
                      ("convert_request", lambda: g.convert_request("convert guide from Jon#1234 to Ash#5678 " + digits)),
                      ("decode", lambda: g.decode("1|" + digits + "!", TAG))):
        t = time.perf_counter()
        try:
            fn()
        except g.GuideError:
            pass
        assert time.perf_counter() - t < 1.0, label
    assert not g.looks_like_string(digits)


def test_a_strangers_empty_dm_with_a_file_is_never_read(duo):
    from test_multiguild_dm import PUPPET

    bot, hit, OibotGM = convert_bot(duo, members={})
    att = Attachment("message.txt", ("convert guide from Jon#1234 to Ash#5678 " + fixture_string()).encode())
    m = DmMessage("", PUPPET, [att])
    asyncio.run(OibotGM.on_message(bot, m))
    assert att.reads == 0 and m.replies == [] and hit == []
    # a member's empty DM whose file isn't the command: read for its first words only, then left alone
    bot, hit, OibotGM = convert_bot(duo)
    att = Attachment("message.txt", b"1" * 1000)
    m = DmMessage("", PUPPET, [att])
    asyncio.run(OibotGM.on_message(bot, m))
    assert att.reads == 1 and m.replies == [] and hit == []


def test_a_file_that_only_starts_like_the_command_is_left_alone_like_the_text(duo):
    """"convert guides …" is not the command: as a message it goes on to the ordinary DM path; as an empty DM's file it
    gets what an empty DM gets (no reply) — and never an exception out of on_message."""
    from test_multiguild_dm import PUPPET

    bot, hit, OibotGM = convert_bot(duo)
    m = DmMessage("convert guides from A#1234 to B#5678", PUPPET)
    asyncio.run(OibotGM.on_message(bot, m))
    text_path = (m.replies, len(hit))
    assert text_path == ([], 1), "the text goes on to the ordinary DM path (the picker here)"
    for body in (b"convert guides from A#1234 to B#5678", b"convert guide2 from A#1234 to B#5678"):
        bot, hit, OibotGM = convert_bot(duo)
        att = Attachment("message.txt", body)
        m = DmMessage("", PUPPET, [att])
        asyncio.run(OibotGM.on_message(bot, m))
        assert m.replies == [] and hit == [] and att.reads == 1
