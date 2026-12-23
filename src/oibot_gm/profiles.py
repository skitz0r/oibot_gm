"""GameProfile: everything version-specific, loaded from YAML. No game logic
lives in code that knows about TBC or Forever by name."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import yaml

from .models import SpecInfo


@dataclass
class Family:
    """A stacking family: buffs in the same family don't stack on a target — the strongest present one counts.
    The family also says who benefits (value keys: all | physical | spell | mana | melee | ranged | healer | tank | spec:<Name>)."""

    id: str
    name: str
    value: dict[str, float] = field(default_factory=dict)
    status: str = "assumed"
    note: str = ""

    def benefit(self, spec: SpecInfo) -> float:
        return _benefit(self.value, spec)


def _benefit(value: dict[str, float], spec: SpecInfo) -> float:
    """Highest matching value key; spec override wins even if lower."""
    override = value.get(f"spec:{spec.spec}")
    if override is not None:
        return float(override)
    best = 0.0
    for key, v in value.items():
        if key.startswith("spec:"):
            continue
        hit = (
            key == "all"
            or key == spec.role
            or (key == "physical" and spec.dmg == "physical")
            or (key == "spell" and spec.dmg == "spell")
            or (key == "mana" and spec.mana)
        )
        if hit:
            best = max(best, float(v))
    return best


@dataclass
class Buff:
    id: str
    name: str
    providers: list[str]  # "Class:Spec" or "Class:*"
    scope: str
    kind: str
    stacking: str
    value: dict[str, float] = field(default_factory=dict)  # own beneficiary map; empty = use the family's
    family: str | None = None  # stacking family id (defaults to the buff's own id: a family of one)
    strength: float = 1.0  # multiplier on the family's benefit (ranks, weaker variants)
    _family: "Family | None" = None  # resolved by the profile
    note: str = ""
    icon: dict[str, str] = field(default_factory=dict)  # {abbr, colour} for badges/emojis
    slot: str | None = None  # buffs sharing a slot are mutually exclusive per provider (totem elements)
    status: str = "assumed"  # confirmed | reported | assumed — how sure we are this is how the game version behaves
    choices: list[str] = field(default_factory=list)  # raid scope: each provider fills one of these, in priority order (blessings)
    wanted: int | None = None  # raid scope: providers for full coverage (default: 1, or len(choices))

    @property
    def max_benefit(self) -> float:
        vals = self.value or (self._family.value if self._family else {})
        return max([float(v) * float(self.strength) for v in vals.values()] or [0.0])

    @property
    def short(self) -> str:
        return self.name.split(" (")[0]

    @property
    def abbr(self) -> str:
        return self.icon.get("abbr") or "".join(w[0] for w in self.short.split() if w[0].isalpha())[:4]

    @property
    def colour(self) -> str:
        return self.icon.get("colour", "#98A3B5")

    @property
    def art(self) -> str | None:
        return self.icon.get("art")

    def provided_by(self, spec: SpecInfo) -> bool:
        return provides(self.providers, spec)

    @property
    def family_id(self) -> str:
        return self.family or self.id

    def benefit(self, spec: SpecInfo) -> float:
        """The buff's own beneficiary map when it has one, else the family's map × the buff's strength."""
        if self.value:
            return _benefit(self.value, spec) * float(self.strength)
        if self._family is not None:
            return self._family.benefit(spec) * float(self.strength)
        return 0.0


@dataclass
class Item:
    id: int
    name: str
    slot: str
    type: str
    boss: str
    tiers: dict[str, str]
    usable: list[str] = field(default_factory=list)
    token_group: str | None = None
    note: str = ""

    def usable_by(self, spec: SpecInfo) -> bool:
        if not self.usable:  # derive from tiers when not listed
            return self.tier_for(spec) is not None
        return any(u == spec.key or u == f"{spec.cls}:*" or u == f"role:{spec.role}" for u in self.usable)

    def tier_for(self, spec: SpecInfo) -> str | None:
        """Most specific tier key wins: Class:Spec, then Class:*, then role:<role>."""
        for key in (spec.key, f"{spec.cls}:*", f"role:{spec.role}"):
            if key in self.tiers:
                return self.tiers[key]
        return None


