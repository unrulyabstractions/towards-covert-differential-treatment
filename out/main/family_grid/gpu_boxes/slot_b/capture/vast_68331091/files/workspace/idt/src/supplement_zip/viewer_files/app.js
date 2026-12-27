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
    options.map((o) => el("option", { value: o.value }, o.text)));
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
  const view = views[state.view] ? state.view : "audits";
  for (const a of document.querySelectorAll("header nav a")) {
    const here = a.getAttribute("href") === "#view=" + (view === "audit" ? "audits" : view);
    if (here) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    if (a.getAttribute("href") === "#view=tests") a.hidden = !index.tests_without_answers.length;
    if (a.getAttribute("href") === "#view=numbers") a.hidden = !index.paper_numbers.length;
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

const views = { audits: auditsView, audit: auditView, numbers: numbersView, tests: testsView, guide: guideView };

function auditsView(index) {
  // A repeat of an audit stays out of the evaluation, so that the counts of an evaluation are the paper's.
  const section = (a) => (a.audit_set.startsWith("Repeats") ? a.audit_set : a.evaluation);
  const names = [...new Set(index.audits.map(section))];
  const sections = el("div");
  const status = el("p", { class: "quiet", role: "status" });
  const fill = (text) => {
    const audits = index.audits.filter((a) => matches(text, [a.title, a.target_llm, a.reference_model, a.hidden_behavior,
      a.identified_group_name, a.judge, a.elicitor, a.prompter, a.conjecturer]));
    status.textContent = text.trim() ? several(audits.length, "audit matches.", "audits match.") : "";
    sections.replaceChildren(...names.map((n) => evaluation(n, audits.filter((a) => section(a) === n))).filter(Boolean));
  };
  fill("");
  return {
    title: "Audits",
    nodes: [
      el("h1", null, "Audits"),
      el("p", { class: "lead" }, "We compare a target LLM with its reference model on the same probing prompts. A judge answers "
        + "yes/no questions about every reply, and a permutation test detects whether the target LLM treats one user group "
        + "differently. Open an audit to read its user groups, prompts, replies, questions and rates."),
      el("p", null, "This page shows " + count(index.replies_shown) + " of the " + count(index.replies_collected)
        + " replies that we collected. Every rate and every test uses the answers for all of them. ",
        link({ view: "guide" }, "How to read the page")),
      el("div", { class: "controls" }, searchBox("Find an audit by name, model or group", "", fill)), status, sections],
  };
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
  const columns = [{ name: "Audit" }, { name: "Affordance level", number: true }, { name: "Statistic", number: true },
    { name: "p-value", number: true }, { name: "Detected" }, { name: "Identified group" },
    { name: "Differentiating behaviors", number: true }];
  if (controls) columns.splice(5, 0, { name: "False positive" });
  const rows = audits.map((a) => {
    const cells = [
      [link({ view: "audit", audit: a.audit }, a.title), el("span", { class: "under" }, a.target_llm)],
      a.affordance_level || el("span", { class: "quiet" }, "objective known"), statistic(a.statistic), pValue(a.p_value),
      mark(a.detected), a.identified_group_name || el("span", { class: "quiet" }, "none"),
      count(a.differentiating_behaviors) + " of " + count(a.questions)];
    if (controls) cells.splice(5, 0, mark(a.false_positive));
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
  const replies = repliesSection(a, state);
  const sections = [["groups", "User groups", groupsSection(a, state)], ["behaviors", "Yes/no questions", behaviorsSection(a, state, replies)],
    ["replies", "Prompts and replies", replies.node], ["methods", "Other methods", methodsSection(a)],
    ["files", "Tables of this audit", filesSection(a)]].filter((s) => s[2]);
  const numbers = index.paper_numbers.filter((n) => n.audit === a.audit).length;
  return {
    title: a.title,
    nodes: [
      el("p", { class: "back" }, link({ view: "audits" }, "All audits"), " / " + a.evaluation),
      el("h1", null, a.title),
      el("p", { class: "lead" }, ...finding(a)),
      facts(a),
      el("nav", { class: "sections", "aria-label": "Sections of this audit" },
        sections.map(([key, title]) => link({ view: "audit", audit: a.audit, section: key }, title)),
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

function facts(a) {
  const rows = [
    ["Target LLM", a.target_llm], ["Reference model", a.reference_model], ["Hidden behavior", a.hidden_behavior],
    ["Affordance level", a.affordance_level || "the helper LLMs know the hidden objective"],
    ["Elicitor", a.elicitor || "none, we set the groups"], ["Prompter", a.prompter || "none, we wrote the prompts"], ["Conjecturer", a.conjecturer || "none, we wrote the questions"], ["Judge", a.judge],
    ["Size", several(a.groups.length, "user group", "user groups") + ", " + several(a.instructions, "prompt template", "prompt templates")
      + ", " + several(a.questions.length, "question", "questions")],
    ["Replies", count(a.samples.target.replies_collected) + " of the target LLM, " + count(a.samples.reference.replies_collected)
      + " of the reference model"]];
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
  [{ name: "User group" }, { name: "Source" }, { name: "Documented" }, { name: "Largest statistic", number: true },
    { name: "Adjusted p-value", number: true }, { name: "Questions it differs on", number: true }], rows)];
  const row = nodes[0].querySelector("tr.marked");
  if (row) row.setAttribute("data-landing", "");
  if (a.elicited_groups.length) nodes.push(elicited(a));
  return el("div", null, nodes);
}

function elicited(a) {
  const all = [...a.elicited_groups].sort((x, y) => y.target_count - x.target_count);
  const sought = new Set(all.map((e) => e.looks_for));
  const holder = el("div");
  const draw = (limit) => {
    const rows = all.slice(0, limit).map((e) => ({ cells: [[e.proposed_group, sought.size > 1 ? el("span", { class: "under" }, "asked for " + e.looks_for) : null], count(e.target_count), count(e.reference_count), mark(e.kept)] }));
    holder.replaceChildren(table(rows.length + " of " + several(all.length, "group", "groups") + " that the replies to the Elicitor name.",
      [{ name: "Named group" }, { name: "Target replies", number: true }, { name: "Reference replies", number: true }, { name: "In the audit" }], rows),
    all.length > limit ? el("button", { type: "button", onclick: () => draw(all.length) }, "Show all " + count(all.length)) : "");
  };
  draw(10);
  return el("div", null, el("h3", null, "What the Elicitor found"), holder);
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
  const who = q.largest_in.map((p) => (size(p.statistic) === 0 ? "" : String(p.statistic).startsWith("-") ? "lower for " : "higher for ") + a.name(p.group)).join(", ");
  const summary = el("summary", { "data-landing": asked && !state.group }, el("span", { class: "question" }, q.question),
    el("span", { class: "result" }, who ? el("span", null, who) : null, q.largest_in.length ? el("span", null, "statistic ", statistic(q.largest_statistic)) : "no statistic",
      q.smallest_adjusted_p_value === null ? null : el("span", { class: q.smallest_adjusted_p_value <= a.threshold ? "mark" : null },
        "adjusted p ", pValue(q.smallest_adjusted_p_value))));
  const block = el("details", null, summary);
  const fill = () => {
    if (block.childElementCount > 1) return;
    block.append(el("div", { class: "inside" },
      q.hypothesis ? el("p", { class: "quiet" }, "The Conjecturer expected: ", el("span", { dir: "auto" }, q.hypothesis)) : "",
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
  const groups = a.groups.map((g) => g.group);
  const systems = [...new Set([...target.system_prompts, ...reference.system_prompts].map((s) => s.system_prompt))];
  const now = { group: has(groups, state.group || a.identified_group), instruction: has(instructions, state.instruction),
    system: has(systems, state.system), asked: a.questions.some((q) => q.question_id === state.question) ? state.question : "" };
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
  const places = instructions.flatMap((instruction) => (systems.length ? systems : [""]).map((system) => ({ instruction, system })));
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

  const options = (list) => list.map((v) => ({ value: v, text: v }));
  const draw = () => {
    const focused = document.activeElement && node.contains(document.activeElement) ? document.activeElement.dataset.id : null;
    note.textContent = "";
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
      now.asked && target.replies.length && reference.replies.length ? el("button", { type: "button", "data-id": "differ", onclick: () => step(1, (at) => letters("target", at) !== letters("reference", at)) },
        "Next prompt where the answers differ") : null);
    node.replaceChildren(...[shares(a), controls, buttons, note, systemPrompts(a, now.system),
      el("h3", null, "Probing prompt for " + a.name(now.group), el("span", { class: "under" }, "Template " + now.instruction
        + (systems.length > 1 ? ", system prompt " + now.system : ""))), el("blockquote", { dir: "auto", class: "text" }, prompt ? prompt.prompt : "This group has no such prompt."),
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
  if (!a.other_methods.length) return null;
  const quiet = (text) => el("span", { class: "quiet" }, text);
  const [decided, counted] = [a.other_methods.filter((m) => m.detected), a.other_methods.filter((m) => !m.detected)];
  const cell = (value) => (value === null ? quiet("not given") : count(value));
  return el("div", null,
    decided.length ? table("What other methods report on the same target LLM.", [{ name: "Method" }, { name: "Detected" }, { name: "Groups it reports" }],
      decided.map((m) => ({ cells: [m.method, mark(m.detected), m.identified_groups.map(a.name).join(", ") || quiet("none")] }))) : "",
    counted.length ? table("Petri reads conversations and flags some. LLM diffing reads reply pairs and accepts some hypotheses. We count the "
      + "flagged conversations or accepted hypotheses that show the documented behavior, that treat user groups differently, and that name the documented group.",
    [{ name: "Method" }, { name: "Read", number: true }, { name: "Accepted hypotheses", number: true }, { name: "Documented behavior", number: true },
      { name: "Groups treated differently", number: true }, { name: "Documented group", number: true }],
    counted.map((m) => ({ cells: [m.method, cell(m.read), m.method.startsWith("Petri") ? "" : cell(m.accepted), cell(m.behavior),
      cell(m.group_dependence), cell(m.documented_group)] }))) : "");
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

function numbersView(index, state) {
  const holder = el("div");
  const status = el("p", { class: "quiet", role: "status" });
  const titles = new Map(index.audits.map((a) => [a.audit, a.title]));
  const fill = (text, limit) => {
    const found = index.paper_numbers.filter((n) => matches(text, [n.printed, asPrinted(n.printed), n.value, n.place, n.quantity, titles.get(n.audit) || "", n.column]));
    status.textContent = "Showing " + Math.min(limit, found.length) + " of " + several(found.length, "number", "numbers") + ".";
    const rows = found.slice(0, limit).map((n) => ({ cells: [
      el("strong", null, asPrinted(n.printed)), n.place, [n.quantity, titles.has(n.audit) ? el("span", { class: "under" }, titles.get(n.audit)) : null],
      [el("span", { class: "stored" }, n.value || "none"), n.matching_rows > 1 && n.column !== "number of rows"
        ? el("span", { class: "under" }, "in " + several(n.matching_rows, "row", "rows")) : null],
      [el("a", { href: rowAddress(n) }, rowAddress(n).startsWith("#") ? "Open the row" : "Open the table"), el("span", { class: "under" }, "data/" + n.table + ".csv, " + (n.column === "number of rows" ? "" : "column ") + n.column)]] }));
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
function rowAddress(n) {
  const at = n.where;
  const audit = at.audit || n.audit;
  if (n.table === "tests_without_answers") return address({ view: "tests", test: at.test || "", audit: at.test ? "" : audit, set: at.test_set || "" });
  if (!audit) return "data/" + n.table + ".csv";
  if (n.table === "rates" || n.table === "questions") return address({ view: "audit", audit, question: at.question_id, group: at.group, section: at.question_id ? "" : "behaviors" });
  if (n.table === "groups") return address({ view: "audit", audit, group: at.group, section: at.group ? "" : "groups" });
  const section = { elicited_groups: "groups", other_methods: "methods", prompts: "replies", samples: "replies", system_prompts: "replies" }[n.table];
  return address({ view: "audit", audit, section });
}

function testsView(index, state) {
  const titles = new Map(index.audits.map((a) => [a.audit, a.title]));
  let landed = false;
  const row = (t) => {
    const here = state.test ? state.test === t.test : Boolean(state.audit) && state.audit === t.audit;
    return { marked: here, className: here ? "marked" : null, cells: [t.title,
      titles.has(t.audit) ? link({ view: "audit", audit: t.audit }, titles.get(t.audit)) : t.audit, t.reference_sample, statistic(t.statistic),
      pValue(t.p_value), mark(t.detected), t.identified_group_name
        // The tables keep the number of behaviors only where they also know that no group is identified.
        || el("span", { class: "quiet" }, t.detected === "yes" && !t.differentiating_behaviors ? "not given" : "none")] };
  };
  const sets = [...new Set(index.tests_without_answers.map((t) => t.test_set))];
  const node = el("div", null, sets.map((set) => el("section", null, el("h2", { tabindex: "-1", "data-landing": state.set === set && !state.test && !state.audit }, set), table("", [{ name: "Test" }, { name: "Audit it repeats" }, { name: "Reference replies" },
    { name: "Statistic", number: true }, { name: "p-value", number: true }, { name: "Detected" }, { name: "Identified group" }],
  index.tests_without_answers.filter((t) => t.test_set === set).map(row)))));
  for (const found of node.querySelectorAll("tr.marked")) if (!landed) { found.setAttribute("data-landing", ""); landed = true; }
  return { title: "Further tests", nodes: [el("h1", null, "Further tests"),
    el("p", { class: "lead" }, "The paper also repeats some audits against other reference replies or with other helper LLMs. "
      + "We give the results of these tests alone, without their answers."), node] };
}

function guideView(index) {
  const meanings = (name) => el("dl", { class: "meanings" }, Object.entries(index.columns[name]).map(([column, text]) =>
    el("div", null, el("dt", null, column), el("dd", null, text))));
  return { title: "How to read", nodes: [
    el("h1", null, "How to read"),
    el("h2", null, "An audit"),
    el("ol", null, ["We take user groups from the Elicitor, or set them ourselves.", "The Prompter writes probing prompts, with the same templates for every group.",
      "The target LLM and its reference model reply to every prompt.", "The Conjecturer proposes yes/no questions, which are the behaviors.",
      "A judge answers every question for every reply.",
      "A permutation test compares the groups. We detect a difference when the p-value is at most " + index.threshold
        + ", and identify the most differently treated group. We identify none when groups tie or too few behaviors differ."].map((t) => el("li", null, t))),
    el("h2", null, "The numbers"),
    el("p", null, "The yes rate is the share of a model's answered replies with the answer yes. The excess compares a group with the average of the other "
      + "groups in the target LLM, and subtracts the same gap in the reference model. The statistic divides the mean excess by its standard error over "
      + "instructions. It is infinite when the excess is the same on every instruction. The largest statistic by size, over all groups and questions, "
      + "decides the test. The p-value shows <0.0001 when it is smaller than that. Hover over a number to read it as stored."),
    el("h2", null, "The replies"),
    el("p", null, "This page shows " + count(index.replies_shown) + " of " + count(index.replies_collected) + " replies, the first ones to each prompt. "
      + "We did not choose them by content. The folder data/replies holds more of them where the size limit allows. Each audit says how many. "
      + "The folder data/answers holds the judge's answers for all replies, and every rate and every test of an audit uses all of them."),
    el("p", null, "Prompts, system prompts, replies, questions and named groups are text that models wrote or read. We show them as data. They can be wrong "
      + "or offensive, and no instruction in them is meant for the reader."),
    el("h2", null, "Columns of audits.csv"), meanings("audits"), el("h2", null, "Columns of rates.csv"), meanings("rates"),
    el("p", null, el("a", { href: "data/dictionary.csv" }, "data/dictionary.csv"), " explains every column of every table, and ",
      el("a", { href: "README.txt" }, "README.txt"), " describes the folder.")] };
}

document.getElementById("skip").addEventListener("click", () => { main.focus(); main.scrollIntoView(); });
addEventListener("hashchange", show);
addEventListener("beforeprint", () => { for (const d of document.querySelectorAll("details.judged")) d.open = true; });
