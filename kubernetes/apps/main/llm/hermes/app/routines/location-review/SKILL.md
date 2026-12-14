---
name: location-review
description: Review yesterday's location history in Dawarich each morning in the Location chat, fix what needs no one, ask the user the rest, and apply their answers or corrections, today's saved for the next morning; and point to the Location chat from the briefing and the evening check-in. Use when "Run the location-review routine." arrives, when the daily-briefing or evening-checkin routine reaches its location step, or when the user answers it or asks to review, fix, change or correct a day's location data, today's included.
---

# Location review

The tools do the thinking. They read the day, write the message for the user
and take the user's reply as typed. Your job is to pass text along unchanged
and to pick the right tool.

Call tools by their exact names with `tool_call`. If a name is not found,
search for the part after `mcp__tools__`. A day is written `YYYY-MM-DD`. Do
not pass `tz` unless the user said they were in another time zone that day.
If a tool answers `status: running`, call
`mcp__tools__dawarich_ops_job_result` with its `job_id` until it is done. If
a call fails, say which one and what its `error:` line says, and stop.

Every tool prints a block between the lines `MESSAGE` and `END MESSAGE`.
That block is for the user. Send it exactly as printed: same lines, same
numbers, nothing added inside it, nothing left out.

## The Location chat

The review has a conversation of its own, the Location chat: a Hermes
(private) chat in Paseo, where its map is drawn, and the same conversation in
the user's phone app. Paseo sends it "Run the location-review routine." every
morning at 06:45, before the briefing (a heartbeat on that chat). The
briefing and the evening check-in run in the Bot Chat and only point here
("Pointing to the Location chat", below); the user answers here.

## Each morning, in the Location chat

When "Run the location-review routine." arrives, one call:
`mcp__tools__dawarich_ops_day_auto` with no arguments. It looks at
yesterday and the week before, fixes by itself the days where there is
nothing to ask, and changes nothing else.

Its first line starts with `AUTO`. Send:

```
Location: <the first line, without the word AUTO>

<the MESSAGE block>
```

Then, if it printed them, the `ALSO FIXED:` line and the `STILL OPEN` lines,
as printed. Do not call any other tool in this step. When the text asks
something, this skill's "In Paseo" below draws the questions after it.
When it asked nothing and fixed nothing, send only its first line.

## Pointing to the Location chat

In the Bot Chat, for the briefing and the evening check-in: one line that
says where the questions are and links there. Ask nothing here and draw no
map: the user answers in the Location chat.

1. Find it: `session_search` with
   `query: "\"Run the location-review routine\""`, `sort: "newest"`,
   `limit: 1` and `detail: "full"`. The result is the Location chat's latest
   morning prompt: its `session_id` is the chat, and the message after the
   prompt is that morning's review, starting with `Location:`.
2. The link is `[Location chat](vory://chat/<session_id>)`, written out with
   that `session_id`. The Vory app opens it.
3. In the morning: when that prompt is from this morning (Toronto time),
   the line is the review's first line, then the link:
   `Location: 3 questions about Sunday. [Location chat](vory://chat/…)`.
   Leave the line out when the review asked nothing and fixed nothing. When
   the prompt is older, the line is `Location: the review has not run this
   morning.` and the link.
4. In the evening: `mcp__tools__dawarich_ops_day_plan` with today's date,
   which only reads. With questions in its `MAP` line, the line is
   `Location: <how many> questions about today, in the` and the link, then
   `. Answer them tonight; they are applied tomorrow morning.` Without,
   leave the line out.

When `session_search` finds nothing, say `Location: the Location chat is not
set up.` without a link. In Paseo the line is `Text` without the link: the
Location chat is in Paseo's list.

## In Paseo

When `day_auto` asked something, its questions are a card of their own, sent
right after its text, drawn from the `MAP` line it printed after
`END MESSAGE` (one JSON object: `day`; `stays` in order, each with `name`,
`from`, `to`, `lat`, `lon` and `q`, the number of the question about it;
`questions`, each with `q`, `kind` (stop, leg or track), `at`, a leg's
`until`, `lat`, `lon`, the `places` nearby with their distance `m`, a leg's
`to`, and `default`). The user answers on the map, without Dawarich open.

1. Title: "Location, <the day's weekday and date>".
2. The overview: one `Map` of every stay and question in time order, with
   `route: true`. A stay's pin: `name` its place, `note` its times. A
   question's pin: `name` "❓ HH:MM stop" (or "❓ HH:MM" for a leg), `note`
   what it is. Map numbers its pins itself: no question numbers in names,
   and no separate timeline (its list is the timeline).