@dataclass
class SpecializationDef:
    """One specialization of a profession (professions.yaml `specializations`): `recipes` = the game's recipe ids only
    its holders can learn. The armory reports no specialization: knowing any of these recipes is how one is read."""
    id: str
    name: str
    recipes: frozenset = frozenset()


@dataclass(frozen=True)
class ProfessionDef:
    """One profession of a game version (professions.yaml): crafting | gathering | secondary, its CDN icon name, and
    whether it has recipes (`recipes: false` for a secondary that makes nothing, like Fishing)."""
    id: str
    name: str
    group: str
    icon: str = ""
    recipes: bool = True
    blizzard_id: int | None = None  # the game's profession id (the recipe list's importer and the armory map by it)
    specializations: tuple = ()  # (SpecializationDef, …) general first; none for most professions and for a version without the data

    def specialization(self, recipe_ids) -> "SpecializationDef | None":
        """The specialization a set of known recipe ids shows: the LAST one (the most specific) with a recipe among
        them; None when none is known — which says nothing either way (no exclusive recipe learned yet)."""
        ids = {i for i in recipe_ids if i is not None}
        return next((s for s in reversed(self.specializations) if s.recipes & ids), None)

    @property
    def makes(self) -> bool:
        """THE rule for 'holds recipes': a gathering profession never does; a profession marked recipes: false doesn't."""
        return self.recipes and self.group != "gathering"


@dataclass(frozen=True)
class RecipeDef:
    """One recipe of the game's list (recipes.yaml, armory link §4.1): Blizzard's id, its profession (the profile's id),
    the game's category ("Leather Boots"), what it makes (None for an enchant), its reagents and what it does."""
    id: int
    name: str
    profession: str
    category: str
    makes: dict | None  # {id, name, quantity} (the least made) + quantity_max only when the game makes a varying count
    reagents: list[dict]  # [{id, name, quantity}]
    key: str  # norm_recipe(name)
    effect: str = ""  # Blizzard's description on one line ("… grant +10 Strength."); "" when it sends none


_RECIPE_CACHE: dict[tuple[str, int], dict[int, RecipeDef]] = {}


def load_recipes(path: Path) -> dict[int, RecipeDef]:
    """recipes.yaml → {id: RecipeDef}; {} when the profile has no list. Parsed once per file version (it is large and
    every profile load reads it)."""
    if not path.exists():
        return {}
    stamp = (str(path), path.stat().st_mtime_ns)
    if stamp not in _RECIPE_CACHE:
        loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
        doc = yaml.load(path.read_text(), Loader=loader) or {}  # noqa: S506 — a safe loader
        _RECIPE_CACHE[stamp] = {int(r["id"]): RecipeDef(
            id=int(r["id"]), name=str(r["name"]), profession=str(r["profession"]), category=str(r.get("category") or ""),
            makes=dict(r["makes"]) if r.get("makes") else None, reagents=[dict(x) for x in (r.get("reagents") or [])],
            key=norm_recipe(str(r["name"])), effect=str(r.get("effect") or "")) for r in (doc.get("recipes") or [])}
    return _RECIPE_CACHE[stamp]


_ITEM_FACTS_CACHE: dict[tuple, dict] = {}
_ITEM_USE_CACHE: dict[tuple, dict] = {}


@dataclass(frozen=True)
class ItemUse:
    """What using an item a recipe makes does and needs (item_facts.yaml `use`, `needs`): Blizzard's "Use:" / "Equip:"
    text on one line ('' = none), and the profession (the profile's id, '' = none) and skill using it needs."""
    text: str = ""
    profession: str = ""
    skill: int = 0


def load_item_use(path: Path) -> dict[int, ItemUse]:
    """item_facts.yaml → {item id: ItemUse} for the items that carry `use` or `needs`; {} when the profile has none.
    Parsed once per file version."""
    if not path.exists():
        return {}
    stamp = (str(path), path.stat().st_mtime_ns)
    if stamp not in _ITEM_USE_CACHE:
        loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
        doc = yaml.load(path.read_text(), Loader=loader) or {}  # noqa: S506 — a safe loader
        out = {}
        for r in doc.get("items") or []:
            needs = r.get("needs") if isinstance(r.get("needs"), dict) else {}
            if r.get("use") or needs:
                out[int(r["id"])] = ItemUse(str(r.get("use") or ""), str(needs.get("profession") or ""), int(needs.get("skill") or 0))
        _ITEM_USE_CACHE[stamp] = out
    return _ITEM_USE_CACHE[stamp]


