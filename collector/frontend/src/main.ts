type State = "open" | "decided" | "configured" | "ignored";

interface Package {
  package: string;
  state: State;
  place: string | null;
  suggested: string | null;
  kinds: string[];
  days: number;
  requests: number;
  uses: number;
  last: string;
  hosts: { name: string; days: number; configured: boolean }[];
}

interface View {
  hosts: { name: string; pushed_at: string | null }[];
  places: { name: string; hosts: string[] }[];
  packages: Package[];
}

const TABS: { state: State; label: string; empty: string }[] = [
  { state: "open", label: "To decide", empty: "Nothing to decide. New packages show up here after a host reports them." },
  { state: "decided", label: "To add", empty: "Nothing is waiting to be added to the configuration." },
  { state: "configured", label: "Configured", empty: "No package that was used ad hoc is configured yet." },
  { state: "ignored", label: "Ignored", empty: "No ignored packages." },
];

const byId = (id: string) => document.getElementById(id)!;
let view: View | null = null;
let tab: State = "open";

function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  props: Partial<HTMLElementTagNameMap[K]> = {},
  ...children: (Node | string)[]
): HTMLElementTagNameMap[K] {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...children);
  return e;
}

function ago(iso: string | null): string {
  if (!iso) return "never reported";
  const minutes = Math.round((Date.now() - Date.parse(iso)) / 60_000);
  if (minutes < 60) return `${Math.max(minutes, 0)} min ago`;
  if (minutes < 48 * 60) return `${Math.round(minutes / 60)} h ago`;
  return `${Math.round(minutes / 1440)} days ago`;
}

function showError(message: string): void {
  byId("error").textContent = message;
  byId("error").hidden = !message;
}

async function call(method: string, path: string, body?: unknown): Promise<Response> {
  const response = await fetch(path, {
    method,
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) throw new Error(`${response.status}: ${await response.text()}`);
  return response;
}

async function load(): Promise<void> {
  try {
    view = (await (await call("GET", "api/packages")).json()) as View;
    showError("");
    render();
  } catch (e) {
    showError(`Could not load the packages. ${e}`);
  }
}

async function decide(name: string, place: string | null | undefined): Promise<void> {
  const path = `api/decisions/${encodeURIComponent(name)}`;
  try {
    await (place === undefined ? call("DELETE", path) : call("PUT", path, { place }));
  } catch (e) {
    showError(`Could not save the choice for ${name}. ${e}`);
    return;
  }
  await load();
}

function actions(p: Package, places: View["places"]): HTMLElement {
  if (p.state !== "open") {
    const where = p.state === "ignored" ? "" : (p.place ?? "");
    const cell = el("div", { className: "actions" }, where);
    if (p.place || p.state === "ignored") {
      cell.append(el("button", { type: "button", textContent: "Undo", onclick: () => decide(p.package, undefined) }));
    }
    return cell;
  }
  const select = el("select", { ariaLabel: `Where ${p.package} goes` });
  for (const place of places) {
    select.append(el("option", { value: place.name, textContent: place.name, title: place.hosts.join(", ") }));
  }
  if (p.suggested) select.value = p.suggested;
  return el(
    "div",
    { className: "actions" },
    select,
    el("button", { type: "button", className: "primary", textContent: "Choose", onclick: () => decide(p.package, select.value) }),
    el("button", { type: "button", textContent: "Ignore", onclick: () => decide(p.package, null) }),
  );
}

function render(): void {
  if (!view) return;
  const { hosts, places, packages } = view;
  byId("hosts").replaceChildren(
    ...hosts.map((h) => el("li", {}, el("strong", { textContent: h.name }), ` ${ago(h.pushed_at)}`)),
  );
  byId("tabs").replaceChildren(
    ...TABS.map((t) => {
      const count = packages.filter((p) => p.state === t.state).length;
      return el("button", {
        type: "button",
        textContent: `${t.label} (${count})`,
        ariaPressed: String(t.state === tab),
        onclick: () => {
          tab = t.state;
          render();
        },
      });
    }),
  );
  const rows = packages
    .filter((p) => p.state === tab)
    .map((p) =>
      el(
        "tr",
        {},
        el("td", {}, el("span", { className: "name", textContent: p.package }), el("span", { className: "kinds", textContent: p.kinds.join(", ") })),
        el("td", {}, ...p.hosts.map((h) => el("span", { className: "chip", textContent: h.configured ? `${h.name} ✓` : h.name, title: `${h.days} days${h.configured ? ", configured here" : ""}` }))),
        el("td", { className: "num", textContent: String(p.days) }),
        el("td", { className: "num", textContent: String(p.requests) }),
        el("td", { className: "num", textContent: String(p.uses) }),
        el("td", { textContent: p.last }),
        el("td", {}, actions(p, places)),
      ),
    );
  const empty = TABS.find((t) => t.state === tab)!.empty;
  byId("packages").replaceChildren(
    ...(rows.length ? rows : [el("tr", {}, el("td", { colSpan: 7, className: "empty", textContent: empty }))]),
  );
}

void load();
