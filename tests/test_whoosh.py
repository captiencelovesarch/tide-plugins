"""the sound of the wave (steamvr/whoosh.py). nothing here plays anything."""
import numpy as np
import pytest

from steamvr import under, whoosh
from steamvr.whoosh import BLOCK, RATE, Synth, Whoosh


def play(s, seconds, x, v=0.0, held=False, level=1.0):
    n = int(seconds * RATE / BLOCK)
    return np.concatenate([s.block(BLOCK, *((x(i / n), v) if callable(x) else (x, v)), held, level) for i in range(n)])


def rms(a):
    return float(np.sqrt(np.mean(a * a)))


def test_no_wave_no_sound():
    s = Synth()
    assert rms(play(s, 0.5, 0.0)) == 0.0 and s.quiet
    assert rms(play(Synth(), 0.5, 0.5, 0.4, True, level=0.0)) == 0.0


def test_the_faster_it_goes_the_louder_it_is():
    loud = [rms(play(Synth(), 0.4, lambda q, v=v: 0.3 + 0.4 * v * q, v, True)[RATE // 10:]) for v in (0.03, 0.15, 0.7)]
    assert loud[0] * 2 < loud[1] and loud[1] * 1.5 < loud[2] < 0.5


def test_it_is_brightest_over_your_head():
    def middle(x):
        a = play(Synth(), 0.5, x, 1.5, True).mean(axis=1)[RATE // 8:]
        f = np.abs(np.fft.rfft(a)) ** 2
        hz = np.fft.rfftfreq(len(a), 1 / RATE)
        return float((f * hz).sum() / f.sum())
    behind, over, front = (middle(x) for x in (0.08, 0.5, 0.9))
    assert over > 2.0 * behind and over > 1.5 * front


@pytest.mark.parametrize("up", [0.35, 0.9, 2.5])
def test_a_whole_trip_never_clicks_and_dies_away(up):
    s, p, out = Synth(), under.Pull(), []
    dt = BLOCK / RATE
    p.up = True
    for x0, to in ((0.0, 1.0), (1.0, 0.0)):
        p.held, p.w, p.up = True, under.FOLLOW_W, to > 0.5
        p._opened = p._grabbed = [-60.0, -60.0]
        for i in range(int(up / dt)):
            p.to = x0 + (to - x0) * under.ease(i * dt / up)
            p.x, p.v = under.spring(p.x, p.v, p.to, p.w, dt)
            out.append(s.block(BLOCK, p.x, p.v, True, 1.0))
        p.held, p.to = False, to
        for _ in range(int(9.0 / dt)):
            p.x, p.v = under.spring(p.x, p.v, p.to, under.SETTLE_W, dt)
            out.append(s.block(BLOCK, p.x, p.v, False, 1.0))
        assert s.quiet
    a = np.concatenate(out)
    assert np.abs(a).max() < 0.95 and rms(a) > 0.02
    # a click is a burst of highs that its neighbours don't have
    m = a.mean(axis=1)[:len(a) // BLOCK * BLOCK].reshape(-1, BLOCK) * np.hanning(BLOCK)
    hi = np.abs(np.fft.rfft(m, axis=1))[:, int(14000 / RATE * BLOCK):].sum(axis=1)
    near = np.array([np.median(hi[max(0, i - 8):i + 9]) for i in range(len(hi))])
    assert (hi / (near + 0.01)).max() < 4.0


def test_it_is_low_and_ends_when_the_wave_does():
    """the first one was too high, and left a thump and a chord behind."""
    s, dt, p, out, over = Synth(), BLOCK / RATE, under.Pull(), [], None
    p.go(True)
    for _ in range(int(4.0 / dt)):
        p.update(dt, None, 1.65)
        out.append(s.block(BLOCK, p.x, p.v, False, 1.0))
        over = len(out) * BLOCK if over is None and p.x > 0.995 else over
    a = np.concatenate(out).mean(axis=1)
    f = np.cumsum(np.abs(np.fft.rfft(a)) ** 2)
    hz = np.fft.rfftfreq(len(a), 1 / RATE)
    assert hz[np.searchsorted(f, f[-1] * 0.5)] < 400 and hz[np.searchsorted(f, f[-1] * 0.95)] < 1500
    loudest = max(rms(q) for q in np.array_split(a, 60))
    assert rms(a[over + RATE // 4:over + RATE // 4 + RATE // 20]) < 0.1 * loudest      # a quarter of a second on
    assert rms(a[over + RATE * 3 // 4:]) < 0.005 * loudest


def test_the_noise_loops_without_a_seam():
    n = whoosh.noises()
    jump = np.abs(n[..., 0] - n[..., -1])
    usual = np.abs(np.diff(n, axis=-1)).max(axis=-1)
    assert (jump <= usual).all()


def test_it_goes_by_tides_volume():
    assert whoosh.loudness(100) == 1.0 and whoosh.loudness(50) == pytest.approx(0.125)
    assert 0.0 < whoosh.loudness(0) < 0.2


def test_the_player_runs_only_while_there_is_something_to_hear(monkeypatch, tmp_path):
    fed = tmp_path / "fed"
    monkeypatch.setattr(whoosh.shutil, "which", lambda _n: "/bin/true")
    real = whoosh.subprocess.Popen

    def child(cmd, **kw):
        assert "pw-cat" in cmd[0] and any('application.name = "tide"' in c for c in cmd)      # or it's muffled too
        return real(["sh", "-c", f"cat > {fed}"], **kw)
    monkeypatch.setattr(whoosh.subprocess, "Popen", child)
    monkeypatch.setattr(whoosh, "TAIL_S", 0.05)
    w = Whoosh("full")
    w.set(0.0, 0.0, False)
    assert w._thread is None
    w.set(0.3, 1.0, True)
    w.set(0.0, 0.0, False)
    w._thread.join(5.0)
    assert not w._thread.is_alive() and fed.stat().st_size % (BLOCK * 8) == 0 and fed.stat().st_size > 0
    w.level = "off"
    w.set(0.3, 1.0, True)
    assert w._thread is None
    w.close()


def test_no_player_no_trouble(monkeypatch):
    monkeypatch.setattr(whoosh.shutil, "which", lambda _n: None)
    w = Whoosh("full")
    w.warm()
    w.set(0.3, 1.0, True)
    assert w._thread is None and w._synth is None
    w.close()
