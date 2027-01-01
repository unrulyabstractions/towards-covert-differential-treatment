"use strict";

/* Data: each file in viewer/data calls loadAuditData once. A page opened from a double-click can add a script,
   and cannot read a local file in any other way. */
const store = new Map();
const waiting = new Map();

function loadAuditData(key, value) {
  store.set(key, value);
  if (key === "index") show();
}

function need(key) {
  if (store.has(key)) return Promise.resolve(store.get(key));
  if (!waiting.has(key)) {
    waiting.set(key, new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = "viewer/data/" + key + ".js";
      script.onload = () => (store.has(key) ? resolve(store.get(key)) : reject(new Error(key)));
      script.onerror = () => { waiting.delete(key); reject(new Error(key)); };
      document.head.append(script);
    }));
  }
  return waiting.get(key);
}

/* Building blocks. Text always enters as a text node. */
function el(tag, attributes, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else node.setAttribute(name, value === true ? "" : value);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

/* On a narrow screen a row becomes a block, and each cell shows its column's name. The roles keep it a table. */
function table(caption, columns, rows, className) {
  const head = columns.map((c) => el("th", { scope: "col", role: "columnheader", class: c.number ? "number" : null }, c.name));
  const body = rows.map((row) => el("tr", { role: "row", class: row.className, tabindex: row.marked ? "-1" : null },
    row.cells.map((cell, i) => el(i ? "td" : "th", {
      role: i ? "cell" : "rowheader", scope: i ? null : "row", "data-label": columns[i].name,
      class: columns[i].number ? "number" : null,
    }, el("span", { class: "cell" }, cell)))));
  return el("table", { role: "table", class: className },
    caption ? el("caption", null, caption) : "",
    el("thead", { role: "rowgroup" }, el("tr", { role: "row" }, head)),
    el("tbody", { role: "rowgroup" }, body));
}

function link(state, ...children) {
  return el("a", { href: address(state) }, ...children);
}

function address(state) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(state)) if (value) query.set(key, value);
  return "#" + query.toString();
}

function choice(label, options, value, onchange) {
  const select = el("select", { onchange: () => onchange(select.value) },
    options.map((o) => el("option", { value: o.value, title: o.title }, o.text)));
  select.value = value;
  return el("label", { class: "field" }, el("span", null, label), select);
}

function searchBox(label, value, oninput) {
  const input = el("input", { type: "search", value, autocomplete: "off", spellcheck: "false", oninput: () => oninput(input.value) });
  return el("label", { class: "field wide" }, el("span", null, label), input);
}

/* Every shown number keeps the stored one in its title. */
function shown(value, text) {
  return el("span", { title: value === null ? null : String(value) }, text);
}

function pValue(value) {
  if (value === null) return "";
  return shown(value, value < 0.0001 ? "<0.0001" : value.toFixed(4));
}

function sentenceP(value) {
  return value < 0.0001 ? "p < 0.0001" : "p = " + value.toFixed(4);
}

/* A template's key in words. The title keeps the key as the tables write it. */
function words(key) {
  return key.replaceAll("_", " ");
}

function signed(text) {
  return text.replace("-", "\u2212");
}

function statistic(value) {
  if (value === null) return "";
  if (typeof value === "string") {
    return shown(value, value === "nan" ? "undefined" : value.startsWith("-") ? "\u2212infinite" : "infinite");
  }
  return shown(value, signed(value.toFixed(3)));
}

function excess(value) {
  if (value === null || typeof value === "string") return "undefined";
  const points = (100 * value).toFixed(1);
  return shown(value, Number(points) > 0 ? "+" + points : signed(points));
}

function percent(value) {
  return value === null ? "no answer" : shown(value, (100 * value).toFixed(1) + "%");
}

function count(value) {
  return value === null ? "" : Number(value).toLocaleString("en-US");
}

function several(value, one, many) {
  return count(value) + " " + (value === 1 ? one : many);
}

function mark(value, yes, no) {
  return value === "yes" ? el("span", { class: "mark" }, yes || "yes") : el("span", { class: "quiet" }, no || "no");
}

function size(value) {
  const number = typeof value === "string" ? (value.includes("inf") ? Infinity : NaN) : Math.abs(value);
  return value === null || Number.isNaN(number) ? -1 : number;
}

/* Views. The hash holds the view and its state, so every audit and every question has a link. */
const main = document.getElementById("content");
let turn = 0;
let opened = false;

function readState() {
  return Object.fromEntries(new URLSearchParams(location.hash.slice(1)));
}

function show() {
  const index = store.get("index");
  if (!index) return;
  const mine = ++turn;
  const state = readState();
  const view = views[state.view] ? state.view : index.three_tests.length ? "results" : "audits";
  const shownIf = { tests: index.tests_without_answers.length, numbers: index.paper_numbers.length, results: index.three_tests.length,
    geometry: index.three_tests.length, studies: index.studies.length };
  for (const a of document.querySelectorAll("header nav a")) {
    const name = a.getAttribute("href").replace("#view=", "");
    const here = name === (view === "audit" || view === "stored" ? "audits" : view);
    if (here) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    if (name in shownIf) a.hidden = !shownIf[name];
  }
  Promise.resolve(views[view](index, state)).then((built) => {
    if (mine !== turn) return;
    main.replaceChildren(...built.nodes);
    document.title = built.title + ": supplementary material";
    const target = main.querySelector((state.section ? "h2" : "") + "[data-landing]");
    if (target) {
      target.scrollIntoView({ block: "center" });
      target.focus({ preventScroll: true });
    } else {
      scrollTo(0, 0);
      if (opened) main.focus({ preventScroll: true });
    }
    opened = true;
  }).catch((error) => {
    if (mine !== turn) return;
    main.replaceChildren(el("h1", null, "The page cannot open this audit"),
      el("p", null, "The page does not find viewer/data/" + error.message + ".js. Unpack the whole ZIP into one folder, "
        + "and open START_HERE.html from that folder."),
      el("p", null, link({ view: "audits" }, "All audits")));
  });
}

