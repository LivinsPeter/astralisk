from __future__ import annotations

import json

import numpy as np

from gazeopen.calibration.profile import load_profile, save_profile, validate_profile


def profile() -> dict:
    return {"version":1,"created_utc":"2026-01-01T00:00:00Z","screen":{"width":1000,"height":800},"camera":{"index":0,"width":1280,"height":720},"points":9,"model":{"degree":2,"alpha":.03,"center":[0.]*9,"scale":[1.]*9,"coef":[[0.]*12,[0.]*12],"intercept":[.5,.5]},"aperture_median":.28,"head_baseline":{"yaw":0,"pitch":0,"tx":0,"ty":0,"tz":-50},"median_error_px":120.,"rating":"fair"}


def test_profile_atomic_roundtrip(tmp_path) -> None:
    path=tmp_path/"default.json"; save_profile(profile(),path)
    data,reason=load_profile(path,(1000,800),0,(1280,720))
    assert reason is None and data==profile()
    assert not list(tmp_path.glob("*.tmp"))


def test_profile_rejections() -> None:
    p=profile()
    assert "version" in validate_profile({**p,"version":2},(1000,800),0,(1280,720))
    assert "screen" in validate_profile(p,(999,800),0,(1280,720))
    assert "camera index" in validate_profile(p,(1000,800),1,(1280,720))
    assert "frame size" in validate_profile(p,(1000,800),0,(640,480))
    bad=json.loads(json.dumps(p)); bad["model"]["center"]=[]
    assert "shape" in validate_profile(bad,(1000,800),0,(1280,720))
    bad=json.loads(json.dumps(p)); bad["model"]["coef"][0][0]=float("nan")
    assert "non-finite" in validate_profile(bad,(1000,800),0,(1280,720))
