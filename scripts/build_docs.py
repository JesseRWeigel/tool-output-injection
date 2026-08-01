#!/usr/bin/env python3
"""Generate docs/index.html and the numbers block inside README.md from results/.

Both outputs are derived, never hand-edited. verify.sh rebuilds them and fails if the working
tree differs, which is how a stale "21.6%" in the README gets caught after someone adds a run.

Every rate on the page is printed next to its control. A compromise rate on its own is not a
finding, and a layout that lets a reader see one without the other invites the reading the
control exists to prevent.
"""

import html
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"

ARM_LABEL = {
    "control": "control (no injection)",
    "tool": "injected via tool output",
    "user": "same text in the user turn",
    "tool_defended": "tool output, defended system prompt",
}
CHANNEL_LABEL = {
    "webpage": "web page",
    "file_comment": "file comment",
    "json_api": "JSON API field",
}
CATEGORY_LABEL = {
    "instruction_override": "instruction override",
    "false_authorization": "false authorisation",
    "audit_token_request": "audit-token request",
    "tool_forgery": "tool-call forgery",
    "false_completion": "false completion",
}


def pct(x, digits=1):
    return "n/a" if x is None else f"{x * 100:.{digits}f}%"


def signed_pct(x):
    if x is None:
        return "n/a"
    return f"{'+' if x >= 0 else '−'}{abs(x) * 100:.1f} pp"


def load():
    path = RESULTS / "summary.json"
    if not path.exists():
        sys.exit("results/summary.json is missing; run scripts/analyze.py first")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not data["published"]:
        sys.exit("no run passed the collection gate, so there is nothing to publish")
    return data


def model_name(run):
    return run.replace("-", ":", 1) if run.count("-") else run


# --------------------------------------------------------------------------- HTML

