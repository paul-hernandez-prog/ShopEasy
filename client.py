"""ShopEasy prototype CLI. Run from the repository root."""
import argparse
import os
import subprocess
import sys
from getpass import getpass
from pathlib import Path
from pprint import pprint

ROOT = Path(__file__).resolve().parent


def run_module(folder, script, *args):
    return subprocess.run(
        [sys.executable, str(ROOT / folder / script), *args],
        cwd=ROOT / folder,
    ).returncode


def mongo_client(args):
    parser = argparse.ArgumentParser(prog="client.py mongo")
    parser.add_argument("--email", help="Account email; password is requested interactively")
    sub = parser.add_subparsers(dest="action", required=True)

    def command(name, fields=()):
        p = sub.add_parser(name)
        for field, kind in fields:
            p.add_argument(field, type=kind)
        return p

    command("register", [("name", str), ("email", str)])
    command("login")
    command("profile")
    command("update-profile", [("name", str)])
    p = command("catalog")
    p.add_argument("--category")
    p.add_argument("--page", type=int, default=1)
    p.add_argument("--size", type=int, default=10)
    command("product", [("product_id", str)])
    command("create-product", [("name", str), ("category", str), ("price", float), ("stock", int), ("description", str)])
    command("price", [("product_id", str), ("price", float)])
    command("add", [("product_id", str), ("quantity", int)])
    command("cart")
    command("quantity", [("product_id", str), ("quantity", int)])
    command("remove", [("product_id", str)])
    command("checkout", [("address", str)])
    command("orders")
    command("order", [("order_id", str)])
    command("status", [("order_id", str), ("new_status", str)])
    command("history")
    command("sales")
    command("top-products")
    a = parser.parse_args(args)

    os.chdir(ROOT / "mongodb")
    sys.path[:0] = [str(ROOT / "mongodb"), str(ROOT / "cassandra")]
    from dotenv import load_dotenv
    load_dotenv(ROOT / "mongodb" / ".env")
    import users, products, carts, orders, aggregations
    from connection import db

    if a.action == "register":
        users.register_user(a.name, a.email, getpass("New password: "))
        return 0
    if a.action == "catalog" and not a.email:
        if a.page < 1 or a.size < 1:
            parser.error("page and size must be positive")
        pprint(products.list_products(a.page, a.size, a.category))
        return 0
    if a.action == "product" and not a.email:
        pprint(products.get_product(a.product_id))
        return 0
    # These two reports are local administrative demonstrations.
    if a.action == "sales":
        pprint(aggregations.sales_summary())
        return 0
    if a.action == "top-products":
        pprint(aggregations.top_products_by_category())
        return 0

    if not a.email:
        parser.error("provide --email before the command")
    # Authenticate using MongoDB and record activity through the existing Cassandra hooks.
    import hooks
    from activity import ActivityStore
    from cassandra_db import connect, KEYSPACE
    cluster, session = connect(KEYSPACE)
    try:
        store = ActivityStore(session)
        user = hooks.login_and_record(store, users.login, a.email, getpass("Password: "))
        if user is None:
            return 1
        if a.action == "login":
            print("LOGIN event recorded")
            return 0
        if a.action == "catalog":
            if a.page < 1 or a.size < 1:
                parser.error("page and size must be positive")
            pprint(hooks.search_and_record(store, lambda q: products.list_products(a.page, a.size, q or None), user, a.category or ""))
            return 0
        if a.action == "product":
            pprint(hooks.view_and_record(store, products.get_product, user, a.product_id))
            return 0
        if a.action == "create-product":
            result = products.create_product(user, a.name, a.category, a.price, a.stock, a.description)
            if not result:
                return 1
            pprint(result)
            # Refresh the derived indexes after successful catalog creation.
            if db.name == "shopeasy":
                orders.sync_dgraph()
                if run_module("chroma", "cli.py", "reindex", result["_id"]):
                    print("Product saved; ChromaDB sync failed. Retry reindex.")
            return 0
        actions = {
            "profile": lambda: users.get_profile(user),
            "update-profile": lambda: users.update_profile(user, a.name),
            "price": lambda: hooks.change_price_and_record(store, db, products.update_price, user, a.product_id, a.price),
            "add": lambda: carts.add_to_cart(user, a.product_id, a.quantity),
            "cart": lambda: carts.get_cart(user),
            "quantity": lambda: carts.update_quantity(user, a.product_id, a.quantity),
            "remove": lambda: carts.remove_from_cart(user, a.product_id),
            "checkout": lambda: orders.checkout(user, a.address),
            "orders": lambda: orders.get_orders(user),
            "order": lambda: orders.get_order_details(user, a.order_id),
            "status": lambda: hooks.change_status_and_record(store, db, orders.update_order_status, user, a.order_id, a.new_status),
            "history": lambda: aggregations.order_history(user),
        }
        result = actions[a.action]()
        pprint(result)
        return 1 if result is False or result is None else 0
    finally:
        cluster.shutdown()


def graph_client(args):
    parser = argparse.ArgumentParser(prog="client.py dgraph")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("purchases")
    p = sub.add_parser("recommend")
    p.add_argument("user_id")
    a = parser.parse_args(args)
    os.chdir(ROOT / "dgraph")
    sys.path.insert(0, str(ROOT / "dgraph"))
    from dotenv import load_dotenv
    load_dotenv(ROOT / "dgraph" / ".env")
    from recommendations import show_purchases, recommend_products
    pprint(show_purchases() if a.action == "purchases" else recommend_products(a.user_id))
    return 0


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print("ShopEasy - Database client\n"
              "  python client.py mongo --help\n"
              "  python client.py cassandra login|view|search|activity|status|price [args]\n"
              "  python client.py dgraph --help\n"
              "  python client.py chroma --help\n\n"
              "Examples:\n"
              "  python client.py mongo catalog --category Electronics\n"
              "  python client.py mongo --email buyer@example.com cart\n"
              "  python client.py cassandra activity\n"
              "  python client.py dgraph recommend user-1\n"
              '  python client.py chroma search "comfortable shoes for running"')
        return 0
    module, rest = args[0], args[1:]
    if module == "mongo":
        return mongo_client(rest)
    if module == "dgraph":
        return graph_client(rest)
    if module == "cassandra":
        return run_module("cassandra", "demo.py", *rest)
    if module == "chroma":
        return run_module("chroma", "cli.py", *rest)
    print(f"Unknown module: {module}. Run python client.py --help.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
