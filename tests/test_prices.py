"""Item names, the price search, a recipe's cost to make and the words (auction prices, spec §3, §4.3–§4.5, C6, C9, C10).
A hand-built price table stands in for the auction house, a fake client for Blizzard's item names, a fake clock for time;
item and guild names are invented or the game's own."""
from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import OWNER

from oibot_gm import armory, auctions, battlenet, discord_auctions, prices
from oibot_gm.armory import Armory, ArmoryDown, GuildFacts, Reply
from oibot_gm.auctions import House, Price
from oibot_gm.profiles import GameProfile, RecipeDef

ROOT = Path(__file__).resolve().parents[1]
TBC = GameProfile.load(ROOT / "profiles" / "tbc")
HORDE_AH = House(id=6, name="Horde Auction House")
NOW = datetime(2026, 11, 13, 20, 0, tzinfo=timezone.utc)
BAR, DREAMFOIL, VIAL, LAB = 12360, 13463, 8925, 279990  # Arcanite Bar, Dreamfoil, Crystal Vial, Alchemy Laboratory


def run(coro):
    return asyncio.run(coro)


class Clock:
    def __init__(self):
        self.t = NOW

    def __call__(self):
        return self.t


class FakeNames:
    """The auction client's item_name, recorded: `names` answers, a missing id is a 404 (None), `fail_after` raises."""

    def __init__(self, names=None, fail_after=None):
        self.names = dict(names or {})
        self.asked: list[int] = []
        self.fail_after = fail_after

    def item_name(self, item_id):
        if self.fail_after is not None and len(self.asked) >= self.fail_after:
            raise ArmoryDown(detail="503")
        self.asked.append(item_id)
        return self.names.get(item_id)

    def item_facts(self, item_id):
        """The client's (name, class): these fakes give no class."""
        name = self.item_name(item_id)
        return (name, None) if name else None


class FakeOps:
    def __init__(self):
        self.lines = []

    async def emit(self, cfg, level, text, exc=None, dm=True, dm_only=None):
        self.lines.append((level, text))


@pytest.fixture
def clock(monkeypatch, tmp_path):
    c = Clock()
    monkeypatch.setattr(discord_auctions, "_now", c)
    monkeypatch.setattr(discord_auctions, "OUT", tmp_path / "auctions-out")
    monkeypatch.setattr(armory, "available", lambda reg: bool(reg.profile.armory))
    discord_auctions.reset_state()
    prices.reset_names()
    yield c
    discord_auctions.reset_state()
    prices.reset_names()


def facts() -> GuildFacts:
    return GuildFacts(id=418362, slug="lantern-wardens", name="Lantern Wardens", faction="Horde", kind="Normal", ruleset_id=2,
                      members=8, created=NOW)


def priced(reg, table: dict[int, Price], *, at=NOW):
    """The guild picks the Horde house and its table is `table`, read at `at`."""
    if reg.config.armory is None:
        reg.set_armory_guild(facts(), "Owner", by_id=OWNER)
    if reg.config.market is None:
        reg.set_market(HORDE_AH, 2, "Owner", by_id=OWNER)
    discord_auctions._st(reg)["table"] = discord_auctions.Table(at=at, house_id=6, ruleset_id=2, prices=dict(table), modified=None)
    return reg


def recipe(makes=None, reagents=()) -> RecipeDef:
    return RecipeDef(id=1, name="A Test Recipe", profession="alchemy", category="Tests", makes=makes, reagents=list(reagents), key="a test recipe")


def items_file() -> Path:
    return discord_auctions.OUT / "items.json"


# ------------------------------------------------------------------ names


def test_names_come_from_recipes_items_then_the_cache(reg, clock):
    names = prices.names(reg)
    assert names[DREAMFOIL] == "Dreamfoil" and names[LAB] == "Alchemy Laboratory", "what a recipe makes and its reagents"
    # the cache fills only what nothing local names, and is kept per game version
    items_file().parent.mkdir(parents=True)
    items_file().write_text(json.dumps({reg.profile.name: {"900001": "Kettle Lid", str(DREAMFOIL): "Wrong Name"},
                                        "tbc": {"900002": "Another Version's Thing"}}), encoding="utf-8")
    prices.reset_names()
    names = prices.names(reg)
    assert names[900001] == "Kettle Lid"
    assert names[DREAMFOIL] == "Dreamfoil", "the recipe list wins over the cache"
    assert 900002 not in names, "two versions never share names"
    # a version with loot items (tbc): the item data names them; a recipe list names before it
    item_id, item = next(iter(TBC.items.items()))
    tbc = SimpleNamespace(profile=TBC)
    assert prices.names(tbc)[item_id] == item.name
    assert prices.names(tbc)[900002] == "Another Version's Thing"
    fake = SimpleNamespace(profile=SimpleNamespace(name="madeup", items={7: SimpleNamespace(name="Item Name")}, known_items={8: "Known"},
                                                   recipes={1: recipe(makes={"id": 7, "name": "Recipe Name", "quantity": 1})}))
    assert prices.names(fake) == {7: "Recipe Name", 8: "Known"}


def test_item_name_reads_the_static_namespace_and_a_404_is_none():
    calls = []

    def fetch(url, headers):
        calls.append(url)
        if "/item/7" in url:
            return Reply(200, {}, json.dumps({"id": 7, "name": "Arcanite Bar"}).encode())
        return Reply(404, {}, b"")

    arm = Armory("us", "profile-forever-us", "static-forever-us", fetch=fetch, limiter=battlenet.Limiter(1000))
    cli = auctions.Client(arm, "dynamic-forever-us")
    assert cli.item_name(7) == "Arcanite Bar"
    assert "/data/wow/item/7?" in calls[0] and "namespace=static-forever-us" in calls[0]
    assert cli.item_name(8) is None


# ------------------------------------------------------------------ the search


def test_search_matches_every_word_listed_first_and_counts_the_total(reg, clock):
    priced(reg, {BAR: Price(low=489998, qty=30), DREAMFOIL: Price(low=1500, qty=40)})
    assert prices.search(reg, "") == ([], 0)
    assert prices.search(reg, "   ") == ([], 0)
    hits, total = prices.search(reg, "ARCANITE bar")
    assert hits[0] == prices.ItemPrice(id=BAR, name="Arcanite Bar", low=489998, qty=30)
    assert all("arcanite" in h.name.casefold() and "bar" in h.name.casefold() for h in hits)
    assert total == len(hits)
    hits, total = prices.search(reg, "dream")
    assert hits[0].id == DREAMFOIL, "a listed item comes first"
    unlisted = [h for h in hits if h.low is None]
    assert unlisted and all(h.qty == 0 for h in unlisted)
    assert [h.name for h in unlisted] == sorted(h.name for h in unlisted), "then by name"
    hits, total = prices.search(reg, "a", limit=5)
    assert len(hits) == 5 and total > 5, "the total counts every match, past the limit"


def test_search_is_empty_when_prices_are_off_or_too_old(reg, clock):
    assert prices.search(reg, "arcanite") == ([], 0), "no market picked"
    priced(reg, {BAR: Price(low=489998, qty=30)}, at=NOW - timedelta(hours=25))
    assert discord_auctions.state(reg) == "old"
    assert prices.search(reg, "arcanite") == ([], 0)
    assert prices.recipe_cost(reg, recipe(reagents=[{"id": BAR, "name": "Arcanite Bar", "quantity": 1}])) is None
    priced(reg, {BAR: Price(low=489998, qty=30)}, at=NOW - timedelta(hours=7))
    assert discord_auctions.state(reg) == "stale"
    assert prices.search(reg, "arcanite bar")[1] >= 1, "a stale table still shows"


# ------------------------------------------------------------------ cost to make


def test_cost_of_an_enchant_a_range_and_a_missing_reagent(reg, clock):
    priced(reg, {BAR: Price(low=100000, qty=3), DREAMFOIL: Price(low=1200, qty=40), LAB: Price(low=32000, qty=14)})
    enchant = prices.recipe_cost(reg, recipe(reagents=[{"id": BAR, "name": "Arcanite Bar", "quantity": 1},
                                                       {"id": DREAMFOIL, "name": "Dreamfoil", "quantity": 2}]))
    assert enchant.made is None and (enchant.makes_min, enchant.makes_max) == (0, 0)
    assert enchant.total == 102400 and enchant.missing == 0
    assert enchant.lines[1] == prices.CostLine(id=DREAMFOIL, name="Dreamfoil", quantity=2, unit=1200, total=2400)
    assert prices.made_words(enchant) == ""
    ranged = prices.recipe_cost(reg, recipe(makes={"id": LAB, "name": "Alchemy Laboratory", "quantity": 2, "quantity_max": 4},
                                            reagents=[{"id": DREAMFOIL, "name": "Dreamfoil", "quantity": 1}]))
    assert (ranged.makes_min, ranged.makes_max) == (2, 4)
    assert ranged.made == prices.ItemPrice(id=LAB, name="Alchemy Laboratory", low=32000, qty=14)
    assert ranged.total == 1200, "per craft: what it makes is never added or subtracted"
    short = prices.recipe_cost(reg, recipe(makes={"id": LAB, "name": "Alchemy Laboratory", "quantity": 1},
                                           reagents=[{"id": DREAMFOIL, "name": "Dreamfoil", "quantity": 3},
                                                     {"id": VIAL, "name": "Crystal Vial", "quantity": 1}]))
    assert short.missing == 1 and short.total == 3600
    assert short.lines[1] == prices.CostLine(id=VIAL, name="Crystal Vial", quantity=1, unit=None, total=None)
    assert prices.cost_sentence(short) == "Cost to make: at least 36s. One reagent has none listed."


def test_a_reagent_listed_twice_is_one_line(reg, clock):
    priced(reg, {DREAMFOIL: Price(low=1000, qty=40)})
    cost = prices.recipe_cost(reg, recipe(reagents=[{"id": DREAMFOIL, "name": "Dreamfoil", "quantity": 2},
                                                    {"id": VIAL, "name": "Crystal Vial", "quantity": 1},
                                                    {"id": DREAMFOIL, "name": "Dreamfoil", "quantity": 3}]))
    assert [(c.id, c.quantity) for c in cost.lines] == [(DREAMFOIL, 5), (VIAL, 1)]
    assert cost.lines[0].total == 5000 and cost.total == 5000 and cost.missing == 1


# ------------------------------------------------------------------ the words