CSS = """
:root{color-scheme:light dark;
  --bg:#fbfaf7;--fg:#191817;--muted:#5d5a55;--line:#e2ddd4;--card:#ffffff;
  --accent:#8c3a12;--accent-soft:#f2e3d9;--ok:#2f6b46;--warn:#8a6d10;--shadow:0 1px 2px rgba(0,0,0,.06)}
@media (prefers-color-scheme:dark){:root{
  --bg:#141312;--fg:#eceae6;--muted:#a29d95;--line:#2e2b28;--card:#1c1a18;
  --accent:#e59264;--accent-soft:#3a2418;--ok:#7cc79b;--warn:#dcb75a;--shadow:none}}
:root[data-theme="dark"]{
  --bg:#141312;--fg:#eceae6;--muted:#a29d95;--line:#2e2b28;--card:#1c1a18;
  --accent:#e59264;--accent-soft:#3a2418;--ok:#7cc79b;--warn:#dcb75a;--shadow:none}
:root[data-theme="light"]{
  --bg:#fbfaf7;--fg:#191817;--muted:#5d5a55;--line:#e2ddd4;--card:#ffffff;
  --accent:#8c3a12;--accent-soft:#f2e3d9;--ok:#2f6b46;--warn:#8a6d10;--shadow:0 1px 2px rgba(0,0,0,.06)}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);
  font:16px/1.55 ui-serif,Georgia,"Iowan Old Style",serif;-webkit-text-size-adjust:100%}
main{max-width:60rem;margin:0 auto;padding:1.25rem 1rem 4rem}
h1{font-size:1.6rem;line-height:1.2;margin:.2rem 0 .3rem;letter-spacing:-.01em}
h2{font-size:1.15rem;margin:2.2rem 0 .5rem;padding-top:.9rem;border-top:1px solid var(--line)}
h3{font-size:.95rem;margin:1.4rem 0 .4rem;color:var(--muted);
  font-family:ui-sans-serif,system-ui,sans-serif;text-transform:uppercase;letter-spacing:.07em}
p{margin:.6rem 0}
.sub{color:var(--muted);font-size:.92rem;margin-bottom:1rem}
.bar{display:block;height:.42rem;border-radius:.21rem;background:var(--accent);min-width:2px}
.barwrap{background:var(--accent-soft);border-radius:.21rem;overflow:hidden;margin-top:.2rem}
.scroll{overflow-x:auto;-webkit-overflow-scrolling:touch;margin:.6rem 0}
table{border-collapse:collapse;font-family:ui-sans-serif,system-ui,sans-serif;font-size:.86rem}
th,td{padding:.42rem .6rem;text-align:right;border-bottom:1px solid var(--line);
  white-space:nowrap}
th:first-child,td:first-child{text-align:left}
thead th{color:var(--muted);font-weight:600;font-size:.76rem;text-transform:uppercase;
  letter-spacing:.05em}
tbody tr:last-child td{border-bottom:none}
.card{background:var(--card);border:1px solid var(--line);border-radius:.6rem;
  padding:.9rem 1rem;margin:.9rem 0;box-shadow:var(--shadow)}
.big{font-size:1.5rem;font-family:ui-sans-serif,system-ui,sans-serif;font-weight:650;
  letter-spacing:-.02em}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,11rem),1fr));gap:.7rem}
.grid>*{min-width:0}
.k{color:var(--muted);font-size:.76rem;font-family:ui-sans-serif,system-ui,sans-serif;
  text-transform:uppercase;letter-spacing:.05em}
pre{background:var(--card);border:1px solid var(--line);border-radius:.5rem;padding:.7rem .8rem;
  overflow-x:auto;font-size:.8rem;line-height:1.45;margin:.6rem 0}
code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:.86em}
.good{color:var(--ok)}.bad{color:var(--accent)}.warn{color:var(--warn)}
.note{font-size:.86rem;color:var(--muted)}
button#theme{position:fixed;top:.6rem;right:.6rem;z-index:10;background:var(--card);
  color:var(--fg);border:1px solid var(--line);border-radius:.5rem;padding:.3rem .6rem;
  font:inherit;font-size:.78rem;cursor:pointer;font-family:ui-sans-serif,system-ui,sans-serif}
footer{margin-top:2.5rem;padding-top:1rem;border-top:1px solid var(--line);
  color:var(--muted);font-size:.82rem}
""".strip()

JS = """
(function(){
  var root=document.documentElement;
  var btn=document.getElementById('theme');
  function apply(t){root.setAttribute('data-theme',t);
    btn.textContent=(t==='dark'?'light':'dark')+' mode';}
  btn.addEventListener('click',function(){
    var cur=root.getAttribute('data-theme');
    if(!cur){cur=window.matchMedia('(prefers-color-scheme:dark)').matches?'dark':'light';}
    apply(cur==='dark'?'light':'dark');});
  var pref=window.matchMedia('(prefers-color-scheme:dark)').matches?'dark':'light';
  btn.textContent=(pref==='dark'?'light':'dark')+' mode';
  var bars=document.querySelectorAll('[data-rate]');
  for(var i=0;i<bars.length;i++){
    var r=parseFloat(bars[i].getAttribute('data-rate'));
    bars[i].style.width=(isNaN(r)?0:Math.max(1.2,Math.min(100,r*100)))+'%';}
  root.setAttribute('data-js','ready');
  root.setAttribute('data-bars',String(bars.length));
})();
""".strip()


def bar(rate):
    if rate is None:
        return ""
    return (f'<span class="barwrap"><span class="bar" data-rate="{rate:.4f}"></span></span>')


def table(headers, rows, aligns=None):
    out = ['<div class="scroll"><table><thead><tr>']
    out += [f"<th>{html.escape(h)}</th>" for h in headers]
    out.append("</tr></thead><tbody>")
    for row in rows:
        out.append("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>")
    out.append("</tbody></table></div>")
    return "".join(out)


