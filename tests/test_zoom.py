from __future__ import annotations

import pytest

from gazeopen.zoom import apply_fine_control_gain, lens_geometry, lens_to_screen


@pytest.mark.parametrize("point",[(0,0),(1919,0),(0,1079),(1919,1079)])
def test_lens_rectangles_stay_on_screen_at_each_corner(point:tuple[int,int])->None:
    source,lens=lens_geometry(point,(1920,1080),3.0)
    for rect in (source,lens):
        x,y,w,h=rect
        assert x>=0 and y>=0 and x+w<=1920 and y+h<=1080


def test_lens_center_maps_to_source_center()->None:
    source,lens=lens_geometry((900,500),(1920,1080),3.0)
    lens_center=(lens[0]+lens[2]/2,lens[1]+lens[3]/2)
    source_center=(source[0]+source[2]/2,source[1]+source[3]/2)
    assert lens_to_screen(lens_center,source,lens,3.0)==pytest.approx(source_center)


def test_fine_control_reduces_movement_around_lens_center()->None:
    source=(300.0,200.0,200.0,160.0)
    lens=(100.0,50.0,600.0,400.0)
    adjusted=apply_fine_control_gain((500.0,250.0),lens,0.25)
    assert adjusted==(425.0,250.0)
    target=lens_to_screen(adjusted,source,lens,3.0)
    assert target==pytest.approx((408.3333333333333,266.6666666666667))


def test_fine_control_rejects_invalid_gain()->None:
    with pytest.raises(ValueError):
        apply_fine_control_gain((0.0,0.0),(0.0,0.0,100.0,100.0),0.0)
