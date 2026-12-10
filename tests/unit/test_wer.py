import pytest

from voice_agent_evals.domain.wer import closest_match, word_error_rate


@pytest.mark.parametrize(
    ("reference", "hypothesis", "expected"),
    [
        ("the cat sat on the mat", "the cat sat on the mat", 0.0),
        ("the cat sat on the mat", "the cat sit on mat", 2 / 6),  # one substitution, one deletion
        ("order ships today", "order ships out today", 1 / 3),  # one insertion
        ("order ships today", "", 1.0),
        ("yes", "no no no", 3.0),  # insertions can push WER above 1
        ("Order 42, SHIPS today!", "order 42 ships today", 0.0),  # normalised first
    ],
)
def test_word_error_rate_in_english(reference: str, hypothesis: str, expected: float) -> None:
    assert word_error_rate(reference, hypothesis) == pytest.approx(expected)


@pytest.mark.parametrize(
    ("reference", "hypothesis", "expected"),
    [
        ("يصل يوم الجمعة", "يصل يوم الجمعة", 0.0),
        ("يَصِلُ يومَ الجُمعة", "يصل يوم الجمعة", 0.0),  # diacritics are not errors
        ("مع السلامة", "مع الســلامة", 0.0),  # nor is tatweel
        ("يصل يوم الجمعة", "يصل يوم الجمعه", 1 / 3),  # taa marbuta heard as haa is one word
        ("طلبك رقم اثنين وأربعين", "طلبك رقم 42", 2 / 4),  # digits for spelled-out words
    ],
)
def test_word_error_rate_in_arabic(reference: str, hypothesis: str, expected: float) -> None:
    assert word_error_rate(reference, hypothesis) == pytest.approx(expected)


def test_reference_without_words_is_rejected() -> None:
    with pytest.raises(ValueError, match="no words"):
        word_error_rate(" ?! ", "anything")
    with pytest.raises(ValueError, match="no words"):
        closest_match("", "anything")


def test_closest_match_ignores_words_around_the_phrase() -> None:
    match = closest_match("ships today", "sure. order 42 ships today and arrives friday.")
    assert (match.errors, match.reference_words, match.heard) == (0, 2, "ships today")
    assert match.wer == 0.0


def test_closest_match_counts_errors_inside_the_phrase() -> None:
    match = closest_match("order forty two ships today", "okay order 42 ships today. bye")
    assert match.heard == "order 42 ships today"
    assert match.errors == 2
    assert match.wer == pytest.approx(0.4)


def test_closest_match_in_arabic() -> None:
    match = closest_match("يصل يوم الجمعة", "طلبك رقم 42 يصل يومَ الجمعه.")
    assert match.heard == "يصل يوم الجمعه"
    assert match.wer == pytest.approx(1 / 3)


def test_closest_match_of_an_empty_transcript_is_all_deletions() -> None:
    match = closest_match("ships today", "")
    assert (match.errors, match.heard, match.wer) == (2, "", 1.0)


def test_closest_match_is_never_worse_than_the_whole_transcript() -> None:
    reference, hypothesis = "the new address please", "what is the new adress please thanks"
    assert closest_match(reference, hypothesis).wer <= word_error_rate(reference, hypothesis)
    assert closest_match(reference, hypothesis).wer == pytest.approx(1 / 4)