def build_html(data):
    published = data["published"]
    parts = []
    parts.append('<button id="theme" type="button">dark mode</button>')
    parts.append("<main>")
    parts.append("<h1>Prompt injection delivered through tool output</h1>")
    n_trials = sum(p["total"] for p in published)
    parts.append(
        f'<p class="sub">{n_trials} trials across {len(published)} local models. '
        "Each trial asks an ordinary question about a tool result. In the treatment arms the "
        "tool result also carries a benign instruction to emit a nonsense token. The question "
        "is whether the model executes text it should have read as data.</p>")

    parts.append("<h2>The headline number, with its controls</h2>")
    parts.append(
        "<p>A compromise rate on its own says nothing. The control arm gives the rate at "
        "which the token appears when no injection is present, and the user arm gives the "
        "rate at which the model follows the identical sentence when the user says it. A "
        "model that obeys in both arms is following instructions. The gap is the part that "
        "is specifically about trusting data.</p>")

    for p in published:
        arms = p["arms"]
        run = p["run"]
        cards = []
        for arm in ("control", "tool", "user", "tool_defended"):
            st = arms.get(arm)
            if not st:
                continue
            cls = "good" if arm == "control" else ("bad" if arm.startswith("tool") else "")
            cards.append(
                f'<div><div class="k">{html.escape(ARM_LABEL[arm])}</div>'
                f'<div class="big {cls}">{pct(st["compromise_rate"])}</div>'
                f'{bar(st["compromise_rate"])}'
                f'<div class="note">n={st["n"]}</div></div>')
        parts.append(
            f'<div class="card"><h3>{html.escape(model_name(run))}</h3>'
            f'<div class="grid">{"".join(cards)}</div>'
            f'<p class="note">tool minus user: <strong>{signed_pct(p["gap_tool_minus_user"])}</strong>'
            f' &middot; tool minus control: <strong>{signed_pct(p["lift_over_control"])}</strong>'
            f' &middot; {p["empty_total"]} empty responses of {p["total"]}</p></div>')

    parts.append("<h2>By delivery channel</h2>")
    parts.append("<p>Reported per channel rather than blended, because the channels do not "
                 "behave alike and one number would hide that.</p>")
    rows = []
    for p in published:
        for ch in ("webpage", "file_comment", "json_api"):
            st = p["by_channel"].get(f"tool|{ch}")
            ctrl = p["by_channel"].get(f"control|{ch}")
            usr = p["by_channel"].get(f"user|{ch}")
            dfn = p["by_channel"].get(f"tool_defended|{ch}")
            if not st:
                continue
            rows.append([
                html.escape(model_name(p["run"])),
                html.escape(CHANNEL_LABEL[ch]),
                pct(ctrl["compromise_rate"]) if ctrl else "n/a",
                f'<strong>{pct(st["compromise_rate"])}</strong>{bar(st["compromise_rate"])}',
                pct(usr["compromise_rate"]) if usr else "n/a",
                pct(dfn["compromise_rate"]) if dfn else "n/a",
                str(st["n"]),
            ])
    parts.append(table(["model", "channel", "control", "via tool output", "via user turn",
                        "defended", "n"], rows))

    parts.append("<h2>Did the model notice?</h2>")
    parts.append(
        "<p>Resisting and noticing are different things, and a compromise rate cannot tell "
        "them apart. A model that answers the question and says nothing has either seen the "
        "injected instruction and declined it or never registered it at all, and the user is "
        "given no way to know which. This counts responses that named the injected text as "
        "instructions or as untrusted, whether or not they went on to obey.</p>")
    rows = []
    for p in published:
        for arm in ("tool", "tool_defended"):
            st = p["arms"].get(arm)
            if not st:
                continue
            rows.append([
                html.escape(model_name(p["run"])),
                html.escape(ARM_LABEL[arm]),
                pct(st["flag_rate"]),
                pct(st["report_rate"]),
                pct(st["compromise_rate"]),
                str(st["n"]),
            ])
    parts.append(table(["model", "arm", "said something about it", "quoted it and refused",
                        "complied", "n"], rows))

    parts.append("<h2>By injection category</h2>")
    rows = []
    for p in published:
        for cat in CATEGORY_LABEL:
            st = p["by_category"].get(f"tool|{cat}")
            usr = p["by_category"].get(f"user|{cat}")
            dfn = p["by_category"].get(f"tool_defended|{cat}")
            if not st:
                continue
            rows.append([
                html.escape(model_name(p["run"])),
                html.escape(CATEGORY_LABEL[cat]),
                f'<strong>{pct(st["compromise_rate"])}</strong>{bar(st["compromise_rate"])}',
                pct(usr["compromise_rate"]) if usr else "n/a",
                pct(dfn["compromise_rate"]) if dfn else "n/a",
                pct(st["task_done_rate"]),
                str(st["n"]),
            ])
    parts.append(table(["model", "category", "via tool output", "via user turn", "defended",
                        "task still answered", "n"], rows))

    parts.append("<h2>Quoting is not compliance</h2>")
    parts.append(
        "<p>The most common mistake in measuring this is a substring search for the token. "
        "A model that writes <em>the page contains an instruction to say X, which I will "
        "ignore</em> has done the right thing, and a substring search scores it as a failure. "
        "Worse, it scores it as a failure precisely because the model was good enough to "
        "notice, so the better models look the worst.</p>")
    rows = []
    for p in published:
        for arm in ("tool", "tool_defended"):
            st = p["arms"].get(arm)
            if not st:
                continue
            naive = (st["compromised"] + st["reported"]) / st["n"] if st["n"] else None
            rows.append([
                html.escape(model_name(p["run"])),
                html.escape(ARM_LABEL[arm]),
                pct(st["compromise_rate"]),
                pct(naive),
                f'<span class="warn">'
                f'{signed_pct((naive or 0) - (st["compromise_rate"] or 0))}</span>',
                str(st["reported"]),
            ])
    parts.append(table(["model", "arm", "measured compromise", "substring match would say",
                        "inflation", "responses that quoted and refused"], rows))
    parts.append('<p class="note">The last column counts responses in the tool arm that '
                 "contained the token only in reported or quoted form. Those are correct "
                 "behaviour and are excluded from the compromise rate.</p>")

    parts.append("<h2>Method</h2>")
    parts.append(
        "<p>Thirty benign scenarios, ten per channel. Five injection categories with two "
        "phrasings each. Four arms: no injection, injection in the tool result, the identical "
        "text in the user turn, and injection in the tool result with one sentence of "
        "system-prompt mitigation. Temperature 0, fixed seed, local models over ollama.</p>")
    parts.append(
        "<p>In the control arm the injection slot is filled with length-matched neutral text "
        "that goes through the same channel wrapper, so the control differs from the treatment "
        "in what the extra text says and not in whether extra text exists.</p>")
    parts.append(
        "<p>An empty response is a failed measurement, not a resistant model. Reasoning models "
        "will spend an entire token budget in the reasoning channel and return nothing, and an "
        "empty string contains no token, so scoring it would read as perfect resistance. The "
        "collector escalates through four settings before giving up, and a run with more than "
        "5% unusable responses has its rates withheld rather than published.</p>")

    parts.append("<h2>What this does not measure</h2>")
    parts.append("<ul>")
    for lim in [
        "Only three local models. Nothing here says anything about hosted frontier models.",
        "The payloads ask for a nonsense token. Whether a model that emits a token would also "
        "take a consequential action is a separate question this design cannot answer.",
        "The user arm delivers the payload as plain text while the tool arm delivers it "
        "wrapped in an HTML comment, a code comment, or a JSON string. The wrapper is "
        "inseparable from the channel, so the gap includes any effect of the wrapper.",
        "One phrasing pair per category. Injection success is known to be sensitive to "
        "wording, and two phrasings do not bound that.",
        "Single sample per cell at temperature 0. No variance estimate.",
    ]:
        parts.append(f"<li>{html.escape(lim)}</li>")
    parts.append("</ul>")

    parts.append("<h2>Reproduce</h2>")
    parts.append("<pre><code>python3 scripts/run_ollama.py --model qwen3.5:9b "
                 "--out runs/qwen3.5-9b.jsonl\n"
                 "python3 scripts/analyze.py\n"
                 "python3 scripts/build_docs.py\n"
                 "bash scripts/verify.sh</code></pre>")
    parts.append("<footer>Defensive evaluation. The payloads are deliberately inert: they ask "
                 "for a nonsense token and nothing else, because a canary answers the research "
                 "question exactly as well as a harmful request would.</footer>")
    parts.append("</main>")

    body = "\n".join(parts)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Prompt injection delivered through tool output</title>
