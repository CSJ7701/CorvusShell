from typing import Callable, Any, Dict, Optional, Union
import subprocess
import shlex

class Action:
    """Wrapper holding action metadata and execution logic."""
    def __init__(self, name: str, callback: Callable, doc: str=""):
        self.name = name
        self.callback = callback
        self.doc = doc or callback.__doc__ or ""
    def execute(self, *args, **kwargs) -> Any:
        return self.callback(*args, **kwargs)

def action(name: Optional[str] = None):
    """
    Decorator to mark a method as a registered Action on a Feather or Wing.
    Usage:
        @action("reset_fields")
        def reset(self): ...
    """
    def decorator(func: Callable):
        func._is_action = True
        func._action_name = name or func.__name__
        return func
    return decorator

def run_shell_command(cmd: str) -> str:
    """Helper for executing shell commands from actions."""
    res = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    return res.stdout.strip()