def load_hotfixes(path: Path) -> tuple[dict[int, list[dict]], dict[int, str]]:
    """hotfixes.yaml (hand-kept: what the game changed that Blizzard's data API doesn't serve yet) → ({recipe id: its
    reagents}, {item id: its "Use:" text}); ({}, {}) when the profile has none. Laid over recipes.yaml and item_facts.yaml
    by GameProfile.load, so every reader (Professions, Raid mats, Prep, the answers) sees the game as it plays.
    scripts/recipes_watch.py lists the entries Blizzard has caught up with, to be deleted."""
    if not path.exists():
        return {}, {}
    doc = yaml.safe_load(path.read_text()) or {}
    recipes = {int(r["id"]): [{"id": int(x["id"]), "name": str(x["name"]), "quantity": int(x["quantity"])} for x in r["reagents"]]
               for r in (doc.get("recipes") or []) if r.get("reagents")}
    uses = {int(r["id"]): str(r["use"]) for r in (doc.get("items") or []) if r.get("use")}
    return recipes, uses


def with_hotfixes(recipes: dict[int, RecipeDef], item_use: dict[int, ItemUse], path: Path) -> tuple[dict, dict]:
    """The imported recipes and item uses with hotfixes.yaml laid over them (new dicts: the load caches stay the import)."""
    fix_r, fix_u = load_hotfixes(path)
    if not fix_r and not fix_u:
        return recipes, item_use
    recipes = {**recipes, **{i: replace(recipes[i], reagents=rs) for i, rs in fix_r.items() if i in recipes}}
    item_use = {**item_use, **{i: replace(item_use.get(i, ItemUse()), text=t) for i, t in fix_u.items()}}
    return recipes, item_use


def load_item_facts(path: Path) -> dict[int, tuple[int, int, int, str]]:
    """item_facts.yaml (generated by scripts/import_item_facts.py) → {item id: (item level, level needed, vendor price
    in copper, Blizzard's item class)} for the recipe list's items; {} when the profile has none. Parsed once per file
    version."""
    if not path.exists():
        return {}
    stamp = (str(path), path.stat().st_mtime_ns)
    if stamp not in _ITEM_FACTS_CACHE:
        loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
        doc = yaml.load(path.read_text(), Loader=loader) or {}  # noqa: S506 — a safe loader
        _ITEM_FACTS_CACHE[stamp] = {int(r["id"]): (int(r.get("level") or 0), int(r.get("required") or 0), int(r.get("sell") or 0),
                                                   str(r.get("class") or "")) for r in (doc.get("items") or [])}
    return _ITEM_FACTS_CACHE[stamp]


@dataclass(frozen=True)
class WritPlace:
    """One Craftsman's Writ (writs.yaml, UNVERIFIED game data): where it is turned in — the zone ("" = no place on
    record), the customer ("" = none named), map coordinates ("" = none given) — and its ids: the quest it starts, the
    writ's item and the asked-for item's (0 = not on record)."""
    item: str = ""  # the asked-for item's name as writs.yaml spells it
    zone: str = ""
    customer: str = ""
    at: str = ""
    quest: int = 0
    writ_id: int = 0
    item_id: int = 0
    tier: str = ""  # the order's level: Journeyman | Expert | Artisan ("" = not on record)
    place: str = ""  # the spot inside the zone (Everlook), "" = none on record
    verified: bool = False  # the owner confirmed the turn-in place in game (the rest are a fan guide's)
    qty: int = 1  # how many of the item the order asks for
    pays: int = 0  # the average money its Coin Pouch holds, in copper (writs.yaml `pays`, by tier; 0 = not on record)


