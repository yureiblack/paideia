# Maths benchmark

This measures how well Paideia reads the maths in a PDF, how often its check
catches a misreading, whether reading the maths helps search find it, and
what practice it offers on it. It runs offline, on ten lectures written for
it, and every number below is written by the benchmark itself,
`scripts/evaluate_maths.py`. None is typed by hand. The design is explained
in decision record 30.

## Reproducing it

From the repository root, with the services running (`docker compose up -d`),
the virtual environment active and Tectonic installed
(`brew install tectonic`):

```
python scripts/evaluate_maths.py                # a few minutes, no model needed
python scripts/evaluate_maths.py --read         # also reads new pages with the local model
python scripts/evaluate_maths.py --practice     # also extracts concepts and chooses exercises
```

The model's readings of every page are kept in
[`maths/readings.json`](maths/readings.json), with the SHA-256 of the image
the model saw, the model and the prompt version. A run without `--read`
scores those readings again with the current code, so a change to the check
is measured in seconds; `--read` asks the page reader only for the parts of
pages it has not read, about ten seconds a whole page and one a piece. Since
decision record 36 the pages are
read by OvisOCR3; the figures of ministral-3:8b, which read them before, are
kept in records 30 and 36, and its readings in `maths/readings.json`. Each run rebuilds its own database, the
development database's name with `_maths_eval` appended, so development and
test data are never touched. It writes every number, page by page, to
[`maths/results.json`](maths/results.json), and rewrites the tables below.

The model's times depend on the machine. Its readings do not change between
runs: it reads at temperature 0, and a kept reading is reused for the same
image.

## The run

<!-- maths:run -->
| | |
|---|---|
| Run | 2026-12-10T05:21:13+00:00 |
| Commit | 86bf841 with uncommitted changes |
| Inputs fingerprint | 5afbabfffe9e |
| Machine | Apple M3 Pro, 18 GB, macOS-27.2.1-arm64-arm-64bit-Mach-O |
| Model | hf.co/mradermacher/OvisOCR3-GGUF:Q8_0, prompt page_transcription/v2 |
| Typesetting | Tectonic 0.17.0 |
| Corpus | 10 lectures, 20 pages, 860 formulas, 8650 words |
| Questions reviewed | 2026-11-24, in a second pass separate from writing them: every question and its evidence rechecked against the lectures by a reviewer given no access to the author's reasoning, its findings then reconciled one by one; four questions reworded, two alternative passages and two steadier quotes added. Not an independent human review. |
<!-- /maths:run -->

## Findings

<!-- maths:findings -->
- The check accepted the perfect reading of 20 of 20 pages.
- Read whole, the model got 831 of 860 formulas right (96.6%), and every formula on 8 of 20 pages.
- Read in pieces, the model got 771 of 808 formulas right (95.4%), and every formula on 4 of 19 pages.
- The app would keep the model's reading of 20 of 20 pages, and 835 of their 860 formulas are right; the check let a differing formula through on 12 of the pages it accepted throughout.
- Of the model's 27 wrong readings the check refused 5; of its 12 right readings it refused 0.
- Planted mistakes: 505 of 784 caught (64%).
- Always caught: a sign flipped (+ and −); a digit changed; a greek letter changed; δ read as δ, or δ as δ; a prime dropped (f′ read as f); a square root dropped; a big operator changed (σ for ∫, π for σ); ∂ read as d; a set relation reversed (∈ and ∉, ⊆ and ⊇); a set operation changed (∪ and ∩); a quantifier or connective changed (∀ and ∃, ∧ and ∨); a relation changed (≤ and ≥, ≠ read as =); a matrix entry left out; a displayed formula left out.
- Never caught: a variable's letter changed; a fraction turned upside down; a sum's or integral's bounds swapped; two matrix entries swapped.
- The notation read least well, whole page: determinant bars 67%; probability (p(a | b), 𝔼, var, 𝒩) 68%; logic (∀, ∃, ¬, ∧, ∨, ⇒, ⇔) 68%; complex numbers (conjugate, re, im) 71%; aligned derivations 80%.
- The app's search, MRR@10: 0.869 on the text layer, 0.883 with the model's readings, 0.891 with perfect readings; for maths typed as words 0.656, 0.729 and 0.708.
- A page took the model 9.8 s (median, both attempts when needed): about 1.1 hours for a 400-page textbook.
- Practice: 26 of 97 concepts were offered a computed exercise; 33 of 35 exercises were of a type their lecture teaches.
<!-- /maths:findings -->

