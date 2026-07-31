import os
import re
import shutil
import subprocess
import typing as t

# module/device/platform/emulator_base.py
# module/device/platform/emulator_linux.py
# Will be used in Alas Easy Install, they shouldn't import any Alas modules.
from module.device.platform.emulator_base import EmulatorBase, EmulatorInstanceBase, EmulatorManagerBase, \
    remove_duplicated_path
from module.device.platform.utils import cached_property, iter_folder


def abspath(path):
    return os.path.abspath(path)


def _which(name):
    """Return absolute path of an executable on PATH, or None."""
    return shutil.which(name)


def _run(cmd, timeout=5):
    """
    Run a command and return (return_code, stdout_text).

    Args:
        cmd (list[str] | str):
        timeout (int):

    Returns:
        tuple[int, str]
    """
    try:
        if isinstance(cmd, str):
            proc = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        else:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return proc.returncode, (proc.stdout or '')
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return 1, ''


class EmulatorInstance(EmulatorInstanceBase):
    @cached_property
    def emulator(self):
        """
        Returns:
            Emulator:
        """
        return Emulator(self.path)


class Emulator(EmulatorBase):
    @classmethod
    def path_to_type(cls, path: str) -> str:
        """
        Args:
            path: Path to executable, case insensitive

        Returns:
            str: Emulator type, such as Emulator.Waydroid
        """
        basename = os.path.basename(path).lower()
        # Waydroid CLI: /usr/bin/waydroid
        if basename == 'waydroid':
            return cls.Waydroid
        return ''

    @staticmethod
    def multi_to_single(exe: str):
        """No multi-instance manager concept on Linux; yield as-is."""
        yield exe

    @staticmethod
    def single_to_console(exe: str):
        """No console counterpart on Linux; return as-is."""
        return exe

    @staticmethod
    def vbox_file_to_serial(file: str) -> str:
        """No vbox file concept on Linux."""
        return ''

    def iter_instances(self):
        """
        Yields:
            EmulatorInstance: Emulator instances found in this emulator.

        Waydroid is a single-instance container. It exposes ADB on
        127.0.0.1:5555 when the user enables ADB in waydroidProp
        (`ro.adb.secure=0` and `service.adb.tcp.port=5555`), or it can be
        queried via `waydroid app list`.
        """
        if self == Emulator.Waydroid:
            # The default ADB serial for Waydroid when adb over tcp is enabled.
            yield EmulatorInstance(
                serial='127.0.0.1:5555',
                name='waydroid',
                path=self.path,
            )

    def iter_adb_binaries(self) -> t.Iterable[str]:
        """
        Yields:
            str: Filepath to adb binaries found in this emulator.

        On Linux Waydroid does not bundle adb; the system adb is used.
        """
        adb = _which('adb')
        if adb:
            yield adb


class EmulatorManager(EmulatorManagerBase):
    @staticmethod
    def is_waydroid_installed():
        """
        Returns:
            bool: True if the waydroid CLI is available on PATH.
        """
        return _which('waydroid') is not None

    @staticmethod
    def waydroid_status():
        """
        Run `waydroid status` and return its raw stdout.

        Returns:
            str: stdout of `waydroid status`, or '' if waydroid is not installed.
        """
        if not EmulatorManager.is_waydroid_installed():
            return ''
        code, out = _run(['waydroid', 'status'], timeout=5)
        return out

    @staticmethod
    def iter_running_emulator():
        """
        Yields:
            str: Path to emulator executables currently running.

        Detects the `waydroid` and `waydroid-container` processes via psutil
        (preferred) or `pgrep` as a fallback.
        """
        try:
            import psutil
            for proc in psutil.process_iter(['name', 'exe']):
                try:
                    name = proc.info.get('name') or ''
                    exe = proc.info.get('exe') or ''
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
                if name in ('waydroid', 'waydroid-container') or os.path.basename(exe) in (
                        'waydroid', 'waydroid-container'):
                    yield exe or name
            return
        except ModuleNotFoundError:
            pass

        # Fallback: pgrep
        for proc_name in ('waydroid', 'waydroid-container'):
            code, out = _run(['pgrep', '-a', proc_name], timeout=5)
            for line in out.splitlines():
                # Output: "1234 waydroid-container ..."
                parts = line.split(None, 2)
                if len(parts) >= 2:
                    yield parts[1]

    @cached_property
    def all_emulators(self) -> t.List[Emulator]:
        """
        Get all emulators installed on current computer.
        """
        emulators = []
        exe = _which('waydroid')
        if exe and Emulator.is_emulator(exe):
            emulators.append(Emulator(exe))
        return emulators

    @cached_property
    def all_emulator_instances(self) -> t.List[EmulatorInstance]:
        """
        Get all emulator instances installed on current computer.
        """
        instances = []
        for emulator in self.all_emulators:
            instances += list(emulator.iter_instances())

        instances: t.List[EmulatorInstance] = sorted(instances, key=lambda x: str(x))
        return instances


if __name__ == '__main__':
    self = EmulatorManager()
    for emu in self.all_emulator_instances:
        print(emu)
