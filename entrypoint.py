"""Prepare the mounted database directory before giving up root privileges."""
import os
import sys

if os.geteuid()==0:
    if sys.argv[1:] == ['python','server.py']:
        os.chown('/data',10001,10001)
    os.setgroups([])
    os.setgid(10001)
    os.setuid(10001)
os.execvp(sys.argv[1],sys.argv[1:])