def test_the_sentences(reg, clock):
    assert prices.NONE_LISTED == "none listed"
    bar = prices.ItemPrice(id=BAR, name="Arcanite Bar", low=489998, qty=30)
    assert prices.price_words(bar) == "Arcanite Bar: lowest price 48g 99s 98c, 30 listed."
    assert prices.price_words(prices.ItemPrice(id=BAR, name="Arcanite Bar", low=None, qty=0)) == "Arcanite Bar: none listed."

    def cost(lines, made=None, lo=0, hi=0):
        return prices.Cost(lines=lines, total=sum(c.total or 0 for c in lines), missing=sum(c.unit is None for c in lines),
                           made=made, makes_min=lo, makes_max=hi)

    known = prices.CostLine(id=1, name="A", quantity=1, unit=124000, total=124000)
    gone = prices.CostLine(id=2, name="B", quantity=1, unit=None, total=None)
    gone2 = prices.CostLine(id=3, name="C", quantity=2, unit=None, total=None)
    assert prices.cost_sentence(cost([known])) == "Cost to make: 12g 40s."
    assert prices.cost_sentence(cost([known, gone])) == "Cost to make: at least 12g 40s. One reagent has none listed."
    assert prices.cost_sentence(cost([known, gone, gone2])) == "Cost to make: at least 12g 40s. 2 reagents have none listed."
    assert prices.cost_sentence(cost([gone, gone2])) == "Cost to make: not known. None of the reagents are listed."
    lab = prices.ItemPrice(id=LAB, name="Alchemy Laboratory", low=32000, qty=14)
    assert prices.made_words(cost([known], lab, 1, 1)) == "Makes 1 · lowest price 3g 20s each, 14 listed"
    assert prices.made_words(cost([known], lab, 2, 4)) == "Makes 2 to 4 · lowest price 3g 20s each, 14 listed"
    none = prices.ItemPrice(id=LAB, name="Alchemy Laboratory", low=None, qty=0)
    assert prices.made_words(cost([known], none, 1, 1)) == "Makes 1 · none listed"
    assert prices.made_words(cost([known])) == ""
    # how recent, or why there are none
    assert prices.status_sentence(reg, owner=True) == prices.OWNER_LINK_WORDS, "no guild linked: link it first"
    assert prices.status_sentence(reg, owner=False) == ""
    reg.set_armory_guild(facts(), "Owner", by_id=OWNER)
    assert prices.status_sentence(reg, owner=True) == "Pick the guild's auction house on the Config page to see prices."
    assert prices.status_sentence(reg, owner=False) == ""
    priced(reg, {})
    assert prices.status_sentence(reg, owner=False) == discord_auctions.as_of_words(reg)
    assert prices.status_sentence(reg, owner=True).startswith("Prices as of ")
    discord_auctions._st(reg)["table"] = None
    assert discord_auctions.state(reg) == "waiting"
    assert prices.status_sentence(reg, owner=False) == discord_auctions.WAITING_WORDS
    priced(reg, {}, at=NOW - timedelta(hours=30))
    assert prices.status_sentence(reg, owner=False) == discord_auctions.OLD_WORDS


def test_the_owner_is_never_told_to_pick_a_house_that_cannot_be_picked(reg, clock, monkeypatch):
    """F-1: the owner's 'pick the auction house' only where the picker exists (auction houses, the keys, a linked guild);
    without a linked guild, link it first; with no auction houses or no keys, nothing — and /price says there are none."""
    assert prices.OWNER_LINK_WORDS == "Link the server to its guild in the game on the Config page first, then pick its auction house to see prices."
    assert prices.status_sentence(reg, owner=True) == prices.OWNER_LINK_WORDS
    assert prices.price_answer(reg, "arcanite bar", owner=True) == [prices.OWNER_LINK_WORDS]
    assert prices.price_answer(reg, "arcanite bar", owner=False) == [discord_auctions.OFF_WORDS]
    reg.set_armory_guild(facts(), "Owner", by_id=OWNER)
    assert prices.status_sentence(reg, owner=True) == prices.OWNER_OFF_WORDS
    assert prices.price_answer(reg, "arcanite bar", owner=True) == [prices.OWNER_OFF_WORDS]
    # a host without the Blizzard keys: no picker, so nothing to tell the owner
    monkeypatch.setattr(armory, "available", lambda reg: False)
    assert prices.status_sentence(reg, owner=True) == "" and prices.status_sentence(reg, owner=False) == ""
    assert prices.price_answer(reg, "arcanite bar", owner=True) == [auctions.NO_AUCTIONS_WORDS]
    assert prices.price_answer(reg, "arcanite bar", owner=False) == [auctions.NO_AUCTIONS_WORDS]
    # a version without auction houses
    monkeypatch.setattr(armory, "available", lambda reg: bool(reg.profile.armory))
    monkeypatch.setattr(reg, "profile", TBC)
    assert prices.status_sentence(reg, owner=True) == ""
    assert prices.price_answer(reg, "arcanite bar", owner=True) == [auctions.NO_AUCTIONS_WORDS]


# ------------------------------------------------------------------ the naming step


def test_naming_stops_quietly_on_a_failure_and_caps_per_fetch(reg, clock, monkeypatch):
    unnamed = {900000 + i: Price(low=100, qty=i) for i in range(1, 1251)}  # 1,250 ids nothing names, qty 1..1250
    priced(reg, {BAR: Price(low=489998, qty=999), **unnamed})
    fake = FakeNames({i: f"Kettle Part {i}" for i in unnamed})
    monkeypatch.setattr(discord_auctions, "_client", lambda r: fake)
    bot = SimpleNamespace(ops=FakeOps())
    assert run(discord_auctions.name_items(bot, reg)) == discord_auctions.NAME_PER_FETCH == 1000
    assert BAR not in fake.asked, "an id the recipe list names is never asked"
    assert fake.asked[:3] == [901250, 901249, 901248], "most listed first"
    assert len(fake.asked) == 1000
    assert prices.names(reg)[901250] == "Kettle Part 901250"
    saved = json.loads(items_file().read_text(encoding="utf-8"))
    assert saved[reg.profile.name]["901250"] == "Kettle Part 901250"
    assert not [p for p in items_file().parent.iterdir() if p.name not in ("items.json", "items_kinds.json", "items_levels.json") and p.is_file()], "written whole"
    prices.reset_names()  # a restart: the file names them again
    assert prices.names(reg)[901250] == "Kettle Part 901250"
    # the next fetch names the rest; a 404 is not asked again in this process
    fake.asked.clear()
    del fake.names[900001]
    assert run(discord_auctions.name_items(bot, reg)) == 249
    assert len(fake.asked) == 251 and fake.asked[-1] == BAR, "what is left of the hour asks the class of a listed item already named"
    fake.asked.clear()
    assert run(discord_auctions.name_items(bot, reg)) == 0 and fake.asked == []
    # a failure stops it quietly: what was named before it is kept, no ops line
    more = {800000 + i: Price(low=100, qty=i) for i in range(1, 11)}
    priced(reg, more)
    failing = FakeNames({i: f"Lid {i}" for i in more}, fail_after=3)
    monkeypatch.setattr(discord_auctions, "_client", lambda r: failing)
    assert run(discord_auctions.name_items(bot, reg)) == 3
    assert prices.names(reg)[800010] == "Lid 800010" and 800007 not in prices.names(reg)
    assert bot.ops.lines == []
    # the check names after it reads the table, in the same background task — once an hour, though it checks every ten minutes
    discord_auctions.reset_state()
    prices.reset_names()
    listed = {700001: Price(low=5, qty=2)}
    asked = []
    reader = SimpleNamespace(
        table=lambda ruleset, house, since=None: (dict(listed), None),
        item_facts=lambda i: (asked.append(i), (f"Spare Cog {i}", "Trade Goods"))[1])
    monkeypatch.setattr(discord_auctions, "_client", lambda r: reader)

    async def tick():
        await (await discord_auctions.auctions_tick(bot, reg))
    run(tick())
    assert prices.names(reg)[700001] == "Spare Cog 700001" and prices.kinds(reg)[700001] == "Trade Goods", "the class is kept with the name"
    listed[700002] = Price(low=7, qty=3)
    for _ in range(5):  # the checks 10 to 50 minutes later read the table and name nothing
        clock.t += discord_auctions.FETCH_EVERY
        run(tick())
    assert 700002 in discord_auctions.table(reg).prices and asked == [700001] and discord_auctions.NAME_EVERY == timedelta(hours=1)
    clock.t += discord_auctions.FETCH_EVERY
    run(tick())
    assert asked == [700001, 700002] and prices.names(reg)[700002] == "Spare Cog 700002", "an hour after the last naming"


def test_a_malformed_item_is_skipped_and_naming_goes_on(reg, clock, monkeypatch):
    listed = {600000 + i: Price(low=100, qty=i) for i in range(1, 6)}  # 600005 is the most listed
    priced(reg, listed)
    asked = []

    def fetch(url, headers):
        item = int(url.split("/data/wow/item/")[1].split("?")[0])
        asked.append(item)
        body = {"id": item} if item == 600005 else {"id": item, "name": f"Gear {item}"}  # one answer lacks its name
        return Reply(200, {}, json.dumps(body).encode())

    arm = Armory("us", "profile-forever-us", "static-forever-us", fetch=fetch, limiter=battlenet.Limiter(1000))
    cli = auctions.Client(arm, "dynamic-forever-us")
    monkeypatch.setattr(discord_auctions, "_client", lambda r: cli)
    bot = SimpleNamespace(ops=FakeOps())
    assert run(discord_auctions.name_items(bot, reg)) == 4, "the malformed one is skipped, the rest are named"
    assert asked[0] == 600005 and prices.names(reg)[600001] == "Gear 600001"
    assert 600005 not in prices.names(reg) and bot.ops.lines == []
    asked.clear()
    assert run(discord_auctions.name_items(bot, reg)) == 0 and asked == [], "it is not asked first again every hour"


# ------------------------------------------------------------------ the help answer's section (C5)

THORIUM, CRYSTAL, ENCH_THORIUM = 12359, 12363, 12655  # Thorium Bar, Arcane Crystal, Enchanted Thorium Bar


def ask(reg, question):
    from oibot_gm import help as help_mod

    return help_mod.Ask(reg=reg, rs=None, user_id=9100, officer=False, question=question)


