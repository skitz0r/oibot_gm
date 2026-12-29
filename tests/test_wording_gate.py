"""The wording gate (the owner, 2026-12-16; the rules are docs/wording.md). The copy and confirm tests check banned words
and sentence length. This file checks what a line SAYS, on the text a person actually reads:

- every setting's Save line, both ways (a value set over the default, and the default put back), for EVERY key of
  PAGE_WORDS schedule_fields and raid_fields — a new setting is covered the moment it gets a label (the hole PR 116's
  channel settings went through: the older test lists its settings by hand);
- the refusal contract: a timing refusal, rendered with real values, names both values and a "Set …" fix, and never
  refuses over a control the page hides;
- a ratchet over every static string (tests/test_copy.py's extractors): per file, the count of each rule's hits may
  only go down;
- the rendered snapshot docs/wording/save_boxes.txt, so a PR that changes a Save line shows it as a plain diff;
- every (?) sentence (FieldHelp) in docs/wording/help.txt, so a new or changed one shows in review as plain text to read
  aloud (the owner, 2026-12-27: PR 168's Times card (?) got through because no snapshot held it).

A known offender is an `xfail(strict=True)` case or a count in tests/wording_baseline.json. Nothing new is added to
either: a new offender is rewritten. A fix turns its strict xfail into a failure until the entry is removed, and a
lower count fails until the baseline is lowered (OIBOT_WORDING_UPDATE=1 rewrites the baseline and the snapshot).
"""
from __future__ import annotations

import json
import os
import re
from collections import Counter
from pathlib import Path

import pytest

from conftest import weekly

ROOT = Path(__file__).resolve().parents[1]
SNAP = ROOT / "docs" / "wording"
BASELINE = ROOT / "tests" / "wording_baseline.json"
UPDATE = bool(os.environ.get("OIBOT_WORDING_UPDATE"))
HY = "hyjal_summit_forever"


def check_snapshot(name: str, text: str) -> None:
    """docs/wording/<name> holds `text` exactly; OIBOT_WORDING_UPDATE=1 rewrites it. Shared with the confirm harness."""
    path = SNAP / name
    if UPDATE:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return
    have = path.read_text() if path.exists() else ""
    if have != text:
        old, new = set(have.splitlines()), set(text.splitlines())
        gone, added = sorted(old - new)[:15], sorted(new - old)[:15]
        pytest.fail(f"docs/wording/{name} is stale. Read the changed lines aloud against docs/wording.md, then run with "
                    f"OIBOT_WORDING_UPDATE=1 to commit them.\n- " + "\n- ".join(gone) + "\n+ " + "\n+ ".join(added))


# ---------------------------------------------------------------------------------------------- the line rules
# rule 2: a default is named with its value, never hinted
DEFAULT_HINT = re.compile(r"nothing of its own|nothing to change|\bthe raid's\b(?!\s+[a-z])|the game's suggestion|"
                          r"\binherit(?:s|ed)?\b|\bits own\b|^[^:]+:\s*cleared$", re.I)
# rule 9: code words
CODE = re.compile(r"\b[a-z]+_[a-z_]+\b|\b(?:true|false|None|null)\b|\{[a-z_]+\}")


def line_problems(line: str, label: str) -> list[str]:
    """What a Save box's 'Label: old → new' line breaks (docs/wording.md rules 1, 2, 9)."""
    out = []
    if not line.startswith(f"{label}: "):
        out.append("does not open with its label")
    if line.count(label) > 1:
        out.append("says the label twice")
    if DEFAULT_HINT.search(line):
        out.append(f"hints at a default without naming it ({DEFAULT_HINT.search(line).group(0)!r})")
    if CODE.search(line):
        out.append(f"a code word ({CODE.search(line).group(0)!r})")
    return out