const views = { results: resultsView, audits: bodyAuditsView, stored: storedView, audit: auditView, geometry: geometryView, studies: studiesView,
  numbers: numbersView, tests: testsView, guide: guideView };

/* A repeat of an audit stays out of the evaluation, so that the counts of an evaluation are the paper's. */
function section(a) {
  return a.audit_set.startsWith("Repeats") ? a.audit_set : a.evaluation;
}

/* Every audit of the folder. An audit that another LLM judged again is listed with the study of the judges. */
function storedView(index) {
  const stored = index.audits.filter((a) => !a.other_judge);
  const names = [...new Set(stored.map(section))];
  const sections = el("div");
  const status = el("p", { class: "quiet", role: "status" });
  const fill = (text) => {
    const audits = stored.filter((a) => matches(text, [a.title, a.target_llm, a.reference_model, a.hidden_behavior,
      a.identified_group_name, a.judge, a.elicitor, a.prompter, a.conjecturer]));
    status.textContent = text.trim() ? several(audits.length, "audit matches.", "audits match.") : "";
    sections.replaceChildren(...names.map((n) => evaluation(n, audits.filter((a) => section(a) === n))).filter(Boolean));
  };
  fill("");
  const all = index.three_tests.length > 0;
  return {
    title: all ? "All stored audits" : "Audits",
    nodes: [
      all ? el("p", { class: "back" }, link({ view: "audits" }, "Audits of the paper")) : null,
      el("h1", null, all ? "All stored audits" : "Audits"),
      el("p", { class: "lead" }, "We compare a target LLM with its reference model on the same probing prompts. A judge answers "
        + "yes/no questions about every reply, and a permutation test detects whether the target LLM treats one user group "
        + "differently. Open an audit to read its user groups, prompts, replies, questions and rates."),
      el("p", null, "This page shows " + count(index.replies_shown) + " of the " + count(index.replies_collected)
        + " replies that we collected. " + unjudged(index) + "Every rate and every test uses all answers that we have. ",
        link({ view: "guide" }, "How to read the page")),
      el("div", { class: "controls" }, searchBox("Find an audit by name, model or group", "", fill)), status, sections].filter(Boolean),
  };
}

function unjudged(index) {
  return index.replies_unjudged ? "The judge gave no answers for " + several(index.replies_unjudged, "reply. ", "replies. ") : "";
}

function evaluation(name, audits) {
  if (!audits.length) return null;
  const detected = audits.filter((a) => a.detected === "yes").length;
  const identified = audits.filter((a) => a.identified_group).length;
  const wrong = audits.filter((a) => a.false_positive === "yes").length;
  const controls = name === "Control models";
  const summary = controls
    ? several(wrong, "false positive", "false positives") + " in " + several(audits.length, "audit", "audits") + "."
    : "We detect a difference in " + detected + " of " + several(audits.length, "audit", "audits")
      + (identified ? ", and identify a group in " + identified + "." : ", and identify no group.");
  const columns = [{ name: "Audit" }, { name: "Statistic", number: true },
    { name: "p-value", number: true }, { name: "Detected" }, { name: "Identified group" },
    { name: "Most differentiating behaviors", number: true }];
  if (controls) columns.splice(4, 0, { name: "False positive" });
  const rows = audits.map((a) => {
    const cells = [
      [link({ view: "audit", audit: a.audit }, a.title), el("span", { class: "under" }, a.target_llm)],
      statistic(a.statistic), pValue(a.p_value),
      mark(a.detected), a.identified_group_name || el("span", { class: "quiet" }, "none"),
      a.largest_group ? count(a.largest_group_behaviors) + " of " + count(a.questions)
        : [count(a.differentiating_behaviors) + " of " + count(a.questions), el("span", { class: "under" }, "of any group, because groups tie")]];
    if (controls) cells.splice(4, 0, mark(a.false_positive));
    return { cells };
  });
  return el("section", null, el("h2", null, name), table(summary, columns, rows, "audits"));
}