def load_writs(path: Path) -> tuple[dict[str, WritPlace], dict[str, dict[str, str]]]:
    """writs.yaml → ({the asked-for item's name, case-folded: WritPlace}, {"ids", "places", "pays": source} — each
    {name, url, read}); ({}, {}) when the profile has none."""
    if not path.exists():
        return {}, {}
    doc = yaml.safe_load(path.read_text()) or {}
    pays = doc.get("pays") or {}
    places = {str(r["item"]).casefold(): WritPlace(item=str(r["item"]), zone=str(r.get("zone") or ""), customer=str(r.get("customer") or ""),
                                                   at=str(r.get("at") or ""), quest=int(r.get("quest") or 0),
                                                   writ_id=int(r.get("writ_id") or 0), item_id=int(r.get("item_id") or 0),
                                                   tier=str(r.get("tier") or ""), place=str(r.get("place") or ""),
                                                   verified=bool(r.get("verified")), qty=int(r.get("qty") or 1),
                                                   pays=int(pays.get(str(r.get("tier") or "")) or 0))
              for r in (doc.get("writs") or [])}
    sources = {k: {kk: str(vv) for kk, vv in (doc.get(f"{k}_source") or {}).items()} for k in ("ids", "places", "pays")}
    return places, sources


@dataclass(frozen=True)
class RaidMatGroup:
    """One group of the Raid mats pane (raid_mats.yaml `groups`): its name, its materials [(item id, name)] in the
    file's order, and `bought` = consumables raiders buy rather than make (no "goes into" of their own)."""
    name: str
    items: tuple = ()
    bought: bool = False


@dataclass(frozen=True)
class RaidMats:
    """raid_mats.yaml (the owner, 2026-12-15): the raid consumables {item id: name} and the groups of what they are
    made from. Empty = the version has no Raid mats."""
    consumables: dict = field(default_factory=dict)
    groups: tuple = ()


def load_raid_mats(path: Path) -> RaidMats:
    """raid_mats.yaml → RaidMats; an empty one when the profile has none."""
    if not path.exists():
        return RaidMats()
    doc = yaml.safe_load(path.read_text()) or {}
    return RaidMats(consumables={int(c["id"]): str(c["name"]) for c in doc.get("consumables") or []},
                    groups=tuple(RaidMatGroup(name=str(g["name"]), bought=bool(g.get("bought")),
                                              items=tuple((int(i["id"]), str(i["name"])) for i in g.get("items") or []))
                                 for g in doc.get("groups") or []))


@dataclass(frozen=True)
class CrateFill:
    """One way to fill a crate (crates.yaml `fills`): a stack of `qty` of item `id`."""
    id: int
    name: str
    qty: int


@dataclass(frozen=True)
class Crate:
    """One Merchant's Favor crate (crates.yaml `crates`, the owner 2026-12-16, UNVERIFIED): the crate's item id, its level
    and kind, what turning it in pays (`favor` / `pays` copper, from its level's row; None = not on record) and its fills."""
    id: int
    tier: str
    kind: str
    favor: int | None = None
    pays: int | None = None
    fills: tuple = ()


def load_crates(path: Path) -> tuple[tuple, dict, tuple]:
    """crates.yaml → (crates in the file's order, the source {name, url, read}, the levels lowest first); empty when the
    profile has none. A crate of crafted goods (`fine`) takes its level's fine_favor / fine_pays."""
    if not path.exists():
        return (), {}, ()
    doc = yaml.safe_load(path.read_text()) or {}
    tiers = {str(t["name"]): t for t in doc.get("tiers") or []}

    def pay(tier: str, key: str) -> int | None:
        v = (tiers.get(tier) or {}).get(key)
        return int(v) if v is not None else None

    crates = tuple(Crate(id=int(c["id"]), tier=str(c["tier"]), kind=str(c["kind"]),
                         favor=pay(str(c["tier"]), "fine_favor" if c.get("fine") else "favor"),
                         pays=pay(str(c["tier"]), "fine_pays" if c.get("fine") else "pays"),
                         fills=tuple(CrateFill(id=int(f["id"]), name=str(f["name"]), qty=int(f["qty"])) for f in c.get("fills") or []))
                   for c in doc.get("crates") or [])
    return crates, {k: str(v) for k, v in (doc.get("source") or {}).items()}, tuple(tiers)


def norm_recipe(name: str) -> str:
    """THE recipe-name key: lower-case, punctuation folded to spaces, runs of spaces to one. 'Devilsaur  Gauntlets,' and
    'devilsaur gauntlets' are one recipe; 'Gauntlet' and 'Gauntlets' are two until an officer merges them."""
    import re

    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", (name or "").lower())).strip()


ARMOR_RANK = {"cloth": 0, "leather": 1, "mail": 2, "plate": 3}


