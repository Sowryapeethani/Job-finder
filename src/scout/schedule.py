"""Create a daily Windows Task Scheduler entry that runs `python -m scout run`."""

import re
import subprocess
import sys
from pathlib import Path

TASK_NAME = "JobScoutDaily"
_SETTINGS_SCRIPT = (
    f"$t = Get-ScheduledTask -TaskName {TASK_NAME}; "
    "$t.Settings.StartWhenAvailable = $true; "
    "$t.Settings.DisallowStartIfOnBatteries = $false; "
    "$t.Settings.StopIfGoingOnBatteries = $false; "
    "$t.Settings.RunOnlyIfNetworkAvailable = $true; "  # wait for internet after wake-up
    f"Set-ScheduledTask -TaskName {TASK_NAME} -Settings $t.Settings | Out-Null"
)


def parse_time(text: str) -> str:
    """'8:00' -> '08:00'. Raises ValueError for anything that is not a 24-hour HH:MM."""
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", text.strip())
    if not match or int(match.group(1)) > 23 or int(match.group(2)) > 59:
        raise ValueError(f"'{text}' is not a time. Use 24-hour HH:MM, for example 08:00.")
    return f"{int(match.group(1)):02d}:{match.group(2)}"


def build_schtasks_args(time: str, python: str, project: str) -> list[str]:
    """The schtasks command. It starts the run inside the project folder so relative paths
    in config.yaml work. /F replaces an existing task of the same name."""
    log = "data\\state\\last-run.log"  # the run's output, to see what happened when no one watched
    command = f'cmd /c "cd /d "{project}" && "{python}" -m scout run > {log} 2>&1"'
    return ["schtasks", "/Create", "/TN", TASK_NAME, "/SC", "DAILY", "/ST", time,
            "/TR", command, "/F"]


def install(time: str) -> int:
    args = build_schtasks_args(parse_time(time), sys.executable, str(Path.cwd()))
    print("Creating the task:\n  " + " ".join(args))
    result = subprocess.run(args, capture_output=True, text=True, check=False)
    print((result.stdout or result.stderr).strip())
    if result.returncode == 0:
        # StartWhenAvailable: if the PC was off at the time, run once it is back on.
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", _SETTINGS_SCRIPT],
            capture_output=True, text=True, check=False)
    return result.returncode


def remove() -> int:
    result = subprocess.run(["schtasks", "/Delete", "/TN", TASK_NAME, "/F"],
                            capture_output=True, text=True, check=False)
    print((result.stdout or result.stderr).strip())
    return result.returncode