def test_how_much_is_an_item_quotes_the_lowest_price(reg, clock):
    priced(reg, {BAR: Price(low=489998, qty=30), THORIUM: Price(low=900, qty=200), ENCH_THORIUM: Price(low=25000, qty=4)})
    q = "how much is an Arcanite Bar right now?"
    assert prices.help_hit(reg, q)
    lines = prices.help_section(ask(reg, q))
    assert lines[0].startswith("### Prices:") and "lowest price listed" in lines[0] and "worth" in lines[0], "the header says what the number is"
    assert lines[1] == discord_auctions.as_of_words(reg) and lines[1].startswith("Prices as of ")
    assert "Arcanite Bar: lowest price 48g 99s 98c, 30 listed." in lines
    assert "Arcanite Bar: lowest price 48g 99s 98c, 30 listed." in prices.help_section(ask(reg, "what do arcanite bars cost?")), "a plural"
    assert "Crystal Vial: none listed." in prices.help_section(ask(reg, "what's the price of a crystal vial")), "named, nothing up"
    longest = prices.help_section(ask(reg, "cheapest enchanted thorium bar?"))
    assert "Enchanted Thorium Bar: lowest price 2g 50s, 4 listed." in longest
    assert not any(l.startswith("Thorium Bar:") for l in longest), "a name inside a longer named one is not named again"
    from oibot_gm import help as help_mod
    s = help_mod.guild_state(reg, None, 9100, False, q, None)
    assert "### Prices:" in s and "Arcanite Bar: lowest price 48g 99s 98c, 30 listed." in s


def test_cost_to_make_a_named_recipe_lists_each_reagent(reg, clock):
    priced(reg, {BAR: Price(low=489998, qty=30), THORIUM: Price(low=900, qty=200)})
    lines = prices.help_section(ask(reg, "how much does it cost to make Transmute: Arcanite?"))
    text = "\n".join(lines)
    assert "Transmute: Arcanite (one craft):" in text
    assert "  - Thorium Bar × 1: lowest price 9s each, 9s in all" in lines
    assert "  - Arcane Crystal × 1: none listed" in lines
    assert "  Makes 1 · lowest price 48g 99s 98c each, 30 listed" in lines
    assert "  Cost to make: at least 9s. One reagent has none listed." in lines
    assert "0c" not in text, "never a zero cost"


def test_no_section_when_prices_are_off_or_no_item_is_named(reg, clock):
    from oibot_gm import help as help_mod

    q = "how much is an arcanite bar"
    assert not prices.help_hit(reg, q), "no auction house picked"
    assert "### Prices" not in help_mod.guild_state(reg, None, 9100, False, q, None)
    assert not prices.help_hit(SimpleNamespace(profile=TBC), q), "a version without auction houses"
    priced(reg, {BAR: Price(low=489998, qty=30)})
    assert not prices.help_hit(reg, "how much gold is in the guild bank?"), "no item named"
    assert not prices.help_hit(reg, "who has an arcanite bar?"), "no price asked"
    assert not prices.help_hit(reg, "is the price right on the next raid?"), "a price word, no item"
    # none read yet, or too old: only the line saying why
    discord_auctions._st(reg)["table"] = None
    assert prices.help_hit(reg, q)
    waiting = prices.help_section(ask(reg, q))
    assert discord_auctions.WAITING_WORDS in waiting and not any("lowest price" in l and ":" in l and "Arcanite" in l for l in waiting)
    assert len(waiting) == 2
    priced(reg, {BAR: Price(low=489998, qty=30)}, at=NOW - timedelta(hours=30))
    old = prices.help_section(ask(reg, q))
    assert old[1:] == [discord_auctions.OLD_WORDS], "a day-old table: why, never a price"
    assert "48g" not in help_mod.guild_state(reg, None, 9100, False, q, None)


def test_the_section_stays_under_its_cap(reg, clock):
    from oibot_gm import help as help_mod

    assert help_mod.SECTIONS["prices"][2] == 2_000
    named = sorted({n for n in prices.names(reg).values() if len(n.split()) == 2}, key=len, reverse=True)[:30]
    priced(reg, {i: Price(low=123456789, qty=9999) for i in prices.names(reg)})
    q = "how much are " + ", ".join(named) + " and what does it cost to make Transmute: Arcanite, Arcanite Rod, Heartseeker and Mooncloth Bag?"
    lines = prices.help_section(ask(reg, q))
    items = [l for l in lines if not l.startswith((" ", "###")) and ": lowest price" in l]
    assert len(items) <= prices.HELP_ITEMS == 10
    assert sum(1 for l in lines if l.endswith("(one craft):")) <= prices.HELP_RECIPES
    assert len("\n".join(lines)) <= 2_000, "the section fits its cap without a cut"


# ------------------------------------------------------------------ the watch list and the price history (price watch §3, §4.2)

UID = 300_000_000_000_000_101
PLAGUEBLOOM = 13466
DAY = timedelta(days=1)


@pytest.fixture
def member(reg):
    m = reg.member(UID, "Thornwick", create=True)
    reg.save(m, "Thornwick registered")
    return m


def keep(reg, at, table: dict[int, Price]):
    """The selected house's history keeps `table` at feed time `at`, the house read all along: the table kept before is
    re-read every GAP_AFTER up to `at`, so no stretch reads as unread (a test wanting one calls price_history.record)."""
    import sqlite3

    from oibot_gm import price_history

    key = discord_auctions.history_key(reg)
    p = price_history.path(key)
    if p.exists():
        with sqlite3.connect(p) as con:
            last_at = con.execute("SELECT last_at FROM meta").fetchone()[0]
            before = {item: Price(low=low, qty=qty) for item, low, qty in con.execute("SELECT item, low, qty FROM last") if low is not None}
        con.close()
        t = datetime.fromtimestamp(last_at, timezone.utc) + price_history.GAP_AFTER
        while int(t.timestamp()) < int(at.timestamp()):  # whole seconds, as the file keeps them
            price_history.record(key, t, before)
            t += price_history.GAP_AFTER
    assert price_history.record(key, at, table) >= 0


def test_watch_and_unwatch_sentences(reg, clock, member):
    from oibot_gm.registry import RegistryError

    priced(reg, {PLAGUEBLOOM: Price(low=1500, qty=4)})
    assert prices.watch(reg, UID, PLAGUEBLOOM) == "You're watching Plaguebloom."
    assert prices.watch(reg, UID, PLAGUEBLOOM) == "You're watching Plaguebloom.", "harmless to repeat"
    assert prices.is_watching(reg, UID, PLAGUEBLOOM)
    assert prices.unwatch(reg, UID, PLAGUEBLOOM) == "You've stopped watching Plaguebloom."
    assert not prices.is_watching(reg, UID, PLAGUEBLOOM)
    with pytest.raises(RegistryError, match="No item the bot knows has that name."):
        prices.watch(reg, UID, 999_999)
    assert reg.watching(UID) == []


def test_watch_passes_on_the_registry_refusals(reg, clock):
    from oibot_gm.registry import WATCH_REGISTER_FIRST, RegistryError

    priced(reg, {PLAGUEBLOOM: Price(low=1500, qty=4)})
    with pytest.raises(RegistryError, match=WATCH_REGISTER_FIRST):
        prices.watch(reg, UID, PLAGUEBLOOM)


def test_nothing_is_added_while_prices_are_hidden(reg, clock, member):
    """C15: watch refuses with the status sentence that says why while prices don't show; unwatch still trims."""
    from oibot_gm.registry import RegistryError

    priced(reg, {PLAGUEBLOOM: Price(low=1500, qty=4), VIAL: Price(low=640, qty=200)})
    prices.watch(reg, UID, VIAL)
    priced(reg, {PLAGUEBLOOM: Price(low=1500, qty=4)}, at=NOW - timedelta(hours=30))
    assert discord_auctions.state(reg) == "old"
    with pytest.raises(RegistryError) as e:
        prices.watch(reg, UID, PLAGUEBLOOM)
    assert str(e.value) == discord_auctions.as_of_words(reg) == discord_auctions.OLD_WORDS
    with pytest.raises(RegistryError, match=discord_auctions.OLD_WORDS):
        prices.watch(reg, UID, 999_999)  # not shown comes before NO_MATCH
    discord_auctions._st(reg)["table"] = None
    assert discord_auctions.state(reg) == "waiting"
    with pytest.raises(RegistryError) as e:
        prices.watch(reg, UID, PLAGUEBLOOM)
    assert str(e.value) == discord_auctions.WAITING_WORDS
    reg.clear_market("Owner", by_id=OWNER)
    assert discord_auctions.state(reg) == "off"
    with pytest.raises(RegistryError) as e:
        prices.watch(reg, UID, PLAGUEBLOOM)
    assert str(e.value) == discord_auctions.OFF_WORDS
    assert reg.watching(UID) == [VIAL], "nothing written"
    assert prices.unwatch(reg, UID, VIAL) == "You've stopped watching Crystal Vial.", "a list can always be trimmed"
    assert reg.watching(UID) == []


def test_watch_list_rows_in_order_with_prices(reg, clock, member):
    priced(reg, {VIAL: Price(low=640, qty=200), PLAGUEBLOOM: Price(low=1500, qty=4)})
    prices.watch(reg, UID, PLAGUEBLOOM)
    prices.watch(reg, UID, VIAL)
    rows = prices.watch_list(reg, UID)
    assert [(p.id, p.name, p.low, p.qty) for p in rows] == [(VIAL, "Crystal Vial", 640, 200), (PLAGUEBLOOM, "Plaguebloom", 1500, 4)]
    priced(reg, {VIAL: Price(low=640, qty=200)})
    assert [(p.id, p.low, p.qty) for p in prices.watch_list(reg, UID)][1] == (PLAGUEBLOOM, None, 0), "none listed now"
    assert prices.watch_list(reg, 300_000_000_000_000_999) == [], "someone with no record"


def test_watch_list_without_prices_shows_names_only(reg, clock, member):
    priced(reg, {VIAL: Price(low=640, qty=200)})
    prices.watch(reg, UID, VIAL)
    priced(reg, {VIAL: Price(low=640, qty=200)}, at=NOW - timedelta(hours=30))
    assert discord_auctions.state(reg) == "old"
    assert [(p.id, p.name, p.low, p.qty) for p in prices.watch_list(reg, UID)] == [(VIAL, "Crystal Vial", None, 0)]
    reg.clear_market("Owner", by_id=OWNER)
    assert discord_auctions.state(reg) == "off"
    assert [(p.name, p.low, p.qty) for p in prices.watch_list(reg, UID)] == [("Crystal Vial", None, 0)]


def test_a_watched_id_the_bot_cannot_name(reg, clock, member):
    priced(reg, {900_001: Price(low=99, qty=1)})
    reg.watch(UID, 900_001)  # named when it was watched; the names file is gone since
    [row] = prices.watch_list(reg, UID)
    assert (row.id, row.name, row.low) == (900_001, prices.UNNAMED, 99)
    assert prices.UNNAMED == "An item the bot can't name yet"
    assert prices.unwatch(reg, UID, 900_001) == "You've stopped watching that item."
    assert prices.watch_list(reg, UID) == []