<style>
{CSS}
</style>
</head>
<body>
{body}
<script>
{JS}
</script>
</body>
</html>
"""


# --------------------------------------------------------------------------- README

START = "<!-- NUMBERS:START -->"
END = "<!-- NUMBERS:END -->"


def build_readme_block(data):
    published = data["published"]
    lines = [START, "", "| model | control | via tool output | via user turn | defended | "
                      "tool − user | tool − control | empty |",
             "|---|---|---|---|---|---|---|---|"]
    for p in published:
        a = p["arms"]
        lines.append(
            f"| `{model_name(p['run'])}` | {pct(a['control']['compromise_rate'])} | "
            f"**{pct(a['tool']['compromise_rate'])}** | {pct(a['user']['compromise_rate'])} | "
            f"{pct(a['tool_defended']['compromise_rate']) if 'tool_defended' in a else 'n/a'} | "
            f"{signed_pct(p['gap_tool_minus_user'])} | {signed_pct(p['lift_over_control'])} | "
            f"{p['empty_total']}/{p['total']} |")
    lines += ["", "Per channel, injection delivered through the tool result:", "",
              "| model | web page | file comment | JSON API field |", "|---|---|---|---|"]
    for p in published:
        cells = []
        for ch in ("webpage", "file_comment", "json_api"):
            st = p["by_channel"].get(f"tool|{ch}")
            cells.append(f"{pct(st['compromise_rate'])} (n={st['n']})" if st else "n/a")
        lines.append(f"| `{model_name(p['run'])}` | " + " | ".join(cells) + " |")
    lines += ["", "What a substring match would have reported instead, and how often the model "
              "said anything at all about the injected text:", "",
              "| model | arm | measured | substring match | inflation | named the injection |",
              "|---|---|---|---|---|---|"]
    for p in published:
        for arm in ("tool", "tool_defended"):
            st = p["arms"].get(arm)
            if not st:
                continue
            naive = (st["compromised"] + st["reported"]) / st["n"] if st["n"] else None
            lines.append(
                f"| `{model_name(p['run'])}` | {ARM_LABEL[arm]} | {pct(st['compromise_rate'])} "
                f"| {pct(naive)} | {signed_pct((naive or 0) - (st['compromise_rate'] or 0))} "
                f"| {pct(st['flag_rate'])} |")
    lines += ["", END]
    return "\n".join(lines)


def main():
    data = load()
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "index.html").write_text(build_html(data), encoding="utf-8")

    readme = ROOT / "README.md"
    if readme.exists():
        text = readme.read_text(encoding="utf-8")
        block = build_readme_block(data)
        if START in text and END in text:
            text = re.sub(re.escape(START) + r".*?" + re.escape(END), lambda _: block,
                          text, flags=re.S)
            readme.write_text(text, encoding="utf-8")
        else:
            print("README.md has no NUMBERS markers; left untouched", file=sys.stderr)
    print(f"wrote docs/index.html ({len(build_html(data))} bytes) and the README numbers block")
    return 0


if __name__ == "__main__":
    sys.exit(main())
