> Archived experimental report. Metrics remain the recorded experiment results. Application descriptions below predate the current local LLM, full-report extraction and connected BHDM1766 investigation. See README.md and WORKSPACE_GUIDE.md for current behavior.

# Regulatory change review for FR Y-9C

The work is a review file for a reporting analyst. A change notice arrives with a deadline. The analyst has to decide which lines on the report it puts in scope, keep the passage that supports each line, and leave a list of what has to be implemented and tested. The screen at http://127.0.0.1:8080 is that file. It does not decide that a holding company is in compliance.

The first notice is the revision of Schedule HC-C for loans to nondepository financial institutions, adopted in 90 FR 56756 on December 8, 2025, and required for the March 31, 2026 report. Best-efforts use of the new definitions was allowed from December 31, 2025. Two documents from the March 31, 2025 transmittal are included beside it: the paragraph that says the proposal was not yet final, and quality edit 6896, which names one Schedule HC-R series and does not include the edit formula.

## Data

The line list comes from two public sources, joined on the eight-character MDRM code.

The schedule structure is the HC-C, HC, and the added HC-R series from the MIT-licensed bank-data-dictionary snapshot in `data/upstream/`. That repository is useful here because it already maps FR Y-9C line numbers to MDRM codes, including Memorandum items 10.a through 10.e. It is not a substitute for the Federal Reserve dictionary. It is a schedule map.

The names, dates, and instruction excerpts come from the Federal Reserve MDRM extract in `preview/MDRM/MDRM_CSV.csv`. The catalog build found all 127 codes it asked for. The ones the notice turns on are confirmed in that extract:

| Line | Series | What the extract says |
| --- | --- | --- |
| HC-C 9.a | BHCKJ454, BHDMJ454 | Loans to nondepository financial institutions, open since March 31, 2010 |
| HC-C 9.b.(1) | BHCK1545, BHDM1545 | Loans for purchasing or carrying securities, including margin loans |
| HC-C M.10.a–e | BHCKPV05–PV09 and the BHDM twins | New series, start date March 31, 2026 |
| HC item 12 | BHCK2170 | Total assets, the $10 billion gate for Memorandum item 10 |
| HC-R Part II item 1.c | BHCKD958 | Cash and balances due from depository institutions, 0 percent risk weight |

The review list is 28 lines: the HC-C body totals and the sublines that are separate categories, Memorandum items 2, 3, and 10, total assets, the allowance on Schedule HC, and BHCKD958. Lien-level detail and the loan-modification memoranda stay in the catalog and in the graph. They are not scored unless a notice names them. Scoring all of them would bury the decision under lines the notice never mentions.

Labels are in `data/labels.json`. A line is in scope when the adopted text rewrites it, boundary when the text only uses it as an exclusion, a footing, or a threshold, and out of scope otherwise. The March 2025 letter that says the proposal is not final has an empty in-scope set. The screen does not show these labels. They are the evaluation set.

There is one notice family. Related passages stay together, so the notices are not used as training text. That is the split the proposal asked for, and it is also why the training set is the dictionary rather than the Federal Register. The proposal's fallback, if distinct changes are too few, is guidance-to-item retrieval. That is the experiment that was run.

## Model

Each review line has two texts. The query side is the MDRM item name and the dictionary excerpt. The document side is the schedule caption, the schedule note, and the series. A pair is positive when both sides belong to the same line and negative when the document is another line. MiniLM (`sentence-transformers/all-MiniLM-L6-v2`) embeds both sides and stays frozen. A PyTorch linear head takes the two embeddings and their absolute difference and is trained with binary cross-entropy. The same head is trained a second time with MDRM codes and item numbers stripped out of both texts.

Leave-one-line-out on that dictionary task, 28 lines:

| Text | Recall at 1 | MRR |
| --- | --- | --- |
| With identifiers | 0.964 | 0.976 |
| Identifiers removed | 0.964 | 0.982 |

