"""Ligne de commande : ``uv run python -m qlockmech <commande>``.

  info     resume de l'empilement et des niveaux
  check    controles de coherence (jeux, alignements, interferences) + masse estimee
  export   DXF laser + STEP + STL (pieces imprimees) dans mech/exports/
  render   images PNG dans docs/renders/ et plans cotes dans docs/plans_cotes.pdf
  plans    les plans cotes seulement
  site     page de presentation dans site/dist/ (voir site/src/)
  all      check + export + render + site
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from .design import REPO_ROOT, Design

EXPORTS = REPO_ROOT / "mech" / "exports"
RENDERS = REPO_ROOT / "docs" / "renders"
PLANS = REPO_ROOT / "docs" / "plans_cotes.pdf"
SITE = REPO_ROOT / "site" / "dist"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="qlockmech", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["info", "check", "export", "render", "plans", "site", "all"])
    ap.add_argument("--kerf", type=float, default=0.0, help="largeur du trait laser a compenser dans les DXF (mm)")
    ap.add_argument("--no-interference", action="store_true", help="saute les controles d'interference (plus rapide)")
    ap.add_argument("--only", nargs="+", default=(), metavar="NN", help="render : debuts de noms des seules vues a refaire, sans les plans (ex. --only 05 13)")
    args = ap.parse_args(argv)

    D = Design()
    print(D.summary())
    if args.command == "info":
        return 0

    from . import checks, parts

    t0 = time.time()
    built = parts.build(D)
    print(f"\nmodele construit en {time.time() - t0:.1f} s ({len(built)} pieces)")
    status = 0

    if args.command in ("check", "all"):
        results = checks.run(D, None if args.no_interference else built)
        text, ok = checks.report(results)
        print("\n" + text)
        print("\n" + parts.mass_text(D, built))
        status = 0 if ok else 1

    if args.command in ("export", "all"):
        from . import export

        files = export.laser_files(D, EXPORTS / "laser", args.kerf)
        files += export.step_files(built, EXPORTS / "step")
        files += export.stl_files(D, built, EXPORTS / "stl")
        print("\nexports :")
        for f in files:
            print(f"  {f.relative_to(REPO_ROOT)}  ({f.stat().st_size / 1024:.0f} kio)")

    if args.command in ("render", "all"):
        from .render import Scene, standard_views

        t0 = time.time()
        files = standard_views(Scene(built), D, RENDERS, tuple(args.only))
        print(f"\nrendus ({time.time() - t0:.0f} s) :")
        for f in files:
            print(f"  {Path(f).relative_to(REPO_ROOT)}")

    if args.command in ("plans", "all") or (args.command == "render" and not args.only):
        from . import plans

        t0 = time.time()
        plans.export(D, built, PLANS)
        print(f"\nplans cotes ({time.time() - t0:.0f} s) :\n  {PLANS.relative_to(REPO_ROOT)}")

    if args.command in ("site", "all"):
        from . import site

        t0 = time.time()
        info = site.build(D, built, SITE)
        print(f"\nsite ({time.time() - t0:.0f} s) : {SITE.relative_to(REPO_ROOT)}, modele de {info['triangles']} triangles, {info['octets'] / 1024:.0f} kio")
    return status


if __name__ == "__main__":
    sys.exit(main())
