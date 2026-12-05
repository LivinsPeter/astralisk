from __future__ import annotations

import numpy as np

from gazeopen.calibration.session import CalibrationSession
from gazeopen.types import FaceSample


def drive_session(session: CalibrationSession, too_few: bool = False) -> None:
    t=0.0; session.start(t)
    for step in range(4000):
        t=step*.02
        phase,target,_=session.view()
        if phase in ("idle","instructions","failed","done"):
            x=y=.5
        else:
            x,y=target or (.5,.5)
        feature=np.array([.16*(x-.5),.07*(y-.5),.28,0.,0.,0.,0.,0.,-50.])
        face=not (too_few and phase=="collect" and step % 5 != 0)
        session.add(FaceSample(t,face,feature if face else None,.28 if face else 0,1))
        if session.done or session.failed:
            break


def test_full_session_completes() -> None:
    session=CalibrationSession((1920,1080),9,False)
    drive_session(session)
    assert session.done
    assert session.result().rating in {"good","fair","poor"}


def test_blinks_are_not_collected() -> None:
    session=CalibrationSession((1920,1080),9,False); session.start(0)
    session.add(FaceSample(3,True,np.zeros(9),.28,1)); session.add(FaceSample(3.8,False,None,0,1))
    for i in range(50):
        session.add(FaceSample(3.8+i*.1,False,None,0,1))
    assert not session.done


def test_too_few_samples_retries_once_then_fails() -> None:
    session=CalibrationSession((1920,1080),9,False); session.start(0)
    session.add(FaceSample(3,True,np.zeros(9),.28,1))
    session.add(FaceSample(3.8,True,np.zeros(9),.28,1))
    session.add(FaceSample(7.8,False,None,0,1))
    assert session.attempt == 1 and not session.failed
    session.add(FaceSample(8.61,False,None,0,1))
    session.add(FaceSample(13.42,False,None,0,1))
    session.add(FaceSample(17.43,False,None,0,1))
    session.add(FaceSample(21.44,False,None,0,1))
    assert session.failed