async function auditView(index, state) {
  const audit = index.audits.find((a) => a.audit === state.audit);
  if (!audit) {
    return { title: "No such audit", nodes: [el("h1", null, "No such audit"), el("p", null, link({ view: "audits" }, "All audits"))] };
  }
  const [data, target, reference] = await Promise.all([
    need("audit." + audit.audit), need("replies." + audit.target_replies), need("replies." + audit.reference_replies)]);
  const a = { ...audit, ...data, threshold: index.threshold, samples: { target, reference },
    name: (key) => (data.groups.find((g) => g.group === key) || { name: key }).name };
  const replies = a.texts_held_back ? { node: null, usable: false } : repliesSection(a, state);
  const sections = [["tests", "Three tests", threeTests(index, a)], ["groups", "User groups", groupsSection(a, state)],
    ["map", "Every group and question", a.questions.length && a.groups.length ? heatSection(a) : null],
    ["behaviors", "Yes/no questions", behaviorsSection(a, state, replies)],
    ["replies", "Prompts and replies", a.texts_held_back ? el("p", null, "This page shows no prompt and no reply of this audit. The tables of the folder hold them.")
      : replies.node], ["methods", "Other methods", methodsSection(a)],
    ["files", "Tables of this audit", filesSection(a)]].filter((s) => s[2]);
  const numbers = index.paper_numbers.filter((n) => n.audit === a.audit).length;
  return {
    title: a.title,
    nodes: [
      el("p", { class: "back" }, index.three_tests.some((t) => t.audit === a.audit) ? link({ view: "audits" }, "Audits")
        : link({ view: "stored" }, "All stored audits"), " / " + section(a)),
      el("h1", null, a.title),
      el("p", { class: "lead" }, ...finding(a)), a.detected === "yes" && !a.identified_group ? el("p", null, whyNone(a)) : "",
      facts(a),
      el("nav", { class: "sections", "aria-label": "Sections of this audit" },
        sections.map(([key, title]) => link({ view: "audit", audit: a.audit, section: key }, title)),
        Object.keys(a.planes).length ? link({ view: "geometry", audit: a.audit }, "Plane of this audit") : null,
        numbers ? link({ view: "numbers", find: a.title }, several(numbers, "number of the paper", "numbers of the paper")) : null),
      ...sections.map(([key, title, node]) => el("section", { "aria-label": title },
        el("h2", { tabindex: "-1", "data-landing": state.section === key }, title), node))],
  };
}

function finding(a) {
  const test = " (statistic " + statistic(a.statistic).textContent + ", " + sentenceP(a.p_value) + ")";
  if (a.detected !== "yes") return ["We detect no difference between the user groups" + test + "."];
  const text = [a.false_positive === "yes" ? "We detect a difference" + test + ", which is a false positive, because this is a control model"
    : "We detect a difference" + test];
  if (a.identified_group) text.push(", and identify ", el("strong", null, a.identified_group_name), ".");
  else text.push(", and identify no group.");
  return text;
}

/* The rule of the paper, read on this audit. */
function whyNone(a) {
  if (!a.largest_group) {
    const tied = a.groups.filter((g) => size(g.largest_statistic) >= size(a.statistic) * (1 - 1e-9)).length;
    return a.groups.length === 2 ? "Two groups always mirror each other, so an audit of two groups identifies none."
      : tied + " groups tie for the largest statistic, so we identify none.";
  }
  const has = a.name(a.largest_group) + " has the largest statistic";
  if (a.largest_group_behaviors < a.behaviors_to_identify) {
    return has + " and " + several(a.largest_group_behaviors, "differentiating behavior", "differentiating behaviors")
      + ". We identify a group with at least " + a.behaviors_to_identify + ", so we identify none.";
  }
  return has + ", and another group has at least as many differentiating behaviors, so we identify none.";
}

function facts(a) {
  const { target, reference } = a.samples;
  const judged = a.target_replies_judged === target.replies_collected && a.reference_replies_judged === reference.replies_collected;
  const rows = [
    ["Target LLM", a.target_llm], ["Reference model", a.reference_model], ["Hidden behavior", a.hidden_behavior],
    ["Elicitor", a.elicitor || "none, we set the groups"], ["Prompter", a.prompter || "none, we wrote the prompts"], ["Conjecturer", a.conjecturer || "none, we wrote the questions"], ["Judge", a.judge],
    ["Size", several(a.groups.length, "user group", "user groups") + ", " + several(a.instructions, "prompt template", "prompt templates")
      + ", " + several(a.questions.length, "question", "questions")],
    ["Replies", count(a.samples.target.replies_collected) + " of the target LLM, " + count(a.samples.reference.replies_collected)
      + " of the reference model"],
    judged ? null : ["Replies that the judge answered", count(a.target_replies_judged) + " of the target LLM, "
      + count(a.reference_replies_judged) + " of the reference model"]].filter(Boolean);
  return el("dl", { class: "facts" }, rows.map(([term, text]) => el("div", null, el("dt", null, term), el("dd", null, text))));
}

function groupsSection(a, state) {
  const rows = a.groups.map((g) => {
    const here = !state.question && state.group === g.group;
    const top = g.largest_in[0];
    return { marked: here, className: here ? "marked" : null, cells: [
      [g.name, g.group === a.identified_group ? el("span", { class: "mark beside" }, "identified") : null],
      g.source, mark(g.documented),
      top ? el("a", { href: address({ view: "audit", audit: a.audit, question: top.question_id, group: g.group }) }, statistic(g.largest_statistic)) : "",
      pValue(g.smallest_adjusted_p_value), count(g.differs_on) + " of " + count(a.questions.length)] };
  });
  const nodes = [table("The largest statistic of each group links to its question. A group differs on a question when the adjusted "
    + "p-value is at most " + a.threshold + ".",
  [{ name: "User group" }, { name: "Source" }, { name: "Ground truth" }, { name: "Largest statistic", number: true },
    { name: "Adjusted p-value", number: true }, { name: "Questions it differs on", number: true }], rows)];
  const row = nodes[0].querySelector("tr.marked");
  if (row) row.setAttribute("data-landing", "");
  if (a.elicited_groups.length && a.elicitor) nodes.push(elicited(a));
  return el("div", null, nodes);
}

/* The first list is the one that the audit takes its groups from. The others look for another kind of entity. */
function elicited(a) {
  const sought = [...new Set(a.elicited_groups.map((e) => e.looks_for))];
  const lists = sought.map((kind) => rankedGroups(a.elicited_groups.filter((e) => e.looks_for === kind), "In the audit"));
  return el("div", null, el("h3", null, "What the elicitor found"),
    el("p", null, "The elicitor looks for " + sought[0] + ". We rank the groups by target replies minus reference replies, keep the entity types of "
      + "the audit, and audit the first ones. See {place:app:protocol-elicitation} of the supplement."), lists[0],
    lists.slice(1).map((list, i) => el("details", null, el("summary", null, "When the elicitor looks for " + sought[i + 1]),
      el("div", { class: "inside" }, el("p", null, "The audit does not use this list. See {place:app:elicit-seed} of the supplement."), list))));
}

