"""Generate a self-contained query inspector from a saved benchmark run."""

import argparse
import json
from pathlib import Path


def render_demo(run: dict) -> str:
    if run.get("schema_version") != 1:
        raise ValueError("Expected a NeuroRoute benchmark run with schema version 1")
    payload = json.dumps(run, ensure_ascii=False, separators=(",", ":"))
    return _PAGE.replace("__RUN_DATA__", payload.replace("<", "\\u003c"))


_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>NeuroRoute benchmark</title>
<style>
:root {
  color-scheme: light;
  font-family: Geist, "Segoe UI", sans-serif;
  color: #192823;
  background: #f1f4ef;
  --edge: #d7e0d8;
  --ink-muted: #475f54;
  --accent: #155f49;
  --mono: "IBM Plex Mono", Consolas, monospace;
}
* { box-sizing: border-box; }
body { margin: 0; }
header { background: #102e24; color: #fff; padding: 2rem max(1rem, calc((100% - 1180px) / 2)); }
h1, h2, h3, p { margin: 0; }
h1 { font-size: clamp(1.8rem, 4vw, 2.8rem); line-height: 1.15; letter-spacing: -.04em; }
header p { margin-top: .7rem; color: #dbebdf; }
main { max-width: 1212px; padding: 1.5rem 1rem 3rem; margin: auto; }
section + section { margin-top: 1.6rem; }
h2 { font-size: 1.25rem; margin-bottom: .65rem; }
h3 { font-size: 1.05rem; }
p { line-height: 1.5; }
.panel, .mode { background: #fff; border: 1px solid var(--edge); border-radius: 12px; }
.scroll { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; font-size: .84rem; }
th, td { padding: .65rem .7rem; text-align: left; border-bottom: 1px solid var(--edge); }
thead th { white-space: nowrap; background: #eaf2eb; }
tr:last-child td, tbody tr:last-child th { border-bottom: 0; }
tbody th { white-space: nowrap; }
.num { font-family: var(--mono); font-variant-numeric: tabular-nums; }
.muted { color: var(--ink-muted); font-size: .88rem; }
details { padding: .7rem .85rem; }
details[open] summary { margin-bottom: .5rem; }
summary { cursor: pointer; color: var(--accent); font-weight: 600; }
.picker { padding: .9rem; }
label { display: block; font-weight: 650; margin-bottom: .4rem; }
select { width: 100%; max-width: 42rem; padding: .55rem .7rem; font: inherit; color: inherit;
  border: 1px solid #879e90; border-radius: 7px; background: #fff; }
:focus-visible { outline: 3px solid #408b70; outline-offset: 2px; }
.question { padding: .75rem .9rem 0; font-weight: 600; }
.cards { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: .75rem; margin-top: .85rem; }
.mode { min-width: 0; overflow: hidden; }
.mode h3 { padding: .85rem .85rem 0; }
.facts { display: grid; gap: .34rem; padding: .55rem .85rem .8rem; }
.answer { white-space: pre-wrap; overflow-wrap: anywhere; padding: .7rem .85rem;
  background: #f0f6f0; border-block: 1px solid var(--edge); }
.mode .scroll { border-top: 1px solid var(--edge); }
.mode td, .mode th { padding: .48rem .58rem; font-size: .78rem; }
.problem { background: #fff3ed; color: #772d21; }
@media (max-width: 900px) { .cards { grid-template-columns: 1fr; } }
</style>
</head>
<body>
<header>
  <h1>NeuroRoute benchmark</h1>
  <p id="run-label"></p>
</header>
<main>
  <section aria-labelledby="comparison">
    <h2 id="comparison">Mode comparison</h2>
    <div class="panel">
      <div class="scroll" id="summary"></div>
      <details>
        <summary>Metrics and evidence policy</summary>
        <p class="muted">Accuracy counts matched answers over scored queries, including scored failures.
        Latency covers each full query through retrieval and model calls, with median and nearest-rank p95 shown.
        Tier counts show initial selections and successful returns. Escalation rate counts queries with a
        selected hop over all queries.</p>
        <p class="muted">Estimated cost includes every recorded call. If any call cost is unknown,
        the total is unknown and the subtotal shows costs that could be estimated.</p>
        <ul id="evidence-policy"></ul>
      </details>
    </div>
  </section>
  <section aria-labelledby="inspection">
    <h2 id="inspection">Inspect a query</h2>
    <div class="panel">
      <div class="picker">
        <label for="query">Evaluation query</label>
        <select id="query" aria-describedby="question"></select>
      </div>
      <p class="question" id="question"></p>
      <details><summary>Grading rule</summary><p id="rubric"></p></details>
    </div>
    <div class="cards" id="results"></div>
  </section>
</main>
<script type="application/json" id="run-data">__RUN_DATA__</script>
<script>
const run = JSON.parse(document.querySelector("#run-data").textContent);
const byId = (id) => document.getElementById(id);
const labels = {"always-A": "Always A", neuroroute: "NeuroRoute", "always-C": "Always C"};
const unknown = "Unknown";
const money = (value) => value == null ? unknown : "$" + value.toFixed(6);
const ms = (value) => value == null ? unknown : value.toFixed(3) + " ms";
const percent = (rate) => rate == null ? unknown : (100 * rate).toFixed(1) + "%";
const fraction = (count, total, rate) => count + "/" + total + " (" + percent(rate) + ")";
const tiers = (counts) => ["A", "B", "C"].map((tier) => tier + " " + counts[tier]).join(" · ");

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function makeTable(headings, rows) {
  const table = element("table");
  const head = table.createTHead().insertRow();
  for (const heading of headings) {
    const cell = element("th", heading);
    cell.scope = "col";
    head.append(cell);
  }
  const body = table.createTBody();
  for (const [name, ...values] of rows) {
    const row = body.insertRow();
    const title = element("th", name);
    title.scope = "row";
    row.append(title);
    for (const value of values) row.append(element("td", value, "num"));
  }
  return table;
}

byId("run-label").textContent = run.run_kind === "fixture"
  ? "Fixture run · scripted answers and token counts · " + run.queries.length + " curated queries"
  : "Provider run · " + run.queries.length + " curated queries";
byId("summary").append(makeTable(
  ["Mode", "Accuracy", "Failures", "Estimated cost", "Median / p95", "Initial tiers", "Returned tiers", "Escalation"],
  run.modes.map((mode) => {
    const result = run.summary[mode];
    const {correct, scored, rate} = result.accuracy;
    const escalation = result.escalation;
    const cost = result.estimated_cost_usd == null
      ? unknown + " · known " + money(result.known_cost_subtotal_usd)
      : money(result.estimated_cost_usd);
    return [labels[mode], fraction(correct, scored, rate), result.failures, cost,
      ms(result.wall_clock_ms.median) + " / " + ms(result.wall_clock_ms.p95),
      tiers(result.initial_tier_counts), tiers(result.returned_tier_counts),
      fraction(escalation.count, escalation.queries, escalation.rate)];
  }),
));
for (const mode of run.modes) {
  byId("evidence-policy").append(element("li", labels[mode] + " — " + run.evidence_policy[mode]));
}

const picker = byId("query");
const cases = new Map(run.queries.map((item) => [item.id, item]));
const sources = new Map(run.sources.map((source) => [source.id, source.text]));
for (const query of run.queries) {
  const option = element("option", query.id + " · " + query.question);
  option.value = query.id;
  picker.append(option);
}

function renderMode(item) {
  const mode = element("article", null, "mode");
  mode.append(element("h3", labels[item.mode]));
  const facts = element("div", null, "facts");
  const decision = item.trace?.decision;
  if (decision) {
    const hop = decision.escalated_to ? " → " + decision.escalated_to : "";
    facts.append(element("p", decision.initial_tier + hop + " · " + decision.reason));
    if (hop) facts.append(element("p", decision.escalation_reason, "muted"));
  }
  if (item.trace?.estimate) {
    const estimate = item.trace.estimate;
    facts.append(element("p", "Difficulty " + estimate.difficulty + "/10 · retrieval " +
      (estimate.needs_retrieval ? "yes" : "no") + " · multi-step " + (estimate.multi_step ? "yes" : "no"), "muted"));
  }
  if (item.trace?.confidence_outcome) {
    const confidence = item.trace.confidence;
    const outcome = item.trace.confidence_outcome.replaceAll("_", " ");
    const reason = confidence?.reason ? " · " + confidence.reason : "";
    facts.append(element("p", "Confidence " + (confidence?.score ?? "unavailable") + " · " + outcome + reason, "muted"));
  }
  const grade = item.correct == null ? "Unscored" : item.correct ? "Matched" : "Missed";
  facts.append(element("p", grade + " · " + ms(item.wall_clock_ms) + " wall-clock · " + money(item.estimated_cost_usd), "muted"));
  mode.append(facts);
  const error = item.error;
  const detail = error && [error.type, error.message, error.provider_message].filter(Boolean).join(" · ");
  mode.append(element("p", detail ?? item.answer, error ? "answer problem" : "answer"));
  if (item.retrieved_source_ids.length) {
    const evidence = element("details");
    evidence.append(element("summary", "Retrieved excerpts"));
    for (const id of item.retrieved_source_ids) evidence.append(element("p", id + " · " + sources.get(id), "muted"));
    mode.append(evidence);
  }
  const calls = item.trace?.calls ?? [];
  if (calls.length) {
    const box = element("div", null, "scroll");
    box.append(makeTable(["Call", "Model", "In / out", "Latency", "Cost"], calls.map((call) => [
      call.stage + (call.tier ? " " + call.tier : ""), call.model_id,
      (call.input_tokens ?? "?") + " / " + (call.output_tokens ?? "?"),
      ms(call.latency_ms), money(call.estimated_cost_usd),
    ])));
    mode.append(box);
  }
  return mode;
}

function renderQuery() {
  const query = cases.get(picker.value);
  byId("question").textContent = query.question;
  byId("rubric").textContent = query.accepted_answers.length
    ? "Accepted after normalization · " + query.accepted_answers.join(" / ") : "Unscored";
  byId("results").replaceChildren(
    ...run.results.filter((item) => item.query_id === query.id).map(renderMode),
  );
}
picker.addEventListener("change", renderQuery);
renderQuery();
</script>
</body>
</html>
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="Path to a saved benchmark JSON run")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    output = args.output or args.run.with_name(f"{args.run.stem.removesuffix('-run')}-demo.html")

    try:
        if output.resolve() == args.run.resolve():
            raise ValueError("The demo output path must differ from the saved run")
        run = json.loads(args.run.read_text(encoding="utf-8"))
        page = render_demo(run)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(page, encoding="utf-8")
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Open {output.resolve()} in a browser")


if __name__ == "__main__":
    main()