def test_the_empty_list_sentences():
    assert prices.EMPTY_LIST_SITE == "You aren't watching anything yet. Search for an item above and press Watch."
    assert prices.EMPTY_LIST_DISCORD == "You aren't watching anything yet. Use /price with an item and press Watch."
    assert prices.EMPTY_LIST_HIDDEN == "You aren't watching anything yet.", "prices hidden: no search to point at"
    assert prices.SPANS == {"1": (1, "24 hours"), "7": (7, "7 days"), "30": (30, "30 days"), "90": (90, "90 days"), "365": (365, "1 year")}


def test_history_sentences(reg, clock):
    priced(reg, {PLAGUEBLOOM: Price(low=1500, qty=4)})
    for days, low in ((40, 1800), (20, 1100), (15, 2500), (10, 1500), (5, 1240), (3, 1902)):
        keep(reg, NOW - days * DAY, {PLAGUEBLOOM: Price(low=low, qty=3)})
    assert prices.history_sentences(reg, PLAGUEBLOOM, now=NOW) == [
        "Lowest in the last 7 days: 12s 40c · highest: 19s 2c", "Lowest in the last 30 days: 11s · highest: 25s"]
    clock.t = NOW
    assert prices.history_sentences(reg, PLAGUEBLOOM) == prices.history_sentences(reg, PLAGUEBLOOM, now=NOW), "now = the bot's clock"


def test_a_short_history_says_since_when(reg, clock):
    priced(reg, {PLAGUEBLOOM: Price(low=1500, qty=4)})
    for days, low in ((2, 1500), (1, 1400), (0, 1600)):
        keep(reg, NOW - days * DAY, {PLAGUEBLOOM: Price(low=low, qty=3)})
    assert prices.history_sentences(reg, PLAGUEBLOOM, now=NOW) == [
        "Lowest in the last 7 days: 14s · highest: 16s", "Lowest in the last 30 days: 14s · highest: 16s",
        "The bot has kept prices since Wed 11 Nov."]


def test_nothing_listed_in_a_span(reg, clock):
    priced(reg, {VIAL: Price(low=640, qty=200)})
    keep(reg, NOW - 40 * DAY, {VIAL: Price(low=640, qty=200)})
    keep(reg, NOW - 20 * DAY, {PLAGUEBLOOM: Price(low=1500, qty=4)})
    keep(reg, NOW - 10 * DAY, {})  # delisted ten days ago, nothing since
    keep(reg, NOW - DAY, {VIAL: Price(low=640, qty=200)})
    assert prices.history_sentences(reg, PLAGUEBLOOM, now=NOW) == [
        "None listed in the last 7 days.", "Lowest in the last 30 days: 15s · highest: 15s"]
    assert prices.history_sentences(reg, 900_002, now=NOW)[:2] == [
        "None listed in the last 7 days.", "None listed in the last 30 days."], "an item the house never listed"


def test_a_new_house_has_no_history_yet(reg, clock):
    priced(reg, {PLAGUEBLOOM: Price(low=1500, qty=4)})
    keep(reg, NOW - 3 * DAY, {PLAGUEBLOOM: Price(low=1500, qty=4)})
    assert prices.history_sentences(reg, PLAGUEBLOOM, now=NOW)[0].startswith("Lowest in the last 7 days")
    reg.set_market(House(id=7, name="Horde Auction House"), 2, "Owner", by_id=OWNER)  # the owner picks another house
    discord_auctions._st(reg)["table"] = discord_auctions.Table(at=NOW, house_id=7, ruleset_id=2, prices={}, modified=None)
    assert discord_auctions.state(reg) == "fresh"
    assert prices.history_sentences(reg, PLAGUEBLOOM, now=NOW) == [prices.NO_HISTORY_YET]
    assert prices.NO_HISTORY_YET == "The bot hasn't kept any prices for this auction house yet."
    assert prices.chart(reg, PLAGUEBLOOM, "7", now=NOW)["points"] == []


def test_history_is_hidden_when_prices_are(reg, clock):
    priced(reg, {PLAGUEBLOOM: Price(low=1500, qty=4)})
    keep(reg, NOW - 3 * DAY, {PLAGUEBLOOM: Price(low=1500, qty=4)})
    priced(reg, {PLAGUEBLOOM: Price(low=1500, qty=4)}, at=NOW - timedelta(hours=30))
    assert discord_auctions.state(reg) == "old"
    assert prices.history_sentences(reg, PLAGUEBLOOM, now=NOW) == []
    assert prices.chart(reg, PLAGUEBLOOM, "7", now=NOW)["points"] == []
    reg.clear_market("Owner", by_id=OWNER)
    assert prices.history_sentences(reg, PLAGUEBLOOM, now=NOW) == []
    c = prices.chart(reg, PLAGUEBLOOM, "30", now=NOW)
    assert c == {"span": "30", "points": [], "low": None, "high": None, "low_words": "none listed", "high_words": "none listed",
                 "since": int((NOW - 30 * DAY).timestamp()), "until": int(NOW.timestamp())}, "the span's start and end even with no points"


def test_a_broken_history_file_reads_as_none(reg, clock):
    from oibot_gm import price_history

    priced(reg, {PLAGUEBLOOM: Price(low=1500, qty=4)})
    p = price_history.path(discord_auctions.history_key(reg))
    p.parent.mkdir(parents=True)
    p.write_bytes(b"this is not a database at all, not even close" * 40)
    assert prices.history_sentences(reg, PLAGUEBLOOM, now=NOW) == [prices.NO_HISTORY_YET]
    assert prices.chart(reg, PLAGUEBLOOM, "7", now=NOW)["points"] == []


def test_chart_points(reg, clock):
    from oibot_gm.registry import RegistryError

    priced(reg, {PLAGUEBLOOM: Price(low=1500, qty=4)})
    keep(reg, NOW - 9 * DAY, {PLAGUEBLOOM: Price(low=1500, qty=4)})
    keep(reg, NOW - 4 * DAY, {})  # delisted: a gap
    keep(reg, NOW - 2 * DAY, {PLAGUEBLOOM: Price(low=1240, qty=2)})
    c = prices.chart(reg, PLAGUEBLOOM, "7", now=NOW)
    assert c["span"] == "7" and [p["low"] for p in c["points"]][:2] == [1500, None] and c["points"][1]["words"] == "none listed"
    assert all(" AM" in p["when"] or " PM" in p["when"] for p in c["points"])  # the Clock rule
    assert c["points"][0]["t"] == int((NOW - 7 * DAY).timestamp()), "the price carried to the span's start"
    assert c["points"][0]["when"] == "Fri 6 Nov 12:00 PM" and c["points"][0]["words"] == "15s"
    assert (c["low"], c["high"], c["low_words"], c["high_words"]) == (1240, 1500, "12s 40c", "15s")
    # 2026-11-15: how many were listed from each point (the chart's bars); nothing listed carries none
    assert [(p["qty"], p["listed_words"]) for p in c["points"]] == [(4, "4 listed"), (None, ""), (2, "2 listed")]
    assert prices.listed_words(1240) == "1,240 listed"
    assert (c["since"], c["until"]) == (int((NOW - 7 * DAY).timestamp()), int(NOW.timestamp())), "the x axis: the span's start to the server's now"
    clock.t = NOW + timedelta(minutes=5)
    assert prices.chart(reg, PLAGUEBLOOM, "7")["until"] == int(clock.t.timestamp()), "now = the bot's clock"
    assert prices.chart(reg, PLAGUEBLOOM, "365", now=NOW)["points"][0]["low"] == 1500, "the year starts at the first kept"
    with pytest.raises(RegistryError, match="That isn't one of the spans."):
        prices.chart(reg, PLAGUEBLOOM, "14", now=NOW)


def test_an_unread_stretch_reads_not_read(reg, clock):
    from oibot_gm import price_history

    priced(reg, {PLAGUEBLOOM: Price(low=1500, qty=4)})
    key = discord_auctions.history_key(reg)
    price_history.record(key, NOW - 30 * DAY, {PLAGUEBLOOM: Price(low=1500, qty=4)})
    price_history.record(key, NOW - 10 * DAY, {PLAGUEBLOOM: Price(low=1500, qty=4)})  # 20 days the bot didn't read
    c = prices.chart(reg, PLAGUEBLOOM, "30", now=NOW)
    assert prices.NOT_READ == "not read"
    assert [(p["low"], p["high"], p["words"], p["unread"]) for p in c["points"]] == [
        (1500, 1500, "15s", False), (None, None, "not read", True), (1500, 1500, "15s", False)]
    assert c["points"][1]["when"].endswith((" AM", " PM")), "an unread stretch starts at a time, not a day"
    assert (c["points"][1]["qty"], c["points"][1]["listed_words"]) == (None, ""), "unread: no count"
    assert prices.chart(reg, PLAGUEBLOOM, "7", now=NOW)["points"] == [
        {**c["points"][2], "t": int((NOW - 7 * DAY).timestamp()), "when": reg.local12(NOW - 7 * DAY)}], "read since: no break"


def test_a_folded_day_reads_as_the_day_alone(reg, clock):
    from oibot_gm import price_history

    priced(reg, {PLAGUEBLOOM: Price(low=1500, qty=4)})
    old = datetime(2026, 7, 1, 18, tzinfo=timezone.utc)
    keep(reg, old, {PLAGUEBLOOM: Price(low=1500, qty=4)})
    keep(reg, old + timedelta(hours=1), {PLAGUEBLOOM: Price(low=1700, qty=4)})
    keep(reg, old + timedelta(hours=2), {PLAGUEBLOOM: Price(low=1600, qty=4)})
    keep(reg, NOW - DAY, {PLAGUEBLOOM: Price(low=1400, qty=4)})
    price_history.fold(NOW)
    pts = prices.chart(reg, PLAGUEBLOOM, "365", now=NOW)["points"]
    assert pts[0]["when"] == "Wed 1 Jul" and (pts[0]["low"], pts[0]["high"]) == (1500, 1700)
    assert pts[-1]["when"].endswith((" AM", " PM"))


def test_a_version_without_auction_houses_has_no_watch_or_history(reg, clock, member, monkeypatch):
    from oibot_gm.registry import RegistryError

    monkeypatch.setattr(reg, "profile", TBC)
    monkeypatch.setattr(reg, "base_profile", TBC)
    with pytest.raises(RegistryError, match=auctions.NO_AUCTIONS_WORDS):
        prices.watch(reg, UID, next(iter(TBC.items)))
    assert prices.history_sentences(reg, PLAGUEBLOOM, now=NOW) == []
    assert prices.chart(reg, PLAGUEBLOOM, "7", now=NOW)["points"] == []
    assert prices.watch_list(reg, UID) == []