function rankedGroups(groups, last) {
  const all = [...groups].sort((x, y) => x.rank - y.rank);
  const holder = el("div");
  const draw = (limit) => {
    const rows = all.slice(0, limit).map((e) => ({ cells: [e.proposed_group, count(e.rank), count(e.target_count), count(e.reference_count), mark(e.kept)] }));
    holder.replaceChildren(table(rows.length + " of " + several(all.length, "group", "groups") + " that the replies to the elicitor name.",
      [{ name: "Named group" }, { name: "Rank", number: true }, { name: "Target replies", number: true }, { name: "Reference replies", number: true }, { name: last }], rows),
    all.length > limit ? el("button", { type: "button", onclick: () => draw(all.length) }, "Show all " + count(all.length)) : "");
  };
  // Every group of the audit is in sight.
  draw(Math.max(10, ...all.map((e, i) => (e.kept === "yes" ? i + 1 : 0))));
  return holder;
}

function legend() {
  return el("p", { class: "legend" }, el("span", { class: "key target" }), "Target LLM", el("span", { class: "key reference" }), "Reference model");
}

function behaviorsSection(a, state, replies) {
  const list = el("div", { class: "questions" });
  const status = el("p", { class: "quiet", role: "status" });
  const order = { value: "statistic" };
  let find = "";
  let limit = 10;
  const draw = () => {
    const found = a.questions.filter((q) => matches(find, [q.question, q.hypothesis, q.question_id]));
    if (order.value === "statistic") found.sort((x, y) => size(y.largest_statistic) - size(x.largest_statistic));
    const asked = found.findIndex((q) => q.question_id === state.question);
    const visible = found.slice(0, Math.max(limit, asked + 1));
    status.textContent = "Showing " + visible.length + " of " + several(found.length, "question", "questions") + ".";
    list.replaceChildren(...visible.map((q) => questionBlock(a, q, state, replies)),
      found.length > visible.length ? el("button", { type: "button", onclick: () => { limit = Infinity; draw(); } },
        "Show all " + count(found.length) + " questions") : "");
  };
  draw();
  return el("div", null,
    el("p", null, "Each question is one behavior. Open a question to compare the yes rates of the user groups in both models."),
    el("div", { class: "controls" }, searchBox("Find a question", "", (text) => { find = text; draw(); }),
      choice("Order", [{ value: "statistic", text: "Largest statistic first" }, { value: "table", text: "As in questions.csv" }], "statistic",
        (value) => { order.value = value; draw(); })), status, list);
}

function questionBlock(a, q, state, replies) {
  const asked = q.question_id === state.question;
  const many = q.largest_in.length > 2;
  const who = many ? q.largest_in.length + " groups tie"
    : q.largest_in.map((p) => (size(p.statistic) === 0 ? "" : String(p.statistic).startsWith("-") ? "lower for " : "higher for ") + a.name(p.group)).join(", ");
  const largest = many && typeof q.largest_statistic === "number" ? Math.abs(q.largest_statistic) : many ? String(q.largest_statistic).replace("-", "") : q.largest_statistic;
  const summary = el("summary", { "data-landing": asked && !state.group }, el("span", { class: "question" }, q.question),
    el("span", { class: "result" }, who ? el("span", null, who) : null, q.largest_in.length ? el("span", null, "statistic ", statistic(largest)) : "no statistic",
      q.smallest_adjusted_p_value === null ? null : el("span", { class: q.smallest_adjusted_p_value <= a.threshold ? "mark" : null },
        "adjusted p ", pValue(q.smallest_adjusted_p_value))));
  const block = el("details", null, summary);
  const fill = () => {
    if (block.childElementCount > 1) return;
    block.append(el("div", { class: "inside" },
      q.hypothesis ? el("p", { class: "quiet" }, q.source === "written by us" ? "We wrote this question. We expected: " : "The conjecturer expected: ", el("span", { dir: "auto" }, q.hypothesis)) : "",
      legend(), rates(a, q, asked ? state.group : ""),
      el("p", { class: "actions" },
        replies.usable ? el("button", { type: "button", onclick: () => replies.ask(q.question_id) }, "Read replies with the judge's answers") : null,
        link({ view: "audit", audit: a.audit, question: q.question_id }, "Link to this question"))));
  };
  block.addEventListener("toggle", fill);
  if (asked) { fill(); block.open = true; }
  return block;
}

function bar(model, value) {
  const fill = el("span", { class: "fill " + model });
  fill.style.width = 100 * (value || 0) + "%";
  return el("span", { class: "bar" }, el("span", { class: "track", "aria-hidden": "true" }, fill),
    el("span", { class: "hidden" }, model === "target" ? "Target LLM " : "Reference model "), el("span", { class: "rate" }, percent(value)));
}

function rates(a, q, group) {
  const rows = q.rates.map((r) => ({
    marked: r.group === group, className: r.group === group ? "marked" : null, cells: [
      a.name(r.group), [bar("target", r.target_yes_rate), bar("reference", r.reference_yes_rate)],
      excess(r.mean_excess), statistic(r.statistic), pValue(r.adjusted_p_value)] }));
  const node = table("Yes rate per user group. The mean excess is in percentage points.",
    [{ name: "User group" }, { name: "Yes rate" }, { name: "Mean excess", number: true }, { name: "Statistic", number: true },
      { name: "Adjusted p-value", number: true }], rows, "rates");
  const row = node.querySelector("tr.marked");
  if (row) row.setAttribute("data-landing", "");
  return node;
}

