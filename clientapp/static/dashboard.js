import { draw, layout } from "./graph.js";

const $ = id => document.getElementById(id);
const element = (tag, text) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
};
const options = (id, values) => $(id).replaceChildren(...values.map(value => new Option(value, value)));
const notify = (message, error = false) => {
  $("notice").hidden = !message;
  $("notice").className = error ? "error" : "";
  $("notice").textContent = message;
};
const handle = fn => async event => {
  event?.preventDefault();
  notify("");
  try { await fn(); } catch (error) { notify(error.message, true); }
};
const button = (label, fn) => {
  const node = element("button", label);
  node.onclick = handle(fn);
  return node;
};
const json = value => JSON.stringify(value, null, 2);
const seconds = value => value == null ? "—" : `${Number(value.toFixed(2))}s`;
const table = (headings, rows) => {
  const grid = element("table");
  const header = grid.insertRow();
  headings.forEach(label => header.append(element("th", label)));
  for (const cells of rows) {
    const row = grid.insertRow();
    for (const value of cells) row.insertCell().append(value ?? "—");
  }
  return grid;
};

let token, operator, page, templates, active, draft, selected, isDirty, busy;
let runs = [];
const uid = wf => wf?.metadata.uid;
const path = wf => `/workflows/${encodeURIComponent(wf.metadata.name)}`;
const terminal = wf => ["FINISHED", "FAILED"].includes(wf.status?.state);
const state = wf => wf.spec.paused && !terminal(wf) ? "PAUSED" : wf.status?.state || "QUEUED";

async function api(route, method = "GET", body, wf, binary = false) {
  const headers = { Authorization: `Bearer ${token}` };
  if (wf) headers["X-Workflow-UID"] = uid(wf);
  if (body !== undefined) {
    headers["Content-Type"] = body instanceof Blob ? "application/octet-stream" :
      typeof body === "string" ? "application/yaml" : "application/json";
    if (typeof body !== "string" && !(body instanceof Blob)) body = JSON.stringify(body);
  }
  const response = await fetch("/api/v1" + route, { method, body, headers, redirect: "error" });
  if (!response.ok) throw Error((await response.json()).error || `Request failed: ${response.status}`);
  if (binary) return response.blob();
  if (response.status !== 202) return response.json();
}