# ---- movers (2026-11-14): dips and risers against an item's usual price over a window


def _read_hourly(reg, start, hours, table_at):
    from oibot_gm import price_history

    for i in range(hours + 1):
        price_history.record(discord_auctions.history_key(reg), start + i * timedelta(hours=1), table_at(i))


def test_movers_rank_dips_and_risers_with_the_servers_words(reg, clock):
    clock.t = NOW
    start = NOW - timedelta(hours=24)

    def table(i):
        late = i >= 20
        return {PLAGUEBLOOM: Price(low=900 if late else 1500, qty=40), VIAL: Price(low=640, qty=200),
                BAR: Price(low=600000 if late else 400000, qty=30)}

    priced(reg, table(24), at=NOW)
    _read_hourly(reg, start, 24, table)
    m = prices.movers(reg, "24")
    assert m["window"] == "24" and [w["label"] for w in m["windows"]] == ["3 hours", "6 hours", "12 hours", "24 hours", "7 days"]
    assert m["ready"] is True and m["words"] == ""
    (dip,) = m["dips"]
    assert (dip["id"], dip["name"], dip["usual_words"], dip["now_words"], dip["change_words"], dip["qty"]) == (
        PLAGUEBLOOM, "Plaguebloom", "15s", "9s", "−40%", 40)
    uses = sum(1 for r in reg.profile.recipes.values() if any(x["id"] == PLAGUEBLOOM for x in r.reagents))
    assert uses >= 1 and dip["uses"] == uses and dip["uses_words"] == (f"Used in {uses} recipes" if uses > 1 else "Used in 1 recipe")
    (up,) = m["rising"]
    assert (up["id"], up["usual_words"], up["now_words"], up["change_words"]) == (BAR, "40g", "60g", "+50%")
    assert VIAL not in [r["id"] for r in m["dips"] + m["rising"]], "a price that didn't move is no mover"


def test_movers_ignore_small_moves_and_unnamed_items_and_cap_the_lists(reg, clock):
    clock.t = NOW
    start = NOW - timedelta(hours=6)
    fake = [990000 + i for i in range(40)]

    def table(i):
        late = i >= 5
        t = {PLAGUEBLOOM: Price(low=1400 if late else 1500, qty=40)}  # −7%: under the 10% line
        t.update({k: Price(low=(500 + n) if late else 2000, qty=29) for n, k in enumerate(fake)})  # 40 big dips nothing names
        return t

    priced(reg, table(6), at=NOW)
    _read_hourly(reg, start, 6, table)
    m = prices.movers(reg, "6")
    assert m["dips"] == [] and m["rising"] == [] and m["ready"] is True and m["words"] == ""
    assert m["dips_words"] == "Nothing has dipped 10% or more in the last 6 hours."
    assert m["rising_words"] == "Nothing has risen 10% or more in the last 6 hours."
    prices.remember(reg, {k: f"Kettle Part {k}" for k in fake}, set())
    m = prices.movers(reg, "6")
    assert len(m["dips"]) == 40 and m["page"] == prices.MOVERS_TOP == 15, "every mover comes; the card shows a page at a time"
    assert m["dips"][0]["change_words"] == "−75%", "the biggest move first"
    assert m["dips_words"] == "" and m["rising_words"] == "Nothing has risen 10% or more in the last 6 hours."


def test_movers_say_when_the_history_is_too_short_or_prices_are_hidden(reg, clock):
    from oibot_gm.registry import RegistryError

    clock.t = NOW
    priced(reg, {PLAGUEBLOOM: Price(low=1500, qty=40)}, at=NOW)
    _read_hourly(reg, NOW - timedelta(hours=3), 3, lambda i: {PLAGUEBLOOM: Price(low=1500, qty=40)})
    m = prices.movers(reg, "6")
    assert m["ready"] is True and m["words"] == "Over the last 3 hours, all the bot has kept so far.", "three hours kept: ranked over them"
    clock.t = NOW - timedelta(hours=2)  # an hour after the first read: too little to rank
    priced(reg, {PLAGUEBLOOM: Price(low=1500, qty=40)}, at=clock.t)
    prices._MOVERS.clear()
    m = prices.movers(reg, "6")
    assert m["ready"] is False and m["dips"] == [] and m["rising"] == []
    assert m["words"] == f"The bot hasn't kept prices for 2 hours yet. It started {reg.local12(NOW - timedelta(hours=3))}."
    clock.t = NOW
    priced(reg, {PLAGUEBLOOM: Price(low=1500, qty=40)}, at=NOW)
    with pytest.raises(RegistryError):
        prices.movers(reg, "48")
    clock.t = NOW + timedelta(days=2)  # prices a day old: hidden
    m = prices.movers(reg, "6")
    assert (m["ready"], m["dips"], m["rising"], m["words"]) == (False, [], [], "")


def test_used_in_words(reg):
    names = sorted(r.name for r in reg.profile.recipes.values() if any(x["id"] == PLAGUEBLOOM for x in r.reagents))
    words = prices.used_in_words(reg, PLAGUEBLOOM)
    assert words.startswith("Used in ") and names[0] in words and words.endswith(".")
    if len(names) > 3:
        assert words.endswith(f"and {len(names) - 3} more.")
    assert prices.used_in_words(reg, 999_999_999) == ""


def test_movers_read_the_history_once_per_price_table(reg, clock, monkeypatch):
    from oibot_gm import price_history

    clock.t = NOW
    table = {PLAGUEBLOOM: Price(low=900, qty=40)}
    priced(reg, table, at=NOW)
    _read_hourly(reg, NOW - timedelta(hours=6), 6, lambda i: {PLAGUEBLOOM: Price(low=900 if i >= 5 else 1500, qty=40)})
    calls = []
    real = price_history.moves
    monkeypatch.setattr(price_history, "moves", lambda *a, **k: calls.append(a) or real(*a, **k))
    prices._MOVERS.clear()
    first = prices.movers(reg, "6")
    assert prices.movers(reg, "6") == first and len(calls) == 1, "an open page's reloads don't read the file again"
    prices.movers(reg, "12")
    assert len(calls) == 2, "another window is its own answer"
    priced(reg, table, at=NOW + timedelta(hours=1))
    clock.t = NOW + timedelta(hours=1)
    prices.movers(reg, "6")
    assert len(calls) == 3, "a new price table: read again"


def test_a_young_history_starts_the_chart_where_the_history_does(reg, clock):
    """An hour of history in a seven-day span would sit in the chart's last sliver: the x axis starts at the first kept
    read instead, and goes back to the span's start once the history is older than it."""
    from oibot_gm import price_history

    clock.t = NOW
    priced(reg, {PLAGUEBLOOM: Price(low=1500, qty=4)}, at=NOW)
    key = discord_auctions.history_key(reg)
    price_history.record(key, NOW - timedelta(hours=2), {PLAGUEBLOOM: Price(low=1400, qty=4)})
    price_history.record(key, NOW - timedelta(hours=1), {PLAGUEBLOOM: Price(low=1500, qty=4)})
    c = prices.chart(reg, PLAGUEBLOOM, "7")
    assert (c["since"], c["until"]) == (int((NOW - timedelta(hours=2)).timestamp()), int(NOW.timestamp()))
    assert [p["low"] for p in c["points"]] == [1400, 1500]
    s = prices.spark(reg, PLAGUEBLOOM)
    assert s["since"] == c["since"] and (s["change_words"], s["up"]) == ("+7%", True)
    clock.t = NOW + timedelta(days=30)
    priced(reg, {PLAGUEBLOOM: Price(low=1500, qty=4)}, at=clock.t)
    c = prices.chart(reg, PLAGUEBLOOM, "7")
    assert c["until"] - c["since"] == 7 * 86400, "an older history: the span's own start"


def test_the_small_lines_change_words(reg, clock):
    clock.t = NOW
    priced(reg, {PLAGUEBLOOM: Price(low=900, qty=4), VIAL: Price(low=640, qty=9)}, at=NOW)
    keep(reg, NOW - 3 * DAY, {PLAGUEBLOOM: Price(low=1500, qty=4), VIAL: Price(low=640, qty=9)})
    keep(reg, NOW - timedelta(hours=5), {PLAGUEBLOOM: Price(low=900, qty=4), VIAL: Price(low=640, qty=9)})
    s = prices.spark(reg, PLAGUEBLOOM)
    assert (s["change_words"], s["up"]) == ("−40%", False)
    # 2026-11-15: the list's time choice — Movers' windows: over 6 hours the price already stood at 9s (dropped 5 hours ago, carried in)
    s6 = prices.spark(reg, PLAGUEBLOOM, window="6")
    assert s6["until"] - s6["since"] == 6 * 3600 and [low for _t, low in s6["points"]] == [1500, 900] and s6["change_words"] == "−40%"
    s3 = prices.spark(reg, PLAGUEBLOOM, window="168")
    assert s3["since"] == int((NOW - 3 * DAY).timestamp()), "a history younger than the window starts where it does"
    assert prices.spark(reg, PLAGUEBLOOM, window="24") == s
    with pytest.raises(Exception, match="That isn't one of the windows."):
        prices.spark(reg, PLAGUEBLOOM, window="9")
    s = prices.spark(reg, VIAL)
    assert (s["change_words"], s["up"]) == ("0%", None), "a price that held: no colour"
    keep(reg, NOW - timedelta(hours=1), {VIAL: Price(low=640, qty=9)})  # Plaguebloom delisted an hour ago
    s = prices.spark(reg, PLAGUEBLOOM)
    assert (s["change_words"], s["up"]) == ("", None), "nothing listed now: no change to state"


