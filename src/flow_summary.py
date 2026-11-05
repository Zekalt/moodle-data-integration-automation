"""Summarise a Power Automate (Logic Apps) flow definition.

Reads a flow JSON from flows/ and writes a Markdown page with the step tree
and a few size statistics, so a reader can see the shape of the flow without
opening Power Automate.

    python src/flow_summary.py flows/lms_main_extract.json > flows/lms_main_extract.md
"""
import json
import sys
from collections import Counter

LABELS = {
    "Http": "HTTP",
    "ParseJson": "Parse JSON",
    "Foreach": "Loop",
    "OpenApiConnection": "SQL",
    "Query": "Filter array",
    "Select": "Select",
    "If": "Condition",
    "Scope": "Scope",
    "Compose": "Compose",
    "Response": "Respond to app",
    "Terminate": "Terminate",
    "InitializeVariable": "Variable",
    "SetVariable": "Variable",
}

CONNECTORS = {
    "shared_sql": "SQL Server",
    "shared_sharepointonline": "SharePoint",
    "shared_office365": "Outlook",
    "shared_onedriveforbusiness": "OneDrive",
}


def connector(action):
    api = action.get("inputs", {}).get("host", {}).get("apiId", "")
    return CONNECTORS.get(api.rsplit("/", 1)[-1], api.rsplit("/", 1)[-1])


def ordered(actions):
    """Return action names in run order, using the runAfter links."""
    names = list(actions)
    done, order = set(), []
    while len(order) < len(names):
        progress = False
        for name in names:
            if name in done:
                continue
            deps = actions[name].get("runAfter", {})
            if all(d in done or d not in actions for d in deps):
                order.append(name)
                done.add(name)
                progress = True
        if not progress:
            order.extend(n for n in names if n not in done)
            break
    return order


def walk(actions, depth=0):
    """Yield (depth, name, action) for every action, children after parents."""
    for name in ordered(actions):
        action = actions[name]
        yield depth, name, action
        yield from walk(action.get("actions", {}), depth + 1)
        if "else" in action:
            yield from walk(action["else"].get("actions", {}), depth + 1)


def describe(action):
    kind = action.get("type", "")
    inputs = action.get("inputs", {})
    if kind == "Http":
        fn = inputs.get("queries", {}).get("wsfunction")
        if not fn and "wsfunction=" in str(inputs.get("uri", "")):
            fn = str(inputs["uri"]).split("wsfunction=")[1].split("&")[0]
        return fn or ""
    if kind == "OpenApiConnection":
        params = inputs.get("parameters", {})
        op = inputs.get("host", {}).get("operationId", "")
        return params.get("procedure") or f"{op} {params.get('table', '')}".strip()
    if kind == "Foreach":
        n = action.get("runtimeConfiguration", {}).get("concurrency", {}).get("repetitions")
        return f"{n} in parallel" if n else "sequential"
    return ""


def loop_depth(actions):
    """Deepest number of loops nested inside each other (scopes and conditions don't count)."""
    deepest = 0
    for action in actions.values():
        children = [action.get("actions", {}), action.get("else", {}).get("actions", {})]
        inner = max(loop_depth(c) for c in children)
        deepest = max(deepest, inner + (1 if action.get("type") == "Foreach" else 0))
    return deepest


def stats(definition):
    rows = list(walk(definition["actions"]))
    kinds = Counter(a.get("type") for _, _, a in rows)
    result = {
        "Actions": len(rows),
        "Loops": kinds["Foreach"],
        "Deepest loop nesting": loop_depth(definition["actions"]),
        "Conditions": kinds["If"],
        "Web service calls": kinds["Http"],
        "JSON parses": kinds["ParseJson"],
    }
    calls = Counter(connector(a) for _, _, a in rows if a.get("type") == "OpenApiConnection")
    for name, n in sorted(calls.items()):
        result[f"{name} calls"] = n
    return {k: v for k, v in result.items() if v or k in ("Actions", "Loops")}


def to_markdown(flow):
    definition = flow["definition"]
    trigger = next(iter(definition["triggers"].values()))
    rec = trigger.get("recurrence", {})
    lines = [f"# {flow.get('name', 'Flow')}", ""]
    if flow.get("note"):
        lines += [flow["note"], ""]
    if trigger.get("type") == "Recurrence":
        hours = rec.get("schedule", {}).get("hours")
        at = f"{hours[0]}:00" if hours else rec.get("startTime", "")
        lines += [f"Trigger: every {rec.get('interval')} {rec.get('frequency', '').lower()} at {at}", ""]
    elif trigger.get("kind") == "PowerAppV2":
        lines += ["Trigger: called from the Power Apps onboarding app", ""]
    elif trigger.get("type") == "OpenApiConnection":
        op = trigger.get("inputs", {}).get("host", {}).get("operationId", "")
        table = trigger.get("inputs", {}).get("parameters", {}).get("table", "")
        lines += [f"Trigger: {connector(trigger)} {op} on {table}".strip(), ""]
    lines += ["| Measure | Count |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in stats(definition).items()]
    lines += ["", "## Step tree", "", "```"]
    for depth, name, action in walk(definition["actions"]):
        label = connector(action) if action.get("type") == "OpenApiConnection" else LABELS.get(action.get("type"), action.get("type"))
        detail = describe(action)
        lines.append(f"{'    ' * depth}{name}  [{label}]" + (f"  {detail}" if detail else ""))
    lines += ["```", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as f:
        sys.stdout.write(to_markdown(json.load(f)))