## The corpus

Ten lectures, written for the benchmark in
[`maths/corpus/`](maths/corpus/): three of linear algebra (systems and row
reduction; matrices, inverses and determinants; vector spaces, eigenvalues
and orthogonality), then single-variable calculus, multivariable calculus,
differential equations, probability and statistics, sets, logic and proof,
series and complex numbers, and numerical methods. Every worked number in
them was checked.

Each is written in the very form the model is asked to write a page in:
Markdown, with its maths in LaTeX between dollar signs. The benchmark
typesets each with TeX, as most textbooks are, in Computer Modern, A4, with
a running header and page numbers, and the app reads the PDF exactly as it
reads an upload. Each paragraph and formula is labelled in the LaTeX, and
TeX records the page each label lands on, so what the source says on a page
is that page's perfect reading.

The lectures were written to show every kind of notation at least five
times. The kinds are named in `api/evaluation/notation.py`, and a test fails
if the corpus falls short of one.

## The check on perfect readings

The check (decision record 26) compares a reading with the PDF's own text
layer, character by character. A perfect reading should pass. One that does
not shows a quirk of the check: a way a correct page would be refused, and
keep its text layer, in any textbook typeset the same way.

<!-- maths:truth -->
20 of 20 perfect readings accepted.

| Lecture | Page | Why the check refused the perfect reading |
|---|---|---|
| | | none |
<!-- /maths:truth -->

## Planted mistakes

The model makes few mistakes on cleanly typeset pages, too few to say how
well the check catches each kind. So mistakes are planted: each page's
perfect reading gets exactly one change, of one kind, in one place, and the
check is asked whether the result agrees with the page. The kinds are in
`api/evaluation/maths_planted.py`. Some can never be seen by a check that
counts characters: a fraction turned upside down, two bounds swapped and two
entries swapped all leave the same characters on the page.

<!-- maths:planted -->
Planted in the 20 pages whose perfect reading the check accepts, up to 3 of each kind per page.

| Mistake | Planted | Caught | Share caught | A mistake it let through |
|---|---|---|---|---|
| A sign flipped (+ and −) | 60 | 60 | 100% |  |
| A digit changed | 60 | 60 | 100% |  |
| A variable's letter changed | 60 | 0 | 0% | `R_i \to cR_i` → `R_j \to cR_i` |
| A Greek letter changed | 41 | 41 | 100% |  |
| Δ read as δ, or δ as Δ | 14 | 14 | 100% |  |
| A superscript dropped | 57 | 33 | 58% | `(AB)^{-1} = B^{-1} A^{-1}, \qquad (A^{T})^{-1} = (A^{-1})^{T` → `(AB)^{-1} = B^{-1} A^{-1}, \qquad (A)^{-1} = (A^{-1})^{T}` |
| A subscript dropped | 60 | 38 | 63% | `(s_1, s_2, \ldots, s_n)` → `(s_1, s_2, \ldots, s)` |
| A prime dropped (f′ read as f) | 20 | 20 | 100% |  |
| A square root dropped | 16 | 16 | 100% |  |
| An accent dropped (hat, bar, dot, arrow) | 20 | 14 | 70% | `\|z\| = \sqrt{a^2 + b^2} = \sqrt{z \overline{z}}` → `\|z\| = \sqrt{a^2 + b^2} = \sqrt{z z}` |
| A fraction turned upside down | 51 | 0 | 0% | `\frac{1}{2}` → `\frac{2}{1}` |
| A big operator changed (Σ for ∫, Π for Σ) | 39 | 39 | 100% |  |
| A sum's or integral's bounds swapped | 35 | 0 | 0% | `(AB)_{ij} = \sum_{k=1}^{n} a_{ik} b_{kj} = a_{i1} b_{1j} + a` → `(AB)_{ij} = \sum_{n}^{k=1} a_{ik} b_{kj} = a_{i1} b_{1j} + a` |
| ∂ read as d | 6 | 6 | 100% |  |
| A set relation reversed (∈ and ∉, ⊆ and ⊇) | 14 | 14 | 100% |  |
| A set operation changed (∪ and ∩) | 6 | 6 | 100% |  |
| A quantifier or connective changed (∀ and ∃, ∧ and ∨) | 11 | 11 | 100% |  |
| A relation changed (≤ and ≥, ≠ read as =) | 41 | 41 | 100% |  |
| A matrix entry left out | 30 | 30 | 100% |  |
| Two matrix entries swapped | 25 | 0 | 0% | `\left[\begin{array}{ccc\|c} 1 & -2 & 1 & 0 \\ 0 & 2 & -8 & 8 ` → `\left[\begin{array}{ccc\|c} 1 & -2 & 1 & 0 \\ 2 & 0 & -8 & 8 ` |
| A word of the prose left out | 60 | 4 | 7% | `undone` → `` |
| A displayed formula left out | 58 | 58 | 100% |  |
<!-- /maths:planted -->