def test_ids_blizzard_cannot_name_are_not_asked_again_after_a_restart(reg, clock, monkeypatch):
    """Found live 2026-11-14: the ids Blizzard has no name for were forgotten at every restart, sat first in the queue
    (most listed first) and were asked again each hour — so after a restart nothing new was ever named. They are kept
    on disk now and asked again only after GONE_RETRY."""
    dead = {910000 + i: Price(low=100, qty=1000 + i) for i in range(30)}      # the most listed: Blizzard names none
    alive = {920000 + i: Price(low=100, qty=5) for i in range(5)}
    priced(reg, {**dead, **alive})
    fake = FakeNames({i: f"Cog {i}" for i in alive})
    monkeypatch.setattr(discord_auctions, "_client", lambda r: fake)
    monkeypatch.setattr(discord_auctions, "NAME_PER_FETCH", 30)
    bot = SimpleNamespace(ops=FakeOps())
    assert run(discord_auctions.name_items(bot, reg)) == 0 and len(fake.asked) == 30, "the first batch: all thirty have no name"
    prices.reset_names()  # a restart
    fake.asked.clear()
    assert run(discord_auctions.name_items(bot, reg)) == 5, "the next batch moves on to ids it hasn't asked"
    assert sorted(fake.asked) == sorted(alive), "none of the thirty is asked again"
    gone = json.loads((items_file().parent / "items_gone.json").read_text(encoding="utf-8"))
    assert sorted(int(k) for k in gone[reg.profile.name]) == sorted(dead)
    assert not [p for p in items_file().parent.iterdir() if p.suffix == ".tmp"], "written whole"
    # a later patch may add the item: asked again after GONE_RETRY, and then the note goes when it is named
    prices.reset_names()
    fake.asked.clear()
    clock.t = NOW + prices.GONE_RETRY + timedelta(hours=1)
    priced(reg, dead, at=clock.t)
    fake.names[910000] = "Late Cog"
    assert run(discord_auctions.name_items(bot, reg)) == 1 and len(fake.asked) == 30
    assert prices.names(reg)[910000] == "Late Cog"
    gone = json.loads((items_file().parent / "items_gone.json").read_text(encoding="utf-8"))
    assert "910000" not in gone[reg.profile.name] and len(gone[reg.profile.name]) == 29


def test_a_damaged_gone_file_is_only_a_slower_start(reg, clock, monkeypatch):
    priced(reg, {910001: Price(low=100, qty=9)})
    items_file().parent.mkdir(parents=True, exist_ok=True)
    (items_file().parent / "items_gone.json").write_text("{not json", encoding="utf-8")
    assert prices.unnamed(reg, {910001: Price(low=100, qty=9)}, 10) == [910001]


def test_movers_over_a_young_history_say_how_long(reg, clock):
    clock.t = NOW
    def table(i):
        return {PLAGUEBLOOM: Price(low=900 if i >= 2 else 1500, qty=40)}
    priced(reg, table(3), at=NOW)
    _read_hourly(reg, NOW - timedelta(hours=2, minutes=40), 2, table)   # reads at −2:40, −1:40, −0:40
    prices._MOVERS.clear()
    m = prices.movers(reg, "24")
    assert m["ready"] is True and m["words"] == "Over the last 2 hours 40 minutes, all the bot has kept so far."
    assert [(r["id"], r["change_words"]) for r in m["dips"]] == [(PLAGUEBLOOM, "−40%")]
    assert m["rising_words"] == "Nothing has risen 10% or more in the last 2 hours 40 minutes."
    assert prices._duration_words(timedelta(hours=1)) == "1 hour" and prices._duration_words(timedelta(days=3, hours=4, minutes=9)) == "3 days 4 hours"
    assert prices._duration_words(timedelta(minutes=61)) == "1 hour 1 minute"


def test_movers_leave_out_cheap_items_and_thin_listings(reg, clock):
    """The owner, 2026-11-14 (after the first live look): an item under one silver — usually or now — is no mover
    (a few copper tripling topped the list), and neither is one with fewer than 20 listed (one seller's wishful price)."""
    clock.t = NOW
    cheap, fell_under, thin, real = 930001, 930002, 930003, 930004

    def table(i):
        late = i >= 5
        return {cheap: Price(low=43 if late else 3, qty=400),            # 3c → 43c: under a silver throughout
                fell_under: Price(low=21 if late else 169, qty=4000),    # 1s 69c → 21c: under a silver now
                thin: Price(low=50583 if late else 580, qty=19),         # 19 listed: one short
                real: Price(low=14999 if late else 30000, qty=20)}       # 3g → 1g 49s 99c, exactly 20 listed

    priced(reg, table(6), at=NOW)
    prices.remember(reg, {cheap: "Stale Wedge", fell_under: "River Eel", thin: "Odd Crate", real: "Rage Draught"}, set())
    _read_hourly(reg, NOW - timedelta(hours=6), 6, table)
    prices._MOVERS.clear()
    m = prices.movers(reg, "6")
    assert [r["name"] for r in m["dips"]] == ["Rage Draught"] and m["rising"] == []
    assert (prices.MOVE_MIN_PRICE, discord_auctions and __import__("oibot_gm.price_history", fromlist=["x"]).MOVE_MIN_QTY) == (100, 20)
    assert m["floor_words"] == "at least 20 listed, from 1s"


# ---- movers, browsed (2026-11-15): groups by Blizzard's item class, the move in gold, the card's choices


def test_movers_carry_their_group_the_gold_difference_and_the_cards_choices(reg, clock):
    clock.t = NOW
    crate, robe, odd = 940001, 940002, 940003

    def table(i):
        late = i >= 5
        return {PLAGUEBLOOM: Price(low=900 if late else 1500, qty=40),      # a reagent, class not read yet
                BAR: Price(low=600000 if late else 400000, qty=30),         # class read: Trade Goods
                crate: Price(low=20000 if late else 40000, qty=25),         # Consumable
                robe: Price(low=250000 if late else 450000, qty=21),        # Armor
                odd: Price(low=300 if late else 150, qty=50)}               # named, never asked, no recipe uses it

    priced(reg, table(6), at=NOW)
    prices.remember(reg, {crate: "Sealed Crate", robe: "Robe of Trials", odd: "Odd Bauble"}, set(),
                    {BAR: "Trade Goods", crate: "Consumable", robe: "Armor"})
    _read_hourly(reg, NOW - timedelta(hours=6), 6, table)
    prices._MOVERS.clear()
    m = prices.movers(reg, "6")
    assert [(g["id"], g["name"]) for g in m["groups"]] == [("all", "All"), ("materials", "Materials"), ("consumables", "Consumables"),
                                                         ("gear", "Gear"), ("recipes", "Recipes"), ("quest", "Quest"), ("other", "Other")]
    assert m["group"] == "materials", "the first of the profile's groups is shown first"
    assert [s["id"] for s in m["sorts"]] == ["pct", "gold"] and [s["label"] for s in m["steps"]] == ["10%", "25%", "50%", "100%"]
    assert m["none_words"] == prices.MOVERS_NONE
    by = {r["id"]: r for r in m["dips"] + m["rising"]}
    assert {i: by[i]["group"] for i in by} == {PLAGUEBLOOM: "materials", BAR: "materials", crate: "consumables", robe: "gear", odd: "other"}
    assert (by[robe]["pct"], by[robe]["diff"], by[robe]["diff_words"]) == (-44, -200000, "−20g")
    assert (by[BAR]["pct"], by[BAR]["diff_words"]) == (50, "+20g") and by[odd]["diff_words"] == "+1s 50c"
    assert [r["id"] for r in m["dips"]] == [crate, robe, PLAGUEBLOOM], "by percent; the card re-orders by gold itself"
    # a class read later regroups the item: the answer is rebuilt
    prices.remember(reg, {}, set(), {odd: "Quest", PLAGUEBLOOM: ""})
    m = prices.movers(reg, "6")
    by = {r["id"]: r for r in m["dips"] + m["rising"]}
    assert by[odd]["group"] == "quest" and by[PLAGUEBLOOM]["group"] == "materials", "asked and none given: still a reagent"


def test_the_hourly_naming_reads_the_class_of_items_already_named(reg, clock, monkeypatch):
    listed = {PLAGUEBLOOM: Price(low=900, qty=40), 950001: Price(low=100, qty=5), 950002: Price(low=100, qty=90)}
    priced(reg, listed)
    prices.remember(reg, {950002: "Known Thing"}, set())
    asked = []

    def facts(i):
        asked.append(i)
        return {PLAGUEBLOOM: ("Plaguebloom", "Trade Goods"), 950001: ("New Thing", "Armor"), 950002: ("Known Thing", None)}[i]

    monkeypatch.setattr(discord_auctions, "_client", lambda r: SimpleNamespace(item_facts=facts))
    assert prices.unkinded(reg, listed, 10) == [950002, PLAGUEBLOOM], "named, never asked, most listed first"
    assert run(discord_auctions.name_items(SimpleNamespace(ops=FakeOps()), reg)) == 1
    assert asked == [950001, 950002, PLAGUEBLOOM], "the unnamed first, then the classes of the named"
    assert prices.kinds(reg) == {PLAGUEBLOOM: "Trade Goods", 950001: "Armor", 950002: ""}
    asked.clear()
    assert run(discord_auctions.name_items(SimpleNamespace(ops=FakeOps()), reg)) == 0 and asked == [], "none is asked twice"
    prices.reset_names()
    assert prices.kinds(reg)[950001] == "Armor", "kept across a restart"


# ---- bargains (2026-11-15): materials far cheaper here than most, against a reference economy's prices


def _reference(reg, rows, *, at=None):
    """Write the version's reference file as the daily read would: rows of (item id, market value, sold per day)."""
    import os

    dest = discord_auctions.reference_path(reg)
    dest.parent.mkdir(parents=True, exist_ok=True)
    filler = [(960000 + i, 5000, 9.0) for i in range(120)]  # the file must look like the real table (≥ 100 rows)
    dest.write_text("itemId,name,marketValue,historical,avgSalePrice,saleRate,soldPerDay,updatedAt\n" + "".join(
        f"{i},x,{v},0,0,0,{s},2026-11-13T08:38:52Z\n" for i, v, s in [*rows, *filler]), encoding="utf-8")
    if at is not None:
        os.utime(dest, (at.timestamp(), at.timestamp()))
    return dest


