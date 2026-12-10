"""Word error rate: word-level edit distance divided by the number of reference words.

Both texts are normalised first (case, punctuation, diacritics, tatweel), so the rate counts
real word differences only. `closest_match` finds the stretch of a long transcript that best
matches a short expected phrase, which is how a `said` check reads an agent's reply.
"""

from __future__ import annotations

from dataclasses import dataclass

from voice_agent_evals.domain.text import words


@dataclass(frozen=True, slots=True)
class WerMatch:
    errors: int
    """Substitutions, deletions and insertions needed to turn the reference into `heard`."""
    reference_words: int
    heard: str
    """The normalised words of the hypothesis that were aligned with the reference."""

    @property
    def wer(self) -> float:
        return self.errors / self.reference_words


def _reference(reference: str) -> list[str]:
    ref = words(reference)
    if not ref:
        raise ValueError("the reference text has no words")
    return ref


def word_error_rate(reference: str, hypothesis: str) -> float:
    """Classic WER of the whole hypothesis against the whole reference."""
    ref, hyp = _reference(reference), words(hypothesis)
    previous = list(range(len(hyp) + 1))
    for i, word in enumerate(ref, start=1):
        current = [i]
        for j, heard in enumerate(hyp, start=1):
            current.append(
                min(previous[j - 1] + (word != heard), previous[j] + 1, current[j - 1] + 1)
            )
        previous = current
    return previous[-1] / len(ref)


def closest_match(reference: str, hypothesis: str) -> WerMatch:
    """The contiguous run of hypothesis words with the lowest WER against the reference.

    Same dynamic programme as `word_error_rate`, except that skipping hypothesis words before
    and after the match is free. Of equally good matches the longest wins, so a misheard last word
    shows up as a substitution rather than a deletion.
    """
    ref, hyp = _reference(reference), words(hypothesis)
    # Each cell holds (edits, start index in hyp) of the best alignment ending there.
    previous = [(0, j) for j in range(len(hyp) + 1)]
    for i, word in enumerate(ref, start=1):
        current = [(i, 0)]
        for j, heard in enumerate(hyp, start=1):
            diagonal, above, left = previous[j - 1], previous[j], current[j - 1]
            current.append(
                min(
                    (diagonal[0] + (word != heard), diagonal[1]),
                    (above[0] + 1, above[1]),
                    (left[0] + 1, left[1]),
                )
            )
        previous = current
    end = min(range(len(previous)), key=lambda j: (previous[j][0], -j))
    errors, start = previous[end]
    return WerMatch(errors, len(ref), " ".join(hyp[start:end]))
