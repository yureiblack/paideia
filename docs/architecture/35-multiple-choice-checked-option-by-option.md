# 35. Multiple choice checked option by option

Date: 2026-12-06
Status: accepted

## Context

Record 34 stopped the model naming the right option by number. It left one
fault, which it recorded: whether each wrong answer really is wrong is the
model's judgement, and nothing checked it. A question with two right
options marks a learner wrong for a right answer.

The owner's question shows it. "Which of the following is a valid
operation for ratio attributes but not for nominal attributes?" offered:
- computing the ratio of two values;
- calculating the difference between two values;
- ordering values;
- comparing values for equality.

Even keyed as the model meant, on the ratio, two other options are right:
differences and order are valid for ratio attributes and not for nominal
ones.

Grounding cannot see this. The reranker scores any option about the
passages at about 0.9 to 1.0, true or false (record 34).

## Decision

### Each option is judged alone

A multiple-choice item that passes every other check, grounding last, is
checked once more. The model is asked about one option at a time. Each
time it is shown:
- the passages the item cites;
- the question;
- that one option, and no other.

It is asked "Is the proposed answer a correct answer to the question,
according to the passages? Give one sentence of reason, then true or
false." The answer has a reason, then the verdict, so the verdict follows
the reason.

The item is kept only if its own answer is judged right and every wrong
one judged wrong. Otherwise it is dropped, with the reason recorded beside
the others (record 14):
- "its answer judged wrong by its passages";
- "another option judged right by its passages".

The options are asked about one at a time because the question differs.
Shown all four, a model is choosing the best of them, and the best is not
the same as the only one. The model that wrote the ratio question had all
four options in front of it, and chose the ratio. Asked of "calculating
the difference" alone, it said yes.

### The answer first, and no more than needed

The item's own answer is asked about first, then the wrong ones in the
order the learner sees them. Asking stops once the item is dropped. A kept
item costs four questions; a dropped one, one to four.

### By the passages the item cites

The check reads the passages grounding scores against: the ones the item
cites. They are shown with their formulas between dollar signs, as every
prompt shows them (record 24).

### An item that cannot be checked is not kept

If the model cannot answer, the item is dropped, "its options could not be
checked", with the reason. The concept's other items stand, as they do
when exercises cannot be chosen (record 27).

### A prompt of its own

The question is the prompt `option_check/v1`, released and locked by its
checksum like every other prompt (record 08). A multiple-choice item
records `"options_checked_by": "option_check/v1"` in its metadata.

`practice_items/v3` (record 34) and this check arrive together. Every v3
multiple-choice item is checked, so no earlier item needs marking.

## Measured

On the local model (ministral-3:8b), through the code as built.

**The 20 multiple-choice items the owner's library held**, written by v1
and v2, each keyed as the model's explanation meant (record 34). 16 were
kept, and 4 dropped:

| Question | Dropped because | What is wrong with it |
|---|---|---|
| Valid for ratio but not nominal attributes | "Calculating the difference" judged right too | It is right too. |
| A key difference between a context switch within a process and one between processes | Its answer judged wrong | Its answer, "the first is more expensive", is false. |
| What happens when a program's page is not loaded | Its answer judged wrong | Its answer says the hardware loads it, and the passage says the kernel does. |
| A policy guaranteed not to show Belady's anomaly | Its answer judged wrong | Its explanation names LRU, which is no option. By the passages, no option is right. |

All 16 kept were read by hand. Each answer is right, and each wrong one
wrong, by its passages. An earlier run asked about every option, without
stopping. It dropped the same 4, and it made one mistake: "Ordering values"
in the ratio question was judged wrong, though it is right. That item
was dropped anyway, for the difference.

**Practice written afresh with v3 and the check**, for the same items'
20 concepts:
- 14 got a multiple-choice item. All 14 passed the check, and were read
  by hand: each answer is right, and each wrong one wrong by its passages.
- 6 got none. Their items were dropped before the check, by record 14's
  rules against mentions of passages and overlong text.

v3 wrote no item the check had to drop. The check's evidence is the 20
older items, where it dropped the 4 flawed ones and none of the 16 sound
ones.

Writing a concept's practice took 33 seconds on average. The median was 29
seconds for concepts whose item was checked, and 25 for those whose item
was dropped before the check: the four questions cost about 4 seconds.

## Testing

- **The check:**
  - each option is asked about alone, the answer first, with no other
    option in the prompt;
  - formulas are shown between dollar signs.
- **Dropping:**
  - another option judged right drops the item, and asking stops at that
    option;
  - an answer judged wrong drops the item after one question;
  - a check the model cannot answer drops the item alone, with its reason;
  - the concept's other items are kept in each case.
- **Grounding comes first:** an item it drops is never asked about.
- **Provenance:** a stored multiple-choice item records the check that
  passed it.
- **The fake model** judges an option right if it is written in the
  passages it is shown. Its right answer is taken from them, so every
  practice test and the end-to-end journey run through the check.
- Turned off, the check fails five of these tests.

## Consequences

- **Up to four more questions to the model** a concept, about 4 seconds
  on the local model.
- **A concept whose item is dropped has no multiple choice.** The same
  passages, model and prompt never write twice, and at temperature 0 they
  would write the same item. Its other items are practised.
- **The check is the same model as the writer.** It judges by the
  passages, so a sound item is not enough: the model must also read the
  passages rightly. In the one run that asked about every option, it
  missed one of the two extra right options, but still caught the item.
- **"By the passages" is the standard.** An option true in fact but not
  said in the passages is judged wrong. The Belady item v3 wrote is kept
  with "the clock algorithm suffers from Belady's anomaly" as a wrong
  answer. The passages say only that FIFO does, but in fact the clock
  algorithm can too. A learner who knows more than the passages can still
  be marked wrong.
- **True/false statements are not checked this way.** A statement's truth
  is still the model's judgement, checked only by grounding.
