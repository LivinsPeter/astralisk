"""Windows runtime wiring and orderly shutdown."""

from __future__ import annotations

import logging
import subprocess
import sys
import threading
import time
from pathlib import Path

from PyQt6.QtCore import QObject, QTimer
from PyQt6.QtWidgets import QApplication, QDialog, QMessageBox

from gazeopen.calibration.profile import load_profile
from gazeopen.calibration.setup import current_setup
from gazeopen.calibrate import run as calibrate_gaze
from gazeopen.capture import CameraWorker
from gazeopen.config import AppConfig, load_config, with_sensitivity
from gazeopen.controller import Controller, State
from gazeopen.logging_setup import configure_logging
from gazeopen.paths import MODEL_PATH, profiles_dir
from gazeopen.platform_win.dpi import enable_dpi_awareness
from gazeopen.platform_win.hotkeys import HotkeyThread, arm_quit_watchdog
from gazeopen.platform_win.screen import primary_size
from gazeopen.platform_win.single_instance import SingleInstance
from gazeopen.platform_win.mouse import Win32Mouse
from gazeopen.platform_win.hotkeys import escape_pressed
from gazeopen.platform_win.window_probe import class_chain_at, clickable_item_center_near
from gazeopen.ui.lens import ZoomLens
from gazeopen.ui.overlay import OverlayWindow
from gazeopen.ui.picker import ControlPicker


class DryRunMouse:
    def __init__(self, logger: logging.Logger) -> None:
        self.logger=logger
        self._position=(0,0)

    def move(self,x:int,y:int)->bool:
        self.logger.info("dry-run would move to (%d, %d)",x,y)
        self._position=(x,y)
        return True

    def position(self)->tuple[int,int]:
        return self._position


class ConsoleView:
    def __init__(self,logger:logging.Logger)->None: self.logger=logger
    def update(self,state:State,x:float|None,y:float|None,held:bool=False)->None:
        self.logger.info("state=%s%s",state," held" if held else "")
    def message(self,text:str)->None: self.logger.error("%s",text)


class Runtime(QObject):
    def __init__(self, app:QApplication, controller:Controller, camera:CameraWorker, hotkeys:HotkeyThread, logger:logging.Logger, config:AppConfig, screen_size:tuple[int,int], overlay:OverlayWindow, lens:ZoomLens)->None:
        super().__init__()
        self.app,self.controller,self.camera,self.hotkeys,self.logger=app,controller,camera,hotkeys,logger
        self.config,self.screen_size=config,screen_size
        self.overlay,self.lens=overlay,lens
        self._calibration_process:subprocess.Popen|None=None
        self._watchdog=None
        hotkeys.activated.connect(self._hotkey)
        hotkeys.registration_error.connect(lambda message: self.logger.error("hotkey: %s",message))
        camera.sample_ready.connect(self._on_sample)
        camera.failed.connect(controller.fail)
        camera.start()
        app.aboutToQuit.connect(self.shutdown)

    def _hotkey(self,name:str)->None:
        if name=="toggle": self.controller.toggle_pause()
        elif name=="calibrate": self._begin_calibration()
        elif name=="quit":
            self._watchdog=arm_quit_watchdog()
            self.app.quit()

    def _on_sample(self,sample:object)->None:
        try:
            if self.controller.state==State.ERROR:
                self.controller.recover()
            self.controller.on_sample(sample)
        except Exception as exc:
            self.logger.exception("Unhandled gaze sample exception")
            self.controller.pause()
            self.controller.view.message(str(exc))

    def _begin_calibration(self)->None:
        if self._calibration_process is not None or self.controller.state==State.CALIBRATING:
            return
        self.controller.begin_calibration()
        self.overlay.hide()
        self.camera.stop()
        self.camera.wait()
        try:
            self._calibration_process=subprocess.Popen([sys.executable,"-m","gazeopen.calibrate","--no-preview","--points",str(self.config.calibration.points)])
        except OSError as exc:
            self.logger.exception("Unable to start recalibration")
            self.controller.calibration_finished(None,cancelled=True)
            self.camera=CameraWorker(self.config.camera.index,self.config.camera.width,self.config.camera.height,self.config.camera.fps,MODEL_PATH)
            self.camera.sample_ready.connect(self._on_sample)
            self.camera.failed.connect(self.controller.fail)
            self.camera.start()
            self.controller.view.message(str(exc))
            return
        QTimer.singleShot(250,self._poll_calibration)

    def _poll_calibration(self)->None:
        process=self._calibration_process
        if process is None:
            return
        code=process.poll()
        if code is None:
            QTimer.singleShot(250,self._poll_calibration)
            return
        self._calibration_process=None
        if code==0:
            profile,reason=load_profile(profiles_dir()/"default.json",self.screen_size,self.config.camera.index,(self.config.camera.width,self.config.camera.height))
        else:
            profile,reason=None,"calibration cancelled or failed"
        if profile is not None and reason is None:
            if profile.get("setup_key") != current_setup():
                self.controller.pause()
                self.logger.warning("Camera setup changed during calibration. Restart gaze control.")
                QMessageBox.warning(None, "Camera setup changed", "Restart GazeOpen with the webcam you want to use.")
                self.app.quit()
                return
            self.controller.profile_error_px = float(profile["median_error_px"])
            self.controller.set_profile_aperture(float(profile["aperture_median"]))
            self.controller.calibration_finished(profile["model"])
        else:
            self.controller.calibration_finished(None,cancelled=True)
            self.logger.warning("Calibration not applied: %s",reason)
        self.camera=CameraWorker(self.config.camera.index,self.config.camera.width,self.config.camera.height,self.config.camera.fps,MODEL_PATH)
        self.camera.sample_ready.connect(self._on_sample)
        self.camera.failed.connect(self.controller.fail)
        self.camera.start()

    def shutdown(self)->None:
        self.controller.pause()
        self.lens.hide()
        self.overlay.hide()
        self.camera.stop()
        self.camera.wait()
        if self._calibration_process is not None and self._calibration_process.poll() is None:
            self._calibration_process.terminate()
            try:
                self._calibration_process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self._calibration_process.kill()
                self._calibration_process.wait()
            self._calibration_process=None
        self.hotkeys.stop()
        self.hotkeys.wait(3000)
        if self._watchdog is not None:
            self._watchdog.cancel()