## The model's readings

Every page is read both ways the app reads it, by the app's own functions:
whole, and piece by piece, each piece seen larger (decision record 37).
Each reading, every part as the model wrote it, is made page text as the
app makes it, and compared with the page's truth. A formula is read right when every one of
its tokens is there, in order, once presentation is set aside: spacing,
bracket sizes, the bracket style of a matrix, `\dfrac` for `\frac`, font
commands, braces around one token, commas, and other spellings of one symbol.
Everything else counts: signs, digits, letters, Greek letters, operators,
accents, primes, scripts, roots, fractions and matrix cells. The comparison
is in `api/evaluation/maths_compare.py`.

<!-- maths:reading -->
| Attempt | Pages usable | Formulas right | Pages with every formula right | Maths tokens wrong | Prose words wrong | Median seconds |
|---|---|---|---|---|---|---|
| Whole page | 20 of 20 | 831 of 860 (96.6%) | 8 of 20 | 1.0% | 0.6% | 9.8 |
| In pieces | 19 of 20 | 771 of 808 (95.4%) | 4 of 19 | 1.7% | 0.1% | 11.7 |
<!-- /maths:reading -->

The app reads a page whole, and in pieces only if the whole reading fails
its check. A piece the check refuses keeps the PDF's text there, and a
page none of whose pieces agree keeps its text layer. From the two
attempts the benchmark works out what the app would have kept, and
compares that with the truth too: a refused piece's formulas, as the PDF's
text, count as wrong.

<!-- maths:app -->
| | |
|---|---|
| Pages read whole and accepted | 18 |
| Pages read again in pieces, every piece accepted | 2 |
| Pages read again in pieces, some pieces keeping the PDF's text | 0: 0 of their 0 pieces keep it |
| Pages that kept the PDF's text layer | 0 |
| Formulas right on the pages read, those in pieces that keep the PDF's text counted wrong | 835 of 860 (97.1%) |
| Pages accepted throughout with a wrong formula the check let through | 12 |
| Model time per page, median (both attempts when needed) | 9.8 s |
<!-- /maths:app -->

### How the check judged the model's readings

A reading is wrong when any of its formulas is.

<!-- maths:check -->
| Attempt | Wrong, refused | Wrong, accepted | Right, refused | Right, accepted | Not usable |
|---|---|---|---|---|---|
| Whole page | 2 | 10 | 0 | 8 | 0 |
| In pieces | 3 | 12 | 0 | 4 | 1 |
<!-- /maths:check -->

### By kind of notation