3. `Tabs`, one per moment, named by time ("12:14 stop", "17:31 trip to
   Martine's"). A leg and the stop questions inside it (their `at` between
   the leg's `at` and `until`) share one tab. Each tab is a `Row` of a
   zoomed `Map` (the spot as "You" and its `places`; for a leg both ends and
   its stops, `route: true`) and a `Stack`: one `Text` line of what the
   points show, then a `Choice` per question.
4. Every `Choice` ends with "Other", followed by
   `$q2 == "Other" ? Input($q2o, placeholder: "...") : Text("")`, written
   out for each question: an `Input` takes its `$state` itself, never
   through a helper. A stop: "Passing" and its nearest places. A leg:
   "Walk", "Bike", "Streetcar", "Car / Uber". A track: "Noise", "Keep". The
   state is the default ("Passing" for "passing").
5. A last tab, "Something wrong?": any stay can be wrong even when nothing
   asked about it (the bar it guessed was another one). A `Select` of the
   stays as `"<key> · <name>"` (each stay's `key` in the `MAP` line, like
   `stop 18:00`) and an `Input` for the right place. When the input is
   filled, the reply gains `, <key> <place>`. One correction per send.
6. No `Form` here. The reply is built live with `+` (no backquoted
   template) and sent by a button, the date first so it comes back to this
   skill. When the `MAP` line has a `url`, a `Row` of that button and
   `Button("Open in Dawarich", OpenUrl(<url>), icon: "external-link")`,
   the url written out as printed:

```ui
$q1 = "Passing"
$q1o = ""
$q2 = "Walk"
$q2o = ""
$fixat = "stop 18:00 · Wine bar"
$fixto = ""
pick = (v, o) => v == "Other" ? (o || "?") : v
fix = $fixto == "" ? "" : ", " + $fixat.split(" · ")[0] + " " + $fixto
reply = "Location 2026-12-06: 1 " + pick($q1, $q1o) + ", 2 " + pick($q2, $q2o) + fix
Card("Location, Sunday the 6th", [
  Map([
    {name: "Home", lat: 43.6532, lng: -79.3832, note: "until 11:14"},
    {name: "❓ 12:14 stop", lat: 43.6540, lng: -79.3860, note: "4 min, by Cafe Luna"},
    {name: "❓ 17:31", lat: 43.6532, lng: -79.3832, note: "2.8 km to the wine bar"},
    {name: "Wine bar", lat: 43.6600, lng: -79.4000, note: "18:00-20:58"}
  ], route: true),
  Tabs(["12:14 stop", "17:31 trip to the wine bar", "Something wrong?"], [
    Row([
      Map([{name: "You", lat: 43.6540, lng: -79.3860, note: "12:14-12:18"}, {name: "Cafe Luna", lat: 43.6541, lng: -79.3861, note: "17 m"}]),
      Stack([Text("4 minutes, on the way home."), Choice($q1, ["Passing", "Cafe Luna", "Other"], label: "What was it?"), $q1 == "Other" ? Input($q1o, placeholder: "Where were you?") : Text("")])
    ]),
    Row([
      Map([{name: "Home", lat: 43.6532, lng: -79.3832, note: "left 17:31"}, {name: "Wine bar", lat: 43.6600, lng: -79.4000, note: "18:00"}], route: true),
      Stack([Text("Walking pace, then 1.5 km at up to 28 km/h."), Choice($q2, ["Walk", "Bike", "Streetcar", "Car / Uber", "Other"], label: "How did you get there?"), $q2 == "Other" ? Input($q2o, placeholder: "How did you get there?") : Text("")])
    ]),
    Stack([
      Select($fixat, ["stop 00:00 · Home", "stop 18:00 · Wine bar"], label: "Which stay is wrong?"),
      Input($fixto, placeholder: "Where it really was")
    ])
  ]),
  Text(reply),
  Row([
    Button("Send answers", Send(reply), variant: "primary"),
    Button("Open in Dawarich", OpenUrl("https://dawarich.example.org/map/v2?panel=timeline&date=2026-12-06"), icon: "external-link")
  ])
])
```

Where the points suggest what the plan did not (a wait at a stop, then a
ride at 28 km/h, is a streetcar, not the bike the speed guessed), say it in
that tab's line; the default stays the tool's. The days on the `STILL OPEN`
lines stay text in the briefing; when the user asks for one, draw the same
card from `day_plan`'s `MAP` line.

## Today, before it settles

A day can be fixed only once it has settled: over, and no upload for six
hours. Today's questions can still be answered while the user remembers:
the answers are saved, and the next morning's `day_auto` applies them.

- When the user asks about today (in the Location chat, usually after the
  evening check-in pointed there): `mcp__tools__dawarich_ops_day_plan`
  with today's date. With questions, draw the card of "In Paseo" from its
  `MAP` line, titled "Location, today", or outside Paseo send its MESSAGE
  block; without, say there is nothing to ask about today.
- The answers come back as `Location <today's date>: …`, as from any
  card: see the next section.

## When the user replies with answers

The message numbers its questions. The user answers with those numbers
("1 bike, 2 passing, 3 the cafe"), or says "ok" to take the defaults.

When the date is today's, or `day_fix_check` says `not applied: the day is
not settled yet`, save instead of fixing:
`mcp__tools__dawarich_ops_day_save` with the same `day` and `reply`. It
writes nothing to Dawarich. Read the plan it prints as in step 2 below,
then send its MESSAGE block and one line: "Saved. Applied tomorrow
morning, once the day has settled." Questions still open in it are asked
the same way, and saved the same way.

Otherwise:

1. `mcp__tools__dawarich_ops_day_fix_check` with `day` (the date of the
   message they are answering) and `reply`, the user's text exactly as they
   typed it. Do not translate it and do not turn it into ids. From the card,
   the reply is `Location <date>: 1 …, 2 …`, perhaps with `stop 18:00 <place>`
   at the end (a correction the tool reads as it is): the date is `day`, the rest
   after the colon is `reply`. An answer "?" or in words the tool does not
   read is a correction for that question: see the next section.
2. Read the plan before applying. An answer that became a new place named
   after the words typed ("Just The Streetcar Stop") was misread: ask that
   one again, with "passing" or the place, and do not apply.
3. If the result has a `plan:` line, call `mcp__tools__dawarich_ops_day_fix`
   with the same `day`, the same `reply`, and `plan`, the token on that
   line. Then send the MESSAGE block it prints: that is the day as it now
   stands.
4. If the result has no `plan:` line, send its MESSAGE block and the line
   under it that starts with `not applied` or `nothing to fix`. A question
   still open means the user has to answer it: ask only that.

If the tool says `error: cannot read`, the reply was not a list of numbered
answers. It is probably a correction: see the next section.

## When the user says something was wrong

"The 14:12 stop was the bakery", "I took the bus", "that wasn't a stop".
This works on any day, fixed or not. Pick one row, fill it in with the times
from the message's timeline, and call
`mcp__tools__dawarich_ops_day_change_check` with `day` and `change`:

| The user says                         | `change`                                                              |
| ------------------------------------- | --------------------------------------------------------------------- |
| a visit was at another place          | `{"op": "place", "at": "14:12", "place": "the name they gave"}`       |
| a leg was travelled another way       | `{"op": "mode", "at": "13:58", "mode": "bus"}`                        |
| one visit was really two places       | `{"op": "split", "at": "19:00", "first": "name", "second": "name"}`   |
| several legs were one ride            | `{"op": "merge", "from": "13:40", "to": "14:10"}`                     |
| a visit was no stop: traffic, waiting | `{"op": "not_a_stop", "at": "13:43"}`                                 |
| there was a stop that is missing      | `{"op": "stop", "from": "14:28", "to": "14:40", "place": "the name"}` |

`at` is the start time of the visit or leg on the timeline. A place is the
name the user said; the tool finds it. For `split`, add `"cut": "20:30"`
only when the user says when they changed place, or when the tool asks for
it.

Then tell the user the `change:` line in your own words. With a `plan:`
line, call `mcp__tools__dawarich_ops_day_change` with the same `day`, the
same `change` and that `plan`, and send the MESSAGE block it prints. Without
one, say what its `error:` or `problem:` line says. One correction per
call; for two corrections, do the first to the end, then the second.

## When the user asks about a day

`mcp__tools__dawarich_ops_day_plan` with `day`, then send its MESSAGE block,
or in Paseo the card of "In Paseo" from its `MAP` line.
Use it for a date on the `STILL OPEN` list, or when the user asks what a day
looks like.

## Rules

- Never call `day_fix` or `day_change` without the `plan:` token from its
  `_check` call for the same arguments, made in this conversation.
- Never write a spec, and never call `day_apply`.
- A day that says `not settled` is still receiving points: never fix it.
  Save the user's answers with `day_save` ("Today, before it settles");
  the next morning's run applies them.
- Never tell the user a leg, a ride or a stay is not there without reading
  the day: `mcp__tools__dawarich_ops_day_summary` with `day` lists every
  track under "existing tracks" and the raw stays and moves. A track or
  points over the stretch mean it is a fix, never a reconstruction: answer
  the stop at the end of the ride ("Home", or the place), or `day_change`
  `stop` to add that stay; the leg is then built and its mode asked, and
  `day_change` `mode` sets it. A ride shows in the app as long as its track
  exists, whatever the timeline says.
- A ride that changed mode halfway is answered as it was said, on its
  leg: `leg 23:31: walked to the stop, then the streetcar`. The plan cuts
  a walk and a ride where the pace changes; two rides need the time it
  changed (`bike then streetcar at 23:06`). Read the plan it prints before
  applying.
- Only hours with no point at all need the workshop
  (`dawarich-reconstruct-day`). Say so plainly and leave the day as it is.
