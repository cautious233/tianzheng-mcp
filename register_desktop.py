"""Register the T20 desktop worker for the current user and Python environment."""
import sys
from pathlib import Path

import win32api
from win32com.client import Dispatch


def register():
    root = Path(__file__).resolve().parent
    user = win32api.GetUserNameEx(2)  # DOMAIN\\user
    service = Dispatch("Schedule.Service")
    service.Connect()
    definition = service.NewTask(0)
    definition.Principal.UserId = user
    definition.Principal.LogonType = 3  # Interactive token
    definition.Principal.RunLevel = 0
    definition.Settings.DisallowStartIfOnBatteries = False
    definition.Settings.StopIfGoingOnBatteries = False
    definition.Settings.MultipleInstances = 1  # Queue
    action = definition.Actions.Create(0)
    action.Path = sys.executable
    action.Arguments = f'"{root / "src" / "bridge.py"}" desktop "$(Arg0)"'
    action.WorkingDirectory = str(root)
    (root / "jobs").mkdir(exist_ok=True)
    name = "Tianzheng-MCP-T20V9-Desktop"
    # TASK_CREATE preserves existing registrations.
    service.GetFolder("\\").RegisterTaskDefinition(name, definition, 2, user, None, 3)
    print(f"Registered {name} for {user}")


if __name__ == "__main__":
    register()