def equippable(item: "Item", spec: SpecInfo, profile: "GameProfile") -> tuple[bool, str]:
    """Structural guard independent of tier data: armour class and token group."""
    if item.type in ARMOR_RANK:
        cls_max = profile.armor.get(spec.cls)
        if cls_max and ARMOR_RANK[item.type] > ARMOR_RANK[cls_max]:
            return False, f"{spec.cls} cannot equip {item.type}"
    if item.token_group and spec.cls not in profile.token_groups.get(item.token_group, []):
        return False, f"{item.token_group} token is not for {spec.cls}"
    return True, ""


@dataclass
class AssignOption:
    """One spell of a debuff row: who casts it ("Warrior:*", "Druid:Guardian"), its name, CDN icon and badge letters."""

    providers: list[str]
    spell: str
    art: str
    abbr: str


@dataclass
class AssignRow:
    """A debuff one or more people keep up (assignments.yaml `rows`); spells that exclude each other are options of one row."""

    id: str
    name: str
    options: list[AssignOption]
    status: str = "assumed"


@dataclass
class AssignChoice:
    """One pick of a kit or of the blessing grid. `short` = the name read out where the kind is already said (the board
    post's blessing line: "Might: warriors"); "" = `name` everywhere."""

    id: str
    name: str
    art: str
    abbr: str
    short: str = ""


@dataclass
class AssignKit:
    """Each provider brings one of `choices` (assignments.yaml `kits`, and `blessings` per class). `group` = the id of the
    card it is drawn in with the other kits of that group (assignments.yaml `groups`: Totems), "" = its own line under
    Debuffs; `short` = its select's word inside that card ("Earth"), "" = `name`."""

    id: str
    name: str
    providers: list[str]
    choices: list[AssignChoice]
    status: str = "assumed"
    group: str = ""
    short: str = ""


@dataclass
class AssignGroup:
    """A card that gathers the kits naming it (assignments.yaml `groups`): its id and the name it is drawn and posted under."""

    id: str
    name: str


@dataclass
class AssignDefs:
    """The game's assignment lists (profiles/<version>/assignments.yaml); empty when the version has none."""

    rows: list[AssignRow] = field(default_factory=list)
    kits: list[AssignKit] = field(default_factory=list)
    blessings: AssignKit | None = None
    groups: list[AssignGroup] = field(default_factory=list)

    def row(self, id: str) -> AssignRow | None:
        return next((r for r in self.rows if r.id == id), None)

    def kit(self, id: str) -> AssignKit | None:
        return next((k for k in self.kits if k.id == id), None)

    def grouped(self, group: str) -> list[AssignKit]:
        """The kits drawn in card `group`, in profile order."""
        return [k for k in self.kits if k.group == group]

    @classmethod
    def parse(cls, doc: dict[str, Any]) -> "AssignDefs":
        def kit(k: dict[str, Any]) -> AssignKit:
            return AssignKit(**{**k, "choices": [AssignChoice(**c) for c in k.get("choices") or []]})

        out = cls(
            rows=[AssignRow(**{**r, "options": [AssignOption(**o) for o in r.get("options") or []]}) for r in doc.get("rows") or []],
            kits=[kit(k) for k in doc.get("kits") or []],
            blessings=kit(doc["blessings"]) if doc.get("blessings") else None,
            groups=[AssignGroup(**g) for g in doc.get("groups") or []],
        )
        known = {g.id for g in out.groups}
        if bad := sorted({k.group for k in out.kits if k.group and k.group not in known}):
            raise ValueError(f"assignments.yaml: kits name groups that `groups` does not list: {', '.join(bad)}")
        return out


def provides(providers: list[str], spec: SpecInfo) -> bool:
    """THE provider match ("Class:Spec" or "Class:*"): Buff.provided_by and option_for both read it."""
    return any(p == spec.key or p == f"{spec.cls}:*" for p in providers)


def option_for(row: AssignRow, spec: SpecInfo) -> AssignOption | None:
    """The spell this spec brings to the row: the first option whose providers match; None = cannot do it."""
    return next((o for o in row.options if provides(o.providers, spec)), None)