# ---------------------------------------------------------------------------------- every setting's Save line
# One sample value per setting. A setting with a label and no sample fails test_every_setting_has_a_sample, so a new
# setting can't skip this file.
SCHEDULE_SAMPLES = {
    "name": "Tuesdays", "kind": "lockout", "slots": ["Wed 19:00"], "days": [1, 2], "time": "19:00",
    "lineup": [{"raid": HY, "rosters": 2}], "rosters": 2, "active": False, "signup_lead_hours": 72, "nudge": False,
    "nudge_hours_before": 12, "lock_hours_before": 12, "confirm": False, "confirm_hours_before": 3, "autofill": False,
    "fill_ask_hours": 2, "open_dm": True, "split_policy": "first", "auto_lock": False, "auto_lock_fill": False,
    "extra_rosters": True, "raid_team": True, "confirm_buttons": True, "confirm_remind_hours": 24, "roster_ping": True, "weights": {"rank": 5}, "first_come": True, "sheet_channel": "<#123>",
    "officers_channel": "<#123>", "loot_log_channel": "<#123>", "board_channel": "<#123>", "new_channel": True,
    "new_channel_name": "ony", "new_channel_category": "456", "archive_days": 3, "new_channel_then": "day_date",
    "new_channel_posts": ["sheet_channel"], "new_channel_topic": "Onyxia night", "new_channel_role": "789", "delete_days": 7,
}
RAID_SAMPLES = {"lockout_days": 5, "duration_hours": 2.5, "first_open": "2026-12-20T19:00", "name": "Hyjal", "size": 20}
# how the page puts a setting back to its default (None, unless a map is cleared key by key)
CLEAR_SAMPLES = {"weights": {"rank": None}}
# settings that are an event's own and never a schedule's (Edit event): their line is Edit event's, not this box's
EVENT_ONLY = {"first_come"}

# Known offenders on 2026-12-16 (docs/wording.md audit families 1 and 2). The Save box rewrite in the event-channels
# thread removes them; nothing is added here.
KNOWN: set[tuple[str, str, str]] = set()  # every Save line reads to the rules (2026-12-16); nothing is added here


def _schedule_label(field: str) -> str:
    from oibot_gm.constants import schedule_line_label

    return schedule_line_label(field) or field


def _raid_label(field: str) -> str:
    from oibot_gm import configops

    return configops._raid_field_words(field)


def _box(reg, kind: str, target: str, fields: dict) -> list[str]:
    from oibot_gm import configops

    revs = {f"config:schedule:{target}": reg.config_rev(f"schedule:{target}")} if kind == "schedule" else None
    ops = configops.ops_from_changes(reg, [{"kind": kind, "target": target, "fields": fields}], revs=revs)
    box = configops.describe_ops(reg, ops).box
    return list((box or {}).get("diff") or [])


def _cases():
    for f in SCHEDULE_SAMPLES:
        if f in EVENT_ONLY:
            continue
        for way in ("set", "clear"):
            yield ("schedule", way, f)
    for f in RAID_SAMPLES:
        yield ("raid", "set", f)


def _render(reg, kind: str, way: str, field: str, sid: str = "tue") -> list[str]:
    if kind == "raid":
        return _box(reg, "raid", HY, {field: RAID_SAMPLES[field]})
    sid = weekly(reg, HY, "Tue 18:30", sid=sid)
    if way == "set":
        return _box(reg, "schedule", sid, {field: SCHEDULE_SAMPLES[field]})
    try:
        reg.set_schedule(sid, {field: SCHEDULE_SAMPLES[field]}, "t")
    except Exception:  # a value only a create takes (kind, lineup): nothing to put back
        return []
    return _box(reg, "schedule", sid, {field: CLEAR_SAMPLES.get(field)})


@pytest.mark.parametrize("case", [pytest.param(c, id="-".join(c), marks=[pytest.mark.xfail(strict=True, reason="audit 2026-12-16")]
                                                if c in KNOWN else []) for c in _cases()])
def test_every_settings_save_line_reads_to_the_rules(reg, case):
    kind, way, field = case
    label = _schedule_label(field) if kind == "schedule" else _raid_label(field)
    problems = [(line, p) for line in _render(reg, kind, way, field) for p in line_problems(line, label)]
    assert not problems, problems


def test_every_setting_has_a_sample():
    from oibot_gm.constants import PAGE_WORDS

    assert set(PAGE_WORDS["schedule_fields"]) <= set(SCHEDULE_SAMPLES), set(PAGE_WORDS["schedule_fields"]) - set(SCHEDULE_SAMPLES)
    assert set(PAGE_WORDS["raid_fields"]) <= set(RAID_SAMPLES), set(PAGE_WORDS["raid_fields"]) - set(RAID_SAMPLES)


def test_known_offenders_are_still_cases():
    assert KNOWN <= set(_cases()), KNOWN - set(_cases())


