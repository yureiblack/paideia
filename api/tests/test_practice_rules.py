"""Tests for the practice rules in app/practice.py.

Purpose: which items a learner ever sees, and what happens after. Text is
plain and never talks about passages; options differ, lose the model's
numbering and are shuffled the same way every time; true/false statements
are true or false as asked; difficulty follows the kind of item; review
follows Leitner boxes; sessions mix concepts.
"""

import hashlib
import itertools
from datetime import UTC, datetime, timedelta

import pytest

from app.practice import (
    DIFFICULTY,
    INTERVALS,
    Candidate,
    flashcard,
    interleave,
    multiple_choice,
    pick,
    schedule,
    short_answer,
    tidy,
    true_false,
    unquoted_maths,
    wanted_truth,
)

NOW = datetime(2026, 11, 11, 9, tzinfo=UTC)


@pytest.mark.parametrize(
    ("text", "tidied"),
    [
        ("A thread has its own stack (passage [1]).", "A thread has its own stack."),
        ("It caches translations [2].", "It caches translations."),
        ("FIFO suffers from it (passages 1 and 3).", "FIFO suffers from it."),
        ("Wait blocks (see passage 2) when negative.", "Wait blocks when negative."),
        ("  Quantum   of 10 to 100 ms. ", "Quantum of 10 to 100 ms."),
        (
            "Which is not a condition for deadlock according to the passages?",
            "Which is not a condition for deadlock?",
        ),
        (
            "It is false because passage 1 explicitly states that LRU never shows it.",
            "It is false because LRU never shows it.",
        ),
        (
            "The passages state that ordering locks prevents it.",
            "Ordering locks prevents it.",
        ),
        (
            "Optimal evicts the latest-used page, as mentioned in passage 1.",
            "Optimal evicts the latest-used page.",
        ),
    ],
)
def test_citation_marks_and_attributions_are_removed(text, tidied):
    assert tidy(text, 300) == tidied


@pytest.mark.parametrize(
    "text",
    [
        "What does passage 2 say about deadlock?",
        "The passages describe four conditions as necessary.",
        "**Deadlock** is a state.",
        "A state where:\nprocesses wait.",
        "",
        "x" * 301,
    ],
)
def test_mentions_of_passages_formatting_and_overlong_text_are_refused(text):
    assert tidy(text, 300) is None


def test_options_lose_their_numbering_and_are_shuffled_the_same_way_each_time():
    def draft():
        return multiple_choice(
            "Which is not a condition for deadlock?",
            "C: Priority scheduling",
            ["1. Mutual exclusion", "2) No preemption", "Hold and wait"],
            "It is not one of the four.",
            [1],
            "seed",
        )

    first = draft()

    assert first == draft()
    assert sorted(first.content["options"]) == [
        "Hold and wait",
        "Mutual exclusion",
        "No preemption",
        "Priority scheduling",
    ]
    assert first.content["options"][first.content["correct"]] == "Priority scheduling"
    assert first.claim == "Which is not a condition for deadlock? Priority scheduling"


def test_the_key_is_the_answer_the_model_wrote_never_a_number():
    # The cause of record 34: the model named the right option by number and
    # sometimes counted from 0. Now it writes the answer itself, and the key
    # is that answer wherever the shuffle puts it.
    for seed in ("a", "b", "c", "d", "e", "f", "g", "h"):
        draft = multiple_choice(
            "Which operation is meaningful for ratio attributes only?",
            "Computing the ratio of two values",
            [
                "Comparing two values for equality",
                "Ordering values by less than or greater than",
                "Calculating the difference between two values",
            ],
            "Only ratio attributes give ratios meaning.",
            [1],
            seed,
        )
        options = draft.content["options"]
        assert options[draft.content["correct"]] == "Computing the ratio of two values"


def test_the_right_option_lands_in_different_places_for_different_items():
    places = {
        multiple_choice(
            "Q?", "C three", ["A one", "B two", "D four"], "Why.", [1], seed
        ).content["correct"]
        for seed in ("a", "b", "c", "d", "e", "f", "g", "h")
    }
    assert len(places) > 1


