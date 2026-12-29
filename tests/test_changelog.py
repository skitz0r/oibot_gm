"""What's new after a restart (changelog.py): the files' lint, one post per new batch, silence when nothing is new, no
history for a channel picked later, and a failed post kept for the next start."""
from __future__ import annotations

import re

import pytest
from test_setup import SetupBot, run

from oibot_gm import changelog
from oibot_gm.changelog import ChangelogMixin


class Bot(ChangelogMixin, SetupBot):
    pass


def start(reg, bot=None):
    """One process start: a fresh bot double with #news-feed (70) in the server."""
    if bot is None:
        bot = Bot(reg)
        bot.add(70, "whats-new")
    run(bot.changelog_start())
    return bot


@pytest.fixture
def folder(tmp_path, monkeypatch):
    d = tmp_path / "changelog"
    d.mkdir()
    monkeypatch.setattr(changelog, "ENTRIES", d)
    return d


def add(folder, day, slug, line):
    (folder / f"2026-12-{day:02d}-{slug}.md").write_text(line + "\n")


def sent(bot):
    return [m.content for m in bot.chans[70].sent]


def test_every_entry_is_one_short_plain_line():
    files = [p for p in changelog.ENTRIES.iterdir() if not p.name.startswith(".")]
    assert files, "docs/changelog ships with the bot"
    for p in files:
        assert changelog.NAME.match(p.name), f"{p.name}: name it <date>-<slug>.md"
        line = p.read_text().strip()
        assert "\n" not in line and 0 < len(line) <= 140, f"{p.name}: one line, 140 characters at most"
        assert line[0].isupper() and line.endswith("."), f"{p.name}: a full sentence"
        assert not re.search(r"—|;|\bPR\b|#\d|(^|\s)/[a-z]", line), f"{p.name}: no dash tail, PR number or slash command"


def test_a_start_posts_only_what_is_new_and_only_once(reg, folder):
    add(folder, 1, "old", "An old change.")
    reg.config.changelog_channel_id = 70
    assert sent(start(reg)) == [], "the first start records, it never posts the history"
    assert sent(start(reg)) == [], "nothing new, nothing posted"
    add(folder, 2, "a", "Members can do A.")
    add(folder, 3, "b", "Members can do B.")
    head = reg.store.head()
    bot = start(reg)
    assert sent(bot) == ["**What's new**\n- Members can do B.\n- Members can do A."]
    assert reg.store.head() != head
    run(bot.changelog_start())  # a reconnect's second on_ready
    assert len(sent(bot)) == 1
    head = reg.store.head()
    assert sent(start(reg)) == [] and reg.store.head() == head, "a quiet restart writes nothing"


def test_no_channel_posts_nothing_and_picking_one_later_starts_with_the_next_change(reg, folder):
    start(reg)
    add(folder, 2, "a", "Members can do A.")
    assert sent(start(reg)) == []
    reg.config.changelog_channel_id = 70
    assert sent(start(reg)) == []
    add(folder, 1, "late", "An older file merged later.")
    assert sent(start(reg)) == ["**What's new**\n- An older file merged later."]


def test_a_long_batch_is_five_lines_and_a_count(reg, folder):
    reg.config.changelog_channel_id = 70
    start(reg)
    for n in range(1, 8):
        add(folder, n, "x", f"Change {n}.")
    lines = sent(start(reg))[0].split("\n")
    assert lines[1] == "- Change 7." and len(lines) == 7 and lines[-1] == "And 2 more changes."
    assert sent(start(reg)) == []


def test_a_failed_post_is_kept_for_the_next_start(reg, folder):
    reg.config.changelog_channel_id = 70
    start(reg)
    add(folder, 2, "a", "Members can do A.")
    bot = Bot(reg)
    bot.add(70, "whats-new").fail = True
    start(reg, bot)
    assert [x[1] for x in bot.ops.lines] == ["warn"] and "#whats-new" in bot.ops.lines[0][2]
    bot = Bot(reg)
    bot.add(70, "whats-new", view_channel=True)
    start(reg, bot)
    assert sent(bot) == [] and "Send Messages" in bot.ops.lines[0][2]
    bot = Bot(reg)
    start(reg, bot)
    assert "gone" in bot.ops.lines[0][2]
    assert sent(start(reg)) == ["**What's new**\n- Members can do A."]


def test_the_owner_picks_the_channel_like_any_other(reg):
    from oibot_gm import configops
    from oibot_gm.discord_pool import channel_consequences

    bot = Bot(reg)
    bot.add(70, "whats-new")
    assert channel_consequences(reg, "changelog", 70, bot) == ["The bot posts what's new in #whats-new after each update, starting with the next one."]
    assert run(bot.set_channel(reg, "changelog", 70, "Owner")) == "changelog channel → #whats-new"
    assert reg.config.changelog_channel_id == 70
    configops.apply(reg, configops.ConfigOp(op="set", path="changelog_channel", value="none"), "Owner", True)
    assert reg.config.changelog_channel_id is None
