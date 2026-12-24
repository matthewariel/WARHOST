#!/usr/bin/env python3
"""Runs several commands at the same time and prints what each of them said, one after the other. Exit code 1 when one failed.

    python3 scripts/run_together.py 'python3 tests/one.py' 'sh tests/two.sh'

scripts/check_repo.sh starts its long tests this way. A shell's own & would make them deaf to Ctrl+C, and they look at signals.
"""
import subprocess
import sys
import tempfile


def main(commands):
    running = []
    for command in commands:
        said = tempfile.TemporaryFile()
        running.append((command, said, subprocess.Popen(["sh", "-c", f"exec {command}"], stdout=said, stderr=subprocess.STDOUT)))
    failed = []
    for command, said, process in running:
        if process.wait():
            failed.append(command)
        said.seek(0)
        sys.stdout.buffer.write(said.read())
        print(f"{'FAILED' if process.returncode else 'ok'} {command}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
