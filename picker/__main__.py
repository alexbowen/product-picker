"""product-picker command line.

  serve                         the web app (npm start)
  batches                       list batches
  run <batch> [--stage S ...] [--force]   run stages (all by default); resumes where it stopped
  summary <batch>               dry-run summary: counts, price range, covers, matches, validation errors
  export <batch>                write out/<batch>-shopify.csv (genres included) and the checklist
  genre-test                    write out/genre-test-shopify.csv: ONE draft test product, genres set in the CSV
"""
import argparse
import json
import sys

from .util import load_env_files


def main(argv=None):
    load_env_files()
    from . import export, pipeline, server, store

    ap = argparse.ArgumentParser(prog="picker", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve")
    sub.add_parser("batches")
    sub.add_parser("genre-test")
    r = sub.add_parser("run")
    r.add_argument("batch")
    r.add_argument("--stage", action="append", choices=store.STAGES)
    r.add_argument("--force", action="store_true")
    for name in ("summary", "export"):
        sub.add_parser(name).add_argument("batch")
    a = ap.parse_args(argv)

    if a.cmd == "serve":
        return server.serve()
    if a.cmd == "genre-test":
        res = export.genre_test()
        print(f"Wrote {res['csv']}")
        print(f"  handle  {res['handle']}  (draft, not published)")
        print(f"  genres  {', '.join(res['genres'])}")
        print(f"  cell    {res['value']}")
        return
    if a.cmd == "batches":
        for b in store.list_batches():
            print(f"{b['id']:40} {b['count']:4} items  updated {b['updated']}")
        return
    if a.cmd == "run":
        def progress(stage, n, total, item):
            print(f"  {stage:8} {n}/{total}  {item['artist']} - {item['title']}")
        pipeline.run(a.batch, a.stage, None, a.force, progress)
        b = store.get(a.batch)
        errs = [(i["artist"], i["title"], s, st["error"]) for i in b["items"] for s, st in i["stages"].items() if st["status"] == "error"]
        print(f"\nDone. {len(errs)} error(s).")
        for e in errs[:30]:
            print(f"  {e[0]} - {e[1]}: {e[2]}: {e[3]}")
        return 1 if errs else 0
    if a.cmd == "summary":
        s = export.summary(store.get(a.batch))
        print_summary(s)
        return 0 if s["ok_to_export"] else 1
    if a.cmd == "export":
        res = export.export(a.batch)
        print_summary(res["summary"])
        print("\nWritten:")
        for p in res["written"]:
            print(f"  {p}")
        return


def print_summary(s):
    print(f"Products: {s['items']} (+{s['skipped']} skipped)")
    p = s["price"]
    if p["min"] is not None:
        print(f"Sell price: {p['min']:.2f} – {p['max']:.2f} (median {p['median']:.2f}); total sell {p['total_sell']:.2f}, cost {p['total_cost']:.2f}")
    print("By genre:  " + ", ".join(f"{k} {v}" for k, v in s["by_genre"].items()))
    print("By format: " + ", ".join(f"{k} {v}" for k, v in s["by_format"].items()))
    print("By origin: " + ", ".join(f"{k} {v}" for k, v in s["by_origin"].items()))
    for label, key in (("Missing covers", "missing_covers"), ("Covers not public", "not_public_covers"), ("Low-confidence matches", "low_match")):
        if s[key]:
            print(f"{label} ({len(s[key])}): " + "; ".join(s[key][:10]) + (" …" if len(s[key]) > 10 else ""))
    if s["errors"]:
        print(f"\nValidation errors ({len(s['errors'])} products):")
        for v in list(s["errors"].values())[:30]:
            print(f"  {v['name']}: {'; '.join(v['errors'])}")
    print("\nOK to export." if s["ok_to_export"] else "\nNot ready to export.")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyError, RuntimeError, ValueError, FileNotFoundError) as e:
        print(f"\n✖ {str(e).strip(chr(39))}", file=sys.stderr)
        sys.exit(1)
