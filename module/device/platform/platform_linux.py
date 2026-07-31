import os
import re
import subprocess

import psutil

from module.base.decorator import run_once
from module.base.timer import Timer
from module.device.connection import AdbDeviceWithStatus
from module.device.platform.emulator_linux import Emulator, EmulatorInstance, EmulatorManager
from module.device.platform.platform_base import PlatformBase
from module.logger import logger


class EmulatorUnknown(Exception):
    pass


def get_focused_window():
    """No-op window focus tracking on Linux (headless / Wayland)."""
    return 0


def set_focus_window(hwnd):
    """No-op on Linux."""
    pass


def minimize_window(hwnd):
    """No-op on Linux."""
    pass


def get_window_title(hwnd):
    """No-op on Linux."""
    return ''


def flash_window(hwnd, flash=True):
    """No-op on Linux."""
    pass


class PlatformLinux(PlatformBase, EmulatorManager):
    """
    Linux platform implementation.

    Supports Waydroid as the Android backend. Waydroid is a container-based
    Android runtime for Linux that exposes ADB on `127.0.0.1:5555` once the
    user enables ADB over TCP via `waydroidProp`:

        ro.adb.secure=0
        service.adb.tcp.port=5555

    Waydroid lifecycle is managed via:
        waydroid session start | stop
        waydroid container start | stop
        waydroid show-full-ui

    Alas controls the running Azur Lane package via ADB after the session is up,
    so Waydroid's GUI does not need to be focused/minimized like Windows emulators.
    """

    @classmethod
    def execute(cls, command):
        """
        Args:
            command (str):

        Returns:
            subprocess.Popen:
        """
        logger.info(f'Execute: {command}')
        # `start_new_session` to avoid waydroid getting tree-killed when Alas gets killed
        return subprocess.Popen(command, shell=True, start_new_session=True)

    @classmethod
    def kill_process_by_regex(cls, regex: str) -> int:
        """
        Kill processes whose cmdline matches the given regex.

        Args:
            regex (str):

        Returns:
            int: Number of processes killed
        """
        count = 0
        pattern = re.compile(regex)
        for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
            try:
                cmdline = ' '.join(proc.info['cmdline'] or [])
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
            if pattern.search(cmdline):
                logger.info(f'Kill process: {cmdline}')
                try:
                    proc.kill()
                    count += 1
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
        return count

    def _waydroid_session_running(self):
        """
        Check whether waydroid session is running via `waydroid status`.

        Returns:
            bool: True if session is running.
        """
        try:
            proc = subprocess.run(
                ['waydroid', 'status'], capture_output=True, text=True, timeout=5
            )
            out = (proc.stdout or '') + (proc.stderr or '')
            # `waydroid status` prints:
            #   Session: <state>
            #   Container: <state>
            # where <state> is RUNNING | STOPPED | ...
            session_running = bool(re.search(r'Session:\s*RUNNING', out))
            container_running = bool(re.search(r'Container:\s*RUNNING', out))
            return session_running and container_running
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return False

    def _emulator_start(self, instance: EmulatorInstance):
        """
        Start an emulator without error handling.
        """
        if instance == Emulator.Waydroid:
            # Start the container first (requires root, usually invoked via
            # `systemctl start waydroid-container`).
            self.execute('waydroid container start')
            # Bring up the user session and the full UI so Azur Lane can render.
            self.execute('waydroid session start')
        else:
            raise EmulatorUnknown(f'Cannot start an unknown emulator instance: {instance}')

    def _emulator_stop(self, instance: EmulatorInstance):
        """
        Stop an emulator without error handling.
        """
        if instance == Emulator.Waydroid:
            # Stop the user session first, then the container.
            self.execute('waydroid session stop')
            self.execute('waydroid container stop')
        else:
            raise EmulatorUnknown(f'Cannot stop an unknown emulator instance: {instance}')

    def _emulator_function_wrapper(self, func: callable):
        """
        Args:
            func (callable): _emulator_start or _emulator_stop

        Returns:
            bool: If success
        """
        try:
            func(self.emulator_instance)
            return True
        except OSError as e:
            logger.error(f'OSError: {e}')
            # waydroid container start/stop typically requires root or sudo.
            if 'Operation not permitted' in str(e) or 'Permission denied' in str(e):
                logger.error(
                    'To start/stop Waydroid container, ALAS needs to be run with '
                    'sudo or the waydroid-container service must be started via systemctl.'
                )
        except EmulatorUnknown as e:
            logger.error(e)
        except Exception as e:
            logger.exception(e)

        logger.error(f'Emulator function {func.__name__}() failed')
        return False

    def emulator_start_watch(self):
        """
        Returns:
            bool: True if startup completed
                False if timeout
        """
        logger.hr('Emulator start', level=2)
        serial = self.emulator_instance.serial
        logger.info(f'Waiting for waydroid to come online on serial {serial}')

        def adb_connect():
            m = self.adb_client.connect(self.serial)
            if 'connected' in m:
                return False
            elif '(10061)' in m:
                # cannot connect to 127.0.0.1:5555:
                # Connection refused (10061 / ECONNREFUSED)
                return False
            else:
                return True

        @run_once
        def show_online(m):
            logger.info(f'Emulator online: {m}')

        @run_once
        def show_ping(m):
            logger.info(f'Command ping: {m}')

        @run_once
        def show_package(m):
            logger.info(f'Found azurlane packages: {m}')

        interval = Timer(0.5).start()
        timeout = Timer(120).start()
        while 1:
            interval.wait()
            interval.reset()
            if timeout.reached():
                logger.warning(f'Emulator start timeout')
                return False

            # Check device connection
            devices = self.list_device().select(serial=serial)
            if devices:
                device: AdbDeviceWithStatus = devices.first_or_none()
                if device.status == 'device':
                    pass
                if device.status == 'offline':
                    self.adb_client.disconnect(serial)
                    adb_connect()
                    continue
            else:
                adb_connect()
                continue
            show_online(devices.first_or_none())

            # Check command availability
            try:
                pong = self.adb_shell(['echo', 'pong'])
            except Exception as e:
                logger.info(e)
                continue
            show_ping(pong)

            # Check azuelane package
            packages = self.list_known_packages(show_log=False)
            if len(packages):
                pass
            else:
                continue
            show_package(packages)

            # All check passed
            break

        logger.info('Emulator start completed')
        return True

    def emulator_start(self):
        logger.hr('Emulator start', level=1)
        for _ in range(3):
            # Stop
            if not self._emulator_function_wrapper(self._emulator_stop):
                return False
            # Start
            if self._emulator_function_wrapper(self._emulator_start):
                if self.emulator_start_watch():
                    return True
                else:
                    continue
            else:
                if self._emulator_function_wrapper(self._emulator_stop):
                    continue
                else:
                    return False

        logger.error('Failed to start emulator 3 times, stopped')
        return False

    def emulator_stop(self):
        logger.hr('Emulator stop', level=1)
        for _ in range(3):
            if self._emulator_function_wrapper(self._emulator_stop):
                return True
            else:
                if self._emulator_function_wrapper(self._emulator_start):
                    continue
                else:
                    return False

        logger.error('Failed to stop emulator 3 times, stopped')
        return False


if __name__ == '__main__':
    self = PlatformLinux('alas')
    d = self.emulator_instance
    print(d)
