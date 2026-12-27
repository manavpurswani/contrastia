"""Command line: `contrastia serve`, `contrastia vault ...`, `contrastia refresh`, `contrastia purge`."""

from __future__ import annotations

import argparse
import getpass
import json
import sys

from .config import API_PORT, REPO_ROOT, load_settings


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="contrastia", description="Local market research terminal (paper only).")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="start the terminal on 127.0.0.1")
    s.add_argument("--port", type=int, default=API_PORT)
    s.add_argument("--sample", action="store_true", help="open the invented sample workspace")
    v = sub.add_parser("vault", help="manage API keys in the encrypted vault")
    v.add_argument("action", choices=["list", "import-env", "set", "delete"])
    v.add_argument("name", nargs="?")
    r = sub.add_parser("refresh", help="fetch the morning data (and one ticker)")
    r.add_argument("--ticker")
    g = sub.add_parser("purge", help="delete all stored data from one provider (when its terms require it)")
    g.add_argument("provider")
    g.add_argument("--yes", action="store_true")
    a = p.parse_args(argv)

    if a.cmd == "serve":
        from .api import serve

        ws = "sample" if a.sample else None
        print(f"Contrastia on http://127.0.0.1:{a.port}  (workspace: {ws or load_settings().workspace}; Ctrl+C stops it)")
        serve(a.port, ws)
        return 0

    settings = load_settings()
    from .vault import KNOWN_KEYS, Vault

    vault = Vault(settings.vault_path, settings.vault_key_file)
    if a.cmd == "vault":
        if a.action == "list":
            where = {"keyring": "the system keychain", "file": str(settings.vault_key_file), "passphrase": "your passphrase"}
            print(f"Vault key: {where.get(vault.backend, vault.backend)}")
            for d in vault.describe():
                print(f"{d['name']:<22} {'present' if d['present'] else 'missing'}")
        elif a.action == "import-env":
            names = vault.import_env(REPO_ROOT / ".env")
            print("Imported: " + (", ".join(names) if names else "nothing new") + ". Values are not shown.")
        elif a.action == "set":
            if a.name not in KNOWN_KEYS:
                print(f"Unknown key. Known: {', '.join(KNOWN_KEYS)}", file=sys.stderr)
                return 2
            vault.set(a.name, getpass.getpass(f"{a.name} (input hidden): "))
            print("Saved.")
        elif a.action == "delete":
            print("Deleted." if a.name and vault.delete(a.name) else "Not found.")
        return 0

    from .app import App

    app = App(settings)
    if a.cmd == "refresh":
        app.vault.import_env(REPO_ROOT / ".env")
        out = app.refresh("morning", a.ticker.upper() if a.ticker else None)
        for x in out.get("results", []):
            mark = "ok " if x["ok"] else "-- "
            print(mark + f"{x['provider']:<11} {x['subject']:<18} " + (f"{x.get('records', 0)} records" if x["ok"] else x.get("error", "")))
        return 0 if out.get("ok") else 1
    if a.cmd == "purge":
        if not a.yes:
            n = app.store.conn.execute("SELECT COUNT(*) FROM records WHERE provider=?", (a.provider,)).fetchone()[0]
            print(f"This deletes {n} records and every raw response from {a.provider}. Run again with --yes to do it.")
            return 1
        print(json.dumps(app.store.purge_provider(a.provider)))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
