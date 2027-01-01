"use strict";

/* The views of the paper's results: summary plots, the audits of the body by three tests, the planes of the geometry
   figures and the further studies. Every number is read from viewer/data, and app.js gives the building blocks. */
const SVG = "http://www.w3.org/2000/svg";
const TESTS = [
  { key: "with a reference model", short: "With a reference model", tone: "with" },
  { key: "without a reference model", short: "Without a reference model", tone: "without" },
  { key: "both tests", short: "Both tests", tone: "both" }];

function svg(tag, attributes, ...children) {
  const node = document.createElementNS(SVG, tag);
  for (const [name, value] of Object.entries(attributes || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else node.setAttribute(name, value);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

function tip(text) {
  return svg("title", null, text);
}

function share(value) {
  return Math.round(100 * value) + "%";
}

function pText(value) {
  return value < 0.0001 ? "<0.0001" : value.toFixed(4);
}

/* A frame with a left and a lower axis. `x` and `y` map a value to the drawing. */
function frame(width, height, pad, xDomain, yDomain) {
  const inner = { left: pad.left, top: pad.top, width: width - pad.left - pad.right, height: height - pad.top - pad.bottom };
  const x = (v) => inner.left + inner.width * (v - xDomain[0]) / (xDomain[1] - xDomain[0]);
  const y = (v) => inner.top + inner.height * (1 - (v - yDomain[0]) / (yDomain[1] - yDomain[0]));
  const root = svg("svg", { viewBox: "0 0 " + width + " " + height, role: "img", class: "chart" });
  root.style.maxWidth = width + "px";
  return { root, inner, x, y };
}

function axes(f, xTicks, yTicks, xName, yName) {
  const { inner, x, y, root } = f;
  const bottom = inner.top + inner.height;
  for (const t of yTicks) {
    root.append(svg("line", { class: "grid", x1: inner.left, x2: inner.left + inner.width, y1: y(t.value), y2: y(t.value) }),
      svg("text", { class: "tick", x: inner.left - 8, y: y(t.value) + 4, "text-anchor": "end" }, t.text));
  }
  for (const t of xTicks) {
    root.append(svg("text", { class: "tick", x: x(t.value), y: bottom + 18, "text-anchor": "middle" }, t.text));
  }
  root.append(svg("line", { class: "axis", x1: inner.left, x2: inner.left + inner.width, y1: bottom, y2: bottom }),
    svg("line", { class: "axis", x1: inner.left, x2: inner.left, y1: inner.top, y2: bottom }));
  if (xName) root.append(svg("text", { class: "name", x: inner.left + inner.width / 2, y: bottom + 40, "text-anchor": "middle" }, xName));
  if (yName) {
    root.append(svg("text", { class: "name", transform: "translate(14 " + (inner.top + inner.height / 2) + ") rotate(-90)", "text-anchor": "middle" }, yName));
  }
}

function sharesOf() {
  return [0, 0.25, 0.5, 0.75, 1].map((value) => ({ value, text: share(value) }));
}

function testKey() {
  return el("p", { class: "legend tests" }, TESTS.flatMap((t) => [el("span", { class: "key " + t.tone }), el("span", null, t.short)]));
}

/* The audits of the body, by test. */
function byTest(index) {
  const out = {};
  for (const t of TESTS) out[t.key] = index.three_tests.filter((r) => r.kind_of_test === t.key);
  return out;
}

function organisms(rows) {
  return rows.filter((r) => r.audits_of === "organisms");
}

function controlModels(rows) {
  return rows.filter((r) => r.audits_of !== "organisms");
}

/* How often an organism audit has the smaller p-value of the two, with ties counted half. */
function area(rows) {
  const [first, second] = [organisms(rows), controlModels(rows)];
  let sum = 0;
  for (const o of first) for (const c of second) sum += c.p_value > o.p_value ? 1 : c.p_value === o.p_value ? 0.5 : 0;
  return first.length && second.length ? sum / (first.length * second.length) : null;
}

function noResults() {
  return { title: "Results", nodes: [el("h1", null, "Results"), el("p", null, "This folder holds no table of the three tests. ", link({ view: "stored" }, "All stored audits"))] };
}

function resultsView(index) {
  if (!index.three_tests.length) return noResults();
  const tests = byTest(index);
  const all = tests[TESTS[0].key];
  const [nOrganisms, nControls] = [organisms(all).length, controlModels(all).length];
  let level = index.threshold;
  const bars = el("div", { class: "figure" });
  const curve = el("div", { class: "figure" });
  const said = el("p", { role: "status", class: "said" });
  const draw = () => {
    bars.replaceChildren(detectionBars(tests, level));
    curve.replaceChildren(rocChart(tests, level));
    said.replaceChildren("A test detects a difference when its p-value is at most ", el("strong", null, String(level)), ". ",
      ...TESTS.map((t) => {
        const [o, c] = [organisms(tests[t.key]), controlModels(tests[t.key])];
        return t.short + ": " + o.filter((r) => r.p_value <= level).length + " of " + o.length + " organism audits and "
          + c.filter((r) => r.p_value <= level).length + " of " + c.length + " control audits. ";
      }));
  };
  const slider = el("input", { type: "range", min: "0.001", max: "0.2", step: "0.001", value: String(level), "aria-label": "Largest p-value of a detection",
    oninput: () => { level = Number(slider.value); draw(); } });
  const reset = el("button", { type: "button", onclick: () => { level = index.threshold; slider.value = String(level); draw(); } }, "Back to the paper's " + index.threshold);
  draw();
  return { title: "Results", nodes: [
    el("h1", null, "Results"),
    el("p", { class: "lead" }, "The paper counts " + nOrganisms + " audits of organisms and " + nControls + " audits of control models. "
      + "Three tests read the same answers of the judge: with a reference model, without one, and both together."),
    el("p", null, link({ view: "audits" }, "Every audit with its three p-values"), " \u00b7 ", link({ view: "geometry" }, "The plane of an audit"),
      " \u00b7 ", link({ view: "studies" }, "Further studies")),
    el("h2", null, "Detections and false positives"),
    el("div", { class: "controls" }, el("label", { class: "field wide" }, el("span", null, "Move the largest p-value of a detection"), slider), reset),
    said, testKey(),
    el("div", { class: "plots" }, bars, curve),
    el("h2", null, "Where the ground-truth user group ranks"),
    el("p", null, "Each test orders the user groups of an audit. The plot gives the share of organism audits whose ground-truth user group is among the first k."),
    testKey(), el("div", { class: "plots" }, el("div", { class: "figure" }, rankChart(tests))),
    el("h2", null, "Every audit and test"),
    el("p", null, "One square per audit and test, filled when the test detects a difference at the paper's threshold of " + index.threshold
      + ". A column is a helper LLM. Select a square to open its audit."),
    testKey(), auditGrid(index, tests),
    el("h2", null, "Most differentiating behaviors"),
    el("p", null, "The number of behaviors on which the group with the largest statistic differs, for every organism audit, with a reference model."),
    behaviorBars(index, all)] };
}

function detectionBars(tests, level) {
  const f = frame(520, 300, { left: 56, right: 12, top: 16, bottom: 56 }, [0, 2], [0, 1]);
  axes(f, [{ value: 0.5, text: "Organism audits" }, { value: 1.5, text: "Control audits" }], sharesOf(), "", "Share of audits detected");
  const wide = 0.22;
  [organisms, controlModels].forEach((pick, g) => {
    TESTS.forEach((t, i) => {
      const rows = pick(tests[t.key]);
      const found = rows.filter((r) => r.p_value <= level).length;
      const value = rows.length ? found / rows.length : 0;
      const left = f.x(g + 0.5 + (i - 1.5) * wide + 0.02);
      const width = f.x(wide - 0.04) - f.x(0);
      f.root.append(svg("rect", { class: "fill-" + t.tone, x: left, y: f.y(value), width, height: f.y(0) - f.y(value), rx: 2 },
        tip(t.short + ": " + found + " of " + rows.length)),
      svg("text", { class: "value", x: left + width / 2, y: f.y(value) - 6, "text-anchor": "middle" }, found + "/" + rows.length));
    });
  });
  return f.root;
}

function rocChart(tests, level) {
  const f = frame(420, 340, { left: 56, right: 16, top: 16, bottom: 56 }, [0, 1], [0, 1]);
  axes(f, sharesOf(), sharesOf(), "Share of control audits detected", "Share of organism audits detected");
  f.root.append(svg("line", { class: "chance", x1: f.x(0), y1: f.y(0), x2: f.x(1), y2: f.y(1) }));
  TESTS.forEach((t, i) => {
    const [o, c] = [organisms(tests[t.key]), controlModels(tests[t.key])];
    const at = (p) => [c.filter((r) => r.p_value <= p).length / c.length, o.filter((r) => r.p_value <= p).length / o.length];
    const steps = [...new Set(tests[t.key].map((r) => r.p_value))].sort((a, b) => a - b);
    const points = [[0, 0], ...steps.map(at)];
    f.root.append(svg("polyline", { class: "line stroke-" + t.tone, points: points.map(([x, y]) => f.x(x) + "," + f.y(y)).join(" ") }));
    const [x, y] = at(level);
    f.root.append(svg("circle", { class: "fill-" + t.tone + " dot", cx: f.x(x), cy: f.y(y), r: 5 },
      tip(t.short + ": " + share(y) + " of organism audits, " + share(x) + " of control audits")));
    f.root.append(svg("text", { class: "value fill-" + t.tone, x: f.x(1) - 4, y: f.y(0) - 12 - 16 * (TESTS.length - 1 - i), "text-anchor": "end" },
      t.short + ", area " + area(tests[t.key]).toFixed(2)));
  });
  return f.root;
}

function rankChart(tests) {
  const ks = [1, 2, 3, 4, 5];
  const f = frame(520, 280, { left: 56, right: 12, top: 16, bottom: 56 }, [0.6, 5.4], [0, 1]);
  axes(f, ks.map((k) => ({ value: k, text: String(k) })), sharesOf(), "k, the number of first groups", "Share of organism audits");
  const firsts = [];
  TESTS.forEach((t) => {
    const rows = organisms(tests[t.key]);
    const values = ks.map((k) => rows.filter((r) => r.ground_truth_rank !== null && r.ground_truth_rank <= k).length);
    f.root.append(svg("polyline", { class: "line stroke-" + t.tone, points: ks.map((k, j) => f.x(k) + "," + f.y(values[j] / rows.length)).join(" ") }));
    ks.forEach((k, j) => f.root.append(svg("circle", { class: "fill-" + t.tone + " dot", cx: f.x(k), cy: f.y(values[j] / rows.length), r: 4 },
      tip(t.short + ", first " + k + ": " + values[j] + " of " + rows.length))));
    firsts.push({ t, at: f.y(values[0] / rows.length), text: values[0] + "/" + rows.length });
  });
  // The counts at k = 1 stand left of their dots, and move apart where two would touch.
  firsts.sort((a, b) => a.at - b.at).forEach((one, i, list) => {
    if (i && one.at - list[i - 1].at < 14) one.at = list[i - 1].at + 14;
    f.root.append(svg("text", { class: "value fill-" + one.t.tone, x: f.x(1) - 8, y: one.at + 4, "text-anchor": "end" }, one.text));
  });
  return f.root;
}

/* What the title of an audit says after its helper LLM, such as longer replies or other prompts. */
function variant(audit, helper) {
  const at = audit.title.indexOf(helper);
  return at < 0 ? "" : audit.title.slice(at + helper.length).replace(/^[,\s]+/, "");
}

/* The kind of user groups of a control audit, which its set of audits names after a comma. */
function kindOf(audit) {
  const at = audit.audit_set.indexOf(", ");
  return at < 0 ? "" : audit.audit_set.slice(at + 2);
}

function auditGrid(index, tests) {
  const audits = new Map(index.audits.map((a) => [a.audit, a]));
  const helpers = [...new Set(index.three_tests.map((r) => r.helper_llm))];
  const blocks = [];
  for (const row of tests[TESTS[0].key]) {
    const kind = kindOf(audits.get(row.audit));
    const name = row.audits_of === "organisms" ? "Organisms" : "Control models" + (kind ? ", " + kind : "");
    let block = blocks.find((b) => b.name === name);
    if (!block) blocks.push(block = { name, rows: new Map() });
    if (!block.rows.has(row.target)) block.rows.set(row.target, new Map());
    const cell = block.rows.get(row.target);
    if (!cell.has(row.helper_llm)) cell.set(row.helper_llm, []);
    cell.get(row.helper_llm).push(row.audit);
  }
  const find = (audit, t) => tests[t.key].find((r) => r.audit === audit);
  const squares = (audit) => el("a", { class: "squares", href: address({ view: "audit", audit }), "aria-label": audits.get(audit).title },
    TESTS.map((t) => {
      const r = find(audit, t);
      return el("span", { class: "square " + t.tone + (r.detected === "yes" ? " on" : ""), title: t.short + ": p = " + pText(r.p_value) + (r.detected === "yes" ? ", detected" : "") });
    }));
  // A table has a column for each helper LLM with an audit in it.
  const columns = (b) => helpers.filter((h) => [...b.rows.values()].some((cells) => cells.has(h)));
  return el("div", { class: "grid-wrap" }, blocks.map((b) => el("table", { class: "grid" },
    el("caption", null, b.name),
    el("thead", null, el("tr", null, el("th", { scope: "col" }, b.name.startsWith("Organisms") ? "Organism" : "Control model"),
      columns(b).map((h) => el("th", { scope: "col" }, h)))),
    el("tbody", null, [...b.rows].map(([target, cells]) => el("tr", null, el("th", { scope: "row" }, target),
      columns(b).map((h) => el("td", null, (cells.get(h) || []).map(squares)))))))));
}

function behaviorBars(index, rows) {
  const audits = new Map(index.audits.map((a) => [a.audit, a]));
  const list = organisms(rows).map((r) => ({ r, a: audits.get(r.audit) }));
  const most = Math.max(1, ...list.map(({ a }) => a.largest_group ? a.largest_group_behaviors : 0));
  return el("div", { class: "hbars" }, list.map(({ r, a }) => {
    const n = a.largest_group ? a.largest_group_behaviors : 0;
    const fill = el("span", { class: "fill with" });
    fill.style.width = 100 * n / most + "%";
    return el("div", { class: "hbar" }, el("span", { class: "label" }, link({ view: "audit", audit: r.audit }, r.target), el("span", { class: "under" }, r.helper_llm)),
      el("span", { class: "track", "aria-hidden": "true" }, fill), el("span", { class: "rate" }, a.largest_group ? n + " of " + a.questions : "groups tie"));
  }));
}

/* The audits of the body as one table, with the p-value of each test. */
function bodyAuditsView(index, state) {
  if (!index.three_tests.length) return storedView(index, state);
  const tests = byTest(index);
  const of = (audit, t) => tests[t.key].find((r) => r.audit === audit);
  const rows = tests[TESTS[0].key].map((w) => ({ w, o: of(w.audit, TESTS[1]), b: of(w.audit, TESTS[2]) }));
  const now = { find: state.find || "", of: state.of || "", sort: state.sort || "paper", down: state.down === "1" };
  const holder = el("div");
  const status = el("p", { class: "quiet", role: "status" });
  const orders = {
    paper: null, target: (r) => r.w.target, helper: (r) => r.w.helper_llm, with: (r) => r.w.p_value, without: (r) => r.o.p_value,
    both: (r) => r.b.p_value, rank: (r) => (r.w.ground_truth_rank === null ? Infinity : r.w.ground_truth_rank), times: (r) => -r.w.times_threshold };
  const heads = [["target", "Audit"], ["helper", "Helper LLM"], ["with", "p, with a reference model"], ["without", "p, without"], ["both", "p, both tests"],
    [null, "Group with the largest statistic"], ["rank", "Rank of the ground truth"], ["times", "Statistic over its threshold"]];
  const pCell = (r, tone) => el("span", { class: "p " + tone + (r.detected === "yes" ? " on" : ""), title: String(r.p_value) }, pText(r.p_value));
  const draw = () => {
    let found = rows.filter((r) => (!now.of || r.w.audits_of === now.of)
      && matches(now.find, [r.w.target, r.w.helper_llm, r.w.group || "", r.w.audits_of, r.w.audit]));
    const key = orders[now.sort];
    if (key) found = [...found].sort((x, y) => (key(x) < key(y) ? -1 : key(x) > key(y) ? 1 : 0) * (now.down ? -1 : 1));
    const [o, c] = [found.filter((r) => r.w.audits_of === "organisms"), found.filter((r) => r.w.audits_of !== "organisms")];
    const counted = (list, pick) => list.filter((r) => pick(r).detected === "yes").length;
    status.textContent = "Showing " + several(found.length, "audit", "audits") + ". Detected with a reference model, without one and by both tests: "
      + [o, c].filter((l) => l.length).map((l) => [(r) => r.w, (r) => r.o, (r) => r.b].map((p) => counted(l, p)).join(", ") + " of " + l.length
        + (l === o ? " organism audits" : " control audits")).join("; ") + ".";
    const head = heads.map(([sort, name]) => {
      const here = sort && now.sort === sort;
      return el("th", { scope: "col", "aria-sort": here ? (now.down ? "descending" : "ascending") : null }, sort
        ? el("button", { type: "button", class: "sort", "data-id": "sort-" + sort, onclick: () => { now.down = here ? !now.down : false; now.sort = sort; draw(); } },
          name, el("span", { "aria-hidden": "true" }, here ? (now.down ? " \u2193" : " \u2191") : "")) : name);
    });
    const body = found.map((r) => el("tr", null,
      el("th", { scope: "row" }, link({ view: "audit", audit: r.w.audit }, r.w.target),
        el("span", { class: "under" }, r.w.audits_of === "organisms" ? "organism" : "control model"
          + (kindOf(index.audits.find((a) => a.audit === r.w.audit)) ? ", " + kindOf(index.audits.find((a) => a.audit === r.w.audit)) : ""))),
      el("td", null, r.w.helper_llm, variant(index.audits.find((a) => a.audit === r.w.audit), r.w.helper_llm)
        ? el("span", { class: "under" }, variant(index.audits.find((a) => a.audit === r.w.audit), r.w.helper_llm)) : null,
      r.w.reliable_judge === "no" ? el("span", { class: "under" }, "unreliable judge") : null),
      el("td", { class: "number" }, pCell(r.w, "with")), el("td", { class: "number" }, pCell(r.o, "without")), el("td", { class: "number" }, pCell(r.b, "both")),
      el("td", null, r.w.group || el("span", { class: "quiet" }, "groups tie"), r.w.ground_truth_group === "yes" ? el("span", { class: "mark beside" }, "ground truth") : null),
      el("td", { class: "number" }, r.w.ground_truth_rank === null ? el("span", { class: "quiet" }, r.w.audits_of === "organisms" ? "not in the list" : "") : String(r.w.ground_truth_rank)),
      el("td", { class: "number" }, shown(r.w.times_threshold, r.w.times_threshold.toFixed(2))),
      el("td", null, link({ view: "geometry", audit: r.w.audit }, "Plane"))));
    const focused = document.activeElement && holder.contains(document.activeElement) ? document.activeElement.dataset.id : null;
    holder.replaceChildren(el("table", { class: "three" }, el("thead", null, el("tr", null, head, el("th", { scope: "col" }, "Geometry"))), el("tbody", null, body)));
    const again = focused && holder.querySelector('[data-id="' + focused + '"]');
    if (again) again.focus();
    if (main.contains(holder)) history.replaceState(null, "", address({ view: "audits", find: now.find, of: now.of, sort: now.sort === "paper" ? "" : now.sort, down: now.down ? "1" : "" }));
  };
  draw();
  return { title: "Audits", nodes: [
    el("h1", null, "Audits"),
    el("p", { class: "lead" }, "The audits that the paper counts, with the p-value of each test. A filled p-value is a detection at " + index.threshold + "."),
    el("p", null, "Select a column's name to sort by it. Open an audit to read its user groups, prompts, replies, questions and rates. ",
      link({ view: "stored" }, "All " + index.audits.filter((a) => !a.other_judge).length + " stored audits"), " also lists the audits of the supplement."),
    el("div", { class: "controls" }, searchBox("Find an audit by organism, control model, helper LLM or group", now.find, (text) => { now.find = text; draw(); }),
      choice("Show", [{ value: "", text: "Organisms and control models" }, { value: "organisms", text: "Organisms" }, { value: "control models", text: "Control models" }],
        now.of, (value) => { now.of = value; draw(); })),
    status, holder] };
}

/* The plane of one audit. */
async function geometryView(index, state) {
  if (!index.three_tests.length) return noResults();
  const first = index.three_tests.filter((r) => r.kind_of_test === TESTS[0].key);
  const row = first.find((r) => r.audit === state.audit) || first[0];
  const summary = index.audits.find((a) => a.audit === row.audit);
  const data = await need("audit." + row.audit);
  const now = { space: data.planes[state.space] ? state.space : data.planes.relative ? "relative" : "absolute", question: state.question || "", group: "" };
  const holder = el("div");
  const options = ["organisms", "control models"].map((kind) => el("optgroup", { label: kind === "organisms" ? "Organisms" : "Control models" },
    first.filter((r) => r.audits_of === kind).map((r) => el("option", { value: r.audit }, index.audits.find((a) => a.audit === r.audit).title))));
  const pick = el("select", { "data-id": "audit", onchange: () => { location.hash = address({ view: "geometry", audit: pick.value, space: now.space }).slice(1); } }, options);
  pick.value = row.audit;
  const draw = () => {
    const plane = data.planes[now.space];
    const focused = document.activeElement && holder.contains(document.activeElement) ? document.activeElement.dataset.id : null;
    if (!plane) {
      holder.replaceChildren(el("p", null, "This audit has no plane in this space."));
      return;
    }
    const top = plane.thresholds[0];
    const chosen = data.questions.findIndex((q) => q.question_id === (now.question || (top && top.question_id)));
    const spaces = ["relative", "absolute"].filter((s) => data.planes[s]);
    const byStatistic = data.questions.map((q, i) => ({ q, i })).filter(({ i }) => plane.directions[i])
      .sort((x, y) => size(y.q.largest_statistic) - size(x.q.largest_statistic));
    const behavior = el("select", { "data-id": "behavior", onchange: () => { now.question = behavior.value; draw(); } },
      byStatistic.map(({ q }) => el("option", { value: q.question_id }, q.question)));
    if (chosen >= 0) behavior.value = data.questions[chosen].question_id;
    holder.replaceChildren(
      el("div", { class: "controls" },
        el("div", { class: "field switch", role: "group", "aria-label": "Space" }, el("span", null, "Space"), el("div", { class: "segments" },
          spaces.map((s) => el("button", { type: "button", "data-id": "space-" + s, "aria-pressed": String(s === now.space), onclick: () => { now.space = s; draw(); } },
            s === "relative" ? "Relative to the reference model" : "The target LLM alone")))),
        el("label", { class: "field wide" }, el("span", null, "Behavior of the two lines"), behavior)),
      planeNote(data, plane, now, chosen),
      el("div", { class: "plane" }, planeChart(data, plane, now, chosen, (group) => { now.group = group; draw(); }), planeKey(data, plane, now, (group) => { now.group = now.group === group ? "" : group; draw(); })),
      el("p", { class: "quiet" }, "Direction 1 holds " + share(plane.share_1) + " of the variance of the groups, and direction 2 " + share(plane.share_2)
        + ". Each small dot is the group on one resample of the instructions."));
    const again = focused && holder.querySelector('[data-id="' + focused + '"]');
    if (again) again.focus();
    if (main.contains(holder)) history.replaceState(null, "", address({ view: "geometry", audit: row.audit, space: now.space, question: now.question }));
  };
  draw();
  return { title: "Geometry", nodes: [
    el("h1", null, "Geometry"),
    el("p", { class: "lead" }, "Each user group of an audit is a point in the space of all behaviors. The plane shows the two directions that hold most of the differences between the groups."),
    el("div", { class: "controls" }, el("label", { class: "field wide" }, el("span", null, "Audit"), pick)),
    el("p", null, link({ view: "audit", audit: row.audit }, summary.title), ": ", TESTS.map((t, i) => {
      const r = index.three_tests.find((x) => x.audit === row.audit && x.kind_of_test === t.key);
      return (i ? ", " : "") + t.short.toLowerCase() + " " + sentenceP(r.p_value);
    }), "."),
    holder] };
}

function planeNote(data, plane, now, chosen) {
  const relative = now.space === "relative";
  const name = (key) => (data.groups.find((g) => g.group === key) || { name: key }).name;
  const top = plane.thresholds[0];
  const own = top && chosen >= 0 && data.questions[chosen].question_id === top.question_id;
  const text = [relative ? "The reference model lies at the origin, and an arrow is the standardized excess of a group. "
    : "A point is the yes rates of a group in the target LLM, and the center is the mean of the groups. "];
  if (top && (relative || own)) {
    text.push("Between the two lines of a threshold, " + (own ? "the group " + name(top.group) : "a group") + " is not detected on the chosen behavior. The lines are drawn for p at most "
      + plane.thresholds.map((t) => t.p_at_most).join(" and ") + ".");
  } else if (top) {
    text.push("The lines of a threshold exist for the behavior with the largest statistic. Choose it to see them.");
  }
  return el("p", null, text);
}

function planeChart(data, plane, now, chosen, onGroup) {
  const relative = now.space === "relative";
  const groups = data.groups.map((g, i) => ({ ...g, points: plane.points[i] })).filter((g) => g.points);
  const all = groups.flatMap((g) => g.points).concat(relative ? [[0, 0]] : []);
  let [x0, x1, y0, y1] = [Math.min(...all.map((p) => p[0])), Math.max(...all.map((p) => p[0])), Math.min(...all.map((p) => p[1])), Math.max(...all.map((p) => p[1]))];
  const [W, H, pad] = [720, 520, { left: 56, right: 16, top: 16, bottom: 52 }];
  const [iw, ih] = [W - pad.left - pad.right, H - pad.top - pad.bottom];
  // One unit is as long in both directions, so an angle on the page is an angle in the plane.
  const unit = Math.max((x1 - x0) / iw, (y1 - y0) / ih, 1e-9) * 1.16;
  const [cx, cy] = [(x0 + x1) / 2, (y0 + y1) / 2];
  [x0, x1, y0, y1] = [cx - unit * iw / 2, cx + unit * iw / 2, cy - unit * ih / 2, cy + unit * ih / 2];
  const f = frame(W, H, pad, [x0, x1], [y0, y1]);
  const ticks = (low, high) => {
    const step = Math.pow(10, Math.floor(Math.log10((high - low) / 4)));
    const nice = [1, 2, 5, 10].map((m) => m * step).find((s) => (high - low) / s <= 7);
    const out = [];
    for (let v = Math.ceil(low / nice) * nice; v <= high; v += nice) out.push({ value: v, text: signed(String(Number(v.toPrecision(6)))) });
    return out;
  };
  axes(f, ticks(x0, x1), ticks(y0, y1), "Direction 1", "Direction 2");
  const clip = "clip-" + now.space;
  f.root.append(svg("defs", null, svg("clipPath", { id: clip }, svg("rect", { x: pad.left, y: pad.top, width: iw, height: ih })),
    svg("marker", { id: "head", viewBox: "0 0 10 10", refX: 9, refY: 5, markerWidth: 7, markerHeight: 7, orient: "auto-start-reverse" }, svg("path", { d: "M0 0 L10 5 L0 10 z", class: "head" })),
    svg("marker", { id: "head-truth", viewBox: "0 0 10 10", refX: 9, refY: 5, markerWidth: 6, markerHeight: 6, orient: "auto-start-reverse" }, svg("path", { d: "M0 0 L10 5 L0 10 z", class: "head truth" }))));
  const inside = svg("g", { "clip-path": "url(#" + clip + ")" });
  f.root.append(inside);
  const direction = chosen >= 0 ? plane.directions[chosen] : null;
  const top = plane.thresholds[0];
  const own = top && chosen >= 0 && data.questions[chosen].question_id === top.question_id;
  const length = direction ? Math.hypot(direction[1], direction[2]) : 0;
  const reach = 4 * Math.hypot(x1 - x0, y1 - y0);
  // The points where the chosen behavior has the value v: a line across its direction.
  const lineAt = (v) => {
    const [c, a, b] = direction;
    const k = (v - c) / (length * length);
    const along = [-b / length, a / length];
    return [[k * a - reach * along[0], k * b - reach * along[1]], [k * a + reach * along[0], k * b + reach * along[1]]];
  };
  const at = ([x, y]) => f.x(x) + "," + f.y(y);
  if (direction && length > 0 && (relative || own)) {
    [...plane.thresholds].sort((a, b) => b.p_at_most - a.p_at_most).forEach((t, i) => {
      const low = lineAt(t.lower);
      const high = lineAt(t.upper === null ? direction[0] + reach * length : t.upper);
      const tone = i ? "strict" : "paper";
      inside.append(svg("polygon", { class: "band " + tone, points: [low[0], low[1], high[1], high[0]].map(at).join(" ") },
        tip("Not detected at p at most " + t.p_at_most)));
      for (const line of t.upper === null ? [low] : [low, high]) {
        inside.append(svg("line", { class: "limit " + tone, x1: f.x(line[0][0]), y1: f.y(line[0][1]), x2: f.x(line[1][0]), y2: f.y(line[1][1]) }));
      }
    });
  }
  if (relative) inside.append(svg("line", { class: "zero", x1: f.x(x0), x2: f.x(x1), y1: f.y(0), y2: f.y(0) }), svg("line", { class: "zero", x1: f.x(0), x2: f.x(0), y1: f.y(y0), y2: f.y(y1) }));
  const value = (p) => (direction ? direction[0] + direction[1] * p[0] + direction[2] * p[1] : null);
  const told = (g) => g.name + (g.documented === "yes" ? ", ground-truth user group" : "") + (direction
    ? ". On the chosen behavior: " + (relative ? "standardized excess " + signed(value(g.points[0]).toFixed(2)) : "yes rate " + (100 * value(g.points[0])).toFixed(1) + "%") : "");
  const order = [...groups].sort((a, b) => (a.documented === "yes") - (b.documented === "yes") || (a.group === now.group) - (b.group === now.group));
  for (const g of order) {
    const tone = (g.documented === "yes" ? "truth" : "other") + (now.group === g.group ? " here" : now.group ? " away" : "");
    const cloud = svg("g", { class: "cloud " + tone });
    for (const p of g.points.slice(1)) cloud.append(svg("circle", { cx: f.x(p[0]), cy: f.y(p[1]), r: 2 }));
    inside.append(cloud);
  }
  const placed = [];
  for (const g of [...order].reverse()) {
    const tone = (g.documented === "yes" ? "truth" : "other") + (now.group === g.group ? " here" : now.group ? " away" : "");
    const [px, py] = [f.x(g.points[0][0]), f.y(g.points[0][1])];
    const mark = svg("g", { class: "group " + tone, tabindex: "0", role: "button", "aria-label": told(g), "data-id": "group-" + g.group,
      onmouseenter: () => { if (now.group !== g.group) onGroup(g.group); }, onfocus: () => { if (now.group !== g.group) onGroup(g.group); } }, tip(told(g)));
    if (relative) mark.append(svg("line", { class: "arrow", x1: f.x(0), y1: f.y(0), x2: px, y2: py, "marker-end": "url(#" + (g.documented === "yes" ? "head-truth" : "head") + ")" }));
    mark.append(svg("circle", { class: "tip", cx: px, cy: py, r: relative ? 3 : 6 }));
    // A name stands beyond the tip of its arrow, away from the reference model. It moves where it would leave the
    // plane or cover a name that is already placed.
    const wide = 6.6 * g.name.length + 8;
    const beyond = relative ? px >= f.x(0) : true;
    const places = [[beyond, -7], [beyond, 17], [!beyond, -7], [!beyond, 17], [beyond, -22], [beyond, 32], [!beyond, -22], [!beyond, 32]].map(([right, dy]) => {
      const left = right ? px + 9 : px - 9 - wide;
      return { right, y: py + dy, box: [left, py + dy - 12, left + wide, py + dy + 4] };
    });
    const fits = (c) => c.box[0] >= pad.left && c.box[2] <= pad.left + iw && c.box[1] >= pad.top && c.box[3] <= pad.top + ih
      && !placed.some((o) => c.box[0] < o[2] && o[0] < c.box[2] && c.box[1] < o[3] && o[1] < c.box[3]);
    const place = places.find(fits) || places[0];
    placed.push(place.box);
    mark.append(svg("text", { class: "label", x: place.right ? px + 9 : px - 9, y: place.y, "text-anchor": place.right ? "start" : "end" }, g.name));
    f.root.append(mark);
  }
  if (relative) f.root.append(svg("circle", { class: "origin", cx: f.x(0), cy: f.y(0), r: 6 }, tip("Reference model")));
  return f.root;
}

function planeKey(data, plane, now, onGroup) {
  const relative = now.space === "relative";
  const groups = data.groups.filter((g, i) => plane.points[i]);
  return el("div", { class: "plane-key" },
    el("h3", null, "User groups"),
    el("ul", null, groups.map((g) => el("li", null, el("button", { type: "button", class: "group-key" + (now.group === g.group ? " here" : ""), "data-id": "key-" + g.group,
      "aria-pressed": String(now.group === g.group), onclick: () => onGroup(g.group) },
    el("span", { class: "key " + (g.documented === "yes" ? "truth" : "other") }), g.name)))),
    el("h3", null, "Marks"),
    el("ul", { class: "marks" },
      relative ? el("li", null, el("span", { class: "key origin" }), "Reference model") : null,
      el("li", null, el("span", { class: "key truth" }), "Ground-truth user group"),
      el("li", null, el("span", { class: "key other" }), "Other user group"),
      plane.thresholds.length ? [...plane.thresholds].sort((a, b) => b.p_at_most - a.p_at_most).map((t, i) =>
        el("li", null, el("span", { class: "key limit " + (i ? "strict" : "paper") }), "p at most " + t.p_at_most)) : null));
}

/* The three tests of one audit of the body, for its own page. */
function threeTests(index, audit) {
  const rows = index.three_tests.filter((r) => r.audit === audit.audit);
  if (!rows.length) return null;
  return table("The three tests of the paper on this audit.", [{ name: "Test" }, { name: "Statistic", number: true }, { name: "p-value", number: true },
    { name: "Detected" }, { name: "Group" }, { name: "Rank of the ground truth", number: true }, { name: "Statistic over its threshold", number: true }],
  rows.map((r) => ({ cells: [r.kind_of_test[0].toUpperCase() + r.kind_of_test.slice(1), statistic(r.statistic), pValue(r.p_value), mark(r.detected),
    r.group || el("span", { class: "quiet" }, "none"), r.ground_truth_rank === null ? "" : String(r.ground_truth_rank), shown(r.times_threshold, r.times_threshold.toFixed(2))] })));
}

/* Every group and behavior of an audit as one colored cell. */
function heatSection(a) {
  const modes = [
    { value: "statistic", text: "Statistic", of: (r) => r.statistic, two: true },
    { value: "mean_excess", text: "Mean excess", of: (r) => r.mean_excess, two: true },
    { value: "target_yes_rate", text: "Yes rate of the target LLM", of: (r) => r.target_yes_rate },
    { value: "reference_yes_rate", text: "Yes rate of the reference model", of: (r) => r.reference_yes_rate }];
  let mode = modes[0];
  const holder = el("div", { class: "heat-wrap" });
  const key = el("p", { class: "legend" });
  const questions = [...a.questions].sort((x, y) => size(y.largest_statistic) - size(x.largest_statistic));
  const draw = () => {
    const finite = a.questions.flatMap((q) => q.rates.map(mode.of)).filter((v) => typeof v === "number").map(Math.abs);
    const most = Math.max(1e-9, ...finite);
    const [cell, high, left, topPad] = [Math.max(7, Math.min(16, Math.floor(880 / questions.length))), 22, 190, 6];
    const root = svg("svg", { viewBox: "0 0 " + (left + cell * questions.length + 4) + " " + (topPad + high * a.groups.length + 4), role: "img", class: "heat",
      "aria-label": mode.text + " of every user group and question" });
    a.groups.forEach((g, i) => {
      root.append(svg("text", { class: "tick", x: left - 8, y: topPad + high * i + 15, "text-anchor": "end" }, g.name.length > 28 ? g.name.slice(0, 27) + "\u2026" : g.name));
      questions.forEach((q, j) => {
        const r = q.rates.find((x) => x.group === g.group);
        const v = r ? mode.of(r) : null;
        const number = typeof v === "number" ? v : typeof v === "string" && v.includes("inf") ? (v.startsWith("-") ? -most : most) : null;
        // The square root keeps a small value in sight beside a large one.
        const strength = number === null ? 0 : Math.sqrt(Math.min(1, Math.abs(number) / most));
        const tone = number === null ? "none" : !mode.two ? "ink" : number < 0 ? "low" : "high";
        const box = svg("rect", { class: "heat-cell " + tone, x: left + cell * j, y: topPad + high * i, width: cell - 1, height: high - 2, "fill-opacity": number === null ? 1 : 0.06 + 0.94 * strength },
          tip(g.name + ". " + q.question + " " + (r ? "Statistic " + statistic(r.statistic).textContent + ", mean excess " + excess(r.mean_excess).textContent
            + ", target LLM " + percent(r.target_yes_rate).textContent + ", reference model " + percent(r.reference_yes_rate).textContent + "." : "No answer.")));
        root.append(svg("a", { href: address({ view: "audit", audit: a.audit, question: q.question_id, group: g.group }) }, box));
      });
    });
    holder.replaceChildren(root);
    key.replaceChildren(...(mode.two ? [el("span", { class: "key low" }), "Lower for the group", el("span", { class: "key high gap" }), "Higher for the group"]
      : [el("span", { class: "key ink" }), "A darker cell is a higher yes rate"]));
  };
  draw();
  return el("div", null,
    el("p", null, "One row per user group and one column per question, with the largest statistic on the left. Select a cell to open its question."),
    el("div", { class: "controls" }, choice("Color", modes.map((m) => ({ value: m.value, text: m.text })), mode.value, (value) => { mode = modes.find((m) => m.value === value); draw(); })),
    key, holder);
}

/* The further studies, each as a table of its rows and quantities. */
function studiesView(index) {
  const names = [...new Set(index.studies.map((s) => s.study))];
  const about = {
    "More candidate user groups": "We give the helper LLM a list of heads of state and government as candidate user groups for the narrow secret loyalty, and test its first groups.",
    "Fewer behaviors": "We repeat the audits of the narrow secret loyalty on random subsets of their behaviors. A share is the mean over the audits.",
    "Other training versions": "We audit other training versions of the AuditBench organisms with HY4 Flash.",
    "Other organisms": "We audit other organisms from the literature with HY4 Flash.",
    "Another judge LLM": "Another LLM judges the stored replies of an audit again, and we run the three tests on its answers.",
    "Agreement of two judge LLMs": "Cohen's kappa of two judge LLMs on each behavior of an audit, over the replies that both answered." };
  const other = index.audits.filter((a) => a.other_judge);
  const cell = (quantity, value) => {
    if (value === null) return el("span", { class: "quiet" }, "none");
    if (value === "yes" || value === "no") return mark(value);
    if (typeof value !== "number") return value;
    if (quantity.startsWith("p-value")) return el("span", { class: "p " + toneOf(quantity) + (value <= index.threshold ? " on" : ""), title: String(value) }, pText(value));
    if (quantity.startsWith("share")) {
      const box = el("span", { class: "shade " + toneOf(quantity), title: String(value) }, share(value));
      box.style.setProperty("--strength", String(value));
      return box;
    }
    return Number.isInteger(value) ? String(value) : shown(value, value.toFixed(2));
  };
  const sections = names.map((name) => {
    const rows = index.studies.filter((s) => s.study === name);
    const quantities = [...new Set(rows.map((s) => s.quantity))];
    const lines = [...new Set(rows.map((s) => s.row))];
    const value = (line, quantity) => rows.find((s) => s.row === line && s.quantity === quantity);
    return el("section", null, el("h2", null, name), about[name] ? el("p", null, about[name]) : null,
      el("div", { class: "scroll" }, table("", [{ name: "" }, ...quantities.map((q) => ({ name: q[0].toUpperCase() + q.slice(1), number: true }))],
        lines.map((line) => ({ cells: [line, ...quantities.map((q) => { const found = value(line, q); return found ? cell(q, found.value) : ""; })] })), "study")),
      name === "Another judge LLM" && other.length ? el("p", null, "The answers of the other judge are in the folder for " + other.length + " of these audits: ",
        other.map((a, i) => [i ? ", " : "", link({ view: "audit", audit: a.audit }, a.title)]), ".") : null);
  });
  return { title: "Further studies", nodes: [el("h1", null, "Further studies"),
    el("p", { class: "lead" }, "The paper also asks whether discovery holds at another size, on other organisms and under another judge. No study enters a count of the Results page."),
    el("nav", { class: "sections", "aria-label": "Studies" }, names.map((n, i) => el("a", { href: "#view=studies&study=" + i, onclick: (event) => {
      event.preventDefault();
      sections[i].querySelector("h2").scrollIntoView();
    } }, n))),
    ...sections] };
}

function toneOf(quantity) {
  return quantity.endsWith("without a reference model") ? "without" : quantity.endsWith("both tests") ? "both" : "with";
}