def _load_or_calibrate(config:AppConfig, screen_size:tuple[int,int], logger:logging.Logger, recalibrate:bool)->dict | None:
    path=profiles_dir()/"default.json"
    profile,reason=(None,"recalibration requested") if recalibrate else load_profile(path,screen_size,config.camera.index,(config.camera.width,config.camera.height))
    identity = current_setup()
    if profile is not None and reason is None and (identity is None or profile.get("setup_key") != identity):
        reason = "The camera setup changed or this profile has no matching device information."
    if profile is None or reason is not None:
        logger.warning("Calibration required: %s",reason)
        prompt = "First gaze setup" if not path.exists() else "New gaze calibration"
        if QMessageBox.question(None, prompt,
                                "GazeOpen needs to calibrate for you, this webcam, and the primary screen. "
                                "Sit comfortably and follow the dots. Start now?") != QMessageBox.StandardButton.Yes:
            return None
        if calibrate_gaze(config.calibration.points, preview_after=False):
            return None
        profile,reason=load_profile(path,screen_size,config.camera.index,(config.camera.width,config.camera.height))
        if profile is None or reason is not None or profile.get("setup_key") != current_setup():
            QMessageBox.warning(None, "Gaze setup changed", reason or "Restart gaze setup with the same webcam connected.")
            return None
    return profile


def run(dry_run: bool = False, recalibrate: bool = False, debug: bool = False,
        *, sensitivity: str = "normal") -> int:
    enable_dpi_awareness()
    logger=configure_logging(logging.DEBUG if debug else logging.INFO)
    instance=SingleInstance()
    if instance.already_running:
        instance.close()
        return 0
    try:
        app=QApplication(sys.argv[:1])
        app.setQuitOnLastWindowClosed(False)
        picker = ControlPicker()
        if picker.exec() != QDialog.DialogCode.Accepted:
            return 0
        if picker.mode == "voice":
            from gazeopen.voice_runtime import run_voice
            config = load_config()
            profile = _load_or_calibrate(config, primary_size(), logger, recalibrate)
            if profile is None:
                return 0
            aperture = float(profile["aperture_median"])
            if aperture <= 0 or not profile.get("setup_key"):
                QMessageBox.warning(None, "Voice setup", "A matching face calibration is required. Restart with --recalibrate.")
                return 1
            return run_voice(app, config, dry_run, aperture)
        if picker.mode == "hand":
            from gazeopen.hand_runtime import run_hand
            return run_hand(app, load_config(), dry_run)
        return _run_gaze(app, logger, dry_run, recalibrate, sensitivity)
    finally:
        instance.close()


def _run_gaze(app: QApplication, logger: logging.Logger, dry_run: bool,
              recalibrate: bool, sensitivity: str) -> int:
    config = with_sensitivity(load_config(), sensitivity)
    logger.info("Pointer sensitivity: %s", sensitivity)
    size=primary_size()
    if not MODEL_PATH.is_file():
        QMessageBox.warning(None, "Gaze setup needed", r"Run .\setup.cmd from the repository folder, then start GazeOpen again.")
        return 1
    profile=_load_or_calibrate(config,size,logger,recalibrate)
    if profile is None:
        return 0
    hotkeys=HotkeyThread({"toggle":config.hotkeys.toggle,"calibrate":config.hotkeys.calibrate,"quit":config.hotkeys.quit})
    hotkeys.start()
    hotkeys.wait_ready()
    mouse=DryRunMouse(logger) if dry_run else Win32Mouse(logger)
    view=ConsoleView(logger)
    overlay=OverlayWindow()
    controller:Controller
    lens=ZoomLens(overlay,lambda:controller.cancel_zoom())
    controller=Controller(config,profile["model"],size,mouse,view,time.monotonic,logger,dry_run,hotkeys.quit_hotkey_ready,
                          overlay=overlay,lens=lens,profile_error_px=float(profile["median_error_px"]),class_chain_at=class_chain_at,
                          clickable_target_near=clickable_item_center_near,escape_pressed=escape_pressed)
    controller.set_profile_aperture(float(profile["aperture_median"]))
    runtime=Runtime(app,controller,CameraWorker(config.camera.index,config.camera.width,config.camera.height,config.camera.fps,MODEL_PATH),hotkeys,logger,config,size,overlay,lens)
    controller.start()
    def main_exception(kind:type[BaseException],value:BaseException,traceback:object)->None:
        logger.error("Unhandled main-thread exception",exc_info=(kind,value,traceback))
        controller.pause()
        view.message(str(value))
    sys.excepthook=main_exception
    threading.excepthook=lambda args: (logger.error("Unhandled thread exception",exc_info=(args.exc_type,args.exc_value,args.exc_traceback)),controller.pause(),view.message(str(args.exc_value)))
    code=app.exec()
    runtime.shutdown()
    return code
