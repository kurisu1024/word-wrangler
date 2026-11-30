"""Run a command with a time limit. Usage: within.py <seconds> <command> [args].

Exits with the command's status. Past the limit, it kills the command and
everything that the command started, and exits 124.
"""
import os
import signal
import subprocess
import sys

child = subprocess.Popen(sys.argv[2:], start_new_session=True)
try:
    sys.exit(child.wait(timeout=float(sys.argv[1])))
except subprocess.TimeoutExpired:
    os.killpg(child.pid, signal.SIGKILL)
    sys.exit(124)
