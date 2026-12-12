from __future__ import annotations

import numpy as np

from gazeopen.config import AppConfig, ClickConfig, DwellConfig, StartupConfig, ZoomAssistConfig
from gazeopen.controller import Controller, State
from gazeopen.types import FaceSample


class Clock:
    def __init__(self) -> None: self.t=0.0
    def __call__(self) -> float: return self.t


class FakeMouse:
    def __init__(self) -> None: self.moves=[]; self.pos=(0,0); self.clicks=[]
    def move(self,x:int,y:int)->bool: self.moves.append((x,y)); self.pos=(x,y); return True
    def position(self)->tuple[int,int]: return self.pos
    def click(self,count:int=1)->bool: self.clicks.append(count); return True


class FakeView:
    def __init__(self)->None: self.updates=[]; self.messages=[]
    def update(self,state:State,x:float|None,y:float|None,held:bool=False)->None: self.updates.append((state,x,y,held))
    def message(self,text:str)->None: self.messages.append(text)


class FakeLens:
    def __init__(self)->None: self.started=[]; self.hidden=False
    def begin(self,point,screen_size,zoom)->None: self.started.append((point,screen_size,zoom))
    def hide(self)->None: self.hidden=True


def model(nx:float=.5,ny:float=.5)->dict:
    return {"degree":1,"center":[0.]*9,"scale":[1.]*9,"coef":[[0.]*9,[0.]*9],"intercept":[nx,ny]}


def make_controller(*,dry_run:bool=False,quit_ready:bool=True,start_paused:bool=False,nx:float=.5,ny:float=.5,zoom_mode:str="off",dwell_s:float=1.2,clickable_target_near=None):
    clock=Clock(); mouse=FakeMouse(); view=FakeView()
    config=AppConfig(startup=StartupConfig(start_paused=start_paused),zoom_assist=ZoomAssistConfig(mode=zoom_mode),dwell=DwellConfig(dwell_ms=round(dwell_s*1000)),click=ClickConfig(mode="single"))
    controller=Controller(config,model(nx,ny),(1000,800),mouse,view,clock,dry_run=dry_run,quit_hotkey_ready=quit_ready,clickable_target_near=clickable_target_near)
    controller.set_profile_aperture(.28)
    return controller,clock,mouse,view


def active(controller:Controller)->None:
    controller.start(); controller.on_sample(FaceSample(3.1,True,np.zeros(9),.28,10))


def test_paused_blink_and_face_lost_do_not_move() -> None:
    c,_,mouse,_=make_controller(start_paused=True); c.start()
    c.on_sample(FaceSample(1,True,np.zeros(9),.28,1)); assert not mouse.moves
    assert c.resume()
    c.on_sample(FaceSample(3.1,True,np.zeros(9),.1,1)); assert not mouse.moves
    c.on_sample(FaceSample(3.2,False,None,0,1)); assert not mouse.moves


def test_active_moves_and_clamps_to_screen() -> None:
    c,_,mouse,_=make_controller(nx=2,ny=-1); active(c)
    assert c.state==State.ACTIVE and mouse.moves[-1]==(999,0)


def test_manual_override_suspends_control() -> None:
    c,_,mouse,_=make_controller(); active(c); before=len(mouse.moves)
    mouse.pos=(mouse.pos[0]+20,mouse.pos[1])
    c.on_sample(FaceSample(3.2,True,np.zeros(9),.28,1))
    assert len(mouse.moves)==before


def test_pause_zone_toggles_once_and_resume_countdown() -> None:
    c,_,_,_=make_controller(ny=-.1); active(c)
    for i in range(1,80): c.on_sample(FaceSample(3.1+i/30,True,np.zeros(9),.28,1))
    assert c.state==State.PAUSED
    for i in range(80,100): c.on_sample(FaceSample(3.1+i/30,True,np.zeros(9),.28,1))
    assert c.state==State.PAUSED


def test_quit_hotkey_failure_prevents_resume_and_dry_run_never_moves() -> None:
    c,_,mouse,view=make_controller(quit_ready=False); assert c.start()==State.PAUSED
    assert not c.resume() and not mouse.moves and view.messages
    d,_,dry_mouse,_=make_controller(dry_run=True); active(d)
    assert d.state==State.ACTIVE and not dry_mouse.moves