@dataclass
class GameProfile:
    name: str
    root: Path
    classes: dict[str, dict[str, dict[str, Any]]]
    spec_aliases: dict[str, str]
    token_groups: dict[str, list[str]]
    armor: dict[str, str]
    biscouncil: dict[str, Any]
    buffs: list[Buff]
    comp_rules: dict[str, Any]
    raids: dict[str, dict[str, Any]]
    items: dict[int, Item]
    known_items: dict[int, str]
    loot: dict[str, Any]
    icons: dict[str, dict[str, str]] = field(default_factory=dict)  # {classes, roles, specs('Class:Spec')} -> CDN icon names
    plurals: dict[str, str] = field(default_factory=dict)  # classes.yaml `plurals`: class → its people in a sentence ("warriors"); missing = the class name
    families: dict[str, Family] = field(default_factory=dict)  # stacking families; buffs without one get a family of their own
    label: str = ""  # display name for people ("WoW: Forever"): profiles/<version>/profile.yaml `label`, else the name titled
    raid_level: int | None = None  # profile.yaml `raid_level`: a character below it is never offered for an event; None = no floor
    guides: dict[str, Any] = field(default_factory=dict)  # guides.yaml: the leveling-guide tool's zone / continent / dungeon tables (§5.55); empty = no tool for this version
    professions: dict[str, ProfessionDef] = field(default_factory=dict)  # professions.yaml (§5.60); empty = the version has none
    profession_rules: dict[str, int] = field(default_factory=lambda: {"skill_cap": 300, "trade_slots": 2})
    recipe_seed: dict[str, dict[str, Any]] = field(default_factory=dict)  # normalised name → {id, name, profession, skill}
    recipes: dict[int, RecipeDef] = field(default_factory=dict)  # recipes.yaml: the game's recipe list by id; empty = typed recipes
    item_facts: dict = field(default_factory=dict)  # item_facts.yaml: {item id: (level, required, sell, class)} of the recipe list's items
    item_use: dict = field(default_factory=dict)  # item_facts.yaml: {item id: ItemUse} — what using a made item does and needs
    writs: dict = field(default_factory=dict)  # writs.yaml: {asked-for item name, case-folded: WritPlace} — UNVERIFIED places and ids
    writs_source: dict = field(default_factory=dict)  # writs.yaml {"ids": {name, url, read}, "places": {…}}
    raid_mats: RaidMats = field(default_factory=RaidMats)  # raid_mats.yaml: the Raid mats pane's consumables and material groups
    crates: tuple = ()  # crates.yaml: the Crates pane's Merchant's Favor crates (Crate), UNVERIFIED
    crates_source: dict = field(default_factory=dict)  # crates.yaml `source` {name, url, read}
    crate_tiers: tuple = ()  # crates.yaml `tiers` names, lowest first
    armory: dict[str, Any] | None = None  # integrations.yaml `armory` {region, profile_namespace, static_namespace, classes, rulesets}; None = no armory
    auctions: dict[str, Any] | None = None  # integrations.yaml `auctions` {dynamic_namespace, factions, reference_items}; None = no prices
    item_url: str | None = None  # integrations.yaml `wowhead_item_url` ({id} filled per item: the site's item links); None = no links
    assignments: AssignDefs = field(default_factory=AssignDefs)  # assignments.yaml: debuff rows, kits, the blessing grid; empty = none (tbc)
    _spec_cache: dict[str, SpecInfo] = field(default_factory=dict)

    @classmethod
    def load(cls, root: Path) -> "GameProfile":
        def y(name: str) -> Any:
            return yaml.safe_load((root / name).read_text())

        c = y("classes.yaml")
        bdoc = y("buffs.yaml")
        buffs = [Buff(**b) for b in bdoc["buffs"]]
        families = {f["id"]: Family(**f) for f in bdoc.get("families", [])}
        raids = {r["id"]: r for r in y("raids.yaml")["raids"]}
        items: dict[int, Item] = {}
        known: dict[int, str] = {}
        for f in sorted((root / "items").glob("*.yaml")):
            doc = yaml.safe_load(f.read_text())
            for it in doc.get("items", []):
                items[int(it["id"])] = Item(**it)
            known.update({int(k): v for k, v in doc.get("known_items", {}).items()})
        for it in items.values():
            known.setdefault(it.id, it.name)
        meta = y("profile.yaml") if (root / "profile.yaml").exists() else {}
        pdoc = (y("professions.yaml") or {}) if (root / "professions.yaml").exists() else {}
        professions = {pid: ProfessionDef(id=pid, name=str(d["name"]), group=str(d["group"]), icon=str(d.get("icon") or ""),
                                             recipes=bool(d.get("recipes", True)),
                                             blizzard_id=int(d["blizzard_id"]) if d.get("blizzard_id") is not None else None,
                                             specializations=tuple(SpecializationDef(id=str(s["id"]), name=str(s["name"]), recipes=frozenset(int(i) for i in s.get("recipes") or []))
                                                                   for s in (pdoc.get("specializations") or {}).get(pid) or []))
                       for pid, d in (pdoc.get("professions") or {}).items()}
        rules = {"skill_cap": int(pdoc.get("skill_cap", 300)), "trade_slots": int(pdoc.get("trade_slots", 2))}
        seed = {norm_recipe(r["name"]): {"id": int(r["id"]), "name": str(r["name"]), "profession": str(r["profession"]), "skill": int(r.get("skill", 0))}
                for r in (pdoc.get("recipes") or [])}
        integ = (y("integrations.yaml") or {}) if (root / "integrations.yaml").exists() else {}
        writs, writs_source = load_writs(root / "writs.yaml")
        crates, crates_source, crate_tiers = load_crates(root / "crates.yaml")
        recipes, item_use = with_hotfixes(load_recipes(root / "recipes.yaml"), load_item_use(root / "item_facts.yaml"), root / "hotfixes.yaml")
        return cls(
            name=c["profile"],
            label=str((meta or {}).get("label") or c["profile"].title()),
            raid_level=int((meta or {})["raid_level"]) if (meta or {}).get("raid_level") is not None else None,
            root=root,
            classes=c["classes"],
            spec_aliases=c.get("spec_aliases", {}),
            icons=c.get("icons", {}),
            plurals=c.get("plurals", {}),
            token_groups=c.get("token_groups", {}),
            armor=c.get("armor", {}),
            biscouncil=c.get("biscouncil", {}),
            buffs=buffs,
            families=families,
            comp_rules=y("comp_rules.yaml"),
            raids=raids,
            items=items,
            known_items=known,
            loot=y("loot_defaults.yaml"),
            guides=(y("guides.yaml") or {}) if (root / "guides.yaml").exists() else {},
            professions=professions,
            profession_rules=rules,
            recipe_seed=seed,
            recipes=recipes,
            item_facts=load_item_facts(root / "item_facts.yaml"),
            item_use=item_use,
            writs=writs,
            writs_source=writs_source,
            raid_mats=load_raid_mats(root / "raid_mats.yaml"),
            crates=crates,
            crates_source=crates_source,
            crate_tiers=crate_tiers,
            armory=dict(integ["armory"]) if integ.get("armory") else None,
            auctions=dict(integ["auctions"]) if integ.get("auctions") else None,
            item_url=str(integ["wowhead_item_url"]) if integ.get("wowhead_item_url") else None,
            assignments=AssignDefs.parse((y("assignments.yaml") or {}) if (root / "assignments.yaml").exists() else {}),
        )

    def __post_init__(self):
        if not self.label:
            self.label = self.name.title()
        self.link_families()

    def link_families(self) -> None:
        """Every buff resolves to a Family object: a declared one, or an implicit family of one built from its own value map."""
        for b in self.buffs:
            fid = b.family_id
            if fid not in self.families:
                self.families[fid] = Family(id=fid, name=b.short, value=dict(b.value), status=b.status, note="")
            b._family = self.families[fid]

    def with_overrides(self, buffs: dict[str, dict], families: dict[str, dict], raids: dict | None = None) -> "GameProfile":
        """A copy with guild-level aura facts applied: per buff scope/family/strength/status/note; per family
        name/value/status/note (a family id that doesn't exist yet is created). `raids` = the copy's raid list (the
        game's plus the guild's own — registry.with_own_raids)."""
        import copy

        out = copy.copy(self)
        if raids is not None:
            out.raids = raids
        out.families = {k: copy.deepcopy(f) for k, f in self.families.items()}
        out.buffs = [copy.copy(b) for b in self.buffs]
        for fid, over in (families or {}).items():
            f = out.families.setdefault(fid, Family(id=fid, name=over.get("name") or fid.replace("_", " ").title()))
            for k in ("name", "status", "note"):
                if k in over and over[k] is not None:
                    setattr(f, k, over[k])
            if "value" in over and over["value"] is not None:
                f.value = {k: float(v) for k, v in over["value"].items()}
        for bid, over in (buffs or {}).items():
            b = next((x for x in out.buffs if x.id == bid), None)
            if not b:
                continue
            for k in ("scope", "family", "status", "note"):
                if k in over and over[k] is not None:
                    setattr(b, k, over[k])
            if over.get("strength") is not None:
                b.strength = float(over["strength"])
            if over.get("family"):
                b.value = {}  # moved into a family: the family's beneficiaries apply
        out._spec_cache = dict(self._spec_cache)
        out.link_families()
        return out

    @property
    def has_professions(self) -> bool:
        return bool(self.professions)

    def profession(self, pid: str) -> ProfessionDef:
        return self.professions[pid]

    def professions_in(self, group: str) -> list[ProfessionDef]:
        return [d for d in self.professions.values() if d.group == group]

    @property
    def has_recipe_list(self) -> bool:
        """THE gate of phase 1 (armory link §4.1): the version carries the game's recipe list."""
        return bool(self.recipes)

    def recipes_of(self, pid: str) -> list[RecipeDef]:
        """A profession's recipes by the game's category, then name."""
        return sorted((r for r in self.recipes.values() if r.profession == pid), key=lambda r: (r.category, r.name, r.id))

    def recipes_named(self, key: str) -> list[RecipeDef]:
        """Every recipe whose norm_recipe key is `key`, in every profession (one name can be two professions' recipes)."""
        return sorted((r for r in self.recipes.values() if r.key == key), key=lambda r: (r.profession, r.id))

    def spec(self, cls: str, spec: str) -> SpecInfo:
        spec = self.spec_aliases.get(spec, spec)
        key = f"{cls}:{spec}"
        if key not in self._spec_cache:
            try:
                attrs = self.classes[cls][spec]
            except KeyError as e:
                raise KeyError(f"unknown spec {key}") from e
            self._spec_cache[key] = SpecInfo(cls=cls, spec=spec, **attrs)
        return self._spec_cache[key]

    def party_buffs(self) -> list[Buff]:
        return [b for b in self.buffs if b.scope == "party" and b.kind == "aura" and b.providers]

    def raid_buffs(self) -> list[Buff]:
        return [b for b in self.buffs if b.scope == "raid" and b.kind == "aura" and b.providers]

    def buff_assumptions(self) -> list[str]:
        """One line per scoping assumption the cards should disclose."""
        out = []
        slots = {b.slot for b in self.party_buffs() if b.slot}
        if slots:
            st = {b.status for b in self.party_buffs() if b.slot}
            out.append(f"totems: one per element per shaman, party-wide, static radius ({'/'.join(sorted(st))})")
        others = [b for b in self.party_buffs() if not b.slot]
        if others:
            out.append("auras/shouts: party-wide (" + ", ".join(f"{b.abbr} {b.status}" for b in others) + ")")
        rb = self.raid_buffs()
        if rb:
            out.append("cast buffs: raid-wide (" + ", ".join(f"{b.abbr} {b.status}" for b in rb) + ")")
        return out

    def item_name(self, item_id: int) -> str:
        return self.known_items.get(item_id, f"item {item_id}")

    def slot_weight(self, item: Item, spec: SpecInfo) -> float:
        sw = self.loot["slot_weight"]
        # Hunters use melee weapons as stat sticks; everyone else's ranged slot is stats too.
        if item.slot in ("two_hand", "one_hand") and spec.cls == "Hunter":
            return sw["ranged_weapon_stat"]
        return sw.get(item.slot, 1.0)


def available_profiles(code_root: Path) -> list[tuple[str, str]]:
    """(folder name, display label) of every game profile under profiles/ that loads, A–Z: the claim wizard's choices.
    A folder that fails to load is left out (logged), never offered."""
    import logging

    out = []
    for d in sorted((code_root / "profiles").iterdir()):
        if not (d / "classes.yaml").exists():
            continue
        try:
            out.append((d.name, GameProfile.load(d).label))
        except Exception:  # noqa: BLE001 — a broken profile is not a choice
            logging.getLogger(__name__).exception("profile %s does not load", d.name)
    return out
