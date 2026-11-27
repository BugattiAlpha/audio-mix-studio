import numpy as np
import pytest
import soundfile as sf

from audio_mix_studio.core.analysis import (
    SILENCE_DB,
    peak_db,
    rms_db,
    spectrum_bands,
    waveform_peaks,
)
from audio_mix_studio.core.engine import Engine
from audio_mix_studio.core.exporter import (
    ExportCancelled,
    NothingToExport,
    export_project,
    unique_path,
)
from audio_mix_studio.core.model import OutputSettings, Project
from audio_mix_studio.core.player import Player
from tests.conftest import sine

SR = 44100


def engine_with(seconds=2.0, freq=440.0):
    eng = Engine()
    p = Project()
    eng.set_source("a.wav", sine(seconds, freq=freq))
    p.add_track("a.wav", "a.wav", seconds)
    p.relayout()
    eng.set_project(p)
    return eng, p


@pytest.mark.parametrize("label,sr,subtype", [("WAV (24-bit)", 48000, "PCM_24"), ("WAV (32-bit float)", 96000, "FLOAT"),
                                              ("FLAC (16-bit)", 44100, "PCM_16")])
def test_export_lossless_length_and_rate(tmp_path, label, sr, subtype):
    eng, _ = engine_with(2.0)
    out = export_project(eng, OutputSettings(format_label=label, samplerate=sr), tmp_path / "mix.x")
    info = sf.info(str(out))
    assert info.samplerate == sr and info.subtype == subtype
    assert info.frames == 2 * sr
    assert not list(tmp_path.glob(".*partial*"))


def test_export_mp3(tmp_path):
    eng, _ = engine_with(3.0)
    progress = []
    out = export_project(eng, OutputSettings(format_label="MP3 (320kbps)"), tmp_path / "mix.mp3",
                         progress=progress.append)
    info = sf.info(str(out))
    assert info.duration == pytest.approx(3.0, abs=0.06)
    assert progress[-1] == 1.0 and progress == sorted(progress)


def test_export_nothing(tmp_path):
    eng = Engine()
    eng.set_project(Project())
    with pytest.raises(NothingToExport):
        export_project(eng, OutputSettings(), tmp_path / "x.mp3")
    eng2, p = engine_with()
    p.tracks[0].mute = True
    eng2.set_project(p)
    with pytest.raises(NothingToExport):
        export_project(eng2, OutputSettings(), tmp_path / "x.mp3")


def test_export_cancel_leaves_no_file(tmp_path):
    eng, _ = engine_with(5.0)
    with pytest.raises(ExportCancelled):
        export_project(eng, OutputSettings(format_label="WAV (16-bit)"), tmp_path / "c.wav", cancel=lambda: True)
    assert list(tmp_path.iterdir()) == []


def test_unique_path(tmp_path):
    (tmp_path / "mix.mp3").write_bytes(b"")
    assert unique_path(tmp_path, "mix", "mp3").name == "mix (2).mp3"
    assert unique_path(tmp_path, 'a/b:c*', "wav").name == "a_b_c_.wav"


def test_levels():
    x = sine(1.0, amp=0.5)
    assert peak_db(x) == pytest.approx(-6.02, abs=0.05)
    assert rms_db(x) == pytest.approx(-9.03, abs=0.05)
    assert peak_db(np.zeros((10, 2))) == SILENCE_DB


def test_spectrum_peak_band():
    bands = spectrum_bands(sine(0.1, freq=1000), SR, n_bands=48)
    edges = np.geomspace(30, 18000, 49)
    k = int(np.searchsorted(edges, 1000) - 1)
    assert int(np.argmax(bands)) == k
    assert spectrum_bands(np.zeros((10, 2)), SR).shape == (48,)


def test_waveform_peaks():
    x = np.zeros((1000, 2), dtype=np.float32)
    x[100] = 0.9
    x[900] = -0.7
    mins, maxs = waveform_peaks(x, 10)
    assert maxs[1] == pytest.approx(0.9) and mins[9] == pytest.approx(-0.7)
    mins, maxs = waveform_peaks(x[:5], 20)  # 区間より短い音源
    assert len(maxs) == 20


def test_player_callback_advances_and_finishes():
    eng, _ = engine_with(0.1)
    pl = Player(eng)
    pl._playing = True  # ストリームを開かずにコールバックだけ試す
    out = np.zeros((1024, 2), dtype=np.float32)
    pl._callback(out, 1024, None, None)
    assert pl.position() == pytest.approx(1024 / SR)
    assert np.max(np.abs(out)) > 0.1
    assert pl.meter()[0] > 0.3
    for _ in range(10):
        pl._callback(out, 1024, None, None)
    assert not pl.playing and pl.take_finished() and not pl.take_finished()
    pl.seek(0.05)
    assert pl.position() == pytest.approx(0.05, abs=1 / SR)
    pl.seek(99)
    assert pl.position() == pytest.approx(eng.duration())


def test_player_paused_outputs_silence():
    eng, _ = engine_with(1.0)
    pl = Player(eng)
    out = np.ones((256, 2), dtype=np.float32)
    pl._callback(out, 256, None, None)
    assert np.all(out == 0) and pl.position() == 0
