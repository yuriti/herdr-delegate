"""Install a per-user macOS timer for the current hc-delegate profile."""
import os
from pathlib import Path
import plistlib
import subprocess
import sys

home = Path.home()
profile = Path(os.getenv("HC_DELEGATE_HOME") or home/".config/herdr-delegate")
command = home/".local/bin/hc-delegate"
if not (profile/"codex-only").exists() or not command.is_file():
    sys.exit("Install hc-delegate --codex-only first.")
label = "local.herdr.delegate-cleanup"
plist = home/"Library/LaunchAgents"/(label + ".plist")
env = {"PATH": f"{home}/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
       "HOME": str(home), "HC_DELEGATE_HOME": str(profile)}
if os.getenv("CI_WATCH_HOME"):
    env["CI_WATCH_HOME"] = os.environ["CI_WATCH_HOME"]
job = dict(Label=label, ProgramArguments=[sys.executable, "-B", str(command), "cleanup", "--apply"],
           EnvironmentVariables=env, StartInterval=300, RunAtLoad=True, ProcessType="Background",
           WorkingDirectory=str(profile), StandardErrorPath=str(profile/"cleanup-errors.log"))
plist.parent.mkdir(parents=True, exist_ok=True)
with plist.open("xb") as f:
    plistlib.dump(job, f)
subprocess.run(["plutil", "-lint", str(plist)], check=True)
subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(plist)], check=True)
print(plist)