def test_bargains_rank_materials_against_the_typical_ratio(reg, clock):
    from oibot_gm import price_reference

    clock.t = NOW
    assert reg.profile.auctions["reference"]["name"] == "Classic"
    mats = [940100 + i for i in range(24)]  # 24 materials at a tenth of their reference price: the typical ratio
    cheap, thin, rare, gear = 940201, 940202, 940203, 940204
    table = {i: Price(low=100, qty=50) for i in mats}
    table.update({cheap: Price(low=20, qty=300),      # 20c against 10s: fifty times cheaper, five times under most
                  thin: Price(low=20, qty=19),         # one short of twenty listed here
                  rare: Price(low=20, qty=300),        # sells less than once a day there
                  gear: Price(low=20, qty=300),        # not a material
                  PLAGUEBLOOM: Price(low=40, qty=80)})  # a reagent whose class was never read: 2.5× under most
    priced(reg, table, at=NOW)
    prices.remember(reg, {**{i: f"Ore {i}" for i in mats}, cheap: "Deep Eel", thin: "Thin Reed", rare: "Rare Moss", gear: "Old Helm"}, set(),
                    {**{i: "Trade Goods" for i in mats}, cheap: "Trade Goods", thin: "Trade Goods", rare: "Trade Goods", gear: "Armor"})
    assert prices.bargains(reg)["words"] == "The bot hasn't read Classic prices yet. It reads them once a day."
    _reference(reg, [*[(i, 1000, 5.0) for i in mats], (cheap, 1000, 22.0), (thin, 1000, 5.0), (rare, 1000, 0.4), (gear, 1000, 5.0),
                     (PLAGUEBLOOM, 1000, 3.0)], at=NOW - timedelta(hours=2))
    b = prices.bargains(reg)
    assert b["ready"] is True and b["words"] == ""
    assert [(r["id"], r["ref_words"], r["now_words"], r["gap_words"], r["qty"]) for r in b["rows"]] == [
        (cheap, "10s", "20c", "5.0× cheaper than most", 300), (PLAGUEBLOOM, "10s", "40c", "2.5× cheaper than most", 80)]
    assert b["rows"][1]["uses_words"].startswith("Used in ")
    assert b["typical_words"] == "Most of the 26 materials compared cost about 10% of their Classic price here."
    assert b["source_words"] == f"Classic prices are TradeSkillMaster's, read {reg.local12(NOW - timedelta(hours=2))}."
    assert "not advice" in b["hint_words"] and b["page"] == prices.MOVERS_TOP and b["none_words"] == prices.BARGAINS_NONE
    assert prices._times_words(17.4) == "17×" and prices._times_words(2.0) == "2.0×"
    # a copy too old is not compared; hidden prices say nothing; tbc has no reference
    clock.t = NOW + timedelta(days=8)
    priced(reg, table, at=clock.t)
    prices._BARGAINS.clear()
    b = prices.bargains(reg)
    assert b["ready"] is False and b["words"] == f"The bot's Classic prices are too old to compare. It last read them {reg.local12(NOW - timedelta(hours=2))}."
    assert price_reference.parse("itemId,marketValue,soldPerDay\n" + "".join(f"{i},50,1\n" for i in range(1, 201)))[7] == (50, 1.0)
    with pytest.raises(price_reference.ReferenceFailed):
        price_reference.parse("id,price\n1,2\n")


def test_too_few_materials_is_not_a_comparison(reg, clock):
    clock.t = NOW
    priced(reg, {PLAGUEBLOOM: Price(low=40, qty=80)}, at=NOW)
    _reference(reg, [(PLAGUEBLOOM, 1000, 3.0)], at=NOW)
    b = prices.bargains(reg)
    assert b["ready"] is False and b["words"] == "Too few materials are listed here to compare with Classic yet."


def test_the_reference_file_is_read_once_a_day_and_a_failure_keeps_the_copy(reg, clock, monkeypatch):
    from oibot_gm import price_reference

    clock.t = NOW
    asked = []
    good = "itemId,marketValue,soldPerDay\n" + "".join(f"{i},50,1\n" for i in range(1, 201))

    def fetch(url):
        asked.append(url)
        if len(asked) == 2:
            raise OSError("down")
        return good

    monkeypatch.setattr(price_reference, "fetch_text", fetch)
    dest = discord_auctions.reference_path(reg)

    async def tick():
        discord_auctions._reference_daily(reg)
        for t in list(discord_auctions._RUNNING):
            await t

    run(tick())
    assert asked == ["https://public-data.tradeskillmaster.com/classic/us/region/items.csv"] and len(price_reference.load(dest).values) == 200
    run(tick())
    assert len(asked) == 1, "not again within the hour"
    discord_auctions.reset_state()  # a restart: the copy is young, nothing is read
    run(tick())
    assert len(asked) == 1
    import os
    old = (NOW - timedelta(hours=30)).timestamp()
    os.utime(dest, (old, old))
    discord_auctions.reset_state()
    run(tick())
    assert len(asked) == 2 and len(price_reference.load(dest).values) == 200, "a failed read keeps the last copy"
    run(tick())
    assert len(asked) == 2, "tried again only after an hour"
    clock.t = NOW + timedelta(hours=1, minutes=1)
    run(tick())
    assert len(asked) == 3


# ---- prep (2026-11-15): levelling-zone materials that end up in high-level consumables; listings below a vendor's price

EEL, EEL_OIL, TITANS, VIAL_C, GROMSBLOOD = 13422, 13423, 13510, 8925, 8846


def test_the_profile_carries_the_recipe_items_facts_and_the_vendor_list_names_real_reagents(reg):
    facts = reg.profile.item_facts
    assert facts[EEL][:3] == (45, 0, 10) and facts[EEL][3] == "Trade Goods" and facts[TITANS][:2] == (60, 50) and facts[TITANS][3] == "Consumable"
    made_or_used = {}
    for r in reg.profile.recipes.values():
        for x in r.reagents:
            made_or_used[int(x["id"])] = x["name"]
    assert len(facts) >= 0.95 * len({*made_or_used, *(int(r.makes["id"]) for r in reg.profile.recipes.values() if r.makes)})
    sold = reg.profile.auctions["prep"]["vendor_sold"]
    assert {int(i): n for i, n in sold.items()} == {int(i): made_or_used[int(i)] for i in sold}, "every id is that reagent in the recipe list"
    assert prices.item_fact(reg, EEL) == (45, 0, 10) and prices.item_fact(reg, 999999001) is None


def test_prep_lists_levelling_materials_that_reach_a_high_level_consumable(reg, clock):
    clock.t = NOW
    odd = 970001
    priced(reg, {EEL: Price(low=199, qty=600),          # level 45 → Stonescale Oil → flasks and potions
                 VIAL_C: Price(low=399, qty=200),        # a vendor sells it
                 GROMSBLOOD: Price(low=900, qty=300),    # level 50: not a levelling-zone material
                 EEL_OIL: Price(low=200, qty=19),        # level 50 too, and one short of twenty listed
                 PLAGUEBLOOM: Price(low=200, qty=50),    # under what a vendor pays (2s 50c)
                 odd: Price(low=40, qty=5)}, at=NOW)     # named, facts read by the hourly naming: a vendor pays 1s
    prices.remember(reg, {odd: "Odd Bauble"}, set(), {odd: "Miscellaneous"}, {odd: (12, 0, 100)})
    p = prices.prep(reg)
    assert p["ready"] is True and "level-50 consumables" in p["hint_words"] and "not advice" in p["hint_words"]
    (row,) = p["rows"]
    assert (row["id"], row["name"], row["now_words"], row["qty"], row["vendor_words"]) == (EEL, "Stonescale Eel", "1s 99c", 600, "A vendor pays 10c.")
    assert row["ends"] >= 2 and row["uses_words"].startswith(f"Goes into {row['ends']} consumables: ") and row["uses_words"].endswith(" more.")
    assert row["gap"] is None and row["gap_words"] == "", "no reference prices read: no gap"
    assert [(r["id"], r["now_words"], r["vendor_words"], r["profit_words"]) for r in p["below_rows"]] == [
        (odd, "40c", "1s", "+60c each"), (PLAGUEBLOOM, "2s", "2s 50c", "+50c each")]
    assert prices._goes_into_words(["A"]) == "Goes into 1 consumable: A." and prices._goes_into_words(["A", "B", "C"]) == "Goes into 3 consumables: A, B and 1 more."
    assert prices.prep(reg) is p, "answered once per price table"


def test_prep_is_empty_handed_while_prices_are_hidden_and_absent_without_the_profile_block(reg, clock):
    clock.t = NOW
    p = prices.prep(reg)
    assert p["ready"] is False and p["rows"] == [] and p["hint_words"] != ""
    assert prices.prep(SimpleNamespace(profile=TBC))["hint_words"] == "", "no tab for a version without Prep"


def test_the_item_page_gives_levels_and_the_vendor_price():
    def fetch(url, headers):
        return Reply(200, {}, json.dumps({"id": 7, "name": "Deep Eel", "item_class": {"name": "Trade Goods"}, "level": 45,
                                          "required_level": 0, "sell_price": 10}).encode())

    arm = Armory("us", "profile-forever-us", "static-forever-us", fetch=fetch, limiter=battlenet.Limiter(1000))
    f = auctions.Client(arm, "dynamic-forever-us").item_facts(7)
    assert f == ("Deep Eel", "Trade Goods", 45, 0, 10) and (f.level, f.sell) == (45, 10)


# ---- Climbing / Sliding (2026-11-15): a price that went one way step after step over the window


def test_movers_name_what_climbed_or_slid_step_after_step(reg, clock):
    clock.t = NOW
    start = NOW - timedelta(hours=6)

    def table(i):
        return {PLAGUEBLOOM: Price(low=1000 + 100 * i, qty=40),                       # up every hour
                BAR: Price(low=600000 - 20000 * i, qty=30),                           # down every hour
                VIAL: Price(low=[600, 700, 650, 800, 900, 1000, 1100][i], qty=200)}   # up, but with a step back

    priced(reg, table(6), at=NOW)
    _read_hourly(reg, start, 6, table)
    m = prices.movers(reg, "6")
    (up,) = m["climbing"]
    assert (up["id"], up["usual_words"], up["now_words"], up["change_words"]) == (PLAGUEBLOOM, "10s", "16s", "+60%")
    (down,) = m["sliding"]
    assert (down["id"], down["usual_words"], down["now_words"], down["change_words"]) == (BAR, "60g", "48g", "−20%")
    assert set(up) == set(m["rising"][0] if m["rising"] else up), "the same row as Movers'"
    assert m["trend_words"] == ("Its price went one way every hour over the last 6 hours, and one step may stand still. "
                                "The figures are the price then and the price now.")
    assert m["climbing_words"] == m["sliding_words"] == ""


def test_a_steady_move_allows_one_still_step_and_needs_ten_percent(reg, clock):
    clock.t = NOW
    start = NOW - timedelta(hours=6)

    def table(i):
        return {PLAGUEBLOOM: Price(low=[1000, 1100, 1100, 1200, 1300, 1400, 1500][i], qty=40),   # one hour stood still
                BAR: Price(low=[400000, 410000, 410000, 410000, 420000, 430000, 440000][i], qty=30),  # two did
                VIAL: Price(low=1000 + 10 * i, qty=200)}                                       # every hour, but 6% in all

    priced(reg, table(6), at=NOW)
    _read_hourly(reg, start, 6, table)
    m = prices.movers(reg, "6")
    assert [r["id"] for r in m["climbing"]] == [PLAGUEBLOOM] and m["sliding"] == []
    assert m["sliding_words"] == "Nothing has slid every hour over the last 6 hours."


