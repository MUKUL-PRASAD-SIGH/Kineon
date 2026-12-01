# Labelling rules for training recordings

Draft, 1 Dec 2026. Review with everyone who records before the first session, and change it only between recording days, so every window in one training set follows the same rules.

These rules decide what each label means. A model can only be as consistent as its labels, so when in doubt, label `unsure` and move on.

## Before a session

- [ ] The participant has agreed in writing to their recordings being used to train the model, and knows they can withdraw.
- [ ] They have a code (`p01`, `p02`, …). Names live only in a separate private list, never in labels, file names or chat.
- [ ] The backend runs in capture mode on a separate database: `KINEON_CAPTURE_DIR=data/capture KINEON_DB=data/capture.db`.
- [ ] The watch is on the wrist named in the session plan, with the strap snug unless the plan says loose.
- [ ] The watch app is tracking and readings are reaching the laptop (the label's `windows_recorded` count goes up).

## During a session

1. Set the label to `none`.
2. Start the activity and settle into it for about 5 seconds.
3. Set the activity's label. The labeller page or `POST /v2/capture/label` both work.
4. Do the activity for 60 seconds. That gives about 6 windows of 10 seconds.
5. Set the label to `none` before stopping or changing activity.

Steps 1 and 5 matter: windows that straddle a change are labelled `none` and dropped, so the model never learns from half one activity and half another.

## What each label means

| Label | Counts as | Do | Do not |
| --- | --- | --- | --- |
| `rest` | not tremor | Forearm resting on a table or lap, hand relaxed and still. Sitting quietly, watching a screen | Fidget, talk with your hands |
| `tremor_mimic` | tremor | Imitate a steady resting tremor: forearm resting, hand shaking rhythmically. Vary the style between recordings with the labeller's **Tremor style** (slow about 4 per second or fast about 8; fine or large; or during movement, such as while pouring) | Shake wildly, change speed in the middle of a recording, stop and start |
| `postural_bottle` | tremor | Hold a half-full bottle out in front at shoulder height and imitate a fine steady tremor while holding it | Drink from it, swing it |
| `brushing` | not tremor | Brush teeth normally, as you do every day. Alternate manual and electric brushes between sessions | Exaggerate the strokes |
| `writing` | not tremor | Write sentences on paper. Alternate pen and pencil between sessions | Draw large shapes |
| `stirring` | not tremor | Stir a cup of tea, then a pot or pressure cooker | Whisk fast |
| `walking` | not tremor | Walk at a normal pace with arms swinging freely, indoors or outdoors | Carry things in the watch hand |
| `waving` | not tremor | Wave hello at different speeds, as if greeting someone across a room | Shake the hand like a tremor |
| `typing` | not tremor | Type on a laptop keyboard or phone | Rest the wrist without typing |
| `other` | not tremor | Other everyday activities. Say which in the session log: eating with the hand, rolling rotis, chopping, folding clothes, using a phone | Anything that looks like a tremor imitation |
| `unsure` | dropped | Anything that went wrong or you cannot label cleanly: the participant sneezed, dropped something, the activity changed early | |
| `none` | dropped | Between activities, while setting up, during breaks | |

**Imitated tremor is voluntary.** It stands in for real, involuntary tremor until patients are recorded. Keep it labelled as imitated in every result and claim.

## Recording conditions

Set **Wrist**, **Dominant hand** and **Strap** in the labeller at the start of every session. They're saved with every label, so results can be reported by condition. Set **Tremor style** before pressing a tremor button. See [`laptop-c-extra-recordings.md`](laptop-c-extra-recordings.md) steps C2 and C3.

## Session plan

Each participant records each of the eight main labels (`rest`, `tremor_mimic`, `postural_bottle`, `brushing`, `writing`, `stirring`, `walking`, `waving`) three times, for 60 seconds each. `typing` and `other` are welcome extras.

| Session | Wrist | Strap | Notes |
| --- | --- | --- | --- |
| `s1` | Usual watch wrist | Snug | Manual brush, pen, cup |
| `s2` | Other wrist | Snug | Electric brush, pencil, pot |
| `s3` | Usual watch wrist | Loose | Any; this is how people really wear watches |

Change the order of activities between sessions so tiredness does not line up with one label.

Target for a first training set: at least 4 participants × 8 labels × 3 sessions, about 576 windows. More people beats more minutes from the same people, because the test holds out whole people.

## Look-alikes

Look-alikes are everyday movements that can look like tremor on a wrist: rides, electric toothbrushes, washing, chopping, clapping and more. The full list, the evidence and why each one matters are in [`false-positives.md`](false-positives.md).

- Record them with the labeller's **Look-alikes** buttons, 60 seconds each, the same way as any activity.
- Each button saves a **not-tremor** label (mostly `other`) plus a tag such as `auto_rickshaw`. The tag is not a new label: it only lets the comparison report each look-alike on its own.
- Look-alikes are tagged, never labelled as tremor. The API refuses a look-alike tag on `tremor_mimic`, `postural_bottle`, `none` or `unsure`.
- If a participant shows a real tremor during a look-alike (caffeine, cold, stress), press **Mark unsure**. Never let a real tremor be saved as a look-alike, or a look-alike as tremor.
- Record rides as a passenger only. Never while driving or riding.

## Session log

Keep one line per activity, in a shared sheet that stays private to the team:

| Date | Participant | Session | Label | Start time | Wrist | Strap | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-02 | p01 | s1 | brushing | 10:14 | left | snug | manual brush |

Write down anything unusual in Notes. If a label was set wrong, note the time span; it can be fixed in the capture file before building the training set.

## Honest limits

- Imitated tremor is not patient tremor. Report it that way every time results are shown.
- Team members are young and healthy; patients are older and move differently. A model trained only on the team is a starting point, not a validated tool.
