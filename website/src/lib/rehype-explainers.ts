import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import type { Element, ElementContent, Root } from "hast";
import type { Plugin } from "unified";
import { slotName } from "./remark-explainers";

// Fills each <div id="explainer-NAME"> (see remark-explainers.ts) with an explainer built from
// src/data/NAME.json, the recorded real runs that scripts/docs_figures/ writes. Runs after the sanitizer: the
// markup comes from our own data files, never from page text. The explainer only steps through recorded
// results; nothing here computes a domain answer.
//
// Without JavaScript every scenario and every step is shown in order (the complete record). With JavaScript,
// components/Explainers.astro turns it into a scenario picker and a stepper.

const dataDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../data");

export interface Row {
  label: string;
  value: string;
  tone?: "ok" | "fail" | "wait" | "focus" | "info";
  note?: string;
}
export interface Step {
  title: string;
  text: string;
  rows?: Row[];
  output?: string;
  outputLabel?: string;
}
export interface Scenario {
  id: string;
  label: string;
  summary: string;
  input?: string;
  inputLabel?: string;
  steps: Step[];
}
export interface StepperData {
  kind: "stepper";
  title: string;
  intro: string;
  source: string;
  rowsLabel?: [string, string];
  scenarios: Scenario[];
}
export interface FinderData {
  kind: "finder";
  title: string;
  intro: string;
  source: string;
  columns: string[];
  rows: string[][];
  filterColumn: number;
  codeColumns?: number[];
}
export type ExplainerData = StepperData | FinderData;

type Child = ElementContent | string | null | undefined | false;
const h = (tagName: string, properties: Record<string, unknown> = {}, ...children: (Child | Child[])[]): Element => ({
  type: "element",
  tagName,
  properties: properties as Element["properties"],
  children: children
    .flat()
    .filter((c): c is ElementContent | string => c !== null && c !== undefined && c !== false)
    .map((c) => (typeof c === "string" ? { type: "text", value: c } : c)),
});

export function loadExplainer(name: string): ExplainerData {
  return JSON.parse(readFileSync(path.join(dataDir, `${name}.json`), "utf-8")) as ExplainerData;
}

const TONE_LABEL: Record<string, string> = { ok: "passed", fail: "refused", wait: "waiting", focus: "now", info: "" };

function rows(step: Step, labels: [string, string]): Element | null {
  if (!step.rows?.length) return null;
  return h(
    "table",
    { className: ["explainer-rows"] },
    h("thead", {}, h("tr", {}, h("th", { scope: "col" }, labels[0]), h("th", { scope: "col" }, labels[1]))),
    h(
      "tbody",
      {},
      step.rows.map((r) =>
        h(
          "tr",
          { className: [`tone-${r.tone ?? "info"}`] },
          h("th", { scope: "row" }, h("span", { className: ["explainer-dot"], ariaHidden: "true" }), r.label),
          h(
            "td",
            {},
            h("code", {}, r.value),
            r.tone && TONE_LABEL[r.tone] ? h("span", { className: ["sr-only"] }, ` (${TONE_LABEL[r.tone]})`) : null,
            r.note ? h("span", { className: ["explainer-note"] }, r.note) : null,
          ),
        ),
      ),
    ),
  );
}