@pytest.mark.parametrize(
    ("answer", "wrong", "reason"),
    [
        ("Paging", ["paging", "TLB", "Frames"], "options repeat"),
        ("Paging", ["TLB", "Frames"], "not one right answer and three wrong ones"),
        (
            "Paging",
            ["TLB", "Frames", "Swap", "Disk"],
            "not one right answer and three wrong ones",
        ),
        ("Paging", ["TLB (passage 1)", "Frames", "**Swap**"], None),
    ],
)
def test_options_must_be_four_distinct_and_plain(answer, wrong, reason):
    result = multiple_choice("Q?", answer, wrong, "Why.", [1], "seed")
    if reason:
        assert result == reason
    else:
        assert isinstance(result, str)  # the formatted option refuses the item


def test_a_true_false_statement_must_be_as_asked():
    asked_false = true_false(
        "LRU shows the anomaly.", False, "It never does.", [1], False
    )
    came_true = true_false("FIFO shows the anomaly.", True, "It does.", [1], False)

    assert asked_false.content == {
        "statement": "LRU shows the anomaly.",
        "truth": False,
        "explanation": "It never does.",
    }
    assert came_true == "not the truth asked for"


def test_about_half_of_the_statements_are_asked_to_be_false():
    keys = [hashlib.sha256(str(n).encode()).hexdigest() for n in range(200)]
    share = sum(wanted_truth(k) for k in keys) / len(keys)
    assert 0.35 < share < 0.65
    assert wanted_truth(keys[0]) == wanted_truth(keys[0])


def test_difficulty_follows_the_kind_of_item():
    assert short_answer("What is a TLB?", "A cache.", [1]).difficulty == 3
    assert flashcard("TLB", "A cache of translations.", [1]).difficulty == 1
    assert DIFFICULTY == {
        "true_false": 1,
        "flashcard": 1,
        "multiple_choice": 2,
        "short_answer": 3,
        "exercise": 3,
    }


def test_review_follows_leitner_boxes():
    assert INTERVALS == (1, 2, 4, 8, 16)
    box, due = schedule(0, True, NOW)  # a new item answered right
    assert (box, due) == (1, NOW + timedelta(days=1))
    box, due = schedule(box, True, NOW)
    assert (box, due) == (2, NOW + timedelta(days=2))
    for _ in range(5):
        box, due = schedule(box, True, NOW)
    assert (box, due) == (5, NOW + timedelta(days=16))  # the last box stays
    assert schedule(4, False, NOW) == (1, NOW + timedelta(days=1))
    assert schedule(0, False, NOW) == (1, NOW + timedelta(days=1))


def test_interleaving_never_repeats_a_concept_when_it_can_be_avoided():
    items = ["a1", "a2", "a3", "b1", "b2", "c1"]

    mixed = interleave(items, lambda item: item[0])

    assert sorted(mixed) == sorted(items)
    assert all(x[0] != y[0] for x, y in itertools.pairwise(mixed))
    assert [x for x in mixed if x[0] == "a"] == ["a1", "a2", "a3"]  # order kept
    assert interleave(["a1", "a2"], lambda item: item[0]) == ["a1", "a2"]


def candidate(item, concept, due_in_hours, place, difficulty=1):
    return Candidate(
        item, concept, NOW + timedelta(hours=due_in_hours), place, difficulty
    )


def test_a_session_takes_due_items_longest_due_first_then_roadmap_order():
    items = [
        candidate("late", "a", -48, 2),
        candidate("early-b", "b", -1, 0),
        candidate("early-a", "a", -1, 1),
        candidate("tomorrow", "c", 24, 0),
    ]

    session = pick(items, NOW)

    assert [c.id for c in session] == ["late", "early-b", "early-a"]
    stage = pick(items, NOW, due_only=False)
    assert [c.id for c in stage][-1] == "tomorrow"


def test_a_session_is_bounded_and_interleaved():
    items = [
        candidate(f"{c}{n}", c, -1, place)
        for place, c in enumerate("ab")
        for n in range(8)
    ]

    session = pick(items, NOW, limit=10)

    # Eight items each: concepts take turns, so five of each, alternating.
    assert len(session) == 10
    assert sorted(c.concept for c in session) == ["a"] * 5 + ["b"] * 5
    assert all(x.concept != y.concept for x, y in itertools.pairwise(session))