<!-- maths:notation -->
| Notation | Formulas in the corpus | Read right, whole page | Read right, in pieces | Right among the formulas the app keeps |
|---|---|---|---|---|
| Greek letters | 109 | 95% | 92% | 94% |
| Sigmas (σ, Σ as a letter) | 11 | 82% | 82% | 82% |
| Deltas (δ, Δ) | 17 | 94% | 100% | 94% |
| Bold, blackboard and script letters | 104 | 92% | 95% | 96% |
| Number sets (ℕ, ℤ, ℚ, ℝ, ℂ) | 24 | 96% | 92% | 96% |
| Subscripts | 179 | 94% | 92% | 96% |
| Superscripts | 191 | 96% | 94% | 97% |
| Fractions | 109 | 96% | 95% | 98% |
| Roots | 15 | 87% | 79% | 87% |
| Binomial coefficients | 6 | 100% | 100% | 100% |
| Accents (hat, bar, tilde, dots, arrow) | 36 | 81% | 94% | 92% |
| Primes (f′, f″) | 35 | 97% | 89% | 97% |
| Sums (Σ) | 32 | 94% | 94% | 97% |
| Products (Π) | 5 | 100% | 100% | 100% |
| Integrals (∫, ∬, ∮) | 24 | 92% | 95% | 92% |
| Big unions and intersections | 5 | 100% | 100% | 100% |
| Limits | 16 | 88% | 94% | 94% |
| Derivatives (d/dx, f′, ẋ) | 47 | 98% | 91% | 98% |
| Partial derivatives (∂) | 9 | 100% | 100% | 100% |
| Gradients (∇) | 8 | 100% | 88% | 88% |
| Infinity | 24 | 96% | 100% | 100% |
| Matrices | 13 | 100% | 92% | 100% |
| Determinant bars | 6 | 67% | 100% | 83% |
| Augmented matrices | 6 | 100% | 100% | 100% |
| Transposes and inverses | 24 | 100% | 96% | 100% |
| Norms and inner products | 20 | 100% | 95% | 95% |
| Dots in sums and matrices (…, ⋯, ⋮, ⋱) | 29 | 100% | 97% | 100% |
| Set membership and inclusion (∈, ∉, ⊂, ⊆) | 28 | 96% | 93% | 96% |
| Set operations (∪, ∩, ∖, ∅, complement) | 13 | 100% | 100% | 100% |
| Sets written out ({x : …}) | 16 | 94% | 88% | 94% |
| Logic (∀, ∃, ¬, ∧, ∨, ⇒, ⇔) | 19 | 68% | 83% | 68% |
| Inequalities (<, ≤, ≥, ≪) | 51 | 98% | 98% | 98% |
| Other relations (≠, ≈, ≡, ∼, ⊥) | 33 | 88% | 68% | 88% |
| Arrows and maps (→, ↦, ↔) | 36 | 94% | 97% | 97% |
| Named functions (sin, ln, det, …) | 77 | 90% | 74% | 86% |
| Absolute values, floor and ceiling | 39 | 97% | 92% | 92% |
| Cases (piecewise definitions) | 6 | 100% | 100% | 100% |
| Aligned derivations | 5 | 80% | 40% | 80% |
| Probability (P(A | B), 𝔼, Var, 𝒩) | 22 | 68% | 68% | 68% |
| Complex numbers (conjugate, Re, Im) | 7 | 71% | 43% | 29% |
| Congruences (mod) | 6 | 83% | 0% | 83% |
<!-- /maths:notation -->

### What the model got wrong

<!-- maths:changes -->
| How a wrong formula differed | Times |
|---|---|
| structure | 49 |
| left out | 27 |
| added | 15 |
| letter | 2 |
<!-- /maths:changes -->

