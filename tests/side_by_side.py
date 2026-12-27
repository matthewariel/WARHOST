#!/usr/bin/env python3
"""Runs the tests of one file in several processes at once. For files whose tests mostly wait.

    python3 tests/side_by_side.py 6 tests/start_code_test.py [WORD ...]   only tests with one of the words in their name

Every test of the file has to have its own folder and its own ports. What failed is printed whole, and the exit status is 1.
"""
import concurrent.futures
import importlib.util
import pathlib
import subprocess
import sys
import time
import unittest


def names(path):
    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    found = [unittest.defaultTestLoader.loadTestsFromModule(module)]
    while found:
        test = found.pop()
        if isinstance(test, unittest.TestSuite):
            found.extend(test)
        else:
            yield f"{type(test).__name__}.{test._testMethodName}"


def run(path, name):
    begin = time.monotonic()
    done = subprocess.run([sys.executable, path, name], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return name, done.returncode, done.stdout.decode(errors="replace"), time.monotonic() - begin


def main():
    many, path, words = int(sys.argv[1]), pathlib.Path(sys.argv[2]).resolve(), sys.argv[3:]
    wanted = sorted(name for name in names(path) if not words or any(word in name for word in words))
    if not wanted:
        print(f"no such test in {path.name}")
        return 1
    begin = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(many) as pool:
        results = list(pool.map(lambda name: run(path, name), wanted))
    for name, status, output, _ in results:
        if status:
            print(f"--- {name}\n{output}")
    failed = [name for name, status, *_ in results if status]
    slowest = max(results, key=lambda result: result[3])
    print(f"{path.name}: {len(results) - len(failed)} of {len(results)} passed in {time.monotonic() - begin:.0f} s, the slowest took {slowest[3]:.0f} s ({slowest[0]})")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
