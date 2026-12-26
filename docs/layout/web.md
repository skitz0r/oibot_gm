# Layout — the web app: auth and guild selection, the JSON API, the ops and setup routes, the guide tool, the scratch server and scripts

One entry per module: what it is THE place for, the names other code relies on, and the decisions behind them.
Part of the agent guide (`CLAUDE.md` › Layout). Keep an entry true in the same commit that changes its module.

```
scripts/raidhelper_roster.py  a Raid-Helper event export (JSON) → `<guild>/test_roster.yaml` rows ({name, character, cls, spec, rank}) for the
                       PRIVATE data repo: the test bench's seed then rehearses against the guild's real signup shape (§5.42); `--members` → the import rows
                       {discord_id, name, character, cls, spec} for Registry.import_members (POST /api/members/import, MCP import_members — §5.53: the
                       real roster from a signup list; skipped rows named, preview writes nothing, a rank needs the actor); specs → classes, never names here
scripts/answer_probe.py  the live probe of the answer lookups (design §5.68): the REAL model answers tests/answer_bench.BENCH through
                       answer_loop.answer on a scratch copy of fixtures/demo per case (bench_registry; never the data repo, nothing under out/:
                       a work folder under the system temp directory); judges each final answer on BenchCase.answer (each entry a fact or a
                       tuple of readings — unmet / readings; `answered_instead` lets an asks_back case pass by naming every match), `never` and
                       the ending; lookups reported, not judged; --model / --effort / --compare / --baseline (help.answer beside it) / --only /
                       --repeat / --budget (3 USD, its own usage file — never the bot's monthly cap) / --pass-mark 0.8; exit 0 pass, 1 under the
                       mark or a never hit, 2 nothing run, 3 its budget reached; results.json per run
scripts/serve_scratch.py  THIS worktree's site on a throw-away copy of fixtures/demo for screenshots (§5.67 phase 4; never the live bot):
                       a git-inited data repo under the temp directory (GitStore push=False), the demo characters imported, `--seed` = a two-raid open
                       one-off, a locked and a finished one, a schedule with regulars, a minimum; the bot = tests/test_raid_night.NightBot (Discord
                       recorded, never called), uvicorn on 127.0.0.1 only, the login = the test suite's bearer. Refuses with DISCORD_TOKEN set, on
                       LIVE_PORT, or on a folder outside the temp directory or holding anything it didn't write (MARKER: it deletes only what it
                       built); .env loading off and every secret out of the environment before AND after the imports; every module-level output path
                       in the scratch folder; the suite's refused network reads refused. scripts/shots.py <base> refuses without a URL.
                       `--member` = the site as a member who is not an officer: a throw-away OIBOT_WEB_SECRET (secrets.token_hex, this process only),
                       the lowest-id seeded main who is not the owner admitted (conftest.MemberDirectory, with the owner), and
                       <data>/member_cookie.txt = their session signed as web/app.py signs one; shots.py --member-cookie FILE shoots /app/events and
                       each open event from /api/me/events as that session, no bearer (<view>-member-events*.png)
                       `--browse` = a plain browser on this machine clicks through it: browse_as() wraps the app so every request carries the owner's
                       bearer (or, with --member, that member's cookie) — a dev copy to vet a PR beside the live bot (port 8799, never 8788)
  scripts/fetch_fonts.py  THE way the site's web fonts arrive (2026-12-15): Google Fonts' Latin + Latin Extended woff2 files, fetched once by hand into
                       web/static/fonts/ (hashed names + fonts.css + OFL.txt, committed) and served at /fonts/<name> by web/app.py site_font (woff2 immutable for a
                       year, the css a day). Every public page and the SPA link /fonts/fonts.css; the guide's CSP is font-src 'self'. Never link Google again.
  site_head.py         THE head every public page shares (production-readiness audit, 2026-12-14): SITE_NAME ("Early and Often"),
                       ICON_LINKS (the favicon / apple-touch-icon / theme-color tags; files in web/static/site/, served at the root by web/app.py
                       site_icon), titled(what) = "<what> · Early and Often" for a <title>, og(title, desc) = the link-preview tags for a page people
                       share (the guide, the guild homepage, a public schedule). No web imports: boss_guide / boss_notes build their own heads with it.
                       web/app.py also answers a browser's unknown address with not_found_page() (HTML, dressed on the front address; /api, /img,
                       /auth and tools keep the JSON 404) and publishes no /openapi.json. The SPA names each tab "<rail label> · <guild>" (App.tsx).
  web/app.py           FastAPI served inside the bot (OIBOT_WEB_BIND): Discord OAuth2, landing page, icon/emblem/card images (/img/icon/<art>.jpg = the CDN icon, cached; with no CDN — a scratch server — the generated badge, its letters the page's `?abbr=` (1–4 letters, the profile's, sent by the Assignments section) else the file name's; tests/test_icon_badge.py), old URLs → /app redirects;
                       published by a Cloudflare Tunnel (~/.cloudflared/config.yml → gm.earlyandoften.gg). Several guilds: `selected_reg` picks ONE guild per
                       request — `X-Oibot-Guild` header / `?g=<key>` (explicit: honoured or 403 not_member, never switched) > `oibot_guild` cookie > first
                       guild the person may open (guild_routing.member_of); homepage/not-member page = one card per LISTED server (`listed(bot)`:
                       GuildConfig.public — an unlisted guild is never named on the homepage, the not-a-member page, /api/public or /schedule);
                       a TEST server (GuildConfig.test_server, the owner 2026-12-20) is listed but its card sits under a second tab, Test servers
                       (split_test + tabbed(): radio buttons and CSS, no script; Guilds open) on the homepage, the not-a-member page (and NotMember.tsx)
                       and the /schedule index; /schedule with no ?g= and one non-test guild opens that guild's page; public_card carries `test`;
                       no invite → INVITES_CLOSED; GET /schedule[?g=<key>] = the PUBLIC raid schedule (no login: raid name + size, next three runs per
                       schedule in Registry.local12 words, nothing about members; schedule_sections, now schedule_view's, re-exported here) — design §5.49
                       Hardening (security review 2026-12-13; tests/test_web_auth.py): one salt per token kind (`session`, `oauth-state`, `confirm`); a "continue as" ticket is bound to
                       the browser its page was shown in (CONFIRM_COOKIE, hashed nonce in the ticket), spent once (used_tickets), refused on a cross-site Sec-Fetch-Site;
                       the security_headers middleware adds SECURITY_HEADERS (frame-ancestors 'none' / X-Frame-Options DENY, nosniff, Referrer-Policy) wherever a route set none of its
                       own (a page with its own CSP keeps its framing); with an https OIBOT_WEB_URL, TrustedHostMiddleware answers only OIBOT_WEB_URL's and OIBOT_WEB_FRONT's hosts,
                       127.0.0.1, localhost and OIBOT_WEB_HOSTS (comma list), every other Host gets 400.
                       The front address (the owner, 2026-12-13; tests/test_front_address.py): OIBOT_WEB_FRONT (front_url(): a bare http(s) origin, else none) = a SECOND address of this
                       same site, beside OIBOT_WEB_URL, where the guide is the front page — on_front(request) is the Host check, THE one place a route asks which address it is on:
                       `/` there = guide_page(home="/guild", home_label="Guild") for everyone (no session read, cacheable), /strats → 301 `/`, /guild = guild_home (the homepage, on every
                       address); origin(request) = the address a login returns to (redirect_uri). OIBOT_WEB_URL's address is untouched and stays what Discord links carry.
                       Strats <-> Guild without a flash (the owner, 2026-12-14): on the front address web/api.py spa() serves front_shell(index.html) = FRONT_HEAD
                       (first in <head>: html[data-front] + data-skin from guide.theme before anything paints, the paper behind it) and FRONT_ROOT (the bar inside
                       #root until the app mounts); App.tsx reads html[data-front] and draws the same bar while /api/meta is out. The three bars (boss_guide
                       .top.site, SITE_DRESS_CSS .sb, skin.css .sitebar) share view-transition-name sitebar and opt in to @view-transition, so a browser that
                       can fades the page under a still bar. The guide's script points a signed-in reader's Guild link at /app/me (no /guild redirect).
                       The move (step 4 of the plan): OIBOT_WEB_OLD (old_url()) = the address the site moved FROM; with a front address set, the `moved` middleware sends a GET / HEAD for
                       a page on that Host (moved_to(): MOVED_PAGES and /app/… but its assets; /strats → /) to the same page on the front address, 302 with its query. /api, /auth,
                       /img, /healthz and the MCP endpoint answer where they are asked. The links Discord carries move with OIBOT_WEB_URL, set to the front address at the same time.
                       THE site bar there: boss_guide.page(site=True) = SITE_BAR (Strats · Guild in the corner) + SITE_WHO (Log in; the page's script asks GET /auth/whoami → {name} or none,
                       no-store, and puts the name and /app/me there — the guide stays one page for every visitor), 'Updated' under the page; the app's twin is App.tsx's
                       .sitebar, switched on by /api/meta `front` (api.on_front ← app.state.on_front). scripts/serve_scratch.py --front = the front address on http://localhost:<port>.
                       The guild homepage, the public schedule, not-a-member and "Discord didn't answer" there: site_dress(page) = THE dress of a PAGE_HEAD page (SITE_DRESS_BAR with Guild lit,
                       its own Dark switch on guide.theme and the whoami call, SITE_DRESS_CSS = the guide's paper / ink / type over the dark card; 'Home' → /guild 'Guild homepage'); a route
                       calls dressed(request, page), which dresses on the front address only. On a phone the guide's bar keeps Guild, drops Strats (the reader is on it) and the tabs scroll.
  boss_guide.py        THE public raid guide (GET /strats prefers it; the page belongs to a GAME, never a guild — games() / profile_of(), `?game=`): profiles/<game>/boss_guide.yaml validated as `Guide` (raids →
                       encounters: facts, strategy {all,tank,healer,dps}; raid.prep {specs [{class, spec, items [{name, kind trinket/potion/elixir/weapon/rune/engineering/protection/healing, bosses (empty = every boss), swap, alts [names that fill the same row; PrepItem.words names it]}]}], notes} → prep_view() (prep_grid item × boss, then prep_pack; phones show only the pack) at #<raid>-prep-checklist, first in the raid's rail, replacing the sweep's old checklist encounter of that id; positions [Diagram {title, width_yards, marks [Mark {kind, x, y 0-100, facing,
                       radius yards, to path, label}]}] → diagram() / mark_svg() (inline SVG, numbers + escaped text only, moves by CSS offset-path), replays: profiles/<game>/boss_replays.json (or beside OIBOT_BOSS_NOTES_URL; the sweep's wcl_replay.py) = {encounter id: Replay {source, length, hz, box yards, actors [{k role, c class, s spec, d death s, w add window}] — never a name, tracks [half-yard x,y per frame], casts [{t, n}], more [the next fastest kills, ≤ KILLS-1, same shape]}}: Replay(Kill) and Replay.kills = fastest first; a file without `more` still reads, parse_replays() leaves out one that doesn't read, current_replays() keeps it fresh like the guide; GET /strats/replay/{id}.json?kill=i (web/app.py) serves one kill via kill_json() (never `more`); replay() draws the Positions section (with several kills a .rpv pick in the bar swaps the fetched kill and every [data-kv] piece: key, caption, the Abilities lanes / first / axis per kill (Row.more = casts in the other kills), .tl data-steps; canvas drawn by JS after a same-origin fetch, CSP connect-src 'self'; role key and play controls; its time line is abilities(rp=…) right under it) in place of the still diagrams tagged live, abilities, damage_taken, tips {classes,specs,roles,kind, items [TipItem {name, kills 0-100, top of `of` top parses (3 unless said), more}] optional}, notes) → page(guide, icons, classes, specs={'Class:Spec': role}):
                       the call sheet (Jon picked it of three, 2026-12-11): raid tabs in the top bar, a numbered rail per raid (00 Raid prep, then the encounters), hash-routed views per raid / prep / encounter. Dark (Jon, 2026-12-11: a switch, light stays the default, never prefers-color-scheme): THEME_BUTTON (top bar + pick panel for phones) sets html[data-theme=dark], held in localStorage guide.theme; THEME_JS in the head applies it before paint (its own CSP hash, THEME_HASH); every colour is a :root token (--onmark = ink on the highlighter, --c-<role> and --grid for the replay map, which reads them through pal()), inline SVG hexes are re-pointed by the [data-theme=dark] svg [fill=…] rules. encounter.timeline {length s, casts [{name, at [s]}], cooldowns [{class, spec, name, kills, parses [{length, at}], on ['Class:Spec'], note}], tag, sources} (the sweep's cooldown pull; lists uncapped in the model, abilities() draws TL_ROWS rows × TL_MARKS marks) → abilities(): the boss's casts, the picked spec's cooldowns (.tl-s, each use scaled by its own kill's length), then the ones cast on somebody else for every reader. Seconds may be fractions; Encounter.readable_timeline leaves a timeline that does not read out (never the whole guide). whole(): a guide past GUIDE_MAX characters is refused (TooLong, the last good copy stays), never cut short. An encounter sheet = facts (fact(): tanks / healers / armor as a bar when split_of() reads the sweep's '2: 63% · 1: 32% of 250 kills', else the text), plan by role (named(): a step's ability name is a jump, a.ab[data-ab], to its row), abilities() (Jon's pick of two, 2026-12-11: ability_rows() joins abilities + timeline casts + damage_taken by name into ONE list of Row, 'A / B' and 'A (on …)' take the casts of A; with a timeline each row has its cast marks and the cooldowns follow on the same axis, without one it is the plain list .tl.nt; with a replay (Jon's second pick, 2026-12-11) replay() is only the map + controls ABOVE it and abilities(rp=…) is its time line: casts and length from the replay's kill, a Deaths row, .tl[data-rp] whose lanes the script seeks from and runs a playhead through via --ph), positions, kit() (a spec's gear + consumable tips as rows via tip_items(): the tip's `items`, else read from the sweep's sentence, else the tip stays a line under Tips), evidence.
                       picker() = THE one class + spec pick (top bar, localStorage guide.spec): it shows that spec's kit block and prep list, marks its plan column (.role.you) and filters the tips; guide.packed keeps the ticks. Icons via /img/icon. Reuses
                       boss_notes.inline (the only markup path) and its fetch loader shape; remote_url() = OIBOT_BOSS_NOTES_URL's folder +
                       boss_guide.yaml. CSP by script hash. The hourly sweep keeps the YAML on the raid-notes branch.
                       PREP RULES (Jon, 2026-12-15): profiles/<game>/raid_prep.yaml = PrepRules {rename {log name: item} (a weapon enchant's label → its stone, Forever renames), readers {name: ["Class" / "Class Spec" / another name]}, one_row [[names]] (a shared cooldown / one buff → ONE row, merge_rows), add [{raid (empty = every raid with a prep list), who [readers / classes / "Class Spec"] or class + specs (empty = every spec; neither = every class), items (an item's bosses filter it to the raids that have them)}]}; kind food = 'Food' in PREP_KINDS; current() lays them over the guide (with_prep_rules, kept per source guide so the page cache's identity check holds). Hand rows go there, never in the sweep's copy (the next sweep overwrites it).
                       CREATURE TYPES (Jon, 2026-12-19): profiles/<game>/creature_types.yaml = CreatureTypes {encounters {encounter name: [Enemy {name, npc (Wowhead Forever NPC id), type}]} (read once from Wowhead's Forever NPC data through a browser; the cloud can't reach Wowhead), types {type: [TypeItem {name, item id, kind, effect (its Forever tooltip line), who (as PrepAdd.who)}]}}; current() lays it over the guide after the prep rules (with_creature_types, kept per source guide): the Type fact (type_words), Encounter.enemies / against → vs_blocks() 'Against <type>' under Tips in kit() (rows filtered by the pick like tips; the script hides a block the pick empties), and a PrepKind item becomes a swap row on the raid prep list of its specs for the bosses of that type (a row the logs already give on some bosses gains them). It wins over the sweep's creature_type guesses.
                       ONE SPEC AT A TIME (2026-12-14, the audit's weight spike): each spec's copy of a block (kit-s, tl-s, the prep .spec) is marked
                       spec_block() inside a slot(); page() strips the marks (every copy, as before); page_parts() → (the served page, its slots
                       empty <div data-slot>, <main data-specs>, + {'Class:Spec': fragment}); the script fetches the picked spec once from
                       GET /strats/spec/<Class:Spec>.html (web/app.py guide_render caches the parts per guide + replays) and drops each block in.
                       Live guide: 3,046 KB / 89k elements → 488 KB / 9k + about 96 KB for the picked spec.
  boss_notes.py        THE public boss notes (GET /strats, route in web/app.py): profiles/<game>/boss_notes.md (the hourly sweep's file; its
                       shape — # title, "Last sweep:", ## raid, ### boss, "- **Plan.**" then "- **Type:**" then tagged facts, ## Sources table —
                       is the contract) → parse() → page(). A small reader, not a Markdown engine: each line escaped, only bold / italic / tag
                       chips / http(s) links put back. current(root): OIBOT_BOSS_NOTES_URL (https, background refresh every REFRESH_S, last good
                       copy kept) else the file by mtime — a git pull or a push to that URL's branch updates it, no restart. CSP: the one
                       inline script by hash. has_notes → the ' · Boss notes' link on the homepage card and /schedule (guild_infos `notes`)
  web/api_ops.py       install_ops_api (called from api.py): POST /api/ops/change — `text` (officers, Claude) or typed `changes`/`ops` (tiered: a Save applies
                       unless Described.review, then needs_review + token; `confirmed`; `revs` config:<section> → 409; BOOT-prefixed tokens: expired → silent
                       re-preview when the fingerprint matches, restarted → shown again; §5.67 phase 4: review = Described.review OR asks_first — a
                       schedule's or raid's Save always previews its box first —, and a held structured token is DESCRIBED AGAIN at the press: other
                       words → needs_review + the fresh box + a new token, nothing written); the admin setup routes (/api/admin/config|aura|family|aura/reset|raid|
                       raid/reset|raid/schedule|raid/schedule/remove|recruitment|plain-permissions, + api_setup's channels via app.state.ops_translate) are TRANSLATORS
                       into changes through apply_ops under the SAME tier (D51): a warn-class / consequence batch needs `confirmed` + the section revs it touches,
                       else it answers `review_required` with the Described preview and writes nothing; no page posts to them (tests/test_frontend_source.py);
                       the text branch with the answer tools on (design §5.68): a question verdict, or a bare change (no ops, no questions,
                       nothing refused), → `reply` = help_answer(may_act=False, link=False, entry="site"), `questions` [] (ASK_GUIDE outside
                       the ask audience; /api/ask shares the constant)
  web/api_setup.py     install_setup_api (called from api.py; design §5.46): GET/POST /api/admin/channels (rows with `missing`/`problem`, never while Discord is
                       GET/POST /api/admin/event-channels (event_channels_view: the two categories, the delete rule, the server's categories, Archive's count, one sentence per category the bot can't use; owner writes through Registry.set_event_channels, turning deleting on or sooner answers first with consequences.archive_delete_consequence's box until `seen`).
                       channel_names(bot, reg) = {id: name} of the server's text channels for the Channels sections ({} while Discord is unreachable); POST /api/raid/{rid}/open takes `channels` (a one-off's own), /api/run/{key}/reschedule the channel keys in `timing`.
                       unreachable; POST = a translator through app.state.ops_translate), POST /api/admin/news-webhook (owner; the URL never in an ops line),
                       GET /api/admin/setup (checklist, invite, error alerts + the owner's choices and the settings rev; Host card for a superuser / the
                       bearer), GET /api/members/unregistered (officers: the people in the Discord server with no record — api.newcomers over bot.server_people; POST /api/members/save
                       with such a `uid` makes the record under that name, anyone else is refused NOT_IN_SERVER), GET /api/admin/left + POST
                       /api/admin/member/remove (officers' Remove record); discord_ready(bot, reg) → /api/meta.discord. No /api/admin/invite: the invite
                       is created AT the recruitment Save (invite_create). A stale membership (§2.9): web/app.viewer drops v.officer for any write
                       (v.stale_write → api.who 503 STALE_OFFICER). Companion tokens (§5.50, owner): GET /api/companions (rows, never a value),
                       POST /api/companions/issue (the value in that body ONCE, no-store; refused for MCP), POST /api/companions/revoke.
                       The server's guild (armory link §5.1): GET /api/admin/armory (officers read) + POST (owner: {name, preview} → found + sentences;
                       {name, guild_id, rev} → linked (no guild_id → 400: the previewed guild only), another id now → 409; {clear, preview?, rev?}; MCP writes need the owner as actor; 404 where
                       armory.available is false — /api/meta.armory is that flag); one ops.audited line per write naming the guild
  guides/              the leveling-guide tool (design §5.55): rxp_decode (decode / encode an RXPGuides import string: RC4 keyed from the BattleTag +
                       zlib + Adler-32; GuideError = the refusal in words), rxp_md (Markdown per guide group), rxp_json (GuideGame from
                       GameProfile.guides; dataset / summaries), explorer.html (the vendored one-file route explorer, data inlined in #guides-data),
                       build.py (build → out/guides/<guild>/<uid>/: explorer.html · RXPGuides_LocalGuides.zip · guide-text.zip · guides.json ·
                       status.json, swapped in whole; FILES = the downloads; OIBOT_RXP_ADDON = the host's addon zip for the free starter guides;
                       the inputs are never written or logged; lock_for = one build per member at a time); reissue.py = THE re-issue to the
                       member's own other account (reissue(text, tag, new_tag) → the new string, nothing written; convert_request = the DM's
                       `convert guide from <Tag1> to <Tag2> [given …]` read in code; CHANNEL_REFUSAL); library.py (§5.63) = the guild guide library:
                       <guild>/guides/index.yaml + one unlocked text per guide, a VERSION per faction (alliance|horde|both, id <faction>-<UTC stamp>),
                       latest = newest not withdrawn; upload (any member, unlocked once by their tag, UPLOADS_PER_DAY 5, STORED_MAX 12 MB per upload,
                       LIBRARY_MAX 200 MB in all — no delete) / issue (locked to the requester's tag in the upload's section `layout`, a withdrawn one officers only) / withdraw (a `guide` notice to the uploader) / restore, one commit each under a
                       per-guild lock, decode/encode under reissue.SLOTS; rows / the *_consequence sentences; NO BattleTag or string is ever written (D7)
  web/api_guides.py    install_guides_api (called from api.py): GET/POST /api/me/guide (status / build in a thread; MCP never builds), /clear,
                       POST /reissue (the other-account string as a no-store download; MCP never; the DM twin is discord_bot.guide_convert,
                       run first in on_message so the string reaches no model, memory or log),
                       GET /api/me/guide/explorer (inline, its own CSP sandbox, no-store), /file/{name} (the three downloads) — the folder is
                       always the session's own uid; /api/meta.guides = the version has the tool. The library (§5.63): GET /api/guides/library,
                       POST …/upload and …/{id}/download (members, never MCP), …/{id}/withdraw|restore (officers live, `preview` → sentences, MCP actor)
  web/api.py           JSON API (/api/*) for the React app + SPA mount at /app (history fallback to index.html). POSTs need `X-Requested-With: oibot` (CSRF).
                       Mutations reuse Registry/configops exactly like the Discord commands. Every route reads `v.reg` (the selected guild); `POST /api/guild`
                       sets the selection; SSE is per guild (`publish(topic, guild)`; None = every page); Discord-side site URLs carry `?g=<key>`.
                       GET /api/me's `sheets` rows = api_me.me_sheet_row (one per live raid; the members' event page reuses it); the members'
                       Events routes = install_member_events_api (web/api_member_events.py, docs/layout/events.md)
                       Phase 3 (§5.44): POST /api/ask (TellTheBot's question half over HelpMixin.help_answer: officer view for officers, member view
                       otherwise; an officer's request to act → {act: true}), GET /api/config/summary, /api/readiness + minimums/minimum/rev/slots,
                       /api/meta timezones (grouped, picked never typed) + about_max + cadence_presets, schedule_json next_if_active + the server's sentences
                       Listening (§5.59): GET /api/plain-permissions adds listen / listen_modes / listen_words / listen_ready / listen_recent (listen_json:
                       `when` in local12 words, channel_name); POST /api/admin/plain-permissions (api_ops) takes listen / set_listen into the same plain change
                       §5.67 phase 3: schedule_json carries `raids` (every raid of its lineup), `lineup`, `rev` (config_rev schedule:<id>), no is_default;
                       /api/raids `reset_rev` (raid_all:<rid>); POST /api/admin/raid/schedule {id, fields} / …/remove {id}; ev_json `part`, `event`,
                       /api/raids rows' `own` + the reply's own_sizes / own_hours / own_name_max (Add a raid, §5.70; the write = /api/ops/change kind `raid_add` {name, size, hours});
                       `occurrence`, `lineup` (rc.run_lineup), `start_local` (the picker's machine value), `cancel_tells_channel`; POST
                       /api/run/{key}/reschedule {start?, timing?, preview?, rev?} and /api/run/{key}/lineup {lineup, preview?, rev?} (officers, the verb
                       decides live; preview → {sentences, rev}; a refusal 400, a stale rev 409 with the fresh rev); /api/raid/{rid}/open (+ /preview)
                       take `lineup` (lineup_arg) and carry `occurrence` back (a different one → 409 + the fresh preview); the open route's and the
                       test bench's messages name the run (raid_views.run_title), never its key
                       §5.67 phase 4: /api/meta `page_words` (PAGE_WORDS), `confirm_words` (CONFIRM_WORDS), `leave` (LEAVE_TEMPLATE); box_refused /
                       box_stale = THE `preview` / `seen` handling of /api/run/{key}/lock | cancel | reschedule | lineup | layout (Undo my moves:
                       undo_box_for, RaidMixin.undo_moves) | strategy (strategy_box) and /api/raid/{rid}/open (box 11 = consequences.open_box_for, as /raid open; OPEN_UNREAD); POST
                       /api/admin/raid/regulars takes preview / seen on a removal (box 18); /api/run/{key}/move `shown` (+ by_id); /api/run/{key}/set
                       `spec` and its line through rc.site_words; /api/raid/{rid}/open/preview adds event_view.new_event_view when a lineup is sent,
                       open takes one_off_args (timing.lock_hours_before ∈ NEW_EVENT_LOCKS, rosters 1–4); /api/raids `page` (raid_page.raid_row),
                       /api/readiness `view` (raid_page.readiness_view); POST /api/run/{key}/autofill = Auto-fill groups (event_board.AutoFill; answers
                       at once with autofill_working, `wait: true` — MCP — answers when done); event_board.AUTOFILL_LISTENERS → autofill_heard →
                       publish('run:<raid key>'); GET /api/run/{key}/autofill/steps = a preview's better boards so far (event_board.Steps, officers;
                       event_board.STEP_LISTENERS → autofill_step → publish('autofill:<raid key>', officers=True)); POST /api/run/{key}/assign {roster (0), field, member?, value?, text?} = one assignment press
                       (RaidMixin.assign, officer=True, live_event; no box: saved at once) → {message, assignments: assignments.view of that
                       roster}, an AssignError → 422 with its sentence; `roster` a whole number ≥ 0 or refused ("Choose the roster by
                       its number."); the one raid-verb route NOT in rc.site_words, on purpose (it would strip `**` from a label);
                       install_events_api / install_schedules_api; the final fix wave: /api/run/{key}/remind (remind_box), /api/loot/{run}/end
                       (api_loot: end_box) and /api/run/{key}/move on a locked board (board_move_box) take preview → {box} and seen → 409 with the
                       fresh box (move: + the board) / 400 refusal box; EVERY route that returns a raid verb's line answers in rc.site_words (but /assign, above);
                       /strategy refused after the lock (consequences.strategy_refusal); api_ops' token apply re-describes its box under
                       config_lock in the write's step (apply_ops(expect=)): changed → a fresh box, nothing written
```
