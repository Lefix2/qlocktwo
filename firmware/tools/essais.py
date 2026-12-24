"""Compile et lance les essais du coeur du programme sur cet ordinateur.

    uv run --no-project --with ziglang==0.17.1 python firmware/tools/essais.py
"""
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
CORE, BUILD = ROOT / "components" / "core", ROOT / "build" / "essais"
WARN = ["-Wall", "-Wextra", "-Wdouble-promotion", "-Werror"]


def main() -> int:
    BUILD.mkdir(parents=True, exist_ok=True)
    exe = BUILD / ("essais.exe" if sys.platform == "win32" else "essais")
    # g++ controle aussi les acces memoire ; a defaut, zig sert de compilateur
    cxx = ["g++", "-fsanitize=address,undefined"] if shutil.which("g++") else [sys.executable, "-m", "ziglang", "c++"]
    r = subprocess.run([*cxx, "-std=c++17", "-O1", "-g", *WARN, f"-I{CORE}", *map(str, sorted(CORE.glob("*.cpp"))), str(ROOT / "tests" / "core_test.cpp"), "-o", str(exe)])
    return r.returncode or subprocess.run([str(exe)]).returncode


if __name__ == "__main__":
    sys.exit(main())
