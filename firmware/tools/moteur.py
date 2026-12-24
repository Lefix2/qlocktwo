"""Compile le coeur du programme en WebAssembly, pour la page du projet et l'application : app/moteur.wasm.

    uv run --no-project --with ziglang==0.17.1 python firmware/tools/moteur.py
"""
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
CORE, OUT = ROOT / "firmware" / "components" / "core", ROOT / "app" / "moteur.wasm"
SOURCES = [CORE / f"{n}.cpp" for n in ("cells", "effects", "panel", "renderer", "settings", "tables", "weather")] + [ROOT / "firmware" / "web" / "moteur.cpp"]
FLAGS = ["-target", "wasm32-wasi", "-mexec-model=reactor", "-std=c++17", "-Oz", "-flto", "-fno-exceptions", "-fno-rtti", "-DNDEBUG", "-s"]


def imports(wasm: bytes) -> int:
    """Nombre de fonctions que le module attend du navigateur (section 2) : aucune, il se suffit."""
    def leb(p):
        v = s = 0
        while True:
            b = wasm[p]; v |= (b & 127) << s; p += 1; s += 7
            if b < 128:
                return v, p
    p = 8
    while p < len(wasm):
        kind = wasm[p]
        size, p = leb(p + 1)
        if kind == 2:
            return leb(p)[0]
        p += size
    return 0


def main() -> int:
    r = subprocess.run([sys.executable, "-m", "ziglang", "c++", *FLAGS, f"-I{CORE}", *map(str, SOURCES), "-o", str(OUT)])
    if r.returncode:
        return r.returncode
    wasm = OUT.read_bytes()
    print(f"{OUT.relative_to(ROOT).as_posix()} : {len(wasm) / 1024:.0f} Ko, {imports(wasm)} import")
    return 1 if imports(wasm) else 0


if __name__ == "__main__":
    sys.exit(main())
