const svg = (name, attrs, label) => {
  const node = document.createElementNS("http://www.w3.org/2000/svg", name);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  if (label) node.textContent = label;
  return node;
};

export function layout(tasks) {
  const points = new Map();
  const columns = [];
  while (points.size < tasks.length) {
    const before = points.size;
    for (const task of tasks) {
      if (points.has(task.name)) continue;
      const parents = (task.dependsOn || []).map(edge => points.get(edge.parent));
      if (parents.some(parent => !parent)) continue;
      const column = Math.max(0, ...parents.map(parent => parent.column + 1));
      const row = columns[column] || 0;
      columns[column] = row + 1;
      points.set(task.name, { column, x: 6 + 228 * column, y: 6 + 86 * row });
    }
    if (before === points.size) throw Error("Check for a cycle, duplicate name or missing parent.");
  }
  return { points, width: columns.length * 228, height: Math.max(1, ...columns) * 86 };
}

const short = text => text.length > 19 ? text.slice(0, 18) + "…" : text;

export function draw(container, tasks, states, selected, onSelect) {
  if (!tasks.length) {
    container.textContent = "Add a task to start building your graph.";
    return;
  }
  const { points, width, height } = layout(tasks);
  const canvas = svg("svg", { width, height, "aria-label": "Task dependency graph" });
  for (const task of tasks) {
    const { x, y } = points.get(task.name);
    for (const edge of task.dependsOn || []) {
      const parent = points.get(edge.parent);
      const start = parent.x + 168, top = parent.y + 29, end = y + 29;
      const kind = edge.dependencyType || "DATA";
      const line = svg("path", { class: kind.toLowerCase(),
        d: `M${start},${top} C${start + 30},${top} ${x - 30},${end} ${x - 3},${end}` });
      line.append(svg("title", {}, `${edge.parent} → ${task.name} · ${kind} ${(edge.dataFields || []).join(", ")}`));
      canvas.append(line, svg("polygon", { points: `${x},${end} ${x - 8},${end - 4} ${x - 8},${end + 4}` }));
    }
  }
  for (const task of tasks) {
    const { x, y } = points.get(task.name);
    const label = states ? states.get(task.name)?.state || "WAITING" : task.template;
    const group = svg("g", { transform: `translate(${x},${y})`,
      class: states ? label : task.name === selected ? "selected" : "" });
    group.append(svg("title", {}, `${task.name} · ${task.template} ${states ? label : ""}`),
      svg("rect", { width: 168, height: 58, rx: 9 }),
      svg("text", { x: 10, y: 23 }, short(task.name)),
      svg("text", { x: 10, y: 43, class: "caption" }, short(label)));
    if (onSelect) {
      group.setAttribute("tabindex", "0");
      group.setAttribute("role", "button");
      group.onclick = () => onSelect(task.name);
      group.onkeydown = event => {
        if (["Enter", " "].includes(event.key)) { event.preventDefault(); onSelect(task.name); }
      };
    }
    canvas.append(group);
  }
  container.replaceChildren(canvas);
}