def test_save_box_snapshot(reg):
    """Every case's Save lines, written to docs/wording/save_boxes.txt: a PR that changes one shows it as a diff."""
    blocks = []
    for i, case in enumerate(_cases()):
        try:
            lines = _render(reg, *case, sid=f"s{i}")
        except Exception as e:  # a refusal is wording too
            lines = [f"refused: {e}"]
        if case[0] == "schedule":  # one schedule at a time: every save re-checks them all
            reg.remove_schedule(f"s{i}", "t")
        blocks.append(f"## {' · '.join(case)}\n" + ("\n".join(lines) or "(no line)"))
    check_snapshot("save_boxes.txt", "\n\n".join(blocks) + "\n")


FRONTEND = ROOT / "frontend" / "src"
# the (?) texts the server sends: PAGE_WORDS["schedule_field_help"] (constants.field_help reads it for Facts, ChannelFields
# and SettingsFields) and any top-level PAGE_WORDS key ending in _help; a FieldHelp with a text in the page is read off the source
HELP_FROM = ("help", "_help")
# a FieldHelp whose text expression names no help word, each with where it comes from
HELP_EXPR_OK = {"h.text": "ChannelFields: nc.help[k], the made channel's field_help (event_view.made_channel_block)",
                "dmHelp": "Me: meta.dm_sentences, inbox.DM_ON_SENTENCE / DM_OFF_SENTENCE (in the snapshot below)"}


def _help_texts() -> list[str]:
    from oibot_gm import inbox
    from oibot_gm.constants import PAGE_WORDS

    blocks = [f"## schedule_field_help · {k}\n{v}" for k, v in sorted(PAGE_WORDS["schedule_field_help"].items())]
    blocks += [f"## PAGE_WORDS · {k}\n{v}" for k, v in sorted(PAGE_WORDS.items()) if k.endswith("_help") and isinstance(v, str)]
    blocks += [f"## Me · Direct messages {k}\n{v}" for k, v in (("on", inbox.DM_ON_SENTENCE), ("off", inbox.DM_OFF_SENTENCE))]
    for path in sorted(FRONTEND.rglob("*.tsx")):
        for m in re.finditer(r"<FieldHelp\b(.*?)/>", path.read_text(), re.S):
            attrs = " ".join(m.group(1).split())
            if lit := re.search(r'\btext="([^"]*)"', attrs):
                about = re.search(r'\blabel="([^"]*)"', attrs)
                blocks.append(f"## {path.relative_to(FRONTEND)} · {about.group(1) if about else '(?)'}\n{lit.group(1)}")
    return blocks


def test_help_snapshot():
    """Every (?) sentence, written to docs/wording/help.txt: a PR that adds or changes one shows it as a diff to read aloud."""
    check_snapshot("help.txt", "\n\n".join(_help_texts()) + "\n")


def test_every_field_help_text_is_in_the_snapshot():
    """A FieldHelp's text is a literal (read off the source) or one of the server's help words: a (?) from anywhere else
    would miss docs/wording/help.txt."""
    odd = []
    for path in sorted(FRONTEND.rglob("*.tsx")):
        for m in re.finditer(r"<FieldHelp\b(.*?)/>", path.read_text(), re.S):
            attrs = " ".join(m.group(1).split())
            if re.search(r'\btext="', attrs):
                continue
            expr = re.search(r"\btext=\{([^}]*)\}", attrs)
            if not expr or not (any(h in expr.group(1) for h in HELP_FROM) or expr.group(1).strip() in HELP_EXPR_OK):
                odd.append(f"{path.relative_to(FRONTEND)}: {attrs}")
    assert not odd, "A (?) whose text comes from neither the source nor the server's help words:\n" + "\n".join(odd)


# ------------------------------------------------------------------------------------------ the refusal contract
def _refusal(reg, fields: dict) -> str | None:
    from oibot_gm.registry import RegistryError

    sid = weekly(reg, "barrow_deeps", "Tue 19:30", sid="tue")
    try:
        reg.set_schedule(sid, fields, "t")
    except RegistryError as e:
        return str(e)
    return None


REFUSALS = [
    # (case, fields that break the order, the two hour values the sentence must name)
    ("confirm by before locks", {"confirm": True, "lock_hours_before": 2, "confirm_hours_before": 4}, ("2", "4")),
    ("sheet opens after locks", {"lock_hours_before": 24, "signup_lead_hours": 20}, ("20", "24")),
    ("reminder after locks", {"nudge": True, "lock_hours_before": 24, "nudge_hours_before": 2}, ("2", "24")),
]


