import type { Root } from "mdast";
import type { Plugin } from "unified";

// `<!-- explainer: validation-gates -->` in a docs page marks where an interactive explainer goes. GitHub hides
// the comment. Here it becomes an empty <div id="explainer-validation-gates">, which survives the sanitizer;
// rehype-explainers (run after the sanitizer) fills it from src/data/validation-gates.json. A name with a
// folder (`ev/redelivery`) becomes the id `explainer-ev--redelivery`.
interface Node {
  type: string;
  value?: string;
  children?: Node[];
  data?: { hName?: string; hProperties?: Record<string, unknown>; hChildren?: unknown[] };
}

export const EXPLAINER_MARK = /^<!--\s*explainer:\s*([a-z0-9][a-z0-9/-]*)\s*-->$/;
export const slotId = (name: string) => `explainer-${name.replace(/\//g, "--")}`;
export const slotName = (id: string) => id.replace(/^explainer-/, "").replace(/--/g, "/");

export const remarkExplainers: Plugin<[], Root> = () => (tree) => {
  const walk = (node: Node) => {
    for (const child of node.children ?? []) {
      const m = child.type === "html" ? EXPLAINER_MARK.exec((child.value ?? "").trim()) : null;
      if (m) {
        child.type = "explainerSlot";
        child.data = { hName: "div", hProperties: { id: slotId(m[1] as string) }, hChildren: [] };
        continue;
      }
      walk(child);
    }
  };
  walk(tree as unknown as Node);
};

/** True when a Markdown body places at least one explainer (pages include the explainer script only then). */
export const hasExplainer = (body: string | undefined) => /<!--\s*explainer:/.test(body ?? "");
