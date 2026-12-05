from __future__ import annotations

import numpy as np

from gazeopen.dwell import DwellDetector, PauseZone


def test_still_gaze_fires_once_and_antimidas_locks() -> None:
    detector=DwellDetector(dwell_s=1.2)
    fired=[]
    for i in range(301):
        result=detector.update(300,300,i/30)
        if result.fired: fired.append(i/30)
    assert len(fired)==1 and 1.19 <= fired[0] <= 1.30


def test_rearm_after_leave_and_cooldown() -> None:
    detector=DwellDetector(dwell_s=1.2,cooldown_s=.5)
    events=[]
    for i in range(180):
        t=i/30
        x=300 if t<1.35 or t>=2.4 else 500 if i%2 else 700
        result=detector.update(x,300,i/30)
        if result.fired:
            events.append(i/30)
            if len(events)==2: break
    assert len(events)==2 and events[1] >= 3.6


def test_rearming_does_not_bypass_cooldown_before_3_8_seconds() -> None:
    detector=DwellDetector(dwell_s=1.2,cooldown_s=1.5)
    fired=[]
    for i in range(114):
        t=i/30
        x=300 if t<1.25 else 500 if t<1.35 else 300
        if detector.update(x,300,t).fired: fired.append(t)
    assert len(fired)==1 and fired[0]<1.3


def test_short_excursion_is_grace_but_long_excursion_restarts() -> None:
    short=DwellDetector(dwell_s=.8,grace_s=.15)
    long=DwellDetector(dwell_s=.8,grace_s=.15)
    short_progress=long_progress=0.0
    for i in range(20):
        t=i/30
        x=100 if .3 <= t < .4 else 0
        short.update(x,0,t)
        x=100 if .3 <= t < .6 else 0
        long.update(x,0,t)
    assert short._anchor == (0.0,0.0)
    assert long._anchor == (100,0)


def test_gap_and_jitter() -> None:
    detector=DwellDetector(dwell_s=.5)
    detector.update(0,0,0); detector.update(0,0,.1)
    assert detector.update(0,0,1.1).progress==0
    noisy=DwellDetector(dwell_s=1.0,radius_px=60)
    rng=np.random.default_rng(8)
    assert any(noisy.update(float(rng.normal(0,10)),float(rng.normal(0,10)),i/30).fired for i in range(100))


def test_pause_zone_toggles_once_per_entry() -> None:
    zone=PauseZone((1000,800),height_px=40,width_fraction=.2,dwell_s=2)
    assert not zone.update(500,10,0)
    assert zone.update(500,10,2)
    assert not zone.update(500,10,3)
    assert not zone.update(700,10,3.1)
    assert not zone.update(500,10,3.2)
