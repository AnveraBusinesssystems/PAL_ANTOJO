"""Weekly retail favorite ranking. No sales counts or credentials are written to Git."""
import argparse
import json
import os
import re
import unicodedata
from collections import defaultdict
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlencode

QUERY = "FROM sales SHOW net_items_sold GROUP BY product_title, sales_channel SINCE -90d UNTIL today ORDER BY net_items_sold DESC LIMIT 1000"
RETAIL = {"online store", "shop", "facebook & instagram"}
GROUPS = ("jicama", "beet", "banana", "taro", "colitakis")
def normalized(s):
    return " ".join(unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower().split())

def category(title):
    title = normalized(title)
    for group, aliases in (("jicama", ("jicama",)), ("beet", ("beet", "betabel")), ("banana", ("banana", "platano")), ("taro", ("taro",)), ("colitakis", ("colitaki", "cauliflower", "coliflor"))):
        if any(a in title for a in aliases):
            return group
    return None

def rank(rows, products):
    counts = defaultdict(int)
    for row in rows:
        if isinstance(row, list):
            title, channel, units = row
        else:
            title, channel, units = (row.get(k) for k in ("product_title", "sales_channel", "net_items_sold"))
        if normalized(channel) in RETAIL and category(title):
            counts[normalized(title)] += int(units or 0)
    if not any(n > 0 for n in counts.values()):
        raise ValueError("No positive eligible retail sales; preserving existing favorites")
    scores = {g:0 for g in GROUPS}
    for title, units in counts.items():
        scores[category(title)] += units
    grouped = defaultdict(list)
    for p in products:
        if p.get("status") != "ACTIVE" or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", p["handle"]):
            continue
        group = category(p["title"])
        if group:
            grouped[group].append(p)
    ordered = sorted(GROUPS, key=lambda g: (-scores[g], g))
    result = [[p["handle"] for p in sorted(grouped[g], key=lambda p:(-counts[normalized(p["title"])], p["handle"]))] for g in ordered if grouped[g]]
    if len(result) < 3:
        raise ValueError("Fewer than three eligible categories; preserving existing favorites")
    return result

def http(url, payload, headers):
    req = Request(url, data=payload, headers=headers, method="POST")
    with urlopen(req, timeout=60) as response:
        return json.load(response)

def fetch():
    shop = os.environ.get("SHOPIFY_SHOP_DOMAIN", "")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*\.myshopify\.com", shop):
        raise ValueError("Invalid SHOPIFY_SHOP_DOMAIN")
    token = os.environ.get("SHOPIFY_ADMIN_ACCESS_TOKEN")
    if not token:
        token = http(f"https://{shop}/admin/oauth/access_token", urlencode({"grant_type":"client_credentials","client_id":os.environ["SHOPIFY_CLIENT_ID"],"client_secret":os.environ["SHOPIFY_CLIENT_SECRET"]}).encode(), {"Content-Type":"application/x-www-form-urlencoded"})["access_token"]
    def graphql(query, variables):
        result = http(f"https://{shop}/admin/api/2026-10/graphql.json", json.dumps({"query":query,"variables":variables}).encode(), {"Content-Type":"application/json","X-Shopify-Access-Token":token})
        if result.get("errors"):
            raise RuntimeError("Shopify GraphQL request failed; check API permissions")
        return result["data"]
    report = graphql("query($q:String!){shopifyqlQuery(query:$q){parseErrors tableData{columns{name} rows}}}", {"q":QUERY})["shopifyqlQuery"]
    if report.get("parseErrors") or not report.get("tableData"):
        raise RuntimeError("ShopifyQL report failed; preserving existing favorites")
    table=report["tableData"]
    names=[c["name"] for c in table["columns"]]
    rows=[dict(zip(names,r)) if isinstance(r,list) else r for r in table["rows"]]
    if len(rows)>=1000:
        raise RuntimeError("Report row limit reached; refusing incomplete ranking")
    products=[]
    after=None
    while True:
        page=graphql("query($after:String){products(first:100,after:$after,query:\"status:active\"){nodes{title handle status} pageInfo{hasNextPage endCursor}}}", {"after":after})["products"]
        products.extend(page["nodes"])
        if not page["pageInfo"]["hasNextPage"]:
            break
        after=page["pageInfo"]["endCursor"]
    return rows,products

def update(path, groups):
    source=path.read_text()
    pattern=r"({% assign ranked_groups = ')[^']*(' \| split: '\|' %})"
    updated,n=re.subn(pattern,lambda m:m[1]+"|".join(",".join(g) for g in groups)+m[2],source)
    if n!=1:
        raise ValueError("Expected exactly one favorites marker")
    if updated!=source:
        path.write_text(updated)

def self_test():
    products=[{"title":t,"handle":h,"status":"ACTIVE"} for t,h in [("Jicama Lime","jicama-lime"),("Jicama Hot","jicama-hot"),("Beet Hot","beet-hot"),("Taro","taro"),("Colitakis","colitakis")]]
    rows=[["Jicama Lime","Online Store","5"],["Jicama Hot","Shop","4"],["Beet Hot","Online Store","8"],["Taro","Online Store","7"],["Colitakis","Draft Orders","100"]]
    assert rank(rows,products)[:3]==[["jicama-lime","jicama-hot"],["beet-hot"],["taro"]]
    try:
        rank([],products)
    except ValueError:
        pass
    else:
        raise AssertionError("Empty data must fail closed")
    print("Ranking tests passed")

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--self-test",action="store_true")
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    if args.self_test:
        self_test()
    else:
        if not args.output:
            parser.error("--output required")
        update(args.output,rank(*fetch()))
        print("Favorites ranking refreshed")
