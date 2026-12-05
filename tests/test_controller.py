from __future__ import annotations

import numpy as np

from gazeopen.config import AppConfig
from gazeopen.controller import Controller, State
from gazeopen.types import FaceSample


class Clock:
    def __init__(self) -> None: self.t=0.0
    def __call__(self) -> float: return self.t


class FakeMouse:
    def __init__(self) -> None: self.moves=[]; self.pos=(0,0)
    def move(self,x:int,y:int)->bool: self.moves.append((x,y)); self.pos=(x,y); return True
    def position(self)->tuple[int,int]: return self.pos


class FakeView:
    def __init__(self)->None: self.updates=[]; self.messages=[]
    def update(self,state:State,x:float|None,y:float|None,held:bool=False)->None: self.updates.append((state,x,y,held))
    def message(self,text:str)->None: self.messages.append(text)


def model(nx:float=.5,ny:float=.5)->dict:
    return {"degree":1,"center":[0.]*9,"scale":[1.]*9,"coef":[[0.]*9,[0.]*9],"intercept":[nx,ny]}


def make_controller(*,dry_run:bool=False,quit_ready:bool=True,start_paused:bool=False,nx:float=.5,ny:float=.5):
    clock=Clock(); mouse=FakeMouse(); view=FakeView()
    config=AppConfig(startup=__import__("gazeopen.config",fromlist=["StartupConfig"]).StartupConfig(start_paused=start_paused))
    controller=Controller(config,model(nx,ny),(1000,800),mouse,view,clock,dry_run=dry_run,quit_hotkey_ready=quit_ready)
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