Removing the codes does not make the dictionary task harder. The wording of a line already identifies it. This number says the head can match a description to its own line. It does not say the head has learned to read a change notice.

A second run unfroze the last transformer layer and trained it with the head for one epoch, again on dictionary pairs only, with identifiers removed.

At test time each passage of a notice is scored against every review line. The line's score is the best passage. The screen ranks by the frozen head with identifiers removed.

## What the notice run actually did

Sixteen of the 28 lines are labeled worth opening on the NDFI file (9 in scope, 7 boundary). "Worth opening" is the strict reading: a boundary line is still a line an analyst should look at.

| Method | Precision at 5 | Irrelevant lines in the top 5 | Recall at 10 | Where item 9.a ranks |
| --- | --- | --- | --- | --- |
| Keyword | 0.80 | 1 | 0.56 | 16 |
| Cosine, identifiers removed | 1.00 | 0 | 0.56 | 1 |
| Frozen head, identifiers removed | 1.00 | 0 | 0.56 | 1 |
| Frozen head, identifiers kept | 1.00 | 0 | 0.56 | 1 |
| Last layer fine-tuned | 0.60 | 2 | 0.31 | 14 |

The keyword list puts item 9.b.(1) first, which is a real hit, and puts agricultural production loans, item 3, third. Nothing in the notice revises item 3. Item 9.a, the line the instructions rewrite, is 16th, because the long dictionary text on the margin-loan line shares more words with the notice than the short dictionary text on 9.a.

The frozen head and the cosine baseline both put item 9.a first and keep the top 5 inside the labeled set. On this notice they are effectively the same ranker. The head does not beat cosine similarity in a way that matters. Both beat keyword search on the line that matters.

Recall at 10 is 9 of 16, which is 56 percent, short of the proposal's 80 percent aspiration for "relevant" lines when boundary lines count. Read the other way, 8 of the 9 in-scope lines are in the top 10. Memorandum item 2, which is in scope, is 15th. The lines that fall down the list are mostly fences: item 1 at 14, total assets at 24, item 2.b at 27. The ranker is good at the lines the notice is about and weak at the lines the notice only points at.

Fine-tuning the last layer made the notice ranking worse. Item 9.a fell to 14th. With this many dictionary pairs, adapting the transformer did not transfer. The screen uses the frozen head.

## The two files where a high score is the wrong action

The March 31, 2025 letter says the NDFI proposal was not final and filers should keep the current instructions. No line is in scope. Every method still fills its top 5 with loan lines, because the letter uses the same words as the later revision. Similarity cannot tell "not adopted" from "adopted." The screen carries that as a banner on the file, taken from the document, not from the score.

Edit 6896 names BHCKD958. Keyword, cosine, and the frozen head all rank that series first once the codes are handled the way each method handles them. The top 5 still contains four other lines, and the letter has no formula. The trace stops at the dictionary name and says the formula is not in the file.

## Graph

Neo4j Community 5.26.0 runs in Docker on port 7688. Port 7687 is left alone because another Neo4j was already listening there. The load writes the schedule lines, the MDRM series, the passages, and the public edges: Memorandum item 10 sums to item 9.a, item 9.a excludes item 1 and item 9.b.(1), item 2 stays the home of depository-institution loans, and Memorandum item 10 is gated on BHCK2170. There is no general-ledger mapping. The trace says so, on every line.

## What this does not claim

The 80 percent figure in the proposal is not met for the broad "open this line" label. It is met for the nine rewritten lines, with one miss. That is one notice, labeled from the Federal Register and the supporting statement, not a held-out population of changes. The question box quotes a passage from the open file or refuses. It does not generate an answer past that passage. A small instruction model was the proposal's later step. It is not installed. A generated sentence would be able to invent an edit formula the letter does not contain.

Re-run `python -m y9c_review.train` to reproduce `data/processed/metrics.json`. The frozen-head ranks are what the screen shows.