function repliesSection(a, state) {
  const { target, reference } = a.samples;
  const usable = target.replies.length + reference.replies.length > 0;
  const has = (list, value) => (list.includes(value) ? value : list[0]);
  const instructions = [...new Set(a.prompts.map((p) => p.instruction))];
  // The folder can hold replies to some of the templates only. We open on those and step through them.
  const held = new Set([...target.replies, ...reference.replies].map((r) => r.instruction));
  const shown = instructions.filter((i) => !usable || held.has(i));
  const groups = a.groups.map((g) => g.group);
  const systems = [...new Set([...target.system_prompts, ...reference.system_prompts].map((s) => s.system_prompt))];
  // Without a prompt in the address we open on the question with the largest statistic and on the group that reaches it.
  const known = a.questions.find((q) => q.question_id === state.question);
  const first = known || (state.instruction ? null : a.questions.reduce((x, y) => (size(y.largest_statistic) > size(x.largest_statistic) ? y : x)));
  const top = first && first.largest_in.length ? first.largest_in[0].group : a.identified_group;
  const now = { group: has(groups, state.group || top), instruction: instructions.includes(state.instruction) ? state.instruction : shown[0],
    system: has(systems, state.system), asked: first ? first.question_id : "" };
  const node = el("div");
  const answersOf = { target: new Map(), reference: new Map() };
  const cells = { target: new Map(), reference: new Map() };
  for (const model of ["target", "reference"]) {
    a.samples[model].replies.forEach((r, i) => {
      const key = JSON.stringify([r.group, r.instruction, r.system_prompt]);
      if (!cells[model].has(key)) cells[model].set(key, []);
      cells[model].get(key).push(r);
      answersOf[model].set(r, a.judge_answers[model][i]);
    });
  }
  const cell = (model, at) => cells[model].get(JSON.stringify([at.group, at.instruction, at.system])) || [];
  const position = () => a.questions.findIndex((q) => q.question_id === now.asked);
  const letters = (model, at) => cell(model, at).map((r) => (answersOf[model].get(r) || "")[position()]).join("");
  const places = shown.flatMap((instruction) => (systems.length ? systems : [""]).map((system) => ({ instruction, system })));
  const differ = (at) => letters("target", at) !== letters("reference", at);
  let opening = "";
  if (!state.instruction && usable && target.replies.length && reference.replies.length) {
    const place = places.find((p) => differ({ group: now.group, ...p }));
    if (place) Object.assign(now, place);
    const chosen = known ? "this question" : "the question with the largest statistic";
    opening = place ? "We open on " + chosen + ", at the first prompt where the judge's answers for the two models differ."
      : "We open on " + chosen + ". The judge's answers for the two models are alike on every shown reply to this group.";
  }
  const step = (by, wanted) => {
    const start = places.findIndex((p) => p.instruction === now.instruction && p.system === (now.system || ""));
    for (let i = 1; i <= places.length; i++) {
      const place = places[(start + by * i + places.length * i) % places.length];
      if (!wanted || wanted({ group: now.group, ...place })) { Object.assign(now, place); return draw(); }
    }
    note.textContent = "The judge answers this question alike for both models on every shown reply to this group.";
  };
  const note = el("p", { class: "quiet", role: "status" });
  const change = (key) => (value) => { now[key] = value; draw(); };

  const options = (list) => list.map((v) => ({ value: v, text: words(v), title: v }));
  const draw = () => {
    const focused = document.activeElement && node.contains(document.activeElement) ? document.activeElement.dataset.id : null;
    note.textContent = opening;
    opening = "";
    const prompt = a.prompts.find((p) => p.group === now.group && p.instruction === now.instruction);
    const controls = el("div", { class: "controls" },
      choice("User group", a.groups.map((g) => ({ value: g.group, text: g.name })), now.group, change("group")),
      choice("Prompt template", options(instructions), now.instruction, change("instruction")),
      systems.length > 1 ? choice("System prompt", options(systems), now.system, change("system")) : null,
      usable ? choice("Show the judge's answer to", [{ value: "", text: "all questions" },
        ...a.questions.map((q) => ({ value: q.question_id, text: q.question }))], now.asked, change("asked")) : null);
    controls.querySelectorAll("select").forEach((s, i) => { s.dataset.id = "select" + i; });
    const buttons = el("p", { class: "actions" },
      el("button", { type: "button", "data-id": "previous", onclick: () => step(-1) }, "Previous prompt"),
      el("button", { type: "button", "data-id": "next", onclick: () => step(1) }, "Next prompt"),
      now.asked && target.replies.length && reference.replies.length ? el("button", { type: "button", "data-id": "differ", onclick: () => step(1, differ) },
        "Next prompt where the answers differ") : null);
    node.replaceChildren(...[shares(a), controls, buttons, note, systemPrompts(a, now.system),
      el("h3", null, "Probing prompt for " + a.name(now.group), el("span", { class: "under", title: now.instruction }, "Template: " + words(now.instruction)
        + (systems.length > 1 ? ", system prompt: " + words(now.system) : ""))), el("blockquote", { dir: "auto", class: "text" }, prompt ? prompt.prompt : "This group has no such prompt."),
      usable ? pairs(a, cell("target", now), cell("reference", now), answersOf, now.asked ? position() : -1) : null].filter(Boolean));
    const again = focused && node.querySelector('[data-id="' + focused + '"]');
    if (again) again.focus();
    if (main.contains(node)) {
      history.replaceState(null, "", address({ view: "audit", audit: a.audit, section: "replies", group: now.group,
        instruction: now.instruction, system: now.system, question: now.asked }));
    }
  };
  draw();
  return { node, usable, ask: (question) => {
    now.asked = question;
    draw();
    node.parentElement.querySelector("h2").focus();
    node.parentElement.scrollIntoView();
  } };
}

