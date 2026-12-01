from tests.helpers import tone
from voice_agent_evals.domain.audio import AudioClip, onset_offset_ms


def test_silence_has_requested_length_and_no_speech() -> None:
    clip = AudioClip.silence(500)
    assert clip.duration_ms == 500
    assert not clip.is_speech()
    assert clip.speech_bounds_ms() is None


def test_frames_split_and_pad_the_last_frame() -> None:
    frames = AudioClip.silence(50).frames(20)
    assert [f.duration_ms for f in frames] == [20, 20, 20]


def test_speech_bounds_find_the_audible_part() -> None:
    clip = AudioClip.silence(100).concat(tone(200)).concat(AudioClip.silence(100))
    bounds = clip.speech_bounds_ms(window_ms=2)
    assert bounds == (100.0, 300.0)
    assert clip.trimmed().duration_ms == 200


def test_onset_is_refined_inside_a_frame() -> None:
    clip = AudioClip.silence(6).concat(tone(14))
    assert onset_offset_ms(clip) == 6.0


def test_resample_keeps_duration() -> None:
    clip = tone(300).resample(48_000)
    assert clip.sample_rate == 48_000
    assert abs(clip.duration_ms - 300) < 1
    assert clip.is_speech()


def test_slice_ms_clamps_to_the_clip() -> None:
    clip = tone(100)
    assert clip.slice_ms(50, 500).duration_ms == 50
    assert clip.slice_ms(80, 20).duration_ms == 0
