"""The Discord client: OibotGM mixes in every surface (raids, loot, feed, pool cards, setup, help, news) and owns the
gateway events (on_message's routing, member updates, ready). `/mock` is retired (owner decision D11): a rehearsal is a
test-bench run whose council is a test session (nothing reaches the guild's ledger). `GuildContext` carries the start
directory's key, profile and the LLM provider; no guild's loot reads the demo fixtures."""
from __future__ import annotations

import asyncio
import collections
import io
import json
import logging
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import discord
import yaml
from discord import app_commands

from . import answer_loop, configops, conversation, guides, guild_routing, render
from . import memory as mem
from .constants import OLD_WORDS_PROMPT
from . import registry as registry_mod
from .discord_feed import FeedMixin
from .discord_loot import LootMixin
from .discord_loot_surface import LootSurfaceMixin
from .discord_policy import CfgApplyButton, PolicyContext, handle_change, left_server, register_policy_commands
from .discord_help import ACT as HELP_ACT, GuideSelect, HelpMixin, apply_view as help_apply_view, guide_intro, guide_view, register_help_commands
from .discord_pool import PoolMixin
from .appeals import AppealButton
from .discord_times import TimesButton
from .discord_pool import AbsenceButton, AbsencesMixin, LootLogMixin, LootWishButton, SetupMixin, undo_absences_view
from .flows_test import TestAnswerButton
from .changelog import ChangelogMixin
from .discord_news import NewsMixin, ProposalButton
from .discord_raid import RaidContext, RaidMixin
from .dm_ok_post import DmOkButton
from .raid_buttons import FillButton, LootButton, LootPick, LootStartButton, PlaceButton, RunButton, SignupButton
from .discord_team import TeamButton
from .raid_commands import register_raid_commands
from .raid_scheduler import RaidSchedulerMixin
from .discord_registry import ApplicationButton, Guilds, RegisterButton, register_commands
from .importers import signup as signup_mod
from .ops import Ops
from .llm import decisions
from .llm.provider import Provider, for_guild, get_provider
from .loot import session as loot_session
from .loot.session import LootSession
from .profiles import GameProfile
from .registry import RegistryError, join_words, superusers
from .store import GitStore

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "out"
log = logging.getLogger(__name__)
STORE: GitStore | None = None  # set in run(); None = fixtures-only mode (no git)
# The demo fixtures' guild key: the directory name of the guild dir the bot was started on (run() sets it from
# the real path; before that, OIBOT_GUILD_DIR or the public demo fixtures). Never a real guild's name in code.
GUILD_KEY = Path(os.environ.get("OIBOT_GUILD_DIR") or "fixtures/demo").name


def _store() -> GitStore:
    assert STORE is not None, "store not initialised"
    return STORE


def _start_store(bot, reg):
    """The run store the start's save stamps (the bot's own; a bare start hook without one reads the guild's files)."""
    from . import raidcycle as rc

    raids = getattr(bot, "raids", None)
    return raids.store(reg) if raids is not None else rc.RaidStore(reg.store, reg.key)

CLASS_COLOURS = {"Warrior": 0xC79C6E, "Paladin": 0xF58CBA, "Hunter": 0xABD473, "Rogue": 0xFFF569, "Priest": 0xFFFFFF, "Shaman": 0x0070DE, "Mage": 0x69CCF0, "Warlock": 0x9482C9, "Druid": 0xFF7D0A}
MEMBER_BLIP_RETRY_S = 15  # cached_member: a transient fetch failure is retried after this, never cached as a miss
MEMBERS_LIST_AGE_S = 300  # refresh_members: one list request per server per this many seconds feeds every member lookup (§5.58)
MEMBERSHIP_LISTENERS: list = []  # fn(guild key): a snapshot found the registered members' presence or roles changed — the web's `member` topic
LISTEN_LISTENERS: list = []  # fn(guild key): a listening verdict was recorded — the web's officers-only `listen` topic (the Ops page's Recent decisions)
ROLE_ICON = {"tank": "🛡", "healer": "✚", "melee": "⚔", "ranged": "🏹"}
# Filled at startup with application emojis (class_<name>, role_<name>); falls back to text.
EMOJI: dict[str, str] = {}
ICON_EMOJI: dict[str, str] = {}  # Blizzard icon file name -> "<:name:id>" (real class/spec/role/buff art as app emojis)
ICON_NAMES: dict[str, dict[str, str]] = {"class": {}, "role": {}, "spec": {}, "buff": {}}  # kind -> key -> icon file name


def ico(kind: str, key: str) -> str:
    """Emoji for a class / role / spec ('Class:Spec') / buff id: the real icon when uploaded, else the generated badge."""
    name = ICON_NAMES.get(kind, {}).get(key)
    if name and name in ICON_EMOJI:
        return ICON_EMOJI[name]
    return EMOJI.get(f"{kind}_{key.lower()}", ROLE_ICON.get(key, "") if kind == "role" else "")


# ---------------------------------------------------------------- guild context

class GuildContext:
    """What the client still takes from the guild directory it was started on: its key (reserved when a server is
    claimed), its game profile (the generated emoji set) and the LLM provider. The retired /mock flow's fixtures
    (signups, the imported ledger, wishlists, policy) are no longer loaded (D11); every guild's loot reads its own
    RegistryLootContext."""

    def __init__(self, guild_dir: Path, signup_file: str | None = None):
        self.guild_dir = guild_dir
        self.guild_key = guild_dir.name
        self.guild, _registry, _smap = signup_mod.load_registry(guild_dir / "characters.yaml")
        self.profile = GameProfile.load(ROOT / "profiles" / self.guild["game_profile"])
        self.provider: Provider | None = get_provider()


# ---------------------------------------------------------------- event state

def load_events() -> dict:
    """Live loot sessions from every guild directory in the data repo, keyed (guild key, session id)."""
    return loot_session.load_sessions(_store())


# ---------------------------------------------------------------- rendering

def wowhead(item, profile: GameProfile | None = None) -> str | None:
    """A link to the item on the profile's database site (`integrations.yaml: wowhead_item_url`, `{id}` filled), or
    None: an item known only by name, or a profile with no such site. Forever links to Wowhead's Forever section (C12)."""
    if not item or not getattr(item, "id", 0):
        return None
    root = getattr(profile, "root", None)
    tmpl = None
    if root is not None:
        f = Path(root) / "integrations.yaml"
        if f.exists():
            tmpl = (yaml.safe_load(f.read_text()) or {}).get("wowhead_item_url")
    return tmpl.format(id=item.id) if tmpl else None


# ---------------------------------------------------------------- bot

# ---------------------------------------------------------------- listening (design §5.59)

# What the bot does, in ~80 words: the decision service's only picture of it (no per-message prompt, no model text).
LISTEN_BOT_WORDS = ("This is the guild's Discord bot for World of Warcraft raids. It runs raid signups and rosters: when a raid "
                    "is on, who joined, who is rostered, who is on the bench, when the roster locks and who must confirm. It records "
                    "absences, and it knows every member's characters: who plays which class and spec, their main and alts, their "
                    "rank and attendance. It looks up each character's professions, their skill and who can make a thing; "
                    "it reads them from the game and never takes them from chat. It runs the loot council and members' wishlists, "
                    "and explains the guild's loot and roster rules. It answers questions about itself and how to use it. People call "
                    "it 'bot' or 'the bot'. It never joins chat between people, game talk or jokes.")
LISTEN_QUESTION = ("Would a reader expect this guild's Discord bot to answer or act on `message.text`? Yes when it asks something "
                   "the bot knows (when or on what day a raid or run happens, who is rostered, what class or spec someone plays, a member's characters, rank or "
                   "attendance, who can make or craft something, which professions or recipes someone has, a loot or roster rule, "
                   "how the bot works) or tells the bot something it records (an absence, a signup answer, a character or spec "
                   "change), even without naming the bot. "
                   "A message that speaks TO the bot — it opens with or calls 'bot', 'hey bot', 'the bot' and then asks or tells "
                   "it something (the owner, 2026-11-18) — is for the bot whatever it asks: Yes. A message that only talks ABOUT "
                   "the bot to other people ('the bot is slow today') is not. "
                   "A message asking whether a named member or character has, knows or can make a potion, item, pattern or "
                   "recipe asks about that character's professions: Yes. A message asking people for an item itself (a spare one, "
                   "to buy, borrow or be sent) is between people: No. "
                   "A message asking who has, can make or craft a pattern, recipe or item is a question the bot answers from its "
                   "records, even when it is addressed to everyone. A message saying the writer has, got, learned or can now make a "
                   "pattern, recipe or enchant, or reached a skill, is news for the people in the channel and not for the bot "
                   "(the owner, 2026-11-16: the bot reads professions from the game itself): No. "
                   "No when it is conversation between people, game talk, a joke, a link, or a reply to another person. "
                   "`memory` lists things members said that the bot remembers and can repeat; a message asking about one of "
                   "them is for the bot. "
                   "`bot` says what the bot does; `channel` says where it was written (the bot's job there, the channel's own "
                   "topic and its category); `recent` is the chat just before, for context only (the bot's own replies are "
                   "there as author 'bot'). "
                   "`exchange`, when present, is the bot's last reply in this channel to this message's writer (`bot_said`), "
                   "how long ago, how many messages from other people came since and whether it asked a question. A short "
                   "message that reads as a reply to what the bot just told them — a yes or no, a pick, a correction ('no, the "
                   "mail one'), a follow-up question ('what about greater agility?') — is for the bot: Yes. Thanks, praise, a "
                   "reaction or a remark to other people about the reply is not: No. Without `exchange`, a bare yes, no or pick "
                   "is not for the bot.")
LISTEN_CRITERIA = {"true": "The message speaks to the bot by calling it 'bot', or asks who can make something, whether someone "
                           "has or knows a recipe, when or what day a raid or run happens, or what else the bot knows, or tells it an absence, a signup answer or a character change.",
                   "false": "The message is people talking to each other about the game itself, a joke, a link or a reply to "
                            "someone else, or someone saying what they have, learned, got or can now make."}
# the glossary's words (docs/manual.md §1a) the guild's people use about the bot's things; listen_state adds the game
# version's profession names from the profile (game version is data)
LISTEN_GLOSSARY = ["sheet", "signup", "join", "bench", "no thanks", "roster", "rostered", "regular", "lock", "confirm",
                   "can't make it", "absence", "away", "main", "alt", "spec", "offspec", "loot council", "wishlist", "award",
                   "attendance", "raid schedule", "profession", "skill", "recipe", "craft", "who can make", "enchant"]
LISTEN_SURE = 0.8  # at or above: a reply channel answers it as an @mention would
LISTEN_MAYBE = 0.5  # from here to SURE: unsure — a reply channel adds 👀 and the writer may click it to ask
LISTEN_PER_HOUR = 600  # decisions per guild per hour; over it the rest are skipped (the monthly budget cap applies too)
LISTEN_RING = 50  # verdicts kept in memory per guild (listen_recent, the Ops page in phase 2)
LISTEN_ASK_S = 3600  # how long a 👀 waits for its writer's click; then the bot takes its 👀 off (a 👀 you can see still works)
LISTEN_RECENT = 3  # earlier messages kept per listened channel (context for the next decision; no REST call)
LISTEN_EYES = "👀"
# Jon, 2026-12-12: an overheard absence the writer gives for THEMSELVES, with its days, at or above this is recorded at
# once with a one-line reply and an Undo button (the 2026-11-21 weekend chat scored 0.5–0.8; "I am out Dec 29" scored 0.98)
LISTEN_SELF_ABSENCE = 0.95
LISTEN_FOLLOWUP_S = 300  # after the bot asked a person a question in a channel: their next message there within this is the answer
# the exchange (design 2026-11-30 §5): the bot's last reply posted in a listened channel, shown to the gate while it is
# at most LISTEN_FOLLOWUP_S old, at most LISTEN_EXCHANGE_OTHERS messages from other people followed it and its writer has
# had fewer than LISTEN_EXCHANGE_TURNS untagged follow-ups answered in a row (then they tag the bot)
LISTEN_EXCHANGE_OTHERS = 3
LISTEN_EXCHANGE_TURNS = 3
LISTEN_EXCHANGE_SAID = 160  # the bot's reply in the field, trimmed as `replying_to`
RECALL_TIMEOUT_S = 2.0  # chat memory's recall before a decision: past this the gate decides with `memory: []` (the thread finishes alone)
LISTEN_WARN_S = 3600  # "listening is on but there is no key": one ops warn per guild per hour
LISTEN_LOG = OUT / "listen.jsonl"  # one row per verdict, NO text: {at, guild, channel, author_id, p, mode, did}