def test_countdown_does_not_move_until_elapsed() -> None:
    c,_,mouse,_=make_controller(); c.start()
    c.on_sample(FaceSample(2.9,True,np.zeros(9),.28,1)); assert not mouse.moves
    c.on_sample(FaceSample(3.0,True,np.zeros(9),.28,1)); assert mouse.moves


def test_dwell_clicks_only_while_active() -> None:
    c,_,mouse,_=make_controller(dwell_s=.3); active(c)
    c.pause()
    for i in range(20): c.on_sample(FaceSample(3.2+i/30,True,np.zeros(9),.28,1))
    assert not mouse.clicks
    assert c.resume()
    c.on_sample(FaceSample(7,True,np.zeros(9),.28,1))
    for i in range(15): c.on_sample(FaceSample(7.01+i/30,True,np.zeros(9),.28,1))
    assert mouse.clicks==[1]


def test_zoom_dwell_uses_fresh_lens_and_completes_at_anchor() -> None:
    c,_,mouse,_=make_controller(dwell_s=.3,zoom_mode="on",clickable_target_near=lambda point,radius:(620.,450.)); lens=FakeLens(); c.lens=lens
    active(c)
    for i in range(15): c.on_sample(FaceSample(3.11+i/30,True,np.zeros(9),.28,1))
    assert c.state==State.ZOOMING and lens.started
    c.model["intercept"]=[.62,.5625]
    for i in range(15): c.on_sample(FaceSample(3.7+i/30,True,np.zeros(9),.28,1))
    assert c.state==State.ACTIVE and mouse.clicks==[1] and lens.hidden
    assert mouse.moves[-1]==(619,449)


def test_zoom_is_skipped_without_nearby_clickable_target() -> None:
    c,_,mouse,_=make_controller(dwell_s=.3,zoom_mode="on",clickable_target_near=lambda point,radius:None)
    lens=FakeLens(); c.lens=lens
    active(c)
    for i in range(15): c.on_sample(FaceSample(3.11+i/30,True,np.zeros(9),.28,1))
    assert c.state==State.ACTIVE and not lens.started and mouse.clicks==[1]


def test_missed_folder_zoom_shows_dwell_area_even_if_probe_returns_desktop_center() -> None:
    c, _, mouse, _ = make_controller(nx=50/999, ny=300/799, dwell_s=.3,
        zoom_mode="on", clickable_target_near=lambda point, radius: (500., 400.))
    lens = FakeLens()
    c.lens = lens
    active(c)
    t = 3.1
    while c.state == State.ACTIVE and t < 4:
        t += 1/30
        c.on_sample(FaceSample(t, True, np.zeros(9), .28, 1))
    assert lens.started == [((50., 300.), (1000, 800), 3.)]
    assert not mouse.clicks
    # The left-clamped source begins at (0, 220), the lens at (0, 60).
    # A folder at (85, 315) is displayed at (255, 345).
    c.model["intercept"] = [255/999, 345/799]
    while c.state == State.ZOOMING and t < 5:
        t += 1/30
        c.on_sample(FaceSample(t, True, np.zeros(9), .28, 1))
    assert mouse.clicks == [1]
    assert mouse.pos == (85, 315)


def test_zoom_can_retarget_adjacent_icon_in_left_column() -> None:
    # Desktop I2 is at (25, 200), I1 at (25, 130). The 3x image shows
    # them at (75, 240) and (75, 30) because both rectangles hit the left edge.
    c, _, mouse, view = make_controller(nx=25/999, ny=200/799, dwell_s=.3,
        zoom_mode="on", clickable_target_near=lambda point, radius: (25., 200.))
    c.lens = FakeLens()
    active(c)
    t = 3.1
    while c.state == State.ACTIVE and t < 4:
        t += 1/30
        c.on_sample(FaceSample(t, True, np.zeros(9), .28, 1))
    assert c.state == State.ZOOMING
    # Source y starts at 120 and lens y starts at 0.
    assert view.updates[-1][1:3] == (75., 240.)
    for lens_y, frames in [(240., 7), (30., 7), (30., 5)]:
        c.model["intercept"] = [75/999, lens_y/799]
        for _ in range(frames):
            t += 1/30
            c.on_sample(FaceSample(t, True, np.zeros(9), .28, 1))
        if frames == 7:
            assert not mouse.clicks
    assert mouse.clicks == [1]
    assert (25, 130) in mouse.moves