<!-- maths:wrong -->
| Lecture | Page | Attempt | Check | The page says | The reading has |
|---|---|---|---|---|---|
| 01 | 1 | pieces | refused | `-` | `=` |
| 02 | 1 | whole | accepted | `tr` | `{ t r }` |
| 02 | 1 | pieces | accepted | `tr` | `{ t r }` |
| 02 | 2 | pieces | refused | `^ n; ^ n` | `(nothing); (nothing)` |
| 03 | 1 | pieces | refused | `span` | `{ S p a n }` |
| 03 | 1 | pieces | refused | `nul` | `{ N u l }` |
| 03 | 1 | pieces | refused | `col` | `{ C o l }` |
| 03 | 1 | pieces | refused | `col` | `{ C o l }` |
| 03 | 1 | pieces | refused | `nul` | `null` |
| 04 | 1 | whole | accepted | `\Leftrightarrow` | `\Longleftrightarrow` |
| 04 | 1 | pieces | accepted | `(nothing)` | `^` |
| 04 | 2 | whole | accepted | `(nothing); ^ 2` | `^ 2; (nothing)` |
| 04 | 2 | whole | accepted | `(nothing); ^ \pi` | `^ \pi; (nothing)` |
| 04 | 2 | pieces | accepted | `(nothing); ^ 2` | `^ 2; (nothing)` |
| 05 | 1 | whole | refused | `\hat; \hat; \hat` | `(nothing); (nothing); (nothing)` |
| 05 | 1 | whole | refused | `\hat` | `(nothing)` |
| 05 | 1 | whole | refused | `\hat` | `(nothing)` |
| 05 | 1 | whole | refused | `\hat` | `(nothing)` |
| 05 | 1 | whole | refused | `\hat; \hat; \hat; \hat; \hat; \hat` | `(nothing); (nothing); (nothing); (nothing); (nothing); (nothing)` |
| 05 | 1 | pieces | accepted | `f` | `u` |
| 06 | 1 | whole | accepted | `(nothing); '; (nothing); '; (nothing); '; (nothing); '` | `'; (nothing); '; (nothing); '; (nothing); '; (nothing)` |
| 06 | 2 | whole | accepted | `-` | `(nothing)` |
| 06 | 2 | pieces | accepted | `(nothing)` | `^` |
| 07 | 1 | whole | accepted | `var` | `{ V a r }` |
| 07 | 1 | pieces | accepted | `var` | `{ V a r }` |
| 07 | 2 | whole | accepted | `var` | `{ V a r }` |
| 07 | 2 | whole | accepted | `cov` | `{ C o v }` |
| 07 | 2 | whole | accepted | `cov` | `{ C o v }` |
| 07 | 2 | whole | accepted | `-` | `(nothing)` |
| 07 | 2 | whole | accepted | `bin` | `{ B i n }` |
| 07 | 2 | whole | accepted | `var` | `{ V a r }` |
| 07 | 2 | pieces | accepted | `var` | `{ V a r }` |
| 07 | 2 | pieces | accepted | `cov` | `{ C o v }` |
| 07 | 2 | pieces | accepted | `cov` | `{ C o v }` |
| 07 | 2 | pieces | accepted | `bin` | `{ B i n }` |
| 07 | 2 | pieces | accepted | `var` | `{ V a r }` |
| 08 | 1 | whole | accepted | `\frac; (nothing)` | `(nothing); /` |
| 08 | 1 | whole | accepted | `\Leftrightarrow` | `\Longleftrightarrow` |
| 08 | 1 | whole | accepted | `\Leftrightarrow` | `\Longleftrightarrow` |
| 08 | 1 | whole | accepted | `\Leftrightarrow` | `\Longleftrightarrow` |
| 08 | 1 | whole | accepted | `\Leftrightarrow; \Leftrightarrow` | `\Longleftrightarrow; \Longleftrightarrow` |
| 08 | 1 | pieces | accepted | `A` | `a` |
| 08 | 1 | pieces | accepted | `\Leftrightarrow` | `\Longleftrightarrow` |
| 08 | 1 | pieces | accepted | `\Leftrightarrow; \Leftrightarrow` | `\Longleftrightarrow; \Longleftrightarrow` |
| 08 | 2 | whole | accepted | `\Leftrightarrow` | `\Longleftrightarrow` |
| 08 | 2 | pieces | accepted | `\Leftrightarrow` | `\Longleftrightarrow` |
| 08 | 2 | pieces | accepted | `\pmod {; }` | `mod; (nothing)` |
| 08 | 2 | pieces | accepted | `\pmod` | `mod` |
| 08 | 2 | pieces | accepted | `\pmod` | `mod` |
| 08 | 2 | pieces | accepted | `\pmod` | `mod` |
| 08 | 2 | pieces | accepted | `\pmod` | `mod` |
| 09 | 1 | whole | refused | `n` | `3` |
| 09 | 1 | whole | refused | `{; ^ n }` | `(nothing); (nothing)` |
| 09 | 1 | whole | refused | `\frac; (nothing)` | `_ { n = 1 } ^; \frac 1` |
| 09 | 1 | pieces | accepted | `re` | `{ R e }` |
| 09 | 1 | pieces | accepted | `im` | `{ I m }` |
| 09 | 1 | pieces | accepted | `\overline` | `\bar` |
| 09 | 2 | whole | accepted | `(nothing)` | `\overline` |
| 09 | 2 | whole | accepted | `(nothing)` | `\overline` |
| 09 | 2 | pieces | accepted | `re; im` | `{ R e }; { I m }` |
| 10 | 1 | pieces | accepted | `mach` | `{ \rm m a c h }` |
| 10 | 1 | pieces | accepted | `fl` | `{ f l }` |
| 10 | 1 | pieces | accepted | `fl; mach` | `{ f l }; { { m a c h } }` |
| 10 | 1 | pieces | accepted | `(nothing); (nothing)` | `^; ^` |
| 10 | 1 | pieces | accepted | `mach` | `{ \rm m a c h }` |
| 10 | 1 | pieces | accepted | `mach` | `{ \rm m a c h }` |
<!-- /maths:wrong -->

## Time

<!-- maths:timing -->
| Step | Time |
|---|---|
| Parse a page (text, blocks, headings) | 10.3 ms |
| Find which pages hold maths | 9.5 ms a page |
| Render a page for the model | 49.3 ms |
| Read a page's text layer for the check | 38.7 ms |
| Make page text and check it | 4.8 ms |
| The model's reading of a page, median | 9.8 s |
| A 400-page textbook, at that rate | 1.1 hours |
| Read the lectures again with read pages in place, and embed | 6.69 s for 20 pages |
| Read the lectures again with truth pages in place, and embed | 6.88 s for 20 pages |
<!-- /maths:timing -->