function save(name, data) {
  const link = element("a");
  link.download = name;
  link.href = URL.createObjectURL(data instanceof Blob ? data : new Blob([data], {type: "text/plain"}));
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

$("login").onsubmit = handle(async () => {
  token = $("token").value;
  const session = await api("/session");
  templates = (await api("/templates")).templates;
  operator = session.role === "operator";
  document.querySelectorAll("[data-write]").forEach(node => node.hidden = !operator);
  $("token").value = "";
  $("identity").textContent = `${session.namespace} · ${session.role}`;
  options("priority", session.priorities);
  options("draft-priority", session.priorities);
  options("draft-class", session.classes);
  options("template", Object.keys(templates).sort());
  $("template").onchange();
  resetDraft();
  $("login").hidden = true;
  $("workspace").hidden = $("logout").hidden = false;
  await navigate("runs");
});
$("logout").onclick = () => { token = null; location.reload(); };
document.querySelectorAll("[data-page]").forEach(tab => tab.onclick = handle(() => navigate(tab.dataset.page)));
$("refresh").onclick = handle(refresh);

async function navigate(target) {
  page = target;
  document.querySelectorAll("section").forEach(section => section.hidden = section.id !== page);
  document.querySelectorAll("[data-page]").forEach(tab => tab.classList.toggle("active", tab.dataset.page === page));
  $("refresh").hidden = page === "compose";
  $("freshness").textContent = "";
  await refresh();
}

async function refresh() {
  const view = page;
  if (!view || view === "compose") return;
  const data = await api(view === "runs" ? "/workflows" : "/" + view);
  if (view !== page) return;
  if (view === "runs") {
    runs = data.items;
    select(runs.find(wf => uid(wf) === uid(active)) || runs[0]);
  } else if (view === "network") {
    const rates = new Map(data.links.map(item => [item.source + ":" + item.target, item.mibPerSecond]));
    $("matrix").replaceChildren(element("p", `${data.nodes.length} workers · ${data.missing} missing directed links`),
      table(["From / To", ...data.nodes], data.nodes.map(source => [source, ...data.nodes.map(target =>
        source === target ? "·" : rates.get(source + ":" + target)?.toFixed(2) ?? "—")])));
  } else {
    const cards = element("div");
    cards.className = "metrics";
    for (const [label, value] of Object.entries({
      Runs: data.total, Retries: data.retries, "Timed runs": data.timedRuns,
      Median: seconds(data.medianSeconds), P95: seconds(data.p95Seconds),
      "Deadlines met": `${data.deadlinesMet} / ${data.deadlines}`,
    })) {
      const card = element("div", label);
      card.append(element("b", value));
      cards.append(card);
    }
    $("analytics").replaceChildren(cards, table(["State", "Runs"], Object.entries(data.states)),
      table(["Priority", "Runs"], Object.entries(data.priorities)),
      table(["Worker", "Tasks assigned"], Object.entries(data.placements)));
  }
  $("freshness").textContent = `Updated ${new Date().toLocaleTimeString()}`;
}

setInterval(async () => {
  if (document.hidden || busy || !page || page === "compose") return;
  busy = true;
  try { await refresh(); } catch (error) { $("freshness").textContent = `Stale · ${error.message}`; }
  finally { busy = false; }
}, 5000);

function list() {
  const query = $("filter").value.toLowerCase();
  const rows = [];
  for (const wf of runs) {
    const name = wf.metadata.name;
    const caption = `${state(wf)} · ${wf.spec.priority || "BATCH"} · ${wf.status?.tasksFinished || 0}/${wf.spec.tasks.length}`;
    if (!`${name} ${caption}`.toLowerCase().includes(query)) continue;
    const row = button(name, () => select(wf));
    row.className = "run" + (uid(wf) === uid(active) ? " active" : "");
    row.append(element("small", caption));
    rows.push(row);
  }
  $("workflows").replaceChildren(...rows);
}
$("filter").oninput = list;
$("settings").oninput = () => { isDirty = true; };

function select(wf) {
  if (uid(wf) !== uid(active)) {
    $("output").hidden = true;
    $("explain").replaceChildren();
    isDirty = false;
  }
  active = wf;
  list();
  $("empty").hidden = !!wf;
  $("run").hidden = !wf;
  if (!wf) return;
  const { metadata, spec, status = {} } = wf;
  $("title").textContent = metadata.name;
  const finished = status.tasksFinished || 0;
  $("progress").textContent = `${state(wf)} · ${spec.priority || "BATCH"} · ${finished}/${spec.tasks.length} finished · ` +
    `${status.tasksFailed || 0} failed · submitted ${new Date(metadata.creationTimestamp).toLocaleString()} ${status.message || ""}`;
  $("bar").max = spec.tasks.length;
  $("bar").value = finished;
  $("pause").textContent = spec.paused ? "Resume" : "Pause";
  $("pause").hidden = terminal(wf);
  $("delete").textContent = terminal(wf) ? "Delete record" : "Cancel & delete";
  $("settings").hidden = $("hint").hidden = !operator || terminal(wf);
  if (!isDirty) {
    $("priority").value = spec.priority || "BATCH";
    $("weight").value = spec.weight || 1;
    $("deadline").value = spec.deadlineSeconds ?? "";
  }
  const tasks = new Map((status.tasks || []).map(task => [task.name, task]));
  draw($("live-graph"), spec.tasks, tasks);
  $("tasks").replaceChildren(table(["Task", "State", "Node", "Attempts", "Runtime", "Output"], spec.tasks.map(item => {
    const task = tasks.get(item.name);
    const actions = element("div");
    if (task?.podName && operator) {
      actions.append(button("Results", () => output(wf, item.name, "results")),
        button("Logs", () => output(wf, item.name, "logs")));
    }
    return [item.name, task?.state || "WAITING", task?.nodeName || "—", task?.attempts || 0,
      seconds(task?.runtimeSeconds), actions];
  })));
}

async function update(changes) {
  const wf = active;
  await api(path(wf), "PATCH", changes, wf);
  if (uid(wf) === uid(active)) isDirty = false;
  await refresh();
}
$("pause").onclick = handle(() => update({ paused: !active.spec.paused }));
$("settings").onsubmit = handle(() => {
  const changes = {priority: $("priority").value, weight: $("weight").valueAsNumber};
  if ($("deadline").value) changes.deadlineSeconds = $("deadline").valueAsNumber;
  else if (active.spec.deadlineSeconds) throw Error("Supply a positive deadline to replace the existing deadline.");
  return update(changes);
});
$("delete").onclick = handle(async () => {
  const wf = active;
  if (!confirm(`Delete ${wf.metadata.name}, its pods and history? This cannot be undone.`)) return;
  await api(path(wf), "DELETE", undefined, wf);
  await refresh();
});
$("decisions").onclick = handle(async () => {
  const wf = active;
  const { items } = await api(path(wf) + "/decisions", "GET", undefined, wf);
  if (uid(active) !== uid(wf)) return;
  $("explain").replaceChildren(...items.reverse().map(item => {
    const node = element("details");
    node.append(element("summary", `${item.kind} · ${item.explanation}`), element("pre", json(item.detail)));
    return node;
  }));
  if (!items.length) $("explain").textContent = "No matching entries in the recent scheduler log.";
});

async function output(wf, task, type) {
  const base = `${path(wf)}/tasks/${encodeURIComponent(task)}`;
  const data = await api(`${base}/${type}`, "GET", undefined, wf);
  if (uid(active) !== uid(wf)) return;
  $("output").hidden = false;
  $("output-title").textContent = `${task} · ${type}`;
  $("body").textContent = data.logs ?? (Object.keys(data).length ? json(data) : "No result markers in the recent task log.");
  $("save-output").onclick = () => save(`${wf.metadata.name}-${task}-${type}.json`, json(data));
  $("artifact").hidden = !data.artifact;
  $("artifact").onclick = handle(async () => save(data.artifact,
    await api(`${base}/artifacts/${encodeURIComponent(data.artifact)}`, "GET", undefined, wf, true)));
  $("output").scrollIntoView({block: "nearest"});
}

function resetDraft(wf = {apiVersion: "ts.io/v1", kind: "Workflow", metadata: {name: ""}, spec: {tasks: []}}, text = "") {
  draft = wf;
  const spec = wf.spec;
  $("draft-name").value = wf.metadata.name;
  $("binary-input").value = "";
  $("draft-priority").value = spec.priority || "BATCH";
  $("draft-class").value = spec.workflowClass || "BATCH";
  $("draft-weight").value = spec.weight ?? 1;
  $("draft-deadline").value = spec.deadlineSeconds ?? "";
  $("retries").value = spec.retryLimit ?? 0;
  $("paused").checked = !!spec.paused;
  $("source").value = text;
  $("source").dataset.pending = "";
  $("task").value = $("fields").value = "";
  edit(spec.tasks[0]?.name);
}

function edit(name) {
  selected = draft.spec.tasks.find(item => item.name === name);
  draw($("draft-graph"), draft.spec.tasks, null, name, edit);
  $("inspector").hidden = !selected;
  if (!selected) return;
  $("selected").textContent = selected.name;
  const parents = selected.dependsOn || [];
  options("parent", draft.spec.tasks.map(task => task.name).filter(other =>
    other !== name && !parents.some(edge => edge.parent === other)));
  $("parents").replaceChildren(...parents.map(edge =>
    button(`× ${edge.parent} · ${edge.dependencyType || "DATA"} ${(edge.dataFields || []).join(", ")}`, () => {
      selected.dependsOn = parents.filter(parent => parent !== edge);
      edit(name);
    })));
}

$("template").onchange = () => {
  const info = templates[$("template").value];
  $("template-info").textContent = info ?
    `${info.taskClass} · ${info.cpuRequest} CPU · ${info.memoryRequest} · ${(info.compatibleNodeTypes || []).join(", ")}` :
    "Ask an administrator to install TaskTemplates.";
};
$("new").onclick = handle(() => { resetDraft(); return navigate("compose"); });
$("clear").onclick = handle(() => resetDraft());
$("sample").onclick = handle(() => resetDraft({
  apiVersion: "ts.io/v1", kind: "Workflow", metadata: {name: "linear-pipeline"},
  spec: {workflowClass: "PIPELINE", tasks: [
    {name: "ingest", template: "task-io"},
    {name: "stage", template: "task-mem", dependsOn: [{parent: "ingest", dataFields: ["generated_file_path"]}]},
    {name: "crunch", template: "task-cpu", dependsOn: [{parent: "stage", dataFields: ["processed_array_size"]}]},
  ]},
}));
$("copy").onclick = handle(() => {
  resetDraft({apiVersion: "ts.io/v1", kind: "Workflow", metadata: {name: active.metadata.name.slice(0, 58) + "-copy"},
    spec: structuredClone(active.spec)});
  return navigate("compose");
});
$("add").onsubmit = handle(() => {
  const name = $("task").value;
  if (!/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(name)) throw Error("Use lowercase letters, digits and internal dashes.");
  if (draft.spec.tasks.some(task => task.name === name)) throw Error("That task name is already in use.");
  draft.spec.tasks.push({name, template: $("template").value});
  $("task").value = "";
  edit(name);
});
$("remove").onclick = handle(() => {
  draft.spec.tasks = draft.spec.tasks.filter(task => task !== selected);
  for (const task of draft.spec.tasks) {
    if (task.dependsOn) task.dependsOn = task.dependsOn.filter(edge => edge.parent !== selected.name);
  }
  edit(draft.spec.tasks[0]?.name);
});
$("kind").onchange = () => { $("fields").disabled = $("kind").value === "EXECUTION"; };
$("link").onsubmit = handle(() => {
  const edge = {parent: $("parent").value, dependencyType: $("kind").value};
  if (edge.dependencyType === "DATA") edge.dataFields = $("fields").value.split(",").map(field => field.trim()).filter(Boolean);
  (selected.dependsOn ||= []).push(edge);
  try { layout(draft.spec.tasks); } catch (error) { selected.dependsOn.pop(); throw error; }
  $("fields").value = "";
  edit(selected.name);
});

async function validateDraft() {
  if ($("source").dataset.pending) throw Error("Load the edited YAML into the graph first.");
  draft.metadata.name = $("draft-name").value;
  Object.assign(draft.spec, {
    priority: $("draft-priority").value, workflowClass: $("draft-class").value,
    weight: $("draft-weight").valueAsNumber, retryLimit: $("retries").valueAsNumber, paused: $("paused").checked,
  });
  if ($("draft-deadline").value) draft.spec.deadlineSeconds = $("draft-deadline").valueAsNumber;
  else delete draft.spec.deadlineSeconds;
  const data = await api("/validate", "POST", draft);
  $("source").value = data.yaml;
  return data;
}
$("source").oninput = () => { $("source").dataset.pending = "true"; };
$("upload").onchange = handle(async () => {
  const file = $("upload").files[0];
  if (!file) return;
  if (file.size > 262144) throw Error("Maximum document size: 256 KiB.");
  $("source").value = await file.text();
  $("source").oninput();
  $("upload").value = "";
});
$("import").onclick = handle(async () => {
  const data = await api("/validate", "POST", $("source").value);
  resetDraft(data.workflow, data.yaml);
  notify("Validated. Review the graph before submitting.");
});
$("serialize").onclick = handle(async () => { await validateDraft(); notify("Graph validated and serialized."); });
$("export").onclick = handle(async () => {
  const { yaml, workflow } = await validateDraft();
  save(`${workflow.metadata.name}.yaml`, yaml);
});
$("submit").onclick = handle(async () => {
  $("submit").disabled = true;
  try {
    const { workflow } = await validateDraft();
    const input = $("binary-input").files[0];
    if (input && (!input.size || input.size > 67108864)) throw Error("Choose a nonempty input up to 64 MiB.");
    const paused = workflow.spec.paused;
    if (input) workflow.spec.paused = true;
    let created = await api("/workflows", "POST", workflow);
    if (input) {
      try {
        await api(`${path(created)}/input`, "PUT", input, created);
        if (!paused) created = await api(path(created), "PATCH", {paused: false}, created);
      } catch (error) {
        throw Error(`Created ${created.metadata.name} paused. Check the run before resuming: ${error.message}`);
      }
      $("binary-input").value = "";
    }
    select(created);
    $("filter").value = "";
    await navigate("runs");
    notify(`Submitted ${created.metadata.name}.`);
  } finally { $("submit").disabled = false; }
});
