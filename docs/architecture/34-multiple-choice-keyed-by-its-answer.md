# 34. Multiple choice keyed by its answer, not its number

Date: 2026-12-05
Status: accepted

## Context

The project's owner was asked "Which of the following is a valid operation
for ratio attributes but not for nominal attributes?". They chose
"Computing the ratio of two values" and were marked wrong. The key was
"Calculating the difference between two values".

### What happened

Practice is written by `practice_items/v2` (record 14). The prompt asked
for "four answer options written without numbers or letters, exactly one
of them correct (give its number)". The model answered with a JSON list of
four options and an integer `correct` from 1 to 4. The backend took that
integer as counting from 1, shuffled the options and stored the key.

Nothing said whether the number counts from 1 or from 0, and the options
came as a JSON list, which is counted from 0. The model wrote this item's
options in the order of the chapter's Table 2.2: equality, ordering,
difference, ratio. It gave `correct = 3`, and its explanation was about
ratios ("…which allows for calculating ratios"). Counted from 0, 3 is the
fourth option, the ratio. The backend counted from 1 and keyed the
difference.

The model is asked at temperature 0, so it gives the same answer every
time. The same prompt and passages, asked again, gave the same four
options, the same 3, and the same explanation.

### How often

The owner's library held 20 multiple-choice items, by v1 and v2. With each
item's shuffle undone (its seed is the item's evidence key), the model's
own explanation was set beside the option its number named. In 4 of the 20
the explanation describes the next option, so the key was one option
early:

| Question | Keyed | The explanation |
|---|---|---|
| A key difference between switching threads and switching processes | "Switching threads is more expensive…" | "…is cheaper because the memory mappings stay the same" |
| A known issue with shortest remaining time first | "It ensures that long jobs are always completed first" | long jobs starve |
| A policy guaranteed not to show Belady's anomaly | "evicts the page used most recently" | "evicts the page unused for the longest time" |
| Valid for ratio but not nominal attributes | "Calculating the difference" | "calculating ratios" |

In three of them the keyed answer is false, so a learner who knew the
answer was marked wrong. In the fourth, the owner's, it happened to be
true as well, which hid the cause.

### Why no check caught it

The one check on an item's answer is grounding: the search reranker scores
the question with its keyed answer against the passages the item cites,
and keeps it at 0.5 or more. The reranker scored every option of the 20
items, right or wrong, at about 0.9 to 1.0: it measures whether a sentence
is about the passages, not whether it is true. "Switching threads is more
expensive because it involves changing memory mappings" is about the
passages. The model's explanation, which described the right answer each
time, was compared with nothing.

## Decision

### The model writes the right answer, never its number

`practice_items/v3` asks for:
- the question;
- its right answer, written out in full;
- three wrong answers, each false according to the passages, and none of
  them also an answer to the question;
- one sentence on why the right answer is right.

The schema has `answer` and `wrong` in place of `options` and `correct`.
The backend makes the four options from them and shuffles them with the
item's seed, as before. The key is the answer the model wrote, wherever the
shuffle puts it: there is no number to count wrongly. Grounding scores the
question with that answer.

v1 and v2 stay as they were released, and v3 is added to the released
prompts' checksums (record 08).

### The items keyed by number are retired

A migration retires every multiple-choice item that v1 or v2 wrote, and
marks it `"retired_because": "keyed by number"`. Nothing in an item tells
whether its number was counted from 1 or from 0. Its answers are kept as
retired items' answers are (record 14), and count towards the learner's
state as given.

### Practice an earlier prompt wrote is out of date

A concept was "ready" as long as its items' passages were unchanged, so a
new prompt would never have reached practice already written. A concept
whose practised items an earlier prompt wrote is now "outdated". Computed
exercises are left out of this, since they have a prompt of their own. Its
items are practised until it is prepared again, which writes it with the
current prompt and retires the old items.

The page's note on outdated practice says either cause: its material
changed, or it was written before practice was written the way it is now.

## Measured

The local model (ministral-3:8b) was asked with v2 and with v3, on the
concepts of the four mis-keyed items.
- **v2** on "Attribute type" gave the owner's question again: the same four
  options in the same order, the same `correct = 3`, the same explanation.
- **v3**, on each of the four:
  - *thread:* the right answer is "cheaper because the memory mappings
    remain unchanged". The three wrong ones are false.
  - *shortest remaining time first:* the right answer is that long jobs
    can starve. The three wrong ones are false.
  - *Belady's anomaly:* the right answer is that FIFO suffers from it. The
    three wrong ones are false by the passages.
  - *Attribute type:* a contrived question, which says "according to the
    passages". It is dropped by record 14's rule against mentions of
    passages, so the concept gets no multiple-choice item that time
    rather than a flawed one.

In every v3 item the key is the answer the explanation is about, by
construction.

## Testing

- **The rule:** the key is the answer the model wrote, wherever eight
  seeds shuffle it. The other multiple-choice rule tests are rewritten for
  the answer and the wrong ones, numbering stripped and repeats refused.
- **Outdated practice:** a concept whose items an earlier prompt wrote is
  outdated with its items still practised. Preparing it again writes v3
  items, retires the old and makes it ready.
- **The migration:** it retires a v2 multiple-choice item and marks it.
  It leaves a v2 true/false item and a v3 multiple-choice item alone.
  Going down restores the item.
- The fake model writes the new form, so every practice test, and the
  end-to-end journey's practice, use it.

## Consequences

- **Every concept's practice shows as out of date** until prepared again.
  Writing it takes the local model about half a minute a concept.
- **Concepts lose their multiple-choice item** until then: 20 in the
  owner's library. Their other items are still practised.
- **Answers already given stay as they were marked.** That includes the
  owner's answer to the ratio question and the one to the switching-threads
  question. Which of the old keys were wrong could only be told by reading
  each explanation, not by a rule.
- **A wrong answer is still the model's judgement.** v3 asks that each wrong
  answer be false according to the passages, and that none also answer the
  question, but nothing checks it, and the reranker cannot (see above). One
  of the four measured items called "the clock algorithm suffers from
  Belady's anomaly" a wrong answer. The passages do not say otherwise, but
  in fact it can. A question with more than one right answer can still be
  written, more rarely. *Amended 2026-12-06:* [record 35](35-multiple-choice-checked-option-by-option.md)
  checks each option alone, and drops an item if its answer is judged wrong
  or another option judged right.
