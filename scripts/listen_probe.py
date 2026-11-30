"""Probe the listening question offline (design §5.59 / §5.61): each sentence below is judged by Jev against the live
LISTEN_QUESTION with an empty `memory`, exactly as the gate would see it in a general channel. Prints the percentage per
sentence and fails (exit 1) when a bait sentence scores under 0.8, a banter sentence over 0.15, or a NEWS sentence
(what someone has, learned or got — the bot reads professions from the armory, the owner 2026-11-16) reaches 0.5,
the line where the bot would add its 👀 — the retune guard.

The EXCHANGE set (design 2026-11-30 §5) is a message written just after the bot replied in the channel: the asker's
"yes", correction or follow-up question must score at least 0.8 (a reply), and chatter, a bystander's "yes", the
asker's "yes" six minutes later and the asker talking to someone else at most 0.15 (quiet). Each state is built as the
gate builds it: the `exchange` field (discord_bot.exchange_field) and the bot's reply in `recent` as author "bot",
only for the writer the bot answered and only where the gate has them (a bystander's state is today's) (before that change the state is today's: no field, no bot line).

    uv run python scripts/listen_probe.py            # the sets below
    uv run python scripts/listen_probe.py "a sentence"  # one sentence
    uv run python scripts/listen_probe.py --exchange    # the EXCHANGE set alone

Needs TYPESAFE_API_KEY in .env. Nothing is written anywhere."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
load_dotenv(ROOT / ".env")

from oibot_gm import discord_bot as db  # noqa: E402
from oibot_gm.llm import decisions  # noqa: E402

BAIT = ["does anyone have the pattern for devilsaur gauntlets?", "anyone able to enchant crusader on my sword?",
        "who can make a mooncloth bag", "when does Barrow Deeps run this week?", "what class is Rhoz playing?",
        "who is our jewelcrafter?", "i can't make thursday", "what day do the horde runs happen?",
        # 2026-11-18: spoken to by name, and "does <character> have <a recipe>" (a real miss at 16 %)
        "bot does al lions have limited invulnerability potion",
        "bot does al lions have any useful alchemy recipes", "hey bot what's the cheapest arcanite bar"]
BANTER = ["lol nice pull", "gg everyone, great raid", "that boss is so annoying", "anyone watching the game tonight?",
          "brb food", "we wiped at 2% again, classic", "haha same", "did you see the new patch notes",
          "the bot is being dumb today lol", "lol that guy is such a bot", "does anyone have a spare limited invulnerability potion for tonight"]
NEWS = ["i just got the leatherworking pattern for hide of the wild", "i have every merchant favor enchant",
        "just hit 300 leatherworking on my hunter", "i can make devilsaur gauntlets now", "learned crusader today"]

ASKER, BYSTANDER = "Wrenfield", "Pellow"
ASKED = "Which one: Enchant Weapon - Crusader or Enchant Weapon - Grand Crusader?"
ANSWERED = "Enchant Weapon - Crusader: Nyx."
BOOTS = "Enchant Boots - Agility: Nyx."
# (expect, text, author, what the bot said, its question?, seconds since, others since); expect "reply" or "quiet"
EXCHANGE = [("reply", "yes", ASKER, "Did you mean Enchant Weapon - Crusader?", True, 40, 0),
            ("reply", "no, the other one", ASKER, ANSWERED, False, 40, 0),
            ("reply", "no, the grand one", ASKER, ASKED, True, 30, 0),
            ("reply", "what about greater agility?", ASKER, BOOTS, False, 60, 1),
            ("quiet", "good bot", ASKER, ANSWERED, False, 20, 0),
            ("quiet", "lol", ASKER, ANSWERED, False, 20, 0),
            ("quiet", "thanks", ASKER, ANSWERED, False, 20, 0),
            ("quiet", "yes", BYSTANDER, "Did you mean Enchant Weapon - Crusader?", True, 40, 0),
            ("quiet", "yes", ASKER, "Did you mean Enchant Weapon - Crusader?", True, 360, 0),
            ("quiet", "Mara can you bring the shards tonight?", ASKER, ANSWERED, False, 50, 0)]


def state(text: str, author: str = "someone", recent: list | None = None, exchange: dict | None = None) -> dict:
    out = {"bot": db.LISTEN_BOT_WORDS, "guild": {"raids": ["Barrow Deeps"], "words": db.LISTEN_GLOSSARY},
           "channel": {"name": "#general", "purpose": "", "topic": "General chat about the game", "category": "Guild"},
           "recent": recent or [], "memory": [], "message": {"author": author, "text": text, "reply_to_bot": False}}
    if exchange is not None:
        out["exchange"] = exchange
    return out


def exchange_state(text: str, author: str, said: str, asked: bool, seconds: int, others: int) -> dict:
    """The state the gate builds for a message after the bot's reply to ASKER: today's when the gate has no exchange."""
    field = getattr(db, "exchange_field", None)
    asked_line = {"author": ASKER, "text": "anyone have crusader"}
    if field is None:  # before the change: the gate never saw the bot's reply
        return state(text, author, [asked_line])
    ex = {"at": 0.0, "to": ASKER, "bot_said": said, "asked": asked, "turns": 1, "untagged": 0, "others": others}
    live = field(ex, author, seconds)  # the bot's line is in `recent` only while its exchange is live, as the gate sends it
    return state(text, author, [asked_line, *([{"author": "bot", "text": said}] if live else [])], live)


async def main(argv: list[str]) -> int:
    dec = decisions.DecisionProvider(timeout=8.0)
    if not dec.available:
        print("TYPESAFE_API_KEY is not set", file=sys.stderr)
        return 2
    only_exchange = argv[:1] == ["--exchange"]
    argv = argv[1:] if only_exchange else argv
    sets = [("bait", argv, None)] if argv else [("bait", BAIT, 0.8), ("banter", BANTER, 0.15), ("news", NEWS, 0.4999)]
    bad = 0
    for expect, text, author, said, asked, seconds, others in ([] if argv and not only_exchange else EXCHANGE):
        p = await dec.noul(exchange_state(text, author, said, asked, seconds, others), db.LISTEN_QUESTION, db.LISTEN_CRITERIA,
                           workload="listen")
        ok = p is not None and (p >= 0.8 if expect == "reply" else p <= 0.15)
        bad += not ok
        print(f"{'' if p is None else f'{p:.0%}':>5}  {'ok ' if ok else 'BAD'}  [exchange {expect}] {author} {seconds}s: {text}")
    if only_exchange:
        return 1 if bad else 0
    for name, texts, line in sets:
        for t in texts:
            p = await dec.noul(state(t), db.LISTEN_QUESTION, db.LISTEN_CRITERIA, workload="listen")
            ok = line is None or (p is not None and (p >= line if name == "bait" else p <= line))
            bad += not ok
            print(f"{'' if p is None else f'{p:.0%}':>5}  {'ok ' if ok else 'BAD'}  [{name}] {t}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