function stepper(name: string, d: StepperData): Element {
  const labels = d.rowsLabel ?? ["Check", "Result"];
  return h(
    "section",
    { className: ["explainer", "explainer-stepper"], dataExplainer: name, ariaLabel: d.title },
    h(
      "div",
      { className: ["explainer-head"] },
      h("p", { className: ["explainer-kicker"] }, "Step through recorded runs"),
      h("p", { className: ["explainer-title"] }, d.title),
      h("p", { className: ["explainer-intro"] }, d.intro),
    ),
    h(
      "div",
      { className: ["explainer-picker"], role: "group", ariaLabel: "Scenario", hidden: true },
      d.scenarios.map((s, i) =>
        h("button", { type: "button", dataScenario: String(i), ariaPressed: i === 0 ? "true" : "false" }, s.label),
      ),
    ),
    d.scenarios.map((s, i) =>
      h(
        "div",
        { className: ["explainer-scn"], dataScenario: String(i) },
        h("p", { className: ["explainer-scn-label"] }, s.label),
        h("p", { className: ["explainer-summary"] }, s.summary),
        s.input
          ? h(
              "details",
              { className: ["explainer-input"] },
              h("summary", {}, `Input: ${s.inputLabel ?? "document"}`),
              h("pre", {}, h("code", {}, s.input)),
            )
          : null,
        h(
          "ol",
          { className: ["explainer-rail"], hidden: true, ariaLabel: "Steps" },
          s.steps.map((st, j) =>
            h("li", {}, h("button", { type: "button", dataStep: String(j) }, h("span", { className: ["n"] }, String(j + 1)), st.title)),
          ),
        ),
        h(
          "ol",
          { className: ["explainer-steps"] },
          s.steps.map((st, j) =>
            h(
              "li",
              { className: ["explainer-step"], dataStep: String(j) },
              h("p", { className: ["explainer-step-title"] }, `${j + 1}. ${st.title}`),
              h("p", { className: ["explainer-step-text"] }, st.text),
              rows(st, labels),
              st.output
                ? h(
                    "figure",
                    { className: ["explainer-out"] },
                    h("figcaption", {}, st.outputLabel ?? "Real output"),
                    h("pre", {}, h("code", {}, st.output)),
                  )
                : null,
            ),
          ),
        ),
      ),
    ),
    h(
      "div",
      { className: ["explainer-nav"], hidden: true },
      h("button", { type: "button", dataMove: "-1" }, "← Back"),
      h("span", { className: ["explainer-pos"], ariaLive: "polite" }, ""),
      h("button", { type: "button", dataMove: "1" }, "Next →"),
    ),
    h("p", { className: ["explainer-source"] }, d.source),
  );
}

function finder(name: string, d: FinderData): Element {
  const families = [...new Set(d.rows.map((r) => r[d.filterColumn] ?? ""))].sort();
  return h(
    "section",
    { className: ["explainer", "explainer-finder"], dataExplainer: name, ariaLabel: d.title },
    h(
      "div",
      { className: ["explainer-head"] },
      h("p", { className: ["explainer-kicker"] }, "Search the real table"),
      h("p", { className: ["explainer-title"] }, d.title),
      h("p", { className: ["explainer-intro"] }, d.intro),
    ),
    h(
      "div",
      { className: ["explainer-filters"], hidden: true },
      h(
        "label",
        {},
        "Search ",
        h("input", { type: "search", dataFind: "text", placeholder: "code, word or message", autocomplete: "off" }),
      ),
      h(
        "label",
        {},
        `${d.columns[d.filterColumn]} `,
        h(
          "select",
          { dataFind: "family" },
          h("option", { value: "" }, "all"),
          families.map((f) => h("option", { value: f }, f)),
        ),
      ),
      h("span", { className: ["explainer-count"], ariaLive: "polite" }, `${d.rows.length} of ${d.rows.length}`),
    ),
    h(
      "div",
      { className: ["explainer-table"] },
      h(
        "table",
        {},
        h("thead", {}, h("tr", {}, d.columns.map((c) => h("th", { scope: "col" }, c)))),
        h(
          "tbody",
          {},
          d.rows.map((r) =>
            h(
              "tr",
              { dataFamily: r[d.filterColumn] ?? "" },
              r.map((cell, i) => h("td", {}, d.codeColumns?.includes(i) ? h("code", {}, cell) : cell)),
            ),
          ),
        ),
      ),
    ),
    h("p", { className: ["explainer-source"] }, d.source),
  );
}

export function buildExplainer(name: string): Element {
  const d = loadExplainer(name);
  return d.kind === "finder" ? finder(name, d) : stepper(name, d);
}

export const rehypeExplainers: Plugin<[], Root> = () => (tree) => {
  const walk = (node: Root | Element) => {
    node.children.forEach((child, i) => {
      if (child.type !== "element") return;
      const id = typeof child.properties?.id === "string" ? child.properties.id : "";
      if (child.tagName === "div" && id.startsWith("explainer-") && child.children.length === 0) {
        node.children[i] = buildExplainer(slotName(id));
        return;
      }
      walk(child);
    });
  };
  walk(tree);
};