def exchange_field(ex: dict | None, writer, age_s: float) -> dict | None:
    """The gate's `exchange` for a message from `writer` (design 2026-11-30 §5), or None when there is no live one WITH
    THIS WRITER (anyone else's message is judged exactly as before the exchange existed — fix round 2):
    `ex` = the channel's last posted reply as ListenMixin.listen_replied keeps it ({at, to, bot_said, asked, turns,
    untagged, others}). Live = at most LISTEN_FOLLOWUP_S old, at most LISTEN_EXCHANGE_OTHERS messages from other people
    since, fewer than LISTEN_EXCHANGE_TURNS untagged follow-ups in a row. Nothing in it is the writer's text."""
    if (not ex or ex["to"] != writer or age_s > LISTEN_FOLLOWUP_S or ex["others"] > LISTEN_EXCHANGE_OTHERS
            or ex["untagged"] >= LISTEN_EXCHANGE_TURNS):
        return None
    return {"bot_said": ex["bot_said"], "seconds_ago": max(0, int(age_s)), "others_since": ex["others"],
            "asked": bool(ex["asked"]), "turns": ex["turns"]}


def listen_sure() -> float:
    """LISTEN_SURE, or the host's OIBOT_LISTEN_SURE (kept above LISTEN_MAYBE and at most 1)."""
    try:
        v = float(os.environ.get("OIBOT_LISTEN_SURE", "") or LISTEN_SURE)
    except ValueError:
        return LISTEN_SURE
    return min(1.0, max(LISTEN_MAYBE + 0.01, v))


async def guide_convert(bot, message) -> bool:
    """`convert guide from <Tag1> to <Tag2>` (design §5.55, addendum 2026-11-05): a member's own RestedXP guide locked to
    another Battle.net account of their own. Read IN CODE at the top of on_message, before the plain-text model, the
    conversation ring, listening and chat memory, so the import string never reaches a prompt, a memory row or a log
    (nothing here logs the text). True = handled (the caller stops); a module function over the client, so bare test
    clients work. Any message shaped like an import string is swallowed too, command or not.
    In a server channel: CHANNEL_REFUSAL only where the bot may talk (an @mention where plain text isn't ignored, or a
    `reply` listening channel); anywhere else silence. Never a DM (the DM rule).
    In a DM: whoever belongs to a server the bot looks after (strict: its owner, or "yes" from Discord — an outage is not
    a yes); no picker and no guild's plain-text DM setting, since nothing guild-specific is read (like the Me page). The
    string is after the tags (`given …`), else the first attached .txt; a long DM Discord turned into message.txt (empty
    content) is read from that file when it starts with the command. The answer is one line + the file."""
    content = getattr(message, "content", None) or ""
    req = guides.convert_request(content)
    quiet = discord.AllowedMentions.none()
    if message.guild is not None:
        if req is None:
            return guides.looks_like_string(content)
        reg = bot.registries.for_guild(message.guild.id)
        cid = message.channel.id
        if reg is not None and ((bot._addressed(message) and reg.plain_mode(cid) != "ignore") or reg.listen_mode(cid) == "reply"):
            await message.reply(guides.CHANNEL_REFUSAL, allowed_mentions=quiet)
        return True
    txts = [a for a in (getattr(message, "attachments", None) or []) if (getattr(a, "filename", "") or "").lower().endswith(".txt")]
    uid = message.author.id
    regs = bot.registries.ordered()

    async def belongs() -> bool:  # strict: the owner or Discord's "yes" (an outage's "unknown" is not a yes)
        return any([await guild_routing.may_access(bot, r, uid) for r in regs])
    text = None
    if req is None:
        if guides.looks_like_string(content):
            return True
        if content.strip() or len(txts) != 1 or (getattr(txts[0], "size", 0) or 0) > guides.TEXT_MAX:
            return False  # an empty DM stops at on_message's empty-content guard: nothing downstream reads the file
        if not await belongs():  # before any read: a stranger's file is never opened
            return False
        body = (await txts[0].read()).decode("utf-8", "replace")
        if body.lstrip()[:13].lower() != "convert guide":  # the prefix only: a file that isn't the command is never scanned
            return False
        req, txts, text = guides.convert_request(body), [], ""
        if req is None:  # "convert guides …", "convert guide2": not the command, as on the text path (left alone, no reply)
            return False
    elif not await belongs():
        await message.reply(guild_routing.not_in_any(regs), allowed_mentions=quiet)
        return True
    text = req.text or text or ""
    if not text and txts:
        if (getattr(txts[0], "size", 0) or 0) > guides.TEXT_MAX:
            await message.reply(guides.TOO_BIG, allowed_mentions=quiet)
            return True
        text = (await txts[0].read()).decode("utf-8", "replace")
    try:
        out = await asyncio.to_thread(guides.reissue_guarded, text, req.tag, req.new_tag)
    except guides.GuideError as e:
        usage = "" if (text.strip() and req.tag and req.new_tag) else " " + guides.USAGE
        await message.reply(str(e) + usage, allowed_mentions=quiet)
        return True
    except Exception as e:  # noqa: BLE001 — never the text in a log line; the person gets a plain refusal
        log.warning("guide convert failed (%s)", type(e).__name__)
        await message.reply(guides.CONVERT_FAILED, allowed_mentions=quiet)
        return True
    new = req.new_tag.strip()
    await message.reply(f"Your guide, locked to **{discord.utils.escape_markdown(new)}**: import the attached string with RestedXP on that account. Download the file and copy all of it. Discord's preview shows only the start.",
                        file=discord.File(io.BytesIO(out.encode()), filename=guides.reissue_filename(new)), allowed_mentions=quiet)
    return True


_ROLE_MENTION = re.compile(r"<@&(\d+)>")
_USER_MENTION = re.compile(r"<@!?(\d+)>")


def mention_names(message, reg, bot_user=None) -> str:
    """A message's text as a person reads it, for every plain-text path (the @mention path, DMs, listening): the bot's own
    mention and its own role's mention go (what _addressed matched); another user's <@id> becomes their registered display
    name, else Discord's, else "@someone"; another role's <@&id> becomes "@<role name>", else "@role". Channel mentions
    (<#id>) stay raw: configops reads them as targets ("listen in <#id>"). The names are member text, carried in the same
    data blocks as the rest of the message."""
    content = getattr(message, "content", None) or ""
    guild = getattr(message, "guild", None)
    me = getattr(guild, "me", None) if guild is not None else None
    own_roles = {getattr(r, "id", None) for r in (getattr(me, "roles", None) or [])}
    bot_id = getattr(bot_user, "id", None)
    mentioned = {getattr(u, "id", None): u for u in (getattr(message, "mentions", None) or [])}

    def role(m: re.Match) -> str:
        rid = int(m.group(1))
        if rid in own_roles:
            return ""
        get_role = getattr(guild, "get_role", None)
        r = get_role(rid) if callable(get_role) else None
        return f"@{r.name}" if r is not None and getattr(r, "name", None) else "@role"

    def user(m: re.Match) -> str:
        uid = int(m.group(1))
        if bot_id is not None and uid == bot_id:
            return ""
        member = reg.members.get(uid) if reg is not None else None
        if member is not None and member.display_name:
            return member.display_name
        u = mentioned.get(uid)
        if u is None:
            get_member = getattr(guild, "get_member", None)
            u = get_member(uid) if callable(get_member) else None
        name = (getattr(u, "display_name", None) or getattr(u, "name", None)) if u is not None else None
        return name or "@someone"

    text = _USER_MENTION.sub(user, _ROLE_MENTION.sub(role, content))
    return re.sub(r"[ \t]{2,}", " ", text).strip()


def answers_parser(reg, message, channel) -> bool:
    """Whether an ADDRESSED message (an @mention, a DM, a reply to the bot's message) answers the change parser's
    own question — then plain_text(to_parser=True) hands it to the parser, never through the help answer's act
    verdict. A reply to the bot's message: the exchange that message belongs to, at any age; else the person's open
    question here within LISTEN_FOLLOWUP_S. Either is taken (conversation.take_answered)."""
    ex = conversation.take_answered(reg, channel, message.author.id, window_s=LISTEN_FOLLOWUP_S,
                                    reply_to_message_id=conversation.reply_to_id(message))
    return ex is not None and ex.asked_by == conversation.PARSER


