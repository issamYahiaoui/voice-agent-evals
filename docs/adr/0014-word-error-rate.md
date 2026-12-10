# 14. Word error rate for `said` checks

Date: 2026-12-10 · Status: accepted

## Context

`said: ships today` passes only when those exact words, after normalising case, punctuation
and Arabic marks, appear in the transcript. With the tone fakes that is fine: the transcript is
exact. With a real speech-to-text model it is not. "forty two" comes back as "42", "the
Johnsons" as "the Johnson's", and in Arabic a final taa marbuta is often written as haa. A
text check then fails for a reason that has nothing to do with the agent, and the usual fix, a
loose regex, hides real changes.

## Decision

- `said` takes an optional `max_wer` beside `text`:
  `said: { text: order forty two ships today, max_wer: 0.4 }`. It is a rate between 0 and 1 and
  is rejected with `pattern` or `meaning`, or when `text` has no words.
- The expected text is the reference. Because an agent's reply is usually longer than the
  phrase a scenario checks, the hypothesis is the closest contiguous run of transcript words,
  not the whole transcript: words before and after the phrase are free, edits inside it count.
  This is the classic word-level edit distance with a free start and end row. Of equally close
  runs the longest is kept, so a misheard last word is reported as a substitution.
- Both sides go through the same normalisation as the plain text check, so case, punctuation,
  diacritics and tatweel are never errors. Letter variants that change spelling (taa marbuta
  and haa, alef maqsura and yaa, digits and number words) are counted as errors on purpose: the
  limit is where a scenario says how much of that to accept.
- The implementation is about 70 lines of pure domain code with unit tests in English and
  Arabic. Libraries such as `jiwer` compute whole-transcript WER only, would need the same
  windowing on top, and would add a runtime dependency for one function.
- The measured rate travels with the assertion result. The terminal report prints `WER 0.40` on
  the turn, the HTML report and the playground add a WER column when a scenario uses
  `max_wer`, and the turn telemetry event carries `caller.turn.word_error_rate`. A turn with
  several such checks shows the worst rate.

## Consequences

- A plain `said: text` keeps its exact behaviour; nothing changes for existing scenarios.
- The rate is relative to the reference length, so a short phrase is coarse: with two words
  the only rates are 0, 0.5 and 1. Check a phrase of five words or more when using `max_wer`.
- The closest-run search costs reference length times transcript length per check, which is
  microseconds at reply sizes.