## Finding the maths again

The 48 questions in [`maths/questions.json`](maths/questions.json) are asked
of the lectures read three ways: as the PDF's text layer has them, with the
model's readings in place where the check accepted them, and with perfect
readings in place. Ten name their topic, ten describe it in other words,
twenty ask for a formula, and eight type the maths itself as words, as a
learner would type it into a search box ("nabla f dot u"). Each names the
passage that answers it by a quote of the lecture's prose, which reads the
same in all three. The methods and scores are those of the retrieval
benchmark (`retrieval-benchmark.md`).

<!-- maths:retrieval -->
| Lectures as | Method | Recall@5 | MRR@10 | Right passage first |
|---|---|---|---|---|
| The PDF's text layer (maths not read) | A. Semantic | 0.896 | 0.738 | 60% |
| The PDF's text layer (maths not read) | B. Lexical | 0.917 | 0.843 | 79% |
| The PDF's text layer (maths not read) | C. Hybrid (fused) | 0.938 | 0.839 | 77% |
| The PDF's text layer (maths not read) | D. Hybrid + reranker (the app) | 0.958 | 0.869 | 79% |
| The model's readings, where the check accepted them | A. Semantic | 0.896 | 0.787 | 71% |
| The model's readings, where the check accepted them | B. Lexical | 0.938 | 0.805 | 71% |
| The model's readings, where the check accepted them | C. Hybrid (fused) | 0.979 | 0.853 | 77% |
| The model's readings, where the check accepted them | D. Hybrid + reranker (the app) | 1.000 | 0.883 | 79% |
| Perfect readings | A. Semantic | 0.896 | 0.783 | 67% |
| Perfect readings | B. Lexical | 0.958 | 0.804 | 71% |
| Perfect readings | C. Hybrid (fused) | 0.979 | 0.840 | 75% |
| Perfect readings | D. Hybrid + reranker (the app) | 1.000 | 0.891 | 81% |
<!-- /maths:retrieval -->

The app's search, MRR@10, by kind of question:

<!-- maths:retrieval-kinds -->
| Question | The PDF's text layer (maths not read) | The model's readings, where the check accepted them | Perfect readings |
|---|---|---|---|
| Names the term | 0.950 | 0.900 | 0.950 |
| In other words | 0.861 | 0.853 | 0.875 |
| Asks for a formula | 0.917 | 0.950 | 0.942 |
| Types the maths as words | 0.656 | 0.729 | 0.708 |
| All | 0.869 | 0.883 | 0.891 |
<!-- /maths:retrieval-kinds -->

Postgres's keyword index splits LaTeX at its backslashes, so a passage whose
maths was read is also indexed under its LaTeX commands and environment
names (decision record 24):

<!-- maths:latex-words -->
| Lectures as | Passages | LaTeX commands, most frequent | Environments |
|---|---|---|---|
| The PDF's text layer (maths not read) | 70 | none | none |
| The model's readings, where the check accepted them | 76 | \frac 161, \mathbf 143, \begin 51, \mathbb 46, \partial 42, \to 38 | pmatrix 20, bmatrix 14, vmatrix 7, cases 6, aligned 4 |
| Perfect readings | 73 | \frac 162, \mathbf 142, \begin 52, \mathbb 46, \partial 42, \to 40 | pmatrix 20, array 10, vmatrix 7, cases 6, aligned 5, bmatrix 4 |
<!-- /maths:latex-words -->

## Practice

With `--practice`, the model extracts the concepts of the lectures as the
app has read them, and chooses computed exercises for each as the app does
(decision record 27): the model picks types from the catalogue, and a type
is kept only when the concept's passages use its words. Each type offered is
judged against the types its lecture teaches, listed in
[`maths/exercise-labels.json`](maths/exercise-labels.json). The catalogue is
linear algebra, so outside the first three lectures any exercise offered is
a misfire.

<!-- maths:practice -->
| | |
|---|---|
| Concepts extracted from the lectures as read | 97 |
| Concepts offered at least one computed exercise | 26 |
| Exercises offered | 35 |
| Exercises of a type their lecture teaches | 33 of 35 (94%) |
| Exercise types the lectures teach that were offered somewhere | 10 of 12 |
| Time to extract concepts, and to choose exercises | 969.5 s and 702.7 s |

| Concept | Lectures | Exercise offered that its lecture does not teach |
|---|---|---|
| Matrix inverse | 02 | reduced_form |
| Characteristic Equation | 03, 06 | determinant |
<!-- /maths:practice -->