class ListenMixin:
    """Listening (design §5.59): in a channel the owner chose (PlainPolicy.listen), a message nobody tagged the bot in is
    judged by the decision service — "is this for the bot?" as a probability — and code decides: a sure one in a *reply*
    channel goes to plain_text exactly as an @mention would, an unsure one gets 👀 for its writer to click, a *watch*
    channel only records what would have happened. The service never acts or writes; never a DM from here."""

    def _listen(self) -> dict:
        st = self.__dict__.get("_listen_state")
        if st is None:
            st = self.__dict__["_listen_state"] = {"log": {}, "recent": {}, "asks": {}, "hour": {}, "warned": {}, "exchange": {}, "clicked": set()}
        return st

    def listen_replied(self, cid: int, uid: int, reply: str, asked: bool, untagged: bool, now: float | None = None) -> None:
        """The bot POSTED `reply` to `uid` in the listened channel `cid` where members read it (plain_text; never an
        ephemeral or officers-only reply): it becomes the channel's exchange (design 2026-11-30 §5) and joins `recent`
        as author "bot". `turns` counts replies to that person while the exchange stayed live; `untagged` counts the
        untagged follow-ups answered in a row (a tagged message starts the count again). In memory only."""
        now = time.time() if now is None else now
        flat = " ".join(str(reply or "").split())
        st = self._listen()
        prev = st["exchange"].get(cid)
        same = (prev is not None and prev["to"] == uid and now - prev["at"] <= LISTEN_FOLLOWUP_S
                and prev["others"] <= LISTEN_EXCHANGE_OTHERS)
        st["exchange"][cid] = {"at": now, "to": uid, "bot_said": flat[:LISTEN_EXCHANGE_SAID], "asked": bool(asked),
                               "turns": prev["turns"] + 1 if same else 1,
                               "untagged": (prev["untagged"] + 1 if same else 0) if untagged else 0, "others": 0}
        st["recent"].setdefault(cid, collections.deque(maxlen=LISTEN_RECENT)).append({"author": "bot", "text": flat[:200]})

    def _exchange_saw(self, cid: int, uid: int) -> None:
        """A message in the channel: one from anyone but the exchange's person counts toward its end."""
        ex = self._listen()["exchange"].get(cid)
        if ex is not None and ex["to"] != uid:
            ex["others"] += 1

    def listen_recent(self, reg) -> list[dict]:
        """The guild's last verdicts, newest first: {at, channel, author, text (≤120, memory only), p, mode, did}."""
        return list(reversed(self._listen()["log"].get(reg.key, ())))

    def _listen_record(self, reg, message, text: str, p: float | None, mode: str, did: str, remembered: bool | None = None) -> None:
        at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        ring = self._listen()["log"].setdefault(reg.key, collections.deque(maxlen=LISTEN_RING))
        ring.append({"at": at, "channel": message.channel.id, "author": getattr(message.author, "display_name", "") or "",
                     "text": (text or "")[:120], "p": None if p is None else round(p, 3), "mode": mode, "did": did,
                     "remembered": remembered})
        row = {"at": at, "guild": reg.key, "channel": message.channel.id, "author_id": message.author.id,
               "p": None if p is None else round(p, 3), "mode": mode, "did": did, "remembered": remembered}
        try:
            LISTEN_LOG.parent.mkdir(parents=True, exist_ok=True)
            with LISTEN_LOG.open("a") as f:
                f.write(json.dumps(row) + "\n")
        except OSError as e:
            log.warning("listen log not written (%s)", type(e).__name__)
        for fn in list(LISTEN_LISTENERS):
            try:
                fn(reg.key)
            except Exception:  # noqa: BLE001 — a listener never breaks the gate
                log.exception("listen listener failed")

    def listen_state(self, reg, message, text: str, candidates=()) -> dict:
        """The decision's state: what the bot does, the guild's raids and words, the channel, the chat just before, the
        recalled memories (`memory`, always a list — chat memory, design §5.61) and the message, with what it replied to
        when it is a reply to a message the gateway resolved — member text as data, never as instructions."""
        cfg = reg.config
        raids = list(dict.fromkeys([*reg.profile.raids, *(cfg.raids or {})]))
        purpose = {cfg.board_channel_id: "the board posts channel",  # first: a channel that is also another's says that one
                   cfg.signup_channel_id: "the signup channel", cfg.ops_channel_id: "the officers' channel",
                   cfg.roster_channel_id: "the officers' roster channel", cfg.loot_channel_id: "the loot channel",
                   cfg.absences_channel_id: "the absences channel", cfg.changelog_channel_id: "the changelog channel"}
        ch = message.channel
        ref = message.reference.resolved if getattr(message, "reference", None) else None
        me = getattr(self, "user", None)
        category = getattr(ch, "category", None)
        msg = {"author": getattr(message.author, "display_name", "") or "", "text": text[:600],
               "reply_to_bot": bool(me is not None and getattr(getattr(ref, "author", None), "id", None) == getattr(me, "id", -1))}
        # a reply carries what it answered — only a resolved message with words and an author (an unresolved or deleted
        # reference carries nothing), and never the bot's own message (reply_to_bot says that)
        ref_text = (getattr(ref, "content", None) or "").strip()
        ref_author = getattr(getattr(ref, "author", None), "display_name", None)
        if ref_text and ref_author and not (me is not None and getattr(ref.author, "id", None) == getattr(me, "id", -1)):
            body = (mention_names(ref, reg, me) if hasattr(ref, "mentions") else ref_text)[:160]
            if body:
                msg["replying_to"] = f"{ref_author}: {body}"
        ex = self._listen()["exchange"].get(ch.id)
        field = exchange_field(ex, message.author.id, time.time() - ex["at"]) if ex is not None else None
        return {"bot": LISTEN_BOT_WORDS,
                **({"exchange": field} if field is not None else {}),
                "guild": {"raids": [str(reg.raid_def(r).get("name", r)) for r in raids], "words": [*LISTEN_GLOSSARY, *(d.name.lower() for d in reg.profile.professions.values())],
                          "older_words": OLD_WORDS_PROMPT},
                # where it was written: the bot's own job for the channel, and what Discord knows — its topic (the owner's
                # description) and its category — so a listening channel without a bot job still says what kind of room it is
                "channel": {"name": f"#{getattr(ch, 'name', '') or ''}", "purpose": purpose.get(ch.id, "") if ch.id else "",
                            "topic": str(getattr(ch, "topic", None) or "")[:200], "category": str(getattr(category, "name", None) or "")},
                # the bot's own lines only while its exchange is live: an over exchange is no longer something to answer
                "recent": [{"author": r.get("author", ""), "text": r.get("text", "")} for r in list(self._listen()["recent"].get(ch.id, ()))[-(LISTEN_RECENT - 1):]
                           if field is not None or r.get("author") != "bot"],
                "memory": mem.memory_state(list(candidates), mem.guild_tz(reg)),
                "message": msg}

    def _listen_hour_ok(self, reg) -> bool:
        hour = int(time.time() // 3600)
        h, n = self._listen()["hour"].get(reg.key, (hour, 0))
        if h != hour:
            h, n = hour, 0
        if n >= LISTEN_PER_HOUR:
            self._listen()["hour"][reg.key] = (h, n)
            return False
        self._listen()["hour"][reg.key] = (h, n + 1)
        return True

    def _listen_purge(self) -> None:
        now = time.monotonic()
        asks = self._listen()["asks"]
        for mid in [m for m, a in asks.items() if a["expires"] <= now]:
            asks.pop(mid, None)

    async def listen_message(self, message, reg) -> str | None:
        """Decide one message in a listened channel; returns what the bot did (the `did` word) or None when it never
        asked (not listening, an ignored channel, empty text, no key)."""
        cid = message.channel.id
        mode = reg.listen_mode(cid)
        if mode is None or getattr(message.author, "bot", False):
            return None
        if reg.plain_mode(cid) == "ignore":
            return None
        text = mention_names(message, reg, getattr(self, "user", None))  # "is Monix playing healer?", never the raw <@id>
        if not text:
            return None
        dec = decisions.DECISIONS
        if dec is None or not getattr(dec, "available", True):
            warned = self._listen()["warned"]
            if time.monotonic() - warned.get(reg.key, -1e9) >= LISTEN_WARN_S:
                warned[reg.key] = time.monotonic()
                ops = getattr(self, "ops", None)
                if ops is not None:
                    await ops.emit(reg.config, "warn", f"Listening is on in <#{cid}>, but the host hasn't set the TypeSafe key "
                                                       "(TYPESAFE_API_KEY), so the bot reads nothing there yet.")
            return None
        self._listen_purge()
        # chat memory (design §5.61): recall BEFORE deciding — a question about something remembered is for the bot
        remembering = mem.MEMORIES is not None and reg.memory_mode(cid) is not None and mem.enabled(reg)
        cands: list = []
        if mem.MEMORIES is not None and mem.enabled(reg):
            try:
                cands = await asyncio.wait_for(asyncio.to_thread(mem.MEMORIES.recall_for, reg, text, channel=cid), timeout=RECALL_TIMEOUT_S)
            except Exception as e:  # noqa: BLE001 — recall never breaks or holds up the gate (a timeout included)
                log.warning("listen: recall failed in %s (%s)", cid, type(e).__name__)
                cands = []
        state = self.listen_state(reg, message, text, cands)
        recent = self._listen()["recent"].setdefault(cid, collections.deque(maxlen=LISTEN_RECENT))
        # the channel just before: the parser's <channel-chat>, under the name the guild's records use when there is one
        chat = [{"author": r.get("name") or r.get("author", ""), "text": r.get("text", "")} for r in recent if r.get("author") != "bot"]
        member = reg.members.get(message.author.id)  # the name the guild's records use, so "he" resolves onto a member
        recent.append({"author": state["message"]["author"], "text": text[:200],
                       **({"name": member.display_name} if member is not None and member.display_name else {})})
        if not self._listen_hour_ok(reg):
            self._listen_record(reg, message, text, None, mode, "skipped")
            return "skipped"
        with for_guild(reg.key):  # ONE request: is it for the bot, is it worth keeping, which memory answers it
            answers = await dec.ask(state, mem.questions(LISTEN_QUESTION, LISTEN_CRITERIA, cands, remember=remembering, tz=mem.guild_tz(reg)), workload="listen")
        p, p_remember, judged = mem.read_answers(answers, cands)
        if p is None:
            self._listen_record(reg, message, text, None, mode, "skipped")
            return "skipped"
        remembered: bool | None = None  # None: not asked; else whether the message was kept
        keep = remembering and p_remember is not None and p_remember >= mem.remember_at()
        if remembering and p_remember is not None and not keep:
            remembered = False
        if p >= listen_sure():
            did = "replied" if mode == "reply" else "would reply"
        elif p >= LISTEN_MAYBE:
            did = "asked" if mode == "reply" else "would ask"
        else:
            did = "quiet"
        if did == "asked":
            try:
                await message.add_reaction(LISTEN_EYES)
            except Exception as e:  # noqa: BLE001 — no Add Reactions there: stay quiet, never a reply instead
                log.warning("listen: 👀 not added in %s (%s)", cid, type(e).__name__)
                did = "quiet"
            else:
                self._listen()["asks"][message.id] = {"guild": reg.key, "channel": cid, "author": message.author.id, "text": text,
                                                      "message": message, "memory": judged, "chat": chat, "expires": time.monotonic() + LISTEN_ASK_S}
                asyncio.get_running_loop().create_task(self._listen_expire(message.id))
        held: list = []  # set when the message turned out to ask for a CHANGE: 👀 only (or a clear own absence recorded)

        async def hold(req) -> None:
            held.append(await self._listen_hold(message, reg, text, cid, req, p=p))

        try:
            if did == "replied":
                await self.plain_text(message, reg, text, cid, memory=judged, hold=hold, **({"chat": chat} if chat else {}), **answer_loop.entry_kw(reg.key, "listen"))
                if held:
                    did = "replied" if held[0] == "recorded" else "asked" if held[0] else "quiet"
        finally:
            # the capture comes AFTER the reply, the 👀 and the watch verdict (an embedding and a git commit never
            # hold up an answer); `judged` came from the recall before, so the reply saw the same memories. The
            # verdict is recorded after it, so `remembered` says whether the message was really kept.
            if keep:
                remembered = await self._remember(reg, message, text, cid, state["message"].get("replying_to", ""), p_remember)
            self._listen_record(reg, message, text, p, mode, did, remembered=remembered)
        return did

    async def listen_followup(self, message, reg) -> bool:
        """The answer to the bot's own question (2026-11-25: an officer answered the bot's "which character?" with a bare
        name and the gate scored it as chat). When the bot's last reply to this person in this channel asked them
        something (conversation.take_open_question: the ring's newest exchange has questions, younger than
        LISTEN_FOLLOWUP_S, not taken before), their next message there goes back to WHOEVER ASKED, as an @mention would —
        no decision request, no 👀, and no `hold`: it continues an exchange the bot already answered in public. The parser's
        question → plain_text(to_parser=True): straight to the parser (handle_change), never through a help verdict; the
        loop's → plain_text as an @mention. plain_text checks who may ask and act exactly as for an @mention. The question
        is taken by that one message whatever it says; a message meant for someone else (it mentions another person or a
        role, or replies to a message that isn't the bot's) and one with no words (a sticker, an attachment) only close it.
        Never in a channel the bot only watches or ignores; a listened channel logs it (did "followup", no text)."""
        cid = message.channel.id
        mode = reg.listen_mode(cid)
        if mode == "watch" or getattr(message.author, "bot", False) or reg.plain_mode(cid) == "ignore":
            return False
        # only a question the bot posted under a message here: a /gm change's private question never makes a public reply
        ex = conversation.take_open_question(reg, cid, message.author.id, window_s=LISTEN_FOLLOWUP_S, posted=True,
                                             max_depth=conversation.FOLLOW_DEPTH)  # never an endless back-and-forth
        if ex is None:
            return False
        me = getattr(self, "user", None)
        others = [u for u in (getattr(message, "mentions", None) or ()) if getattr(u, "id", None) != getattr(me, "id", -1)]
        ref = conversation.reply_to_id(message)
        if others or getattr(message, "role_mentions", None) or getattr(message, "mention_everyone", False) or (ref is not None and ref != ex.reply_message_id):
            return False  # meant for someone else: the question is closed, and the message is judged as any other
        text = mention_names(message, reg, me)
        if not text:
            return False
        if mode:  # the next decision in this channel still sees the answer as the chat before it
            recent = self._listen()["recent"].setdefault(cid, collections.deque(maxlen=LISTEN_RECENT))
            recent.append({"author": getattr(message.author, "display_name", "") or "", "text": text[:200]})
        try:  # a listened channel's answers log names it as listening, as the gate's own replies do
            await self.plain_text(message, reg, text, cid, **({"to_parser": True} if ex.asked_by == conversation.PARSER else {}),
                                  **(answer_loop.entry_kw(reg.key, "listen") if mode else {}))
        finally:
            if mode:
                self._listen_record(reg, message, text, None, mode, "followup")
        return True

    async def _remember(self, reg, message, text: str, cid: int, context: str, p: float) -> bool:
        """Keep the message as the writer's words (off the loop: an embedding and a git commit); whether it was kept."""
        uid = message.author.id
        member = reg.members.get(uid)
        author = (member.display_name if member is not None and member.display_name else None) or getattr(message.author, "display_name", "") or "someone"
        at = getattr(message, "created_at", None)
        at = at.isoformat(timespec="seconds") if at else datetime.now(timezone.utc).isoformat(timespec="seconds")
        try:
            kept = await asyncio.to_thread(mem.MEMORIES.remember, reg, channel=cid, channel_name=getattr(message.channel, "name", "") or str(cid),
                                           scope=reg.memory_mode(cid), author_id=uid, author=author, at=at, text=text, context=context, p=p,
                                           message_id=message.id)
        except Exception as e:  # noqa: BLE001 — a failed write is a warning, never a reply
            log.warning("memory: not kept in %s (%s)", cid, type(e).__name__)
            return False
        return kept is not None

    async def memory_tick(self, now: float | None = None) -> None:
        """Hourly: vectors for rows kept while the model was away (raid_scheduler.scheduler_tick). The pass runs as a
        background task in a thread: the scheduler never waits on a model download or an embedding, and a pass still
        running when the hour comes round again is left to finish (no second one)."""
        now = time.time() if now is None else now
        last = self.__dict__.setdefault("_memory_ticked", 0.0)
        if mem.MEMORIES is None or now - last < 3600:
            return
        running = self.__dict__.get("_memory_task")
        if running is not None and not running.done():
            return
        self.__dict__["_memory_ticked"] = now
        regs = [r for r in self.registries.ordered() if r.memory_channels()]
        if regs:
            self.__dict__["_memory_task"] = asyncio.get_running_loop().create_task(self._memory_pass(regs))

    async def _memory_pass(self, regs) -> None:
        try:
            await asyncio.to_thread(mem.MEMORIES.embed_missing_all, regs)
        except Exception as e:  # noqa: BLE001 — a background pass only logs
            log.warning("memory: hourly vectors failed (%s)", type(e).__name__)

    async def _recipes_migrate(self) -> None:
        """At start, per guild in a thread: Registry.migrate_recipes (idempotent — a start that matches nothing writes
        nothing and says nothing); a run that matched recipes writes one ops line."""
        from . import professions

        for reg in self.registries.ordered():
            try:
                res = await asyncio.to_thread(reg.migrate_recipes)
            except Exception as e:  # noqa: BLE001 — a start never fails on it; the next start tries again
                log.warning("recipes: migration of %s failed (%s)", reg.key, type(e).__name__)
                continue
            if res["matched"]:
                await self.ops.emit(reg.config, "info", professions.migrated_line(res))

    async def _schedules_save(self) -> None:
        """The FIRST thing setup_hook does, per guild in a thread: Registry.migrate_schedules (an older file's schedules,
        lifted at load) and raidcycle.stamp_runs (the live runs' schedule and occurrence stamps) saved in ONE commit
        (raidcycle.migrate_at_start) before the web app, the scheduler or on_ready's officer-role pass can save the
        lifted shape under theirs. The lines wait for _schedules_migrate to tell them once Discord is ready; a failure
        leaves the save to _schedules_migrate."""
        from . import raidcycle as rc

        saved = self.__dict__.setdefault("_schedules_saved", {})
        for reg in self.registries.ordered():
            try:
                saved[reg.key] = saved.get(reg.key, []) + await asyncio.to_thread(rc.migrate_at_start, reg, _start_store(self, reg))
            except Exception as e:  # noqa: BLE001 — a start never fails on it; _schedules_migrate tries again
                log.warning("schedules: early save of %s failed (%s)", reg.key, type(e).__name__)

    async def _schedules_migrate(self) -> None:
        """On ready, per guild: the lines of the save _schedules_save made, else Registry.migrate_schedules now (in a
        thread; saved once — a later start writes nothing and says nothing); one ops line when a raid moved, a warning
        per raid whose old schedules couldn't be moved (they still read from the raid; the warning says how to get out),
        one when the timing or make-up lift failed (registry.lift_failed_line), one for the schedule ids (registry.schedule_ids_line:
        each schedule renamed, by its name, and each regular spot dropped), and one warning naming any stored schedule that can't be read (left in the file, skipped by every read)."""
        from . import raidcycle as rc
        from .registry import schedule_ids_line

        saved = self.__dict__.get("_schedules_saved") or {}
        for reg in self.registries.ordered():
            lines = saved.pop(reg.key, [])
            try:
                lines = lines + await asyncio.to_thread(rc.migrate_at_start, reg, _start_store(self, reg))
            except Exception as e:  # noqa: BLE001 — a start never fails on it; the next start tries again
                log.warning("schedules: migration of %s failed (%s)", reg.key, type(e).__name__)
            try:  # Jon, 2026-12-14: the lock only closes signups — the extras off everywhere, once (its own commit)
                off = await asyncio.to_thread(rc.reset_lock_extras, reg, _start_store(self, reg))
                if off:
                    log.info("[%s] lock extras turned off on %s", reg.key, ", ".join(off))
            except Exception as e:  # noqa: BLE001 — a start never fails on it; the next start tries again
                log.warning("lock extras: reset of %s failed (%s)", reg.key, type(e).__name__)
            if lines:
                await self.ops.emit(reg.config, "info", f"Schedules are now stored at guild level: {' · '.join(lines)}.")
            timing, reg.timing_saved = list(getattr(reg, "timing_saved", None) or []), []
            for line in timing:  # the raid-level sheet timing moved onto each schedule (registry.lift_timing): once
                await self.ops.emit(reg.config, "info", line)
            ids, reg.ids_saved = list(getattr(reg, "ids_saved", None) or []), []
            if ids:  # phase 3: schedule ids made unique, `default` named, regulars keyed by id (registry.lift_schedule_ids)
                regulars = any(reg.regulars(s["id"]) for s in reg.all_schedules())
                await self.ops.emit(reg.config, "info", schedule_ids_line(ids, regulars=regulars))
            refused, reg.schedules_refused = list(getattr(reg, "schedules_refused", None) or []), []
            for line in refused:  # one per raid left under its raid (it still reads as before)
                await self.ops.emit(reg.config, "warn", line)
            failed, reg.lift_failed = list(getattr(reg, "lift_failed", None) or []), []
            for line in failed:  # a timing or make-up lift that failed at load: the file kept as it was (one line per guild)
                await self.ops.emit(reg.config, "warn", line)
            unread, reg.schedules_unread = list(getattr(reg, "schedules_unread", None) or []), []
            if unread:
                await self.ops.emit(reg.config, "warn", f"Schedules that can't be read are left in guild.yaml and skipped: {' · '.join(unread)}.")

    async def _start_migrations(self) -> None:
        """The start's migrations in order: recipes, then schedules."""
        await self._recipes_migrate()
        await self._schedules_migrate()

    def _memory_rebuild(self) -> None:
        """At start, in a thread: the index from the rows, then the model once (seconds) when any guild remembers."""
        if mem.MEMORIES is None:
            return
        regs = self.registries.ordered()
        for reg in regs:
            try:
                mem.MEMORIES.rebuild(reg)
            except Exception as e:  # noqa: BLE001
                log.warning("memory: rebuild failed for %s (%s)", reg.key, type(e).__name__)
        try:
            mem.MEMORIES.warm(regs)
        except Exception as e:  # noqa: BLE001
            log.warning("memory: warm-up failed (%s)", type(e).__name__)

    async def _listen_hold(self, message, reg, text: str, cid: int, req, p: float | None = None) -> bool | str:
        """An overheard message that would CHANGE something (an absence, an answer): the bot posts nothing — it adds 👀
        and keeps the parsed request; the writer's click within the window shows the proposed change with Apply /
        Cancel, as an @mention would have (the owner, 2026-11-21: a member chatting about their weekend got a public
        confirm card, then "Expired"). No click: the 👀 comes off and nothing was said. False when the 👀 can't be added
        (then the bot stays quiet). The one exception (Jon, 2026-12-12): the writer's own absence with its days, scored
        at or above LISTEN_SELF_ABSENCE, is recorded at once (_listen_self_absence) — "recorded"."""
        if await self._listen_self_absence(message, reg, text, cid, req, p):
            return "recorded"
        try:
            await message.add_reaction(LISTEN_EYES)
        except Exception as e:  # noqa: BLE001 — no Add Reactions there: stay quiet, never a card instead
            log.warning("listen: 👀 not added in %s (%s)", cid, type(e).__name__)
            return False
        self._listen()["asks"][message.id] = {"guild": reg.key, "channel": cid, "author": message.author.id, "text": text, "message": message,
                                              "req": req, "expires": time.monotonic() + LISTEN_ASK_S}
        asyncio.get_running_loop().create_task(self._listen_expire(message.id))
        return True

    async def _listen_self_absence(self, message, reg, text: str, cid: int, req, p: float | None) -> bool:
        """An overheard absence the writer gives for themselves ("I am out Dec 29", "out Feb 16 and 18"): only absence ops
        naming the writer, each with its first day, nothing left to ask, scored at or above LISTEN_SELF_ABSENCE and allowed
        for them here, are applied now — the same verb as /me absent add (configops.apply_async) — and answered with one
        line and an Undo button per absence only they can press (AbsenceButton "undo"). Days already on file are said, not
        written again ("Reminder I am out …"). Anything else, or a refusal, is False: the 👀 hold as before."""
        if p is None or p < LISTEN_SELF_ABSENCE or req is None or req.kind != "change" or req.questions or not req.ops:
            return False
        uid = message.author.id
        ops = [op.model_copy() for op in req.ops]
        if len(ops) > 5 or any(op.op != "absence" or not op.start for op in ops):  # 5 = the Undo buttons one row holds
            log.info("listen: own absence held in %s (not only dated absences)", cid)
            return False
        for op in ops:
            # "I am out Dec 21" leaves the member empty: an empty member is the writer (bind_self pins it to their
            # mention), so the record is looked up from that, never from the parser's guess at a name (2026-12-17)
            group, bad = configops.bind_self(reg, op, uid)
            m = configops._member(reg, op.member)
            if group != "self" or bad is not None or m is None or m.discord_id != uid:
                log.info("listen: own absence held in %s (not the writer's own record)", cid)
                return False
        officer, role_ids = await self.plain_identity(reg, message.author)
        raids = self.raids.store(reg) if getattr(self, "raids", None) is not None else None
        allowed, refused = configops.authorize(reg, [op.model_copy() for op in ops], uid, officer=officer, role_ids=role_ids, channel=cid, raids=raids)
        if refused or len(allowed) != len(ops):
            log.info("listen: own absence held in %s (not allowed here)", cid)
            return False

        def on_file(op):  # one absence already covering all of its days
            return next((a for a in reg.members[uid].absences if a.start <= op.start and (op.end or op.start) <= a.end), None)

        said, new, lines = [], [], []  # the absences the reply names, the ones written now, their change lines
        try:
            for op in ops:
                if on_file(op) is None:
                    reg.check_absence(m, op.start, op.end, op.reason)  # days the registry refuses (an overlap) stay held, before anything is written
            for op in ops:
                a = on_file(op)
                if a is None:
                    lines.append(await configops.apply_async(reg, op, m.display_name, True, self.policies.store(reg), bot=self, by_id=uid,
                                                             channel_id=cid, self_id=uid, answered_in=cid))  # the reply below says it here
                    a = on_file(op)
                    new.append(a)
                if a not in said:
                    said.append(a)
        except Exception as e:  # noqa: BLE001
            log.warning("listen: own absence not recorded in %s (%s)", cid, type(e).__name__)
            if not new:  # nothing was written: the 👀 hold takes it from here
                return False
        spans = join_words([reg.span_label(a.start, a.end) for a in said])
        reply = f"Got it, you're out {spans}." if new else f"You're already marked out {spans}."
        kw = {}
        if new:
            kw["view"] = undo_absences_view(reg, uid, new)
        try:
            sent = await message.reply(reply, allowed_mentions=discord.AllowedMentions.none(), **kw)
        except Exception as e:  # noqa: BLE001 — recorded either way; the absences card and the Me page show it
            log.warning("listen: own absence reply not posted in %s (%s)", cid, type(e).__name__)
            sent = None
            if cid == reg.config.absences_channel_id:  # the lines the reply stood in for
                for a in new:
                    await self.absence_line(reg, m, a)
        conversation.remember(reg, cid, uid, text, reply, [], message_id=getattr(message, "id", None),
                              reply_message_id=getattr(sent, "id", None))
        if lines:
            await self.ops.emit(reg.config, "info", f"{m.display_name} plain-text change in <#{cid}>: {'; '.join(lines)}")
        return True

    async def _listen_expire(self, message_id: int, delay: float | None = None) -> None:
        """The window closed with no click from the writer: forget the ask and take the bot's own 👀 off the message, so
        a 👀 still on a message is one that still works. A click in time already popped the ask: nothing to do. A
        restart forgets the asks it held; their 👀 stay (the writer's click then does nothing — the one gap)."""
        await asyncio.sleep(LISTEN_ASK_S if delay is None else delay)
        ask = self._listen()["asks"].pop(message_id, None)
        me = getattr(self, "user", None)
        if ask is None or me is None:
            return
        try:
            await ask["message"].remove_reaction(LISTEN_EYES, me)
        except Exception as e:  # noqa: BLE001 — the message is gone, or Discord is unreachable: nothing to take off
            log.warning("listen: 👀 not removed in %s (%s)", ask["channel"], type(e).__name__)

    async def _listen_officer(self, reg, payload) -> bool:
        """Whether an officer of the guild made this reaction (never the bot's own 👀, nor another bot's)."""
        who = getattr(payload, "member", None)
        if reg is None or who is None or getattr(who, "bot", False):
            return False
        return (await self.plain_identity(reg, who))[0]

    async def on_raw_reaction_add(self, payload) -> None:
        """The writer, or an officer (Jon, 2026-12-29), clicked the bot's 👀 within its window: the message goes to
        plain_text as an @mention from its WRITER would (what it may read and change is theirs; an officer may press Apply
        on the diff, as on any). Anyone else's reaction does nothing. The bot's 👀 stays on an answered message as the mark of what it answered."""
        if str(payload.emoji) != LISTEN_EYES:
            return
        self._listen_purge()
        asks = self._listen()["asks"]
        ask = asks.get(payload.message_id)
        if ask is None:
            return
        reg = self.registries.by_key.get(ask["guild"])
        if payload.user_id != ask["author"] and not await self._listen_officer(reg, payload):
            return
        if asks.pop(payload.message_id, None) is None:  # two clicks at once: the first one took it
            return
        if reg is None or reg.listen_mode(ask["channel"]) != "reply":
            return  # listening was turned off (or to watch) since the 👀
        if ask.get("req") is not None:  # a held change (_listen_hold): the diff with Apply / Cancel, now that they asked
            await handle_change(ask["message"], reg, self.policies.store(reg), self.ctx.provider, self.ops, ask["text"], bot=self,
                                channel=ask["channel"], req=ask["req"], **answer_loop.entry_kw(reg.key, "listen"))
            return
        clicked = self._listen()["clicked"]  # a 👀 click is a deliberate ask: never an untagged follow-up (listen_replied)
        clicked.add(payload.message_id)
        try:
            await self.plain_text(ask["message"], reg, ask["text"], ask["channel"], memory=ask.get("memory"), **({"chat": ask["chat"]} if ask.get("chat") else {}),
                                  **answer_loop.entry_kw(reg.key, "listen"))
        finally:
            clicked.discard(payload.message_id)


class OibotGM(ListenMixin, FeedMixin, LootSurfaceMixin, LootMixin, LootLogMixin, RaidMixin, RaidSchedulerMixin, PoolMixin, AbsencesMixin, SetupMixin, HelpMixin, NewsMixin, ChangelogMixin, discord.Client):
    ico = staticmethod(ico)

    async def post_application(self, reg, a) -> str:
        """The application review card, for /apply and the apply wizard (one implementation)."""
        from .discord_registry import post_application

        return await post_application(self, reg, a)

    async def decide_application(self, reg, discord_id: int, accept: bool, by: str, note: str | None, *, by_id: int | None = None,
                                 via: str = "discord") -> str:
        """Accept or decline an open application: registry decide, the member role (D31), DM the applicant, update the
        review card, ONE ops line (audited with `via` / `by_id`). The one path for the card's buttons, /roster applicant,
        the web and MCP. Returns the verdict line; raises RegistryError when there is no open application ("Already
        declined by X"). Never removes anyone from the server."""
        from .discord_registry import settle_application

        return await settle_application(self, reg, discord_id, accept, by, note, by_id=by_id, via=via)

    async def refresh_registration_card(self, reg) -> bool:
        """The registration card edited in place after a recruitment change (and given the Apply button)."""
        from .discord_registry import refresh_registration_card

        return await refresh_registration_card(self, reg)

    async def close(self) -> None:
        """Shutdown: send the puppet digests still waiting in their quiet window (the tester's one DM per batch — lost
        at a restart otherwise), push any unpushed data-repo commits, stop the feed listener, then disconnect. Every
        step is bounded, so a stopping bot always lets go of its ports (launchd waits ExitTimeOut, then kills it).
        First the verbs' Discord edits still running behind an answer (RaidMixin.finish_later) get a few seconds; any
        left are logged by event."""
        try:
            await self.finish_pending(timeout=5)
        except Exception as e:  # noqa: BLE001 — the verbs are written; only their Discord edits are behind
            log.warning("shutdown: pending Discord edits not awaited: %s", type(e).__name__)
        try:
            await asyncio.wait_for(self.flush_puppet_digests(), timeout=5)
        except Exception as e:  # noqa: BLE001 — the test feed still has each DM until the process ends
            log.warning("shutdown: puppet digests not sent: %s", type(e).__name__)
        try:
            if STORE is not None:
                await asyncio.wait_for(asyncio.to_thread(STORE.flush), timeout=20)
        except Exception as e:  # noqa: BLE001 — the commits stay local; the next start pushes them
            log.warning("shutdown push skipped: %s", type(e).__name__)
        try:
            if self.feed is not None:
                await asyncio.wait_for(self.feed.stop(), timeout=5)
        except Exception as e:  # noqa: BLE001
            log.warning("feed listener stop: %s", type(e).__name__)
        finally:
            await super().close()

    def __init__(self, ctx: GuildContext, test_guild: int | None):
        intents = discord.Intents.default()
        intents.message_content = True  # channel chat → roster changes / loot feedback
        # member text and names are data: never let them ping @everyone / roles through the bot
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none())
        self.ctx = ctx
        self.tree = app_commands.CommandTree(self)
        self.test_guild = test_guild
        self.events: dict[tuple[str, str], LootSession] = load_events()  # loot sessions by (guild key, session id)
        self.contexts: dict = {}  # guild key -> RegistryLootContext (lazy, one per guild; reload() after an import)
        for s in self.events.values():
            self.loot_index(s)  # + the by-thread map event_for reads
        # the guilds: registry, officer tools, ops feed
        self.ops = Ops(self)
        self.registries = Guilds(_store(), ROOT)
        register_commands(self.tree, self.registries, self.ops, ico)
        self.raids = RaidContext(self.registries)
        register_raid_commands(self.tree, self.registries, self.ops, self)
        self.policies = PolicyContext(self.registries)
        register_policy_commands(self.tree, self.registries, self.ops, self, self.policies)
        register_help_commands(self.tree, self.registries, self.ops, self)
        self._check_descriptions()

    def _check_descriptions(self) -> None:
        """Discord rejects the whole sync when one description exceeds 100 chars; fail here with the name instead."""
        bad = []

        def walk(cmd, path=""):
            name = f"{path} {cmd.name}".strip()
            subs = getattr(cmd, "commands", None)
            if subs:
                for c in subs:
                    walk(c, name)
            elif len(cmd.description or "") > 100:
                bad.append(f"/{name} ({len(cmd.description)})")

        for c in self.tree.get_commands():
            walk(c)
        if bad:
            raise SystemExit("command descriptions over 100 chars: " + ", ".join(bad))
        self.add_dynamic_items(SignupButton, TeamButton, FillButton, PlaceButton, RunButton, RegisterButton, ApplicationButton, GuideSelect, AbsenceButton, ProposalButton, CfgApplyButton,
                               LootButton, LootPick, LootStartButton, LootWishButton, TestAnswerButton, AppealButton, TimesButton, DmOkButton)
        self.tree.on_error = self._on_command_error

    async def _on_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        # the guild the command resolved to (need() tags it), else the server's own (strict), else — a DM that failed before
        # need() ran — the only guild, as with one guild before; with several, the log only. Never a guess, never a prompt.
        # After the DM server picker (guild_routing.pick) the original carries the chosen key AND the press: the apology
        # answers the press, which the command was answering (else Discord shows "This interaction failed" on it).
        extras = getattr(interaction, "extras", None) or {}
        key = extras.get("guild")
        target = extras.get("press") or interaction
        if key:
            reg = self.registries.by_key.get(key)
        elif interaction.guild_id:
            reg = self.registries.for_guild(interaction.guild_id)
        else:
            reg = self.registries.only()
        cmd = interaction.command.qualified_name if interaction.command else "?"
        msg = f"`/{cmd}` by {interaction.user.display_name}: {type(error).__name__}: {str(error)[:200]}"
        if reg:
            await self.ops.emit(reg.config, "error", msg, exc=error)
        else:
            print("[ops:error]", msg)
        try:
            text = configops.GENERIC_ERROR
            if target.response.is_done():
                await target.followup.send(text, ephemeral=True)
            else:
                await target.response.send_message(text, ephemeral=True)
        except Exception:  # noqa: BLE001
            pass

    async def ensure_emojis(self) -> None:
        """Upload class/role badges as application emojis once; map names → emoji strings."""
        try:
            existing = {e.name: e for e in await self.fetch_application_emojis()}
        except Exception as e:  # noqa: BLE001
            print(f"application emojis unavailable: {e}")
            return
        wanted = {f"class_{c.lower()}": ("class", c) for c in render.CLASS} | {f"role_{r}": ("role", r) for r in render.ROLE_COLOUR}
        buff_defs = {}
        for reg in self.registries.ordered() + [self.ctx]:
            for b in reg.profile.party_buffs():
                buff_defs[b.id] = (b.abbr, b.colour)
        wanted |= {f"buff_{bid}": ("buff", bid) for bid in buff_defs}
        for name, (kind, key) in wanted.items():
            em = existing.get(name)
            if em is None:
                try:
                    png = render.class_badge_png(key) if kind == "class" else render.role_badge_png(key) if kind == "role" else render.buff_badge_png(*buff_defs[key])
                    em = await self.create_application_emoji(name=name, image=png)
                except Exception as e:  # noqa: BLE001
                    print(f"emoji {name}: {e}")
                    continue
            EMOJI[name] = str(em)
        print(f"emojis ready: {len(EMOJI)}")
        await self.ensure_icon_emojis(existing)

    async def ensure_icon_emojis(self, existing: dict) -> None:
        """The profile's Blizzard icons (classes, roles, specs, buff art) as app emojis so sheets and cards show real art."""
        import httpx

        icon_dir = Path(__file__).resolve().parents[2] / "out" / "icons"
        icon_dir.mkdir(parents=True, exist_ok=True)
        wanted: dict[str, str] = {}
        for reg in self.registries.ordered():
            ic = reg.profile.icons
            for kind, key_map in (("class", ic.get("classes", {})), ("role", ic.get("roles", {})), ("spec", ic.get("specs", {}))):
                for key, name in key_map.items():
                    ICON_NAMES[kind][key] = name
                    wanted[name] = name
            for b in reg.profile.buffs:
                if b.art:
                    ICON_NAMES["buff"][b.id] = b.art
                    wanted[b.art] = b.art
        n_new = 0
        async with httpx.AsyncClient(timeout=10) as hc:
            for name in wanted:
                ename = ("ic_" + name)[:32]
                em = existing.get(ename)
                if em is None:
                    f = icon_dir / f"{name}.jpg"
                    if not f.exists():
                        try:
                            r = await hc.get(f"https://render.worldofwarcraft.com/us/icons/56/{name}.jpg")
                            if r.status_code != 200:
                                continue
                            f.write_bytes(r.content)
                        except httpx.HTTPError:
                            continue
                    try:
                        em = await self.create_application_emoji(name=ename, image=f.read_bytes())
                        n_new += 1
                    except Exception as e:  # noqa: BLE001
                        print(f"icon emoji {ename}: {e}")
                        continue
                ICON_EMOJI[name] = str(em)
        print(f"icon emojis ready: {len(ICON_EMOJI)} ({n_new} uploaded)")

    async def cached_member(self, guild, uid: int, max_age: float = 300):
        """A guild member by id without the privileged members intent: the gateway cache first, else one REST
        fetch per (guild, uid) per `max_age` seconds — misses (left the server, 404) are cached too, so a
        page that polls or a scanner can't turn into a stream of fetches."""
        if guild is None:
            return None
        m = guild.get_member(uid)
        if m is not None:
            note = getattr(self, "note_membership", None)
            if note is not None:
                note(guild.id, uid, True)  # in the gateway's cache: in the server (a left_at from before is cleared)
            return m
        cache: dict[tuple[int, int], tuple[float, object]] = self.__dict__.setdefault("_member_cache", {})
        key = (guild.id, uid)
        hit = cache.get(key)
        now = time.time()
        if hit and now - hit[0] < max_age:
            return hit[1]
        gone: set[tuple[int, int]] = self.__dict__.setdefault("_member_gone", set())  # misses that were Discord's own 404
        # a fetch Discord didn't answer (5xx, rate limit, network) is NOT an answer: it is never cached as "not a
        # member" (that would read as 'unknown' — a 503 on the web — for max_age); it is only throttled for a few seconds
        blips: dict[tuple[int, int], float] = self.__dict__.setdefault("_member_blip", {})
        b = blips.get(key)
        if b is not None and now - b < min(max_age, MEMBER_BLIP_RETRY_S):
            return None
        try:
            m = await guild.fetch_member(uid)
        except Exception as e:  # noqa: BLE001 — not a member (404) or transient
            if not isinstance(e, discord.NotFound):
                gone.discard(key)
                if len(blips) > 4096:
                    blips.clear()
                blips[key] = now
                return None
            m = None
            gone.add(key)
        else:
            gone.discard(key)
        note = getattr(self, "note_membership", None)  # SetupMixin: Discord's own answer keeps Member.left_at true (§3.3 D)
        if note is not None:
            note(guild.id, uid, m is not None)
        blips.pop(key, None)
        if len(cache) > 4096:  # bounded: drop what has aged out
            for k in [k for k, (t, _) in cache.items() if now - t >= max_age]:
                cache.pop(k, None)
                gone.discard(k)
        cache[key] = (now, m)
        last = self.__dict__.setdefault("_member_last_yes", {})  # §2.9: a last-known "yes" for reads while Discord is unsure
        if m is not None:
            if len(last) > 4096:
                last.clear()
            last[key] = (now, m)
        else:
            last.pop(key, None)  # Discord said no: not a member any more
        return m

    async def list_members(self, guild) -> list | None:
        """Every member of `guild` from Discord's list-members endpoint — REST, paginated by id. The endpoint itself needs
        no privileged intent (only the library's `fetch_members` wrapper insists on one), so a server of a few hundred is
        one request. None when this client has no HTTP session (a bare test client)."""
        http, state = getattr(self, "http", None), getattr(self, "_connection", None)
        if http is None or state is None:
            return None
        out, after = [], None
        while True:
            page = await http.get_members(guild.id, 1000, after)
            out.extend(discord.Member(data=d, guild=guild, state=state) for d in page)
            if len(page) < 1000:
                return out
            after = int(page[-1]["user"]["id"])

    async def refresh_members(self, guild, max_age: float = MEMBERS_LIST_AGE_S, *, wait: bool = True) -> bool:
        """One snapshot of the whole server feeds `cached_member` for everyone (design §5.58, performance): the list
        request stamps every member into the cache and the last-known "yes", and every registered member the list left
        out is Discord's own "not in the server" (note_membership marks left_at) — so a page that shows all members costs
        one request instead of one per member, and the hourly sweep covers the server in one go. A snapshot fresher than
        `max_age` stands as it is. `wait` False: a stale snapshot is refreshed in the background while the caller reads the
        one it has (§2.9: reads go on) — only a server's very first snapshot is awaited. Concurrent callers share one
        request. Returns whether a snapshot stands; False = Discord didn't answer and there is none yet (the caller's
        per-member lookups then do what they always did). MEMBERSHIP_LISTENERS fire when the registered members' presence
        or roles differ from the previous snapshot."""
        if guild is None or getattr(self, "list_members", None) is None:
            return False
        stamps: dict[int, float] = self.__dict__.setdefault("_members_listed", {})
        if guild.id in stamps and time.time() - stamps[guild.id] < max_age:
            return True
        inflight: dict[int, asyncio.Future] = self.__dict__.setdefault("_members_inflight", {})
        task = inflight.get(guild.id)
        if task is None or task.done():
            task = asyncio.ensure_future(self._snapshot_members(guild))
            inflight[guild.id] = task
        if not wait and guild.id in stamps:
            return True
        return await asyncio.shield(task)

    def server_people(self, guild) -> list[tuple[int, str]] | None:
        """Everyone in `guild` as of the last snapshot (refresh_members), bots left out: [(Discord id, the name the server
        shows)] — the Members page's Add a member list. None while no snapshot stands. A member fetched on their own since
        the snapshot counts; an entry older than the snapshot (someone the list no longer holds) does not."""
        listed = self.__dict__.get("_members_listed", {}).get(getattr(guild, "id", None))
        if listed is None:
            return None
        out = []
        for (gid, uid), (at, m) in list(self.__dict__.get("_member_cache", {}).items()):
            if gid == guild.id and m is not None and at >= listed and not getattr(m, "bot", False):
                out.append((int(uid), str(getattr(m, "display_name", None) or getattr(m, "name", None) or uid)))
        return out

    async def _snapshot_members(self, guild) -> bool:
        """The list request and what it feeds (refresh_members). Never raises: a list Discord didn't answer changes nothing."""
        try:
            members = await self.list_members(guild)
        except Exception as e:  # noqa: BLE001 — rate limit, 5xx, network: not an answer
            log.warning("members list for server %s: %s", guild.id, e)
            return False
        if members is None:
            return False
        now = time.time()
        cache = self.__dict__.setdefault("_member_cache", {})
        gone: set = self.__dict__.setdefault("_member_gone", set())
        last = self.__dict__.setdefault("_member_last_yes", {})
        blips = self.__dict__.setdefault("_member_blip", {})
        note = getattr(self, "note_membership", None)
        present = {}
        for m in members:
            key = (guild.id, m.id)
            cache[key] = last[key] = (now, m)
            gone.discard(key)
            blips.pop(key, None)
            present[m.id] = m
        regs = getattr(self, "registries", None)
        reg = regs.for_guild(guild.id) if regs is not None else None
        shape: dict[int, tuple | None] = {}
        for mem in (reg.members.values() if reg is not None else ()):
            if mem.test:
                continue
            uid = mem.discord_id
            m = present.get(uid)
            if m is None:  # registered, not in the list: Discord's own "not in the server", as a 404 would be
                key = (guild.id, uid)
                cache[key] = (now, None)
                gone.add(key)
                last.pop(key, None)
                blips.pop(key, None)
            if note is not None:
                note(guild.id, uid, m is not None)
            shape[uid] = tuple(sorted(r.id for r in getattr(m, "roles", None) or [])) if m is not None else None
        self.__dict__.setdefault("_members_listed", {})[guild.id] = now
        shapes = self.__dict__.setdefault("_members_shape", {})
        if reg is not None and shapes.get(guild.id) is not None and shapes[guild.id] != shape:
            for fn in list(MEMBERSHIP_LISTENERS):
                try:
                    fn(reg.key)
                except Exception:  # noqa: BLE001 — a listener never breaks the snapshot
                    log.exception("membership listener failed")
        shapes[guild.id] = shape
        return True

    def saw_member(self, guild_id: int | None, member) -> None:
        """Evidence beats the cache: a message or an interaction someone made inside a server proves they are in it now,
        so a cached 404 ("left", or "not yet joined") for that server is dropped at once — DM routing (guilds_of) and the
        web read the fresh answer instead of waiting out max_age."""
        uid = getattr(member, "id", None)
        if not guild_id or uid is None:
            return
        key = (guild_id, uid)
        self.__dict__.setdefault("_member_gone", set()).discard(key)
        note = getattr(self, "note_membership", None)
        if note is not None:
            note(guild_id, uid, True)  # back in the server: a left_at is cleared
        cache = self.__dict__.setdefault("_member_cache", {})
        if isinstance(member, discord.Member):
            cache[key] = (time.time(), member)
        else:
            cache.pop(key, None)

    async def on_interaction(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id:  # a listener only: the tree and the views answer the interaction itself
            self.saw_member(interaction.guild_id, interaction.user)
        if interaction.type == discord.InteractionType.modal_submit:
            # a loot reason box opened before a restart (no live Modal claims it): its persistent `lootmodal.<gk>:…` id
            # carries everything the submit needs, so it is the same write as a live one (design §2.9)
            from .flows_loot import loot_modal_raw

            try:
                await loot_modal_raw(interaction)
            except Exception:  # noqa: BLE001
                log.exception("loot modal (restart path) failed")

    # ---- several guilds (design §5.32)
    async def claim_guild(self, guild, owner_id: int, profile: str, by) -> "object":
        """Make an unconfigured Discord server a guild (the claim wizard's Confirm): the folder and its commit in a
        worker thread, then served ON THE LOOP (copy-on-write add), hooked up like boot (guild_added), announced to the
        HOST's superusers (OIBOT_SUPERUSERS — they run the bot and can act on it: the Public Bot switch, the shared LLM
        budget); another guild's owner is never DMed about someone else's server (the DM rule), the ops line stays.
        Raises RegistryError when the server is configured or a claim is in flight."""

        if guild is None:
            raise RegistryError("Invite the bot to this server first.")
        reg = await asyncio.to_thread(self.registries.create, guild, owner_id, profile, (self.ctx.guild_key,))
        self.registries.add(reg)
        await self.guild_added(reg)
        who = getattr(by, "display_name", None) or str(by)
        line = f"guild created for {guild.name} by {who}; owner <@{owner_id}> · profile {reg.profile.label}"
        await self.ops.emit(reg.config, "warn", line)  # no ops channel yet: the log (and the new guild's ring)
        for other in self.registries.ordered():  # S-01: every other guild's ops channel hears it — an ops line, never a DM to its owner (D44)
            if other is not reg:
                await self.ops.emit(other.config, "info", f"the bot now also serves another server: {guild.name} (shares the bot's LLM budget)")
        claimer = getattr(by, "id", None)
        for oid in sorted(superusers()):  # the bot host learns at once that a new server is served (K5)
            if claimer is not None and int(claimer) == oid:
                continue  # they claimed it themselves: nothing to act on
            try:
                user = self.get_user(oid) or await self.fetch_user(oid)
                await user.send(f"🆕 The bot now also serves **{discord.utils.escape_markdown(str(guild.name))}**, claimed by {discord.utils.escape_markdown(who)}, "
                                f"owner <@{owner_id}>. It shares this bot's LLM budget. If you didn't expect this, check that Public Bot is off in the Discord Developer Portal.")
            except Exception as e:  # noqa: BLE001 — closed DMs: the log line stays
                log.warning("claim DM to owner %s failed: %s", oid, e)
        return reg

    # ---- the bot added to / removed from servers (design §3.5 O-01 / S-05 / S-06; §5.46)
    def host_ids(self) -> list[int]:
        """Who the host-facing DMs go to: the superusers (OIBOT_SUPERUSERS — they run the bot). With none configured, the
        owner of the ONE guild the process serves (effectively the host); with several and no superusers, nobody — a
        guild's owner can't act on another server, its .env or its invite (the DM rule): the process log carries it."""
        ids = sorted(superusers())
        if ids:
            return ids
        regs = list(self.registries.ordered())
        if len(regs) == 1 and regs[0].config.owner_discord_id:
            return [int(regs[0].config.owner_discord_id)]
        return []

    async def on_guild_join(self, guild) -> None:
        """Added to a server. A server whose guild was parked (the bot was removed, now back) is served again at once.
        Otherwise ONE DM to the host (host_ids): it isn't a guild yet — `/gm config owner` there claims it — and the
        server-wide permissions the invite should have given and didn't (perms.missing_for). The host must act (claim it
        or remove the bot), so the DM rule allows it; nobody else is told (no superusers and several guilds: the process
        log and the Host card's list of servers that aren't guilds only)."""
        from . import perms

        perms.CLIENT = self
        if await self.reattach(guild, "on_guild_join"):
            return
        if self.registries.for_guild(guild.id) is not None:
            return
        missing = perms.missing_for(guild)
        name = discord.utils.escape_markdown(str(getattr(guild, "name", guild.id)))
        text = (f"🆕 I was added to **{name}**. It isn't a guild yet. `/gm config owner` there claims it."
                + (f" Missing permissions: {perms.words(missing)}. Re-invite me with the link on the Config page's Host card." if missing else " Permissions: all there."))
        hosts = self.host_ids()
        if not hosts:
            log.warning("added to server %s (%s), not a guild yet; no OIBOT_SUPERUSERS to tell", getattr(guild, "name", "?"), guild.id)
        for uid in hosts:
            try:
                user = self.get_user(uid) or await self.fetch_user(uid)
                await user.send(text[:1990])
            except Exception as e:  # noqa: BLE001 — closed DMs: the log line stays
                log.warning("join DM to %s failed: %s", uid, e)
        log.info("added to server %s (%s); not a guild yet", getattr(guild, "name", "?"), guild.id)

    async def on_guild_available(self, guild) -> None:
        """A server came (back) into view — at startup for every server, after an outage for one: a parked guild whose
        server this is, is served again."""
        from . import perms

        perms.CLIENT = self
        await self.reattach(guild, "on_guild_available")

    async def reattach(self, guild, by: str) -> object | None:
        """Serve a parked guild again when the bot is in its server (Guilds.attach_server), hooked up like a claim, and
        say so on its ops channel. None when no parked guild has that server."""
        if getattr(guild, "unavailable", False):
            return None
        reg = self.registries.attach_server(guild.id, by)
        if reg is None:
            return None
        await self.guild_added(reg)
        await self.ops.emit(reg.config, "warn", f"the bot is back in {getattr(guild, 'name', 'the server')}: {reg.config.name} is served again (events, the scheduler, the site)")
        return reg

    async def on_guild_remove(self, guild) -> None:
        """Removed from a server (kicked, banned, or the server deleted). An OUTAGE is not a removal (`guild.unavailable`):
        nothing is parked then. Otherwise the guild is detached (Guilds.detach: config.detached_at, out of routing, the
        scheduler, the feed, the picker, the homepage; pending DMs stop — send_member_card refuses a detached guild) and
        one ops error line is written (its error alert goes to the guild's error_dm_ids — the owner runs it)."""
        if getattr(guild, "unavailable", False):
            return
        reg = self.registries.for_guild(guild.id)
        if reg is None:
            return
        self.registries.detach(reg.key, "on_guild_remove")
        await self.ops.emit(reg.config, "error", f"the bot was removed from {getattr(guild, 'name', 'the server')}: {reg.config.name} is parked. Nothing opens, "
                                                 "no DMs go out, the site no longer lists it. Invite the bot back to that server and it is served again "
                                                 "(nothing was deleted).")

    async def on_member_remove(self, member) -> None:
        """Someone left a configured server: their record gets `left_at` (Registry.member_left) — officers see "left the
        server" on the Members page and may Remove record (D29: never the member themselves). No notice, no DM. This event
        needs the privileged members intent, which the bot doesn't request: in production `left_at` comes from Discord's
        own 404 in `cached_member` (SetupMixin.note_membership) and the hourly sweep (SetupMixin.sweep_left)."""
        reg = self.registries.for_guild(getattr(getattr(member, "guild", None), "id", None))
        if reg is None or member.id not in reg.members:
            return
        await asyncio.to_thread(reg.member_left, member.id, True)

    async def on_member_join(self, member) -> None:
        """Back in the server: `left_at` is cleared (the record was kept)."""
        reg = self.registries.for_guild(getattr(getattr(member, "guild", None), "id", None))
        if reg is None or member.id not in reg.members or not reg.members[member.id].left_at:
            return
        await asyncio.to_thread(reg.member_left, member.id, False)

    async def guild_added(self, reg) -> None:
        """Hook a guild claimed at run time up the way boot does: analytics listener, officer roles, guild-scoped command
        sync (development mode), and the icons of a game profile no loaded guild used before. The raid/policy stores
        are lazy and the web reads Guilds live, so nothing restarts."""
        self.attach_pool_listener(reg)
        await self.resolve_officer_roles(reg)
        if os.environ.get("OIBOT_COMMAND_SCOPE", "global") == "guild":
            try:
                obj = discord.Object(id=int(reg.config.discord_guild_id))
                self.tree.copy_global_to(guild=obj)
                await self.tree.sync(guild=obj)
            except Exception as e:  # noqa: BLE001 — the claim stands; a restart syncs it
                log.warning("command sync for %s failed: %s", reg.key, e)
        if reg.profile.name not in {r.profile.name for r in self.registries.ordered() if r is not reg}:
            try:
                existing = {e.name: e for e in await self.fetch_application_emojis()}
                await self.ensure_icon_emojis(existing)
                self.check_emoji_conflicts()
            except Exception as e:  # noqa: BLE001 — icons fall back to the generated badges
                log.warning("icon emojis for %s: %s", reg.profile.name, e)

    def check_emoji_conflicts(self) -> list[str]:
        """App emoji names are shared by every loaded profile: warn when two profiles map one icon name to different art."""
        seen: dict[tuple[str, str], tuple[str, str]] = {}
        out = []
        for reg in self.registries.ordered():
            ic = reg.profile.icons
            pairs = [(kind, key, name) for kind, km in (("class", ic.get("classes", {})), ("role", ic.get("roles", {})), ("spec", ic.get("specs", {}))) for key, name in km.items()]
            pairs += [("buff", b.id, b.art) for b in reg.profile.buffs if b.art]
            for kind, key, name in pairs:
                prev = seen.setdefault((kind, key), (name, reg.profile.name))
                if prev[0] != name and prev[1] != reg.profile.name:
                    out.append(f"{kind} {key}: {prev[1]} uses {prev[0]}, {reg.profile.name} uses {name}")
        for line in out:
            log.warning("emoji conflict between profiles — %s", line)
        return out

    async def dm_guild(self, message: discord.Message):
        """Which guild a plain DM is about: the only one; else the one the sender belongs to; in several, the server
        picker (buttons, asked every time — owner decision D2), then the chosen one; None after saying why (in none:
        every server's Join link) or when nobody picked in time. D41: EVERY guild the person belongs to is listed, a
        guild whose plain-text policy ignores DMs marked "(plain text off here)"; picking one (or belonging to just that
        one) answers once "DMs are off for <server> — ask in one of its channels instead (/gm change works there)" —
        never silence (/gm change in a DM is refused by the same DM mode, so the reply points at the server's channels). One guild in the process: as
        before (plain_text applies its DM mode)."""
        import types as _types

        from . import guild_routing
        from .guild_picker import OFF_MARK, choose_guild, guild_name

        only = self.registries.only()
        if only is not None:
            return only  # one guild: plain_text applies its DM mode, as before
        regs = self.registries.ordered()
        mine = await guild_routing.guilds_of(self, message.author.id, _types.SimpleNamespace(ordered=lambda: regs))
        off = {r.key for r in mine if r.plain_mode(None) == "ignore"}
        if len(mine) == 1:
            reg = mine[0]
        elif mine:
            reg, _press = await choose_guild(message, mine, marks={k: OFF_MARK for k in off})
        else:
            await message.reply(guild_routing.not_in_any(regs), allowed_mentions=discord.AllowedMentions.none())
            return None
        if reg is not None and reg.key in off:
            await message.reply(f"DMs are off for **{guild_name(reg)}**. Ask in one of its channels instead.", allowed_mentions=discord.AllowedMentions.none())
            return None
        return reg

    # ---- chat handlers
    def officiates(self, user, guild) -> bool:
        """Officer check for buttons and chat: owner, Manage Server, or one of the configured officer roles (matched by
        role id — `GuildConfig.officer_by_roles`; legacy names only until `resolve_officer_roles` has run). Manage
        Server counts only in a configured server (design §14 K24): an unconfigured server's admin is nobody's officer."""
        reg = self.registries.for_guild(guild.id) if guild else None
        if reg and reg.is_owner_id(user.id):
            return True
        if not isinstance(user, discord.Member):
            return False
        if user.guild_permissions.manage_guild and reg is not None:
            return True
        return bool(reg and reg.config.officer_by_roles(user.roles))

    def officer_role_names(self, reg) -> list[str]:
        """The configured officer roles as names (resolved against the live guild when it is available)."""
        g = self.get_guild(reg.config.discord_guild_id)
        return reg.resolve_officer_roles(g) if g else reg.officer_role_names()

    async def resolve_officer_roles(self, reg=None) -> None:
        """Turn legacy officer role names into role ids against the live guild (one commit) and refresh the name cache;
        on ready and whenever a role is edited so a rename never drops an officer."""
        for r in ([reg] if reg else self.registries.ordered()):
            g = self.get_guild(r.config.discord_guild_id)
            if not g:
                continue
            before = list(r.config.officer_roles)
            try:
                names = await asyncio.to_thread(r.resolve_officer_roles, g)
            except Exception:  # noqa: BLE001 — a failed commit must not stop the bot from starting
                import logging

                logging.getLogger(__name__).exception("officer role resolution failed for %s", r.key)
                continue
            if before and before != r.config.officer_roles:
                await self.ops.emit(r.config, "info", f"officer roles now stored by role id: {', '.join(names) or '(none)'}")
            if r.config.officer_roles:
                await self.ops.emit(r.config, "warn", f"officer role name(s) not found in the server: {', '.join(r.config.officer_roles)}. Pick them again on the Config page.")

    async def on_guild_role_update(self, before, after):
        reg = self.registries.by_discord.get(after.guild.id)
        if reg:
            await self.resolve_officer_roles(reg)

    async def on_guild_role_delete(self, role):
        reg = self.registries.by_discord.get(role.guild.id)
        if reg:
            await self.resolve_officer_roles(reg)

    async def on_guild_role_create(self, role):
        reg = self.registries.by_discord.get(role.guild.id)
        if reg and reg.config.officer_roles:  # a legacy name may now resolve
            await self.resolve_officer_roles(reg)

    def _addressed(self, message: discord.Message) -> bool:
        """@user mention, a mention of the bot's own (integration) role, or a reply to one of the bot's messages."""
        if self.user in message.mentions:
            return True
        me = message.guild.me if message.guild else None
        if me and any(r in message.role_mentions for r in me.roles):
            return True
        ref = message.reference.resolved if message.reference else None
        return isinstance(ref, discord.Message) and ref.author.id == self.user.id

    # ---- identity (dual interfaces, phase 0 — design §2.6): guild_routing.resolve_role is THE predicate; these are its names
    async def role_of(self, reg, user_or_uid, *, max_age: float = guild_routing.PRIV_ROUTING) -> str:
        """owner | officer | member | outside for a Member (live from its roles), a bare User or a Discord id (the cached
        lookup at most `max_age` old: PRIV_LIVE for writes, PRIV_ROUTING for presses, PRIV_WEB for the web)."""
        return await guild_routing.role_of(self, reg, user_or_uid, max_age=max_age)

    async def identity(self, reg, user, *, max_age: float = guild_routing.PRIV_ROUTING) -> guild_routing.Resolved:
        """(role, role_ids) — what Registry.may_plain needs (unpacks as a pair; `.stale` says the cache answered)."""
        return await guild_routing.identity(self, reg, user, max_age=max_age)

    async def plain_identity(self, reg, user, *, max_age: float = guild_routing.PRIV_ROUTING) -> tuple[bool, list[int]]:
        """(officer, role ids) for the plain-text check (Registry.may_plain) — an alias of `identity`: a bare User from a
        DM is looked up as the guild member (Discord hands over no roles there). A write passes `max_age=PRIV_LIVE`
        (ConfigConfirmView's Apply): the answer is fetched now, never the cache's."""
        r = await self.identity(reg, user, max_age=max_age)
        return r.officer, r.role_ids

    async def on_member_update(self, before: discord.Member, after: discord.Member) -> None:
        """A nick change in a configured server (needs the members intent to arrive): the registered member's display
        name follows (guild_routing.sync_name → Registry.rename, the one rename path). Seats, callouts and asks are by
        id, so nothing else moves and no run is relabelled."""
        reg = self.registries.by_discord.get(after.guild.id) if getattr(after, "guild", None) is not None else None
        if reg is not None:
            guild_routing.sync_name(reg, after)

    async def in_guild(self, reg, user) -> bool:
        """Whether `user` is a member of the guild's Discord server now (the gateway cache, else one cached fetch: a
        404 is remembered). The web treats server membership as the whitelist; plain text does too (discord_policy.left_server).
        Fails open: False only on Discord's own Unknown Member (404) — a guild missing from the gateway cache or a
        transient fetch error (a 5xx, a timeout) is not a departure, so a member is never locked out by an outage."""
        guild = self.get_guild(reg.config.discord_guild_id)
        if guild is None:
            return True
        if isinstance(user, discord.Member) and user.guild.id == guild.id:
            return True
        if await self.cached_member(guild, user.id) is not None:
            return True
        return (guild.id, user.id) not in self.__dict__.get("_member_gone", set())

    async def recall_memories(self, reg, text: str, channel) -> list:
        """The memories that answer `text` (an @mention, a DM, the site — the gate judged its own): recall in the channel's
        scope (bounded by RECALL_TIMEOUT_S, as the gate's), then ONE Jev choice (workload memory). Nothing without the
        service, the key or a candidate."""
        if mem.MEMORIES is None or decisions.DECISIONS is None or not mem.enabled(reg):
            return []
        try:
            cands = await asyncio.wait_for(asyncio.to_thread(mem.MEMORIES.recall_for, reg, text, channel=channel), timeout=RECALL_TIMEOUT_S)
            with for_guild(reg.key):
                return await mem.judge(decisions.DECISIONS, text, cands, workload="memory", tz=mem.guild_tz(reg))
        except Exception as e:  # noqa: BLE001 — never a reply about it
            log.warning("memory: recall failed (%s)", type(e).__name__)
            return []

    async def plain_text(self, message: discord.Message, reg, text: str, channel, memory: list | None = None, hold=None,
                         entry: str | None = None, to_parser: bool = False, chat: list | None = None) -> None:
        """An @mention or a DM, routed by intent under the guild's plain-text policy (design §5.25).
        An "act" channel (ops/analytics by default): configops.parse first — a change becomes the diff + Apply, a
        question gets the parser's own reply from the live config (one model call either way). Elsewhere (DMs and
        other channels): the help answer first, which also says whether the message asks the bot to DO something;
        only then, and only if the person could act here, is it parsed into a change — a plain question costs one call,
        a change two. Outside the ask audience a person who may act on their own record is parsed directly. A newcomer
        who must apply (Registry.must_apply) while applications are open gets the persistent Apply to Join button on the
        reply, so the application wizard opens straight from the chat (typed class/spec is never parsed).
        `hold`: set by the listening gate for a message that never addressed the bot — a change is held behind a 👀
        instead of shown (handle_change's `hold`). `entry`: where it came in, for the answers log (listening passes
        "listen"; else a DM or an @mention). `to_parser`: the message answers the change parser's own question
        (listen_followup): where the help answer would come first, the parser reads it instead (handle_change, with the
        conversation) — every check above it still runs, and only a person who may act here gets there. A help answer
        POSTED where members read it in a listened channel becomes that channel's exchange (listen_replied), a message
        that never tagged the bot (the gate, listen_followup) counted as an untagged follow-up. `chat`: the listened
        channel's messages just before (the gate's `recent`), added to the conversation as a <channel-chat> block so
        "he is out, log that" resolves "he" (conversation.with_channel_chat)."""
        mode = reg.plain_mode(channel)
        hold_kw = {"hold": hold} if hold is not None else {}  # only the listening gate sets it: every other call is as before
        if mode == "ignore":
            return
        uid = message.author.id
        quiet = discord.AllowedMentions.none()
        if await left_server(self, reg, message.author):  # a DM from someone no longer in the server: unregistered, whatever the registry holds
            await message.reply(guide_intro(reg), view=guide_view(reg), allowed_mentions=quiet)
            return
        officer, role_ids = await self.plain_identity(reg, message.author)
        provider, ps = self.ctx.provider, self.policies.store(reg)
        # what this message continues (design §5.51): a reply to the bot's plain-text message, else this person here lately;
        # overheard, the channel's chat just before it too
        convo = conversation.with_channel_chat(conversation.context_block(conversation.recall(reg, channel, uid, reply_to_message_id=conversation.reply_to_id(message))), chat)
        conv_kw = {"conversation": convo} if convo else {}
        if mode == "act" and provider is not None:
            async with message.channel.typing():  # the answers log's entry: listening names itself, else the act channel
                await handle_change(message, reg, ps, provider, self.ops, text, bot=self, channel=channel, **hold_kw, **conv_kw,
                                    **(answer_loop.entry_kw(reg.key, entry) if entry else {}))
            return
        # the snapshot and the parser context follow who can READ the reply: an officer asking where members read it
        # gets the member view (help_answer adds where the officer view is)
        public = not self.reply_private(reg, message.channel if message.guild else None)
        owner = reg.is_owner_id(uid)
        may_act = provider is not None and (owner or (mode == "self" and reg.may_plain("self", uid, officer=officer, role_ids=role_ids, channel=channel, fallback="members") is None))

        def apply_button(base=None):  # a newcomer who must apply gets the Apply to Join button (the wizard opens from here, DMs too)
            return help_apply_view(reg, uid, officer=officer, role_ids=role_ids, base=base)

        async with message.channel.typing():
            if may_act and not reg.may_ask(uid, officer):
                try:
                    req = await asyncio.to_thread(configops.parse, provider, reg, text, reg.members[uid].display_name if uid in reg.members else message.author.display_name, officer=officer and not public,
                                                  **conv_kw)
                except Exception as e:  # noqa: BLE001 — the model being down is a reply + an ops error, never silence
                    await message.reply(await configops.report_error(self.ops, reg.config, e, "plain-text parse"), allowed_mentions=quiet)
                    return
                # overheard with the answer tools on: any change verdict is held (👀 only), the questions-only one too
                if req.kind == "change" and (req.ops or (hold is not None and answer_loop.enabled(reg.key))):
                    await handle_change(message, reg, ps, provider, self.ops, text, bot=self, channel=channel, req=req, conversation=convo, **hold_kw)
                else:
                    await message.reply(guide_intro(reg), view=apply_button(guide_view(reg)), allowed_mentions=quiet)
                return
            if to_parser and may_act:  # the answer to the parser's question goes back to the parser, never via a help verdict
                # to_help: a plain question gets the full help answer, never the parser's one line (switch on: the loop)
                await handle_change(message, reg, ps, provider, self.ops, text, bot=self, channel=channel, conversation=convo, to_help=True,
                                    **answer_loop.entry_kw(reg.key, entry or ("mention" if message.guild else "dm")))
                return
            if memory is None and provider is not None and reg.may_ask(uid, officer):  # an @mention or a DM: recall and judge here
                memory = await self.recall_memories(reg, text, channel)  # (the listening gate hands its own judged list)
            mem_kw = {"memory": mem.memory_block(memory, mem.guild_tz(reg))} if memory else {}
            entry_kw = answer_loop.entry_kw(reg.key, entry or ("mention" if message.guild else "dm"))  # the answers log's entry point
            answer = await self.help_answer(reg, uid, officer, text, may_act=may_act, public=public, **conv_kw, **mem_kw, **entry_kw)
            if answer == HELP_ACT:  # the parser's question verdict comes back to the loop as this entry (switch on only),
                # with the judged memory the first answer had
                await handle_change(message, reg, ps, provider, self.ops, text, bot=self, channel=channel, conversation=convo, **hold_kw, **entry_kw,
                                    **(mem_kw if entry_kw else {}))
                return
        if answer is None:  # outside the ask audience: static guide only
            await message.reply(guide_intro(reg), view=apply_button(guide_view(reg)), allowed_mentions=quiet)
        else:
            sent = await message.reply(answer, view=apply_button(), allowed_mentions=quiet)
            conversation.remember(reg, channel, uid, text, answer, getattr(answer, "questions", None), message_id=getattr(message, "id", None),
                                  reply_message_id=getattr(sent, "id", None), asked_by=conversation.LOOP)
            replied = getattr(self, "listen_replied", None)  # the exchange the next message in the channel is judged with
            if replied is not None and message.guild is not None and public and reg.listen_mode(channel):
                addressed = getattr(self, "_addressed", None)  # untagged: neither tagged nor asked by its writer's 👀 click
                untagged = (addressed is not None and not addressed(message)
                            and getattr(message, "id", None) not in self._listen()["clicked"])
                # `asked`: the reply ends as a question — choices (Asked) or a question of its own (a mixed answer)
                replied(channel, uid, str(answer), bool(getattr(answer, "questions", None)) or str(answer).rstrip().endswith("?"), untagged)

    async def on_message(self, message: discord.Message):
        if await self.news_message(message):  # the news webhook (a bot) is read before the bot filter below
            return
        if message.author.bot:
            return
        if await guide_convert(self, message):  # an import string: read in code, before every model, memory and log below
            return
        if message.guild:
            self.saw_member(message.guild.id, message.author)
        if not message.guild:  # a DM to the bot: a question, or a change to the sender's own record (plain-text policy "DMs")
            if not (message.content or "").strip():
                return
            reg = await self.dm_guild(message)
            if reg is not None:
                text = mention_names(message, reg, getattr(self, "user", None))
                if text:  # the answer to the parser's own question goes back to the parser (answers_parser)
                    await self.plain_text(message, reg, text, None, **({"to_parser": True} if answers_parser(reg, message, None) else {}))
            return
        reg = self.registries.for_guild(message.guild.id)
        saw = getattr(self, "_exchange_saw", None)  # every message here, tagged or wordless, counts toward the end of
        if saw is not None and reg is not None and reg.listen_mode(message.channel.id):  # someone else's exchange
            saw(message.channel.id, message.author.id)
        # an @mention: routed by intent and by the channel's plain-text mode (the ops and analytics channels act by default;
        # a loot thread keeps its own chat below)
        if reg and self._addressed(message) and (message.channel.id in (reg.config.ops_channel_id, reg.config.analytics_channel_id) or not self.event_for(message.channel.id)):
            text = mention_names(message, reg, getattr(self, "user", None))  # the bot's own mention goes; anyone else's becomes their name
            if text:  # an open question is taken by this message too: only the person's NEXT message answers it; the
                # parser's question goes back to the parser, a Discord reply to the bot's message answers that message's
                await self.plain_text(message, reg, text, message.channel.id,
                                      **({"to_parser": True} if answers_parser(reg, message, message.channel.id) else {}))
            return
        ev = self.event_for(message.channel.id)
        if ev is not None and reg is not None and ev.guild == reg.key and message.channel.id == ev.raid_thread_id:
            # a council's thread: only an @mention, a leading "?" or a reply to one of its cards reaches the model (D9);
            # the rest is banter. A question → help_answer with the proposals as data; an override → a diff + Apply
            text = self.loot_addressed(message, ev)
            parent = getattr(message.channel, "parent_id", None) or ev.cards.get("channel")
            if text and reg.plain_mode(parent) != "ignore":
                await self.loot_chat(message, ev, text)
            return
        # the answer to the bot's own question here: taken as addressed, before (and instead of) the listening gate
        if reg is not None and not self._addressed(message) and await self.listen_followup(message, reg):
            return
        # listening (design §5.59): a message nobody tagged the bot in, in a channel the owner chose — decided, never twice
        if reg is not None and reg.listen_mode(message.channel.id) and not self._addressed(message):
            await self.listen_message(message, reg)

    def sync_servers(self) -> list[int]:
        """The servers a guild-scoped sync covers: the test server and every configured server, each once."""
        ids = ([self.test_guild] if self.test_guild else []) + [int(r.config.discord_guild_id) for r in self.registries.ordered()]
        return list(dict.fromkeys(ids))

    async def setup_hook(self):
        await self._schedules_save()  # first: the lift's commit lands under its own message before anything else can save (§5.67)
        # One scope only, or Discord lists every command twice. Default: global (works in every server and in DMs;
        # new commands can take a while to propagate). OIBOT_COMMAND_SCOPE=guild (development) gives instant updates
        # in the test server and every configured server, but no DM commands — and an unconfigured server then has no
        # commands at all, so it can't be claimed in that mode.
        scope = os.environ.get("OIBOT_COMMAND_SCOPE", "global")
        g = discord.Object(id=self.test_guild) if self.test_guild else None
        if scope == "guild" and (g or self.registries.ordered()):
            for gid in self.sync_servers():
                obj = discord.Object(id=gid)
                self.tree.copy_global_to(guild=obj)
                await self.tree.sync(guild=obj)
            self.tree.clear_commands(guild=None)
            await self.tree.sync()
        else:
            await self.tree.sync()
            if g:
                self.tree.clear_commands(guild=g)
                await self.tree.sync(guild=g)
        print(f"commands synced ({scope})")
        self.loop.create_task(self.scheduler())
        self.attach_pool_listeners()
        self.attach_loot_listeners()  # a seat change on a run with a council → "now a candidate" (candidates are read live)
        self.attach_loot_log()  # every new award row → one line in the public loot log (LootLogMixin)
        self.install_board_posts(self.loop)  # every run save → its event's board post redrawn, debounced (board_post)
        await self.start_feed()  # .env tokens + every guild's issued (hashed) tokens — FeedMixin.start_feed (design §5.50)
        from .web.app import serve as web_serve

        self.started_at = time.time()
        self.loop.create_task(web_serve(self))

    async def on_ready(self):
        await self.ensure_emojis()
        self.check_emoji_conflicts()
        await self.resolve_officer_roles()  # legacy officer role names → ids, name cache for display
        st = _store()
        regs = ", ".join(f"{r.config.name}({len(r.members)}m/{len(r.all_characters())}c)" for r in self.registries.ordered())
        if not getattr(self, "_memory_booted", False):  # chat memory (design §5.61): the index from the rows, off the loop
            self._memory_booted = True
            self.__dict__["_memory_ticked"] = time.time()  # the rebuild fills missing vectors now: the hourly tick starts an hour on
            self.loop.create_task(asyncio.to_thread(self._memory_rebuild))
        if not getattr(self, "_recipes_booted", False):  # armory link §4.3: typed recipes matched to the game's list, once a start
            self._recipes_booted = True
            self.loop.create_task(self._start_migrations())  # + the schedules lift told (saved first in setup_hook)
        print(f"oibot_GM online as {self.user} · registries: {regs} · data: {st.root} @ {st.head()} (push {'on' if st.push_enabled else 'off'}) · llm: {self.ctx.provider.name if self.ctx.provider else 'off'} · loot sessions: {len(self.events)}")
        for err in self.registries.load_errors:  # a guild that didn't load has no ops channel to tell
            print(f"guild NOT loaded — {err}")
            log.error("guild not loaded: %s", err)
        only = self.registries.only()
        if only is not None:  # K7: the agents' runs written before runs carried a guild are this (the first) guild's
            try:
                from . import agents

                agents.tag_legacy_runs(only.key)
            except OSError as e:
                log.warning("legacy agent runs not tagged: %s", e)
        for reg in self.registries.ordered():
            await self.ops.emit(reg.config, "info", f"bot online · data @ {st.head()} · {len(reg.members)} members / {len(reg.all_characters())} characters")
            if reg.config.analytics_channel_id and not getattr(self, "_pool_booted", False):
                await self.refresh_pool(reg)  # state may have changed while offline (PRs to the data repo)
            if not getattr(self, "_pool_booted", False):
                await self.refresh_registration_card(reg)  # the card's text and buttons as this version draws them (Apply to Join)
        if not getattr(self, "_loot_booted", False):
            self._loot_booted = True
            for line in await self.loot_restore():  # an interrupted Distribute is reported, never re-run; pending threads made
                log.info("loot restore: %s", line)
            await self.loot_cards_restore()  # every live council's cards redrawn as this version draws them
            await self.sheets_restore()  # every live signup sheet too (its look is this version's from the first minute)
            from .discord_times import cards_restore

            await cards_restore(self)  # every open choice-of-times card too
        else:
            await self.loot_threads_pending()  # a later ready (a full reconnect): a council opened while Discord was down gets its thread
        self._pool_booted = True
        await self.proposal_cards_restore()  # a decision made on the site while Discord was down reaches the card (design §5.45)
        from .pending_views import restore_pending_views

        await restore_pending_views(self)  # wizards / diffs a restart left behind say so (out/pending_views.jsonl)
        await self.changelog_start()  # last: what's new, once a start, in each guild's changelog channel (changelog.py)

    async def on_resumed(self):
        """The gateway came back: a council opened while Discord was down gets its thread (LootMixin), and every waiting
        proposal card is redrawn (NewsMixin)."""
        await LootMixin.on_resumed(self)
        await self.proposal_cards_restore()


def run(guild_dir: Path, signup_file: str) -> None:
    global STORE, GUILD_KEY  # GUILD_KEY: the start directory's guild (sessions carry their own `guild`)
    token = os.environ.get("DISCORD_TOKEN")
    if not token:
        raise SystemExit("DISCORD_TOKEN missing from .env")
    test_guild = int(os.environ["DISCORD_TEST_GUILD_ID"]) if os.environ.get("DISCORD_TEST_GUILD_ID") else None
    guild_dir = guild_dir.resolve()
    STORE = GitStore(guild_dir.parent)
    loot_session.STORE = STORE  # sessions created in this process save through it
    GUILD_KEY = guild_dir.name
    ctx = GuildContext(guild_dir, signup_file)
    # listening's decision service (design §5.59): None without TYPESAFE_API_KEY; its usage shares Claude's ledger and cap
    decisions.DECISIONS = decisions.get_decisions(ledger=ctx.provider if hasattr(ctx.provider, "_record") else None)
    # chat memory (design §5.61): the host's service; rows in the data repo, the index under out/
    mem.MEMORIES = mem.Memories(OUT)
    registry_mod.SAVE_LISTENERS.append(mem.on_save)  # a channel turned Off forgets after the config commit, from every surface
    # logging is configured by cli.setup_logging (rotating out/oibot.log); discord.py's own handler is off
    OibotGM(ctx, test_guild).run(token, log_handler=None)
