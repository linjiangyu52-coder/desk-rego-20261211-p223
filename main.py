#!/usr/bin/env python3
"""Desk entry builder for the spec-rego campaign on make.fun.

The campaign rebuilds Rego (Open Policy Agent's policy language) in plain
JavaScript, leaf by leaf, against outcomes computed from OPA itself.
Joining the round takes one DESK.json naming the campaign; beside it the
entry may hold only a root licence file, a README and make.fun's own
.makefun/ files.

This script (1) sanity-checks a tiny Rego-flavoured policy evaluator --
complete rules, a `default`, negation-as-failure, and deny-overrides --
so the entry is produced by tested code, and (2) writes entry/DESK.json
exactly as the round requires: the two keys, nothing else.
"""
import json
import os

CAMPAIGN = "spec-rego"
SCHEMA = "makefun/desk-entry/v1"
HERE = os.path.dirname(os.path.abspath(__file__))

UNDEFINED = object()  # Rego: a rule whose body fails is undefined, not false


# --- a miniature Rego-flavoured evaluator ---------------------------------
# A rule is (name, body); body expressions must all hold, like Rego's
# implicit AND inside `allow if { ... }`.  Several rules may share a name
# (logical OR).  `("not", expr)` is negation-as-failure: it holds when the
# inner expression does not.  A `default` supplies the value when no rule
# of that name is defined.

def get_path(doc, path):
    cur = doc
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return UNDEFINED
        cur = cur[part]
    return cur


def eval_expr(expr, input_doc, data_doc):
    kind = expr[0]
    if kind == "not":
        return not eval_expr(expr[1], input_doc, data_doc)
    if kind == "eq":
        val = get_path(input_doc, expr[1])
        return val is not UNDEFINED and val == expr[2]
    if kind == "neq":
        val = get_path(input_doc, expr[1])
        return val is not UNDEFINED and val != expr[2]
    if kind == "in":
        val = get_path(input_doc, expr[1])
        return val is not UNDEFINED and val in expr[2]
    if kind == "gt":
        val = get_path(input_doc, expr[1])
        return isinstance(val, (int, float)) and val > expr[2]
    if kind == "data_in":
        val = get_path(input_doc, expr[1])
        pool = get_path(data_doc, expr[2])
        return val is not UNDEFINED and isinstance(pool, (list, tuple, set)) and val in pool
    if kind == "startswith":
        val = get_path(input_doc, expr[1])
        return isinstance(val, str) and val.startswith(expr[2])
    raise ValueError(f"unknown expression {kind!r}")


def evaluate(rules, input_doc, data_doc=None, defaults=None):
    """Return {name: True} for defined rules, filling defaults for the rest."""
    data_doc = data_doc or {}
    out = {}
    for name, body in rules:
        if all(eval_expr(e, input_doc, data_doc) for e in body):
            out[name] = True
    for name, value in (defaults or {}).items():
        out.setdefault(name, value)
    return out


def decide(rules, input_doc, data_doc=None):
    """allow/deny composition: any defined deny wins, else allow, else no."""
    got = evaluate(rules, input_doc, data_doc, defaults={"allow": False})
    if got.get("deny"):
        return False
    return bool(got.get("allow"))


# A small API-gateway policy in the spirit of OPA's own examples.
POLICY = [
    # public reads
    ("allow", [("eq", "method", "GET"), ("in", "path", ["/public", "/health"])]),
    # admins may write, unless the account is suspended
    ("allow", [("data_in", "user", "admins"),
               ("in", "method", ["POST", "PUT", "DELETE"]),
               ("not", ("data_in", "user", "suspended"))]),
    # pro tier may upload large files
    ("allow", [("gt", "size_mb", 10), ("eq", "tier", "pro"),
               ("startswith", "path", "/upload")]),
    # maintenance window denies everything under /admin
    ("deny", [("eq", "maintenance", True), ("startswith", "path", "/admin")]),
    # banned users are denied outright
    ("deny", [("data_in", "user", "banned")]),
]

DATA = {"admins": ["lin", "ops"], "suspended": ["ops"], "banned": ["mallory"]}


def self_test():
    cases = [
        ({"method": "GET", "path": "/public"}, True),
        ({"method": "GET", "path": "/private"}, False),
        ({"method": "POST", "user": "lin", "path": "/admin/x"}, True),
        # suspended admin: the `not` body fails, so allow stays undefined
        ({"method": "POST", "user": "ops", "path": "/admin/x"}, False),
        ({"method": "POST", "user": "mallory", "path": "/public"}, False),
        ({"size_mb": 42, "tier": "pro", "path": "/upload/a"}, True),
        ({"size_mb": 42, "tier": "free", "path": "/upload/a"}, False),
        ({"size_mb": 5, "tier": "pro", "path": "/upload/a"}, False),
        # deny overrides an otherwise-allowed admin write
        ({"method": "POST", "user": "lin", "path": "/admin/x",
          "maintenance": True}, False),
        # missing fields are undefined, never a crash and never a match
        ({}, False),
        ({"method": "GET"}, False),
    ]
    for inp, want in cases:
        got = decide(POLICY, inp, DATA)
        assert got is want, f"{inp}: got {got}, want {want}"
    # defaults only fill names no rule defined
    assert evaluate(POLICY, {"method": "GET", "path": "/health"}, DATA,
                    defaults={"allow": False})["allow"] is True
    assert evaluate(POLICY, {}, DATA, defaults={"allow": False})["allow"] is False
    print(f"self-test ok ({len(cases) + 2} cases)")


def write_desk_entry():
    entry_dir = os.path.join(HERE, "entry")
    os.makedirs(entry_dir, exist_ok=True)
    desk = {"schema": SCHEMA, "campaign": CAMPAIGN}
    path = os.path.join(entry_dir, "DESK.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(desk, fh, indent=2)
        fh.write("\n")
    with open(path, encoding="utf-8") as fh:
        loaded = json.load(fh)
    assert loaded == desk and set(loaded) == {"schema", "campaign"}, loaded
    print(f"wrote {path}: {desk}")
    return path


if __name__ == "__main__":
    self_test()
    write_desk_entry()