# --- maths (decision record 24) -----------------------------------------------


def test_formatting_inside_a_formula_is_maths_not_markup():
    # | and * drop an item as formatting, but not inside a formula.
    assert tidy(r"Is $|A| = |A^*|$ for every $A$?", 300) == (
        r"Is \(|A| = |A^*|\) for every \(A\)?"
    )
    assert tidy("Is |A| = |A*| here?", 300) is None


def test_citation_marks_are_removed_from_prose_only():
    # "(2)" is a citation in prose, and maths inside a formula.
    assert tidy(r"It is $f(2)$ (passage 2).", 300) == r"It is \(f(2)\)."


def test_a_formula_that_would_not_render_drops_the_item_with_its_reason():
    draft = short_answer(r"What is $\frac{1}{2$?", "A half.", [1])
    assert draft == "a formula that would not render (a { with no })"
    draft = flashcard("Front", r"Back $\href{x}{y}$", [1])
    assert draft == (
        r"a formula that would not render (\href, which links, images or HTML)"
    )


def test_the_prose_limit_counts_a_formula_as_one_character():
    matrix = r"$\begin{pmatrix} 1 & 2 \\ 3 & 4 \end{pmatrix}$"
    # 40 characters of prose and a 40-character formula fit a limit of 41.
    question = "x" * 39 + " " + matrix
    assert tidy(question, 41) is not None
    assert tidy(question, 40) is None
    # The formulas' LaTeX has its own limit.
    assert tidy("$" + "x" * 300 + "$", 300) is not None
    assert tidy("$" + "x" * 301 + "$", 300) is None


def test_latex_damaged_by_json_is_repaired_in_items():
    # As JSON gives "\\frac" written with one backslash: a form feed.
    draft = short_answer("What is $\x0crac{1}{2}$ of 4?", "Two.", [1])
    assert not isinstance(draft, str)
    assert draft.content["question"] == r"What is \(\frac{1}{2}\) of 4?"


# --- maths quoted, never worked out (decision record 26) -------------------------

PASSAGES = r"Its characteristic polynomial is \(\lambda^2 - 6\lambda + 1\)."


def test_an_item_whose_maths_its_passages_show_is_kept():
    draft = short_answer(
        "What is the characteristic polynomial?",
        r"It is $\lambda^2 - 6\lambda + 1$.",
        [1],
    )
    assert unquoted_maths(draft, PASSAGES) is None


def test_an_answer_with_maths_worked_out_drops_the_item():
    draft = flashcard("Its eigenvalues?", r"$\lambda = 3 \pm 2\sqrt{2}$.", [1])
    assert unquoted_maths(draft, PASSAGES) == (
        r"maths not in its passages (\lambda = 3 \pm 2\sqrt{2})"
    )


def test_wrong_options_may_have_maths_of_their_own():
    polynomials = [
        r"$\lambda^2 - 6\lambda + 1$",
        r"$\lambda^2 + 6\lambda + 1$",
        r"$\lambda^2 - 1$",
        r"$6\lambda$",
    ]
    draft = multiple_choice(
        "Which is its characteristic polynomial?",
        polynomials[0],
        polynomials[1:],
        "It is the polynomial of this matrix.",
        [1],
        "seed",
    )
    assert unquoted_maths(draft, PASSAGES) is None

    wrong_answer = multiple_choice(
        "Which is its characteristic polynomial?",
        polynomials[1],
        [polynomials[0], *polynomials[2:]],
        "It is the second.",
        [1],
        "seed",
    )
    assert unquoted_maths(wrong_answer, PASSAGES) is not None


def test_a_false_statement_may_change_the_maths_a_true_one_may_not():
    false = true_false(
        r"Its characteristic polynomial is $\lambda^2 + 6\lambda + 1$.",
        False,
        "Its middle term has a minus sign.",
        [1],
        wanted=False,
    )
    true = true_false(
        r"Its characteristic polynomial is $\lambda^2 + 6\lambda + 1$.",
        True,
        "That is its polynomial.",
        [1],
        wanted=True,
    )

    assert unquoted_maths(false, PASSAGES) is None
    assert unquoted_maths(true, PASSAGES) is not None