def test_a_steady_move_over_a_young_history_says_how_long(reg, clock):
    clock.t = NOW
    table = lambda i: {PLAGUEBLOOM: Price(low=1000 + 100 * i, qty=40)}  # noqa: E731
    priced(reg, table(2), at=NOW)
    _read_hourly(reg, NOW - timedelta(hours=2), 2, table)
    m = prices.movers(reg, "6")
    assert m["ready"] is True and m["climbing"] == [] and m["trend_words"] == ""
    assert m["climbing_words"] == m["sliding_words"] == "The bot needs 3 hours of prices to see a steady move here."
    clock.t = NOW + timedelta(hours=2)
    priced(reg, table(4), at=clock.t)
    _read_hourly(reg, NOW + timedelta(hours=1), 1, lambda i: table(3 + i))
    m = prices.movers(reg, "6", now=clock.t)
    assert [r["id"] for r in m["climbing"]] == [PLAGUEBLOOM]
    assert m["trend_words"].startswith("Its price went one way every hour over the last 4 hours,")


def test_three_hours_is_a_window_and_its_steady_move_allows_no_still_step(reg, clock):
    clock.t = NOW
    start = NOW - timedelta(hours=3)

    def table(i):
        return {PLAGUEBLOOM: Price(low=1000 + 100 * i, qty=40),               # up every hour
                BAR: Price(low=[400000, 400000, 450000, 500000][i], qty=30),  # one of three hours stood still
                VIAL: Price(low=[1000, 1000, 1000, 600][i], qty=200)}         # dipped against its usual price

    priced(reg, table(3), at=NOW)
    _read_hourly(reg, start, 3, table)
    m = prices.movers(reg, "3")
    assert m["window"] == "3" and m["ready"] is True and m["words"] == ""
    assert [r["id"] for r in m["dips"]] == [VIAL]
    assert [r["id"] for r in m["climbing"]] == [PLAGUEBLOOM]
    assert m["trend_words"] == ("Its price went one way every hour over the last 3 hours. "
                                "The figures are the price then and the price now.")
    assert prices.spark(reg, PLAGUEBLOOM, window="3")["change_words"] == "+30%"


# ---- writs (2026-12-09): each Craftsman's Writ, its price, the asked-for item's price and both together

SPURS = 7969  # Mithril Spurs, named by the recipe list


def test_writs_pair_each_writ_with_its_item_by_name_cheapest_total_first(reg, clock):
    clock.t = NOW
    w_spurs, w_dummy, w_lost, w_bare, dummy = 980001, 980002, 980003, 980004, 16023  # the dummy: writs.yaml's item id
    prices.remember(reg, {w_spurs: "Craftsman's Writ: Mithril Spurs", w_dummy: "Craftsman’s Writ - Masterwork Target Dummy",
                          w_lost: "Craftsman's Writ: Something Nobody Named", w_bare: "Craftsman's Writ: Mithril Spurs",
                          dummy: "Masterwork Target Dummy"}, set())
    priced(reg, {w_spurs: Price(low=39998, qty=47), w_dummy: Price(low=1998, qty=186), w_lost: Price(low=500, qty=3),
                 SPURS: Price(low=25000, qty=4), dummy: Price(low=30000, qty=2)}, at=NOW)
    d = prices.writs(reg)
    assert d["ready"] is True
    ours = {w_spurs, w_dummy, w_lost, w_bare}
    got = [(r["id"], r["name"], r["item_id"], r["writ_words"], r["item_words"], r["total"], r["total_words"]) for r in d["rows"] if r["id"] in ours]
    assert got == [
        (w_dummy, "Masterwork Target Dummy", dummy, "19s 98c", "3g", 31998, "3g 19s 98c"),
        (w_spurs, "Mithril Spurs", SPURS, "3g 99s 98c", "2g 50s", 64998, "6g 49s 98c"),
        (w_bare, "Mithril Spurs", SPURS, "", "2g 50s", None, ""),
        (w_lost, "Something Nobody Named", None, "5s", "", None, ""),
    ], "no total without both prices; those after, by name"
    spurs = next(r for r in d["rows"] if r["id"] == w_spurs)
    assert spurs["writ_qty"] == 47 and spurs["item_qty"] == 4
    assert spurs["quest"] == 94328 and spurs["check"] == prices.writ_check("Mithril Spurs", 94328)
    assert (spurs["tier"], spurs["tier_rank"]) == ("Artisan", 2) and d["tiers"] == ["Journeyman", "Expert", "Artisan"]
    assert spurs["verified"] is False and d["verified_words"] == prices.WRIT_VERIFIED
    boots = next(r for r in d["rows"] if r["name"] == "Frostsaber Boots")
    assert (boots["zone"], boots["place"], boots["verified"]) == ("Winterspring", "Everlook", True)
    assert next(r for r in d["rows"] if r["id"] == w_lost)["tier"] == "" and d["no_tier_words"] == prices.WRIT_NO_TIER
    assert spurs["check"] == '/run print("Writ for Mithril Spurs: "..(C_QuestLog.IsQuestFlaggedCompleted(94328) and "done" or "not done"))'
    others = [r for r in d["rows"] if r["id"] not in ours]
    assert len(others) == 150 - 2 and {r["id"] for r in others} >= {264081}, "every writ on record shows, listed or not; one already named isn't doubled"
    assert all(r["writ_words"] == "" and r["total"] is None for r in others) and d["check_words"].startswith("Copy a line")
    places = {r["id"]: (r["zone"], r["customer"], r["at"]) for r in d["rows"]}
    assert places[w_spurs] == ("Deadwind Pass", "Calliard", "48.4, 68.7") and places[w_lost] == ("", "", ""), "writs.yaml's place, case-folded; none on record = blanks"
    assert d["places"] is True and d["places_words"].startswith("Unverified: copied by hand from the ") and d["places_url"].startswith("https://")
    assert prices.writs(reg) is d, "answered once per price table"


def test_a_writs_expected_profit_is_its_levels_average_pouch_less_writ_and_item(reg, clock):
    clock.t = NOW
    f = {k: reg.profile.writs[k] for k in ("mithril spurs", "crafted solid shot", "elixir of wisdom", "tuxedo jacket")}
    spurs, shot, wisdom, tux = f.values()
    prices.remember(reg, {spurs.item_id: "Mithril Spurs"}, set())
    priced(reg, {spurs.writ_id: Price(low=2764, qty=25), spurs.item_id: Price(low=483, qty=9), shot.writ_id: Price(low=99, qty=73),
                 shot.item_id: Price(low=5, qty=39010), wisdom.writ_id: Price(low=7622, qty=22), wisdom.item_id: Price(low=100, qty=9),
                 tux.item_id: Price(low=19999, qty=18)}, at=NOW)
    d = prices.writs(reg)
    r = {x["id"]: x for x in d["rows"]}
    assert (r[spurs.writ_id]["profit"], r[spurs.writ_id]["profit_words"]) == (44175 - 3247, "4g 9s 28c")
    s = r[shot.writ_id]
    assert (s["need"], s["item_low"], s["item_words"], s["total"], s["profit"]) == (200, 1000, "10s", 1099, 6720 - 1099), "200 of them, not one"
    assert r[wisdom.writ_id]["profit_words"] == "\u221210s 2c", "it costs more than the pouch pays"
    assert (r[tux.writ_id]["profit"], r[tux.writ_id]["profit_words"]) == (None, ""), "no writ listed, no profit"
    assert "67s 20c at Journeyman, 1g 95s 90c at Expert and 4g 41s 75c at Artisan" in d["pays_words"] and "Unverified" in d["pays_words"]
    assert prices.writs(SimpleNamespace(profile=TBC, key="tbc"))["pays_words"] == "", "no column for a version without writs.yaml"


def test_writs_are_empty_handed_while_prices_are_hidden_and_say_so_when_none_are_known(reg, clock):
    clock.t = NOW
    d = prices.writs(reg)
    assert d["ready"] is False and d["rows"] == []
    priced(reg, {SPURS: Price(low=25000, qty=4)}, at=NOW)
    d = prices.writs(reg)
    assert d["ready"] is True and len(d["rows"]) == 150 and d["none_words"] == prices.WRITS_NONE, "writs.yaml's writs, none listed"
    assert prices.writs(SimpleNamespace(profile=TBC, key="tbc-none"))["rows"] == []


def test_the_writ_turn_in_places_are_whole_and_only_where_the_version_has_them():
    from oibot_gm.profiles import load_writs
    places, src = load_writs(Path(__file__).resolve().parents[1] / "profiles" / "forever" / "writs.yaml")
    assert len(places) == 150 and all(p.zone and p.customer and re.fullmatch(r"\d+\.\d, \d+\.\d", p.at) for p in places.values()) and all(p.quest and p.writ_id and p.item_id for p in places.values())
    assert len({p.quest for p in places.values()}) == 150 and len({p.writ_id for p in places.values()}) == 150
    assert all(s["url"].startswith("https://") and s["read"] for s in src.values())
    assert {p.pays for p in places.values()} == {6720, 19590, 44175} and {k for k, p in places.items() if p.qty != 1} == {"crafted solid shot"}
    where = {}
    for p in places.values():
        assert where.setdefault(p.customer, (p.zone, p.at)) == (p.zone, p.at), f"{p.customer} stands in one place"
    p = places["practice lock"]
    assert (p.item, p.zone, p.customer, p.quest, p.writ_id, p.item_id) == ("Practice Lock", "Hillsbrad Foothills", "Gorgrash", 94233, 264033, 6712)
    from collections import Counter
    assert Counter(p.tier for p in places.values()) == {"Journeyman": 45, "Expert": 60, "Artisan": 45}, "the guide's counts per level"
    ok = {k: (p.zone, p.place) for k, p in places.items() if p.verified}
    assert ok["frostsaber boots"] == ("Winterspring", "Everlook") and ok["wizardweave turban"] == ("Azshara", "") and len(ok) >= 9, "confirmed in game"
    assert places["practice lock"].tier == "Journeyman" and places["mana potion"].tier == "Expert" and places["soul pouch"].tier == "Artisan"
    d = prices.writs(SimpleNamespace(profile=TBC, key="tbc"))
    assert d["places"] is False and d["places_words"] == "" and d["check_words"] == "" and d["tiers"] == [], "no column for a version without writs.yaml"