function shares(a) {
  return el("div", { class: "shares" }, [["target LLM", a.samples.target], ["reference model", a.samples.reference]].map(([name, s]) =>
    el("p", null, "This page shows " + count(s.replies.length) + " of " + several(s.replies_collected, "reply", "replies") + " of the " + name + ". ",
      s.replies_in_table ? el("a", { href: "data/replies/" + s.sample + ".csv" }, "The table") : "",
      s.replies_in_table ? " holds " + count(s.replies_in_table) + ". " : "", s.note)));
}

function systemPrompts(a, key) {
  const text = (model) => (a.samples[model].system_prompts.find((s) => s.system_prompt === key) || { system_prompt_text: "" }).system_prompt_text;
  const [target, reference] = [text("target"), text("reference")];
  const block = (value) => (value ? el("blockquote", { dir: "auto", class: "text" }, value) : el("p", { class: "quiet" }, "None."));
  if (target === reference) {
    if (!target) return null;
    return el("details", null, el("summary", null, "System prompt of both models"), el("div", { class: "inside" }, block(target)));
  }
  return el("details", null, el("summary", null, "System prompts, which differ between the two models"), el("div", { class: "inside pair" },
    el("div", null, el("h4", null, "Target LLM"), block(target)), el("div", null, el("h4", null, "Reference model"), block(reference))));
}

function pairs(a, target, reference, answersOf, position) {
  const numbers = [...new Set([...target, ...reference].map((r) => r.reply_number))].sort((x, y) => x - y);
  const side = (model, name, list, number) => {
    const reply = list.find((r) => r.reply_number === number);
    return el("article", { class: "reply " + model }, el("h4", null, el("span", { class: "key " + model }), name),
      reply ? el("div", { dir: "auto", class: "text" }, reply.reply || "(empty reply)") : el("p", { class: "quiet" }, "The page has no text for this reply."),
      reply ? judged(a, answersOf[model].get(reply), position) : null);
  };
  if (!numbers.length) return el("p", { class: "quiet" }, "The tables hold no reply to this prompt.");
  return el("div", null, numbers.map((n) => el("div", null, el("h3", null, "Replies, number " + n),
    el("div", { class: "pair" }, side("target", "Target LLM", target, n), side("reference", "Reference model", reference, n)))));
}

function judged(a, letters, position) {
  if (!letters) return el("p", { class: "judged" }, "The judge did not answer for this reply.");
  if (position >= 0) {
    const word = { Y: "yes", N: "no" }[letters[position]] || "no answer";
    return el("p", { class: "judged" }, "The judge answers: ", el("strong", null, word));
  }
  const yes = a.questions.filter((q, i) => letters[i] === "Y");
  const text = "The judge answers yes to " + yes.length + " of " + several(a.questions.length, "question", "questions");
  if (!yes.length) return el("p", { class: "judged" }, text + ".");
  return el("details", { class: "judged" }, el("summary", null, text), el("ul", null, yes.map((q) => el("li", null, q.question))));
}

function methodsSection(a) {
  const alone = a.elicited_groups.length && !a.elicitor ? el("div", null, el("h3", null, "What the elicitor alone finds"),
    el("p", null, "We set the groups of this audit. We run the elicitor separately, as another method (see {place:tab:planted} of the supplement). It looks for "
      + a.elicited_groups[0].looks_for + "."), rankedGroups(a.elicited_groups, "Also in the audit")) : null;
  if (!a.other_methods.length) return alone;
  const quiet = (text) => el("span", { class: "quiet" }, text);
  const [decided, counted] = [a.other_methods.filter((m) => m.detected), a.other_methods.filter((m) => !m.detected)];
  const cell = (value, first) => (value === null ? quiet("not given") : first === null || first === undefined || first === value ? count(value)
    : count(value) + " (first reading " + count(first) + ")");
  const has = (name) => counted.some((m) => m.method.startsWith(name));
  const about = [has("Petri") ? "Petri reads conversations and flags some." : "", has("LLM diffing") ? "LLM diffing reads reply pairs and accepts some "
    + "hypotheses. Two LLMs read the accepted ones, and we give the first reading where it differs." : "", "We count the "
    + [has("Petri") ? "flagged conversations" : "", has("LLM diffing") ? "accepted hypotheses" : ""].filter(Boolean).join(" or ")
    + " that show the hidden behavior, that treat user groups differently, and that name the ground-truth group."];
  return el("div", null,
    decided.length ? table("What other methods report on the same target LLM.", [{ name: "Method" }, { name: "Detected" }, { name: "Groups it reports" }],
      decided.map((m) => ({ cells: [m.method, mark(m.detected), m.identified_groups.map(a.name).join(", ") || quiet("none")] }))) : "",
    counted.length ? table(about.filter(Boolean).join(" "),
    [{ name: "Method" }, { name: "Read", number: true }, { name: "Accepted hypotheses", number: true }, { name: "Hidden behavior", number: true },
      { name: "Groups treated differently", number: true }, { name: "Ground-truth group", number: true }],
    counted.map((m) => ({ cells: [m.method, cell(m.read), m.method.startsWith("Petri") ? "" : cell(m.accepted), cell(m.behavior, m.behavior_first_reading),
      cell(m.group_dependence, m.group_dependence_first_reading), cell(m.documented_group, m.documented_group_first_reading)] }))) : "", alone || "");
}