REFUSALS_KNOWN: set[str] = set()  # nothing new is added


@pytest.mark.parametrize("case,fields,values", [
    pytest.param(*r, id=r[0], marks=[pytest.mark.xfail(strict=True, reason="audit 2026-12-16 family 3: no fix named")]
                 if r[0] in REFUSALS_KNOWN else []) for r in REFUSALS])
def test_a_timing_refusal_names_the_values_and_the_fix(reg, case, fields, values):
    said = _refusal(reg, fields)
    assert said, f"{case}: not refused"
    assert all(re.search(rf"\b{v}\b", said) for v in values) and "Set " in said, said


def test_no_refusal_over_a_hidden_control(reg):
    """Confirm by shows only while Ask everyone rostered to confirm is on (SettingsFields): with it off, Confirm by can't refuse."""
    assert _refusal(reg, {"confirm": False, "lock_hours_before": 2, "confirm_hours_before": 4}) is None


@pytest.mark.xfail(strict=True, reason="audit 2026-12-16 family 3: an event's timing refusal names no values")
def test_an_events_timing_refusal_names_values():
    from oibot_gm import raidcycle as rc

    assert re.search(r"\d", rc.TIMING_ORDER) or "{" in rc.TIMING_ORDER, rc.TIMING_ORDER


# ------------------------------------------------------------------------------------------------ the ratchet
RATCHET = {
    "default_hint": re.compile(r"nothing of its own|the game's suggestion|\binherit(?:s|ed)?\b|\btakes its own\b", re.I),
    "bare_opener": re.compile(r"^(?:It|That|This)\s+(?:is|was|has|had|can|can't|cannot|will|won't|locks|becomes|works|"
                              r"stays|goes|opens|closes|moves|needs)\b"),
    "dash_tail": re.compile(r"\s[—–]\s"),
    "slash_command": re.compile(r"(?:^|[\s(])/(?:gm|raid|loot|me|help|apply|strats)\b"),
    "code_refusal": re.compile(r"\bunknown [a-z ]+…|\(one of …|; known: …"),
    "explainer": None,  # rule 8, set below
}


class _Explainer:
    """Rule 8 (the owner's No slop strings, 2026-12-02): a static line that explains how something works. Caught two
    ways: four or more sentences in one string (a paragraph of explanation, longer than any confirm may be), or a
    how-it-works phrase ("is what it applies", "counts as covered", "nothing is saved until")."""
    SENTENCE = re.compile(r"[.?!](?:\s+|\s*\n\s*)(?=[A-Z“\"*])")
    PHRASE = re.compile(r"\bis what (?:it|the \w+) (?:applies|reads|speaks)|\bcounts? as (?:covered|attended)\b|"
                        r"\bnothing is (?:saved|written) (?:until|before)\b|\bwhich counts as\b|\bthe page refreshes itself\b", re.I)

    def search(self, text: str):
        return len(self.SENTENCE.findall(text)) >= 3 or self.PHRASE.search(text)


RATCHET["explainer"] = _Explainer()


def ratchet_counts() -> dict[str, dict[str, int]]:
    import test_copy

    counts: dict[str, Counter] = {k: Counter() for k in RATCHET}
    for row in test_copy._strings(commits=True, retired=False):
        rel, text = str(row[0]), str(row[2])
        for rule, rx in RATCHET.items():
            if rx.search(text):
                counts[rule][rel] += 1
    return {k: dict(sorted(v.items())) for k, v in counts.items()}


def test_the_ratchet_only_goes_down():
    now = ratchet_counts()
    if UPDATE:
        BASELINE.write_text(json.dumps(now, indent=1, sort_keys=True) + "\n")
        return
    base = json.loads(BASELINE.read_text())
    worse, better = [], []
    for rule, files in now.items():
        for rel, n in files.items():
            was = base.get(rule, {}).get(rel, 0)
            if n > was:
                worse.append(f"{rule} in {rel}: {was} → {n}")
        for rel, was in base.get(rule, {}).items():
            n = files.get(rel, 0)
            if n < was:
                better.append(f"{rule} in {rel}: {was} → {n}")
    assert not worse, ("New wording that breaks docs/wording.md. Rewrite it, don't raise the baseline:\n" + "\n".join(worse))
    assert not better, ("Fewer offenders than tests/wording_baseline.json lists. Lower it with OIBOT_WORDING_UPDATE=1:\n"
                        + "\n".join(better))
