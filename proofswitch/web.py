from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from html import escape
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from .engine import CRITERIA, DEFAULT_K, DEFAULT_QUERY, MAX_CONTEXT, SUMMARY, Lab


STYLES = Path(__file__).with_name("workbench.css")


def tag(value: str) -> str:
    return f'<span class="status {escape(value)}">{escape(value)}</span>'


def groups(items, empty):
    if not items:
        return f'<p class="empty">{escape(empty)}</p>'
    rows = ("".join(f'<a class="source-id" href="#source-{escape(identifier)}">{escape(identifier)}</a>' for identifier in item)
            for item in items)
    return "<ul class='groups'>" + "".join(f"<li>{row}</li>" for row in rows) + "</ul>"


def render(lab: Lab, case, query, top_k, removed=(), flipped=()):
    report = lab.audit(case, query, top_k, removed, flipped)
    application = lab.cases[case]
    options = "".join(f'<option value="{escape(item.id)}" {"selected" if case == item.id else ""}>'
                      f'{escape(item.name)}</option>' for item in lab.cases.values())
    fields = [("case", case), ("q", query), ("k", top_k)]

    def scenario_url(source_id=None, state=None):
        keep_removed = set(report.removed) if source_id else set()
        keep_flipped = set(report.flipped) if source_id else set()
        if source_id:
            keep_removed.discard(source_id)
            keep_flipped.discard(source_id)
            if state == "removed":
                keep_removed.add(source_id)
            if state == "flipped":
                keep_flipped.add(source_id)
        params = fields + [("remove", item) for item in sorted(keep_removed)] + [
            ("flip", item) for item in sorted(keep_flipped)]
        return "/?" + escape(urlencode(params)) + ("#replay" if source_id else "")

    states = []
    for criterion in report.current.criteria:
        cited = criterion.for_ids + criterion.against_ids
        cites = "".join(f'<a class="source-id" href="#source-{escape(identifier)}">{escape(identifier)}</a>'
                        for identifier in cited)
        states.append(f'<li><span>{CRITERIA[criterion.key]}</span><div>{cites}{tag(criterion.status)}</div></li>')

    cards = []
    for hit, impact in zip(report.hits, report.impacts):
        source = hit.source
        state = "removed" if source.id in report.removed else "kept"
        if source.id in report.flipped:
            state = "flipped"
            source = source.flipped()
        label = CRITERIA.get(source.criterion, "Context only")
        stance = {True: "supports", False: "opposes", None: "no assertion"}[source.supports]
        actions = [("kept", "Use original"), ("removed", "Remove")]
        if impact.flipped is not None:
            actions.append(("flipped", "Replace"))
        controls = []
        for key, caption in actions:
            if key == state:
                controls.append(f'<span class="toggle active" aria-current="true">{caption}</span>')
            else:
                controls.append(f'<a class="toggle" href="{scenario_url(source.id, key)}">{caption}</a>')
        cards.append(f'''<article class="source {state}" id="source-{escape(source.id)}">
          <div class="source-head"><span class="source-id">{escape(source.id)}</span><span>{escape(label)} · {stance}</span>
          <span class="rank">BM25 {hit.score:.2f}</span></div>
          <h3>{escape(source.title)}</h3><p class="quote">{escape(source.text)}</p>
          <div class="controls" aria-label="Interventions for {escape(source.id)}">{''.join(controls)}</div>
          <p class="effects">Original context &nbsp; / &nbsp; Remove → {impact.without}
          {f' &nbsp; · &nbsp; Replace → {impact.flipped}' if impact.flipped else ''}</p>
        </article>''')
    source_list = "".join(cards) or '<p class="empty padded">No document matched this search.</p>'
    document_count = f"{len(report.hits)} {'document' if len(report.hits) == 1 else 'documents'}"
    proof_sets = groups(report.proofs, "The scenario has no admissible proof of eligibility or ineligibility.")
    cut_sets = groups(report.breaks, "Removing retrieved sources cannot change this verdict.")
    restorations = "".join(
        f'<li><a class="source-id" href="{scenario_url(item.source, "kept")}">{escape(item.source)}</a>'
        f' <span>Restore original → {tag(item.verdict)}</span></li>'
        for item in report.restorations
    )
    restoration_panel = (
        '<article class="panel small-panel"><div class="panel-title"><h3>Restore one edit</h3></div>'
        '<p>Restore one source while keeping the other edits.</p>'
        f'<ul class="groups">{restorations}</ul></article>'
        if restorations else ""
    )
    change = 'Verdict changed' if report.current.verdict != report.baseline.verdict else 'Same verdict'
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ProofSwitch | Evidence workbench</title><link rel="stylesheet" href="/workbench.css"></head>
<body><header class="topbar"><div class="wrap masthead"><a href="/" class="brand"><span class="mark" aria-hidden="true">⇄</span>ProofSwitch</a>
<span class="mast-note">Community tool-library review</span></div></header>
<main class="wrap"><div class="hero"><h1>What would change<br class="hero-break"> the verdict?</h1>
<p>Remove or replace a retrieved source and replay the decision. Find the smallest pieces of evidence the verdict depends on.</p></div>
<form class="retrieval" method="get" action="/">
<label>Application<select name="case">{options}</select></label>
<label>Search evidence<input name="q" value="{escape(query)}" maxlength="200" placeholder="Enter search terms"></label>
<label class="depth">Top K<input name="k" type="number" min="1" max="{MAX_CONTEXT}" value="{top_k}" required></label>
<button type="submit">Update retrieval <span aria-hidden="true">↗</span></button></form>
<div class="case-heading"><div><h2>{escape(application.name)}</h2><p>{escape(application.note)}</p></div>
<a href="{scenario_url()}" class="reset">Reset interventions</a></div>
<div class="workbench"><section class="decision-column" aria-label="Decision and proof sets">
<article class="panel verdict" id="replay"><div class="panel-title"><h3>Decision replay</h3><span>{change}</span></div>
<div class="comparison"><div><small>Original</small>{tag(report.baseline.verdict)}</div><span class="arrow" aria-hidden="true">→</span>
<div><small>Scenario</small>{tag(report.current.verdict)}</div></div>
<p>{SUMMARY[report.current.verdict]}</p><ul class="criteria">{''.join(states)}</ul></article>
<article class="panel small-panel"><div class="panel-title"><h3>Minimal proof sets</h3><span>{len(report.proofs)}</span></div>
<p>Each set can establish the scenario verdict on its own.</p>{proof_sets}</article>
<article class="panel small-panel"><div class="panel-title"><h3>Smallest removal sets</h3><span>{len(report.breaks)}</span></div>
<p>Remove every source in any listed set to change the scenario verdict.</p>{cut_sets}</article>
{restoration_panel}
</section><section class="panel documents" aria-label="Retrieved sources"><div class="panel-title document-heading">
<h3>Retrieved sources</h3><span>{document_count}</span></div>{source_list}</section></div>
<footer>ProofSwitch &nbsp; · &nbsp; Fictional case files and rubric &nbsp; · &nbsp; Runs locally</footer>
</main></body></html>'''


def run(lab: Lab, port: int):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            if url.path == "/workbench.css":
                self.reply(HTTPStatus.OK, "text/css", STYLES.read_text(encoding="utf-8"))
                return
            if url.path != "/":
                self.reply(HTTPStatus.NOT_FOUND, "text/plain", "Page not found.")
                return
            try:
                params = parse_qs(url.query, keep_blank_values=True, max_num_fields=30)
                case = params.get("case", [next(iter(lab.cases))])[0]
                query = params.get("q", [DEFAULT_QUERY])[0]
                top_k = int(params.get("k", [str(DEFAULT_K)])[0])
                if len(query) > 200:
                    raise ValueError("Search must be at most 200 characters")
                self.reply(HTTPStatus.OK, "text/html",
                           render(lab, case, query, top_k, params.get("remove", ()), params.get("flip", ())))
            except ValueError as error:
                self.reply(HTTPStatus.BAD_REQUEST, "text/html", '<!doctype html><html lang="en"><title>Invalid scenario</title>'
                           f'<main><h1>Invalid scenario</h1><p>{escape(str(error))}</p><a href="/">Return to the workbench</a></main>')

        def reply(self, status, mime, content):
            body = content.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", f"{mime}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        print(f"ProofSwitch is running at http://127.0.0.1:{port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