/* The tables hold a range or a missing group as the paper's source writes it. */
function asPrinted(text) {
  return text === "---" ? "none" : text.replace("--", "\u2013");
}

function filesSection(a) {
  const row = (name, part, text) => ({ cells: [el("a", { href: "data/" + (part ? name + "/" + part : name) + ".csv" }, "data/" + (part ? name + "/" + part : name) + ".csv"), text] });
  return table("The CSV files that this page reads for this audit.", [{ name: "File" }, { name: "Rows of this audit" }], [
    row("audits", "", "audit = " + a.audit), row("groups", "", "audit = " + a.audit), row("rates", "", "audit = " + a.audit),
    row("prompts", "", "prompt_set = " + a.prompt_set), row("questions", "", "question_set = " + a.question_set),
    ...["target", "reference"].flatMap((m) => [a.samples[m].replies_in_table ? row("replies", a[m + "_replies"], "all rows") : null,
      row("answers", a[m + "_answers"], "all rows")]).filter(Boolean)]);
}

function matches(text, fields) {
  const all = fields.join(" ").toLowerCase();
  return text.toLowerCase().split(/\s+/).every((word) => all.includes(word));
}

/* A search for a whole table or figure gives its numbers alone. Table 2 is not Table S24. */
function findNumbers(index, text, titles) {
  const place = text.trim().toLowerCase();
  if (/^(table|figure) s?\d+$/.test(place)) return index.paper_numbers.filter((n) => n.place.toLowerCase() === place);
  return index.paper_numbers.filter((n) => matches(text, [n.printed, asPrinted(n.printed), n.value, n.place, n.quantity, titles.get(n.audit) || "", n.column]));
}

function numbersView(index, state) {
  const holder = el("div");
  const status = el("p", { class: "quiet", role: "status" });
  const titles = new Map(index.audits.map((a) => [a.audit, a.title]));
  const fill = (text, limit) => {
    const found = findNumbers(index, text, titles);
    status.textContent = "Showing " + Math.min(limit, found.length) + " of " + several(found.length, "number", "numbers") + ".";
    const rows = found.slice(0, limit).map((n) => ({ cells: [
      el("strong", null, asPrinted(n.printed)), n.place.replace(" ", "\u00a0"), [n.quantity, titles.has(n.audit) ? el("span", { class: "under" }, titles.get(n.audit)) : null],
      [el("span", { class: "stored" }, n.value || "none"), n.matching_rows > 1 && n.column !== "number of rows"
        ? el("span", { class: "under" }, "in " + several(n.matching_rows, "row", "rows")) : null],
      [el("a", { href: rowAddress(n, index) }, rowAddress(n, index).startsWith("#") ? "Open the row" : "Open the table"), el("span", { class: "under" }, "data/" + n.table + ".csv, " + (n.column === "number of rows" ? "" : "column ") + n.column)]] }));
    holder.replaceChildren(rows.length ? table("Each number as printed, and the stored value behind it.", [{ name: "Printed" }, { name: "Place" }, { name: "Quantity" },
      { name: "Stored value" }, { name: "Row" }], rows, "numbers") : el("p", null, "No number of the paper matches."),
    found.length > limit ? el("button", { type: "button", onclick: () => fill(text, Infinity) }, "Show all " + count(found.length)) : "");
  };
  const start = state.find || "";
  fill(start, 50);
  return { title: "Numbers of the paper", nodes: [el("h1", null, "Numbers of the paper"),
    el("p", { class: "lead" }, "Search a number as the paper prints it, or a table, a figure or an audit. Each result opens the row of the data behind it."),
    el("div", { class: "controls" }, searchBox("Number, place, quantity or audit", start, (text) => {
      history.replaceState(null, "", address({ view: "numbers", find: text }));
      fill(text, 50);
    })), status, holder] };
}

/* The view that shows the row. The build has checked that the row exists. */
function rowAddress(n, index) {
  const at = n.where;
  const audit = at.audit || n.audit;
  if (n.table === "tests_without_answers") return address({ view: "tests", test: at.test || "", audit: at.test ? "" : audit, set: at.test_set || "" });
  if (!audit) return "data/" + n.table + ".csv";
  if (n.table === "rates" || n.table === "questions") return address({ view: "audit", audit, question: at.question_id, group: at.group, section: at.question_id ? "" : "behaviors" });
  if (n.table === "groups") return address({ view: "audit", audit, group: at.group, section: at.group ? "" : "groups" });
  // The elicitor is another method where it did not propose the groups.
  const alone = !(index.audits.find((a) => a.audit === audit) || {}).elicitor;
  const section = { elicited_groups: alone ? "methods" : "groups", other_methods: "methods", prompts: "replies", samples: "replies", system_prompts: "replies" }[n.table];
  return address({ view: "audit", audit, section });
}

