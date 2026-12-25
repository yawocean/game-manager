"""The Windows process-tree code runs on any OS through psutil, so it is tested everywhere."""
import subprocess, sys, time

import pytest

from gm import osproc

psutil = pytest.importorskip("psutil")

PARENT = "import subprocess,sys,time; subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']); time.sleep(60)"


def test_tree_covers_grandchildren_and_kill_leaves_none():
    p = subprocess.Popen([sys.executable, "-c", PARENT], **osproc.new_group())
    for _ in range(100):
        if len(osproc.tree_stats(p.pid)[0]) == 2:
            break
        time.sleep(0.05)
    pids = osproc.tree_stats(p.pid)[0]
    assert len(pids) == 2
    osproc.signal_tree(p.pid, "suspend")
    time.sleep(0.1)
    assert psutil.Process(p.pid).status() == psutil.STATUS_STOPPED
    osproc.signal_tree(p.pid, "resume")
    osproc.signal_tree(p.pid, "kill")
    p.wait()
    time.sleep(0.2)
    assert osproc.tree_stats(p.pid)[0] == []
    assert not any(psutil.pid_exists(i) and psutil.Process(i).status() != psutil.STATUS_ZOMBIE for i in pids)