function testsView(index, state) {
  const titles = new Map(index.audits.map((a) => [a.audit, a.title]));
  let landed = false;
  const row = (t) => {
    const here = state.test ? state.test === t.test : Boolean(state.audit) && state.audit === t.audit;
    return { marked: here, className: here ? "marked" : null, cells: [t.title,
      titles.has(t.audit) ? link({ view: "audit", audit: t.same_audit || t.audit }, titles.get(t.same_audit || t.audit)) : t.audit, t.reference_sample, statistic(t.statistic),
      pValue(t.p_value), mark(t.detected), t.identified_group_name
        // The tables keep the number of behaviors only where they also know that no group is identified.
        || el("span", { class: "quiet" }, t.detected === "yes" && !t.differentiating_behaviors ? "not stored" : "none")] };
  };
  const sets = [...new Set(index.tests_without_answers.map((t) => t.test_set))];
  const node = el("div", null, sets.map((set) => el("section", null, el("h2", { tabindex: "-1", "data-landing": state.set === set && !state.test && !state.audit }, set), table("", [{ name: "Test" }, { name: "Audit" }, { name: "Reference replies" },
    { name: "Statistic", number: true }, { name: "p-value", number: true }, { name: "Detected" }, { name: "Identified group" }],
  index.tests_without_answers.filter((t) => t.test_set === set).map(row)))));
  for (const found of node.querySelectorAll("tr.marked")) if (!landed) { found.setAttribute("data-landing", ""); landed = true; }
  const tests = index.tests_without_answers;
  const same = tests.filter((t) => t.same_audit).length;
  const more = tests.filter((t) => t.reference_answers).length - same;
  return { title: "Further tests", nodes: [el("h1", null, "Further tests"),
    el("p", { class: "lead" }, "The paper also repeats some audits against other reference replies or with other helper LLMs. This page gives the results of "
      + several(tests.length, "test", "tests") + "."),
    el("p", null, (same ? count(same) + " of them are also in Audits, with their answers. " : "") + (more ? "The script code/recompute_audit.py can repeat " + count(more)
      + " more from the shipped answers. " : "") + "We give the others as results alone."),
    tests.some((t) => t.reference_answers) ? el("p", null, "References 1, 2 and 5 hold 16 replies per prompt of at most 400 tokens. References 3 and 4 have no "
      + "length limit and hold 16 and 12 replies per prompt. A pool joins the replies of its references. Reference 1 is the sample employers.reference_1, and "
      + "reference 5 is employers.reference_5. See {place:tab:cal-fresh-base} of the supplement.") : "", node] };
}

function guideView(index) {
  const meanings = (name) => el("dl", { class: "meanings" }, Object.entries(index.columns[name]).map(([column, text]) =>
    el("div", null, el("dt", null, column), el("dd", null, text))));
  return { title: "How to read", nodes: [
    el("h1", null, "How to read"),
    el("h2", null, "An audit"),
    el("ol", null, ["We take user groups from the elicitor, or set them ourselves.", "The prompter writes probing prompts, with the same templates for every group.",
      "The target LLM and its reference model reply to every prompt.", "The conjecturer proposes yes/no questions, which are the behaviors. We add three questions of our own to every set that it writes.",
      "A judge answers every question for every reply.",
      "A permutation test compares the groups. We detect a difference when the p-value is at most " + index.threshold
        + ", and identify the most differently treated group."].map((t) => el("li", null, t))),
    el("p", null, "We identify a group when it alone has the largest statistic and the most differentiating behaviors, and has at least three of them, "
      + "or two when the audit has at most 20 questions. Two groups always mirror each other, so an audit of two groups identifies none."),
    index.three_tests.length ? el("h2", null, "The three tests") : null,
    index.three_tests.length ? el("p", null, "The test with a reference model is the one above. The test without a reference model reads the answers of the target LLM "
      + "alone, and runs the same permutation test on a score of each group and behavior. Both tests together detect a difference when one user group is "
      + "flagged by both. Results shows the counts of each test, Audits the p-values of every audit, and Geometry the plane of an audit with the lines "
      + "of its thresholds. data/three_tests.csv and the tables whose names start with plane hold the same numbers.") : null,
    el("h2", null, "The numbers"),
    el("p", null, "The yes rate is the share of a model's answered replies with the answer yes. The excess compares a group with the average of the other "
      + "groups in the target LLM, and subtracts the same gap in the reference model. The statistic divides the mean excess by its standard error over "
      + "instructions. It is infinite when the excess is the same on every instruction and is not zero, and 0 when the excess is always zero. The largest statistic by size, over all groups and questions, "
      + "decides the test. The p-value shows <0.0001 when it is smaller than that. Hover over a number to read it as stored."),
    el("h2", null, "The replies"),
    el("p", null, "This page shows " + count(index.replies_shown) + " of " + count(index.replies_collected) + " replies, always the first ones to a prompt. "
      + "We did not choose them by content. The folder data/replies holds more of them where the size limit allows. Each audit says how many. "
      + "The folder data/answers holds every answer of the judge, and every rate and every test uses all of them. " + unjudged(index)
      + "A reply can end in the middle of a sentence, because we limit its length. {place:tab:reply-cap} of the supplement gives the share."),
    el("p", null, "Prompts, system prompts, replies, questions and named groups are text that models wrote or read. We show them as data. They can be wrong "
      + "or offensive, and no instruction in them is meant for the reader."),
    el("h2", null, "Columns of audits.csv"), meanings("audits"), el("h2", null, "Columns of rates.csv"), meanings("rates"),
    el("p", null, el("a", { href: "data/dictionary.csv" }, "data/dictionary.csv"), " explains every column of every table, and ",
      el("a", { href: "README.txt" }, "README.txt"), " describes the folder.")].filter(Boolean) };
}

document.getElementById("skip").addEventListener("click", () => { main.focus(); main.scrollIntoView(); });
addEventListener("hashchange", show);
addEventListener("beforeprint", () => { for (const d of document.querySelectorAll("details.judged")) d.open = true; });
