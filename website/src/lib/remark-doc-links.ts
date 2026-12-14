import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import type { Root } from "mdast";
import type { Plugin } from "unified";
import { site } from "./site";

// Rewrites relative links between Markdown files in the docs folder (e.g. `../guides/release.md#3-what`) to site
// routes (`/docs/guides/release/#3-what`), so the same Markdown works on GitHub and on the site.
const docsRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../../docs");
const repoRoot = path.resolve(docsRoot, "..");
const siteBase = process.env.SITE_BASE ?? "/";
const basePrefix = siteBase === "/" ? "" : `/${siteBase.replace(/^\/+|\/+$/g, "")}`;

interface LinkNode {
  type: string;
  url?: string;
  children?: unknown[];
}

export function docRoute(filePath: string): string | undefined {
  const relative = path.relative(docsRoot, filePath);
  if (!relative || relative.startsWith("..") || path.isAbsolute(relative)) return undefined;
  if (!relative.toLowerCase().endsWith(".md")) return undefined;
  const route = relative.replace(/\\/g, "/").replace(/(^|\/)index\.md$/i, "$1").replace(/\.md$/i, "");
  return `/docs/${route}${route && !route.endsWith("/") ? "/" : ""}`;
}

// A relative link to a file elsewhere in the repository (for example `../benchmarks/README.md`) has no page on the
// site, so it points at the file on GitHub instead. Only files that exist are rewritten.
export function repoBlob(filePath: string): string | undefined {
  const relative = path.relative(repoRoot, filePath);
  if (!relative || relative.startsWith("..") || path.isAbsolute(relative)) return undefined;
  if (!existsSync(filePath)) return undefined;
  return `${site.repo}/blob/main/${relative.replace(/\\/g, "/")}`;
}

// Files under docs/assets/ (generated figures and walkthroughs) are copied to /docs-assets/ by
// scripts/sync-assets.mjs, so an image of, or a link to, one of them points there.
const assetsRoot = path.join(docsRoot, "assets");
export function assetRoute(filePath: string): string | undefined {
  const relative = path.relative(assetsRoot, filePath);
  if (!relative || relative.startsWith("..") || path.isAbsolute(relative)) return undefined;
  if (!existsSync(filePath)) return undefined;
  return `${basePrefix}/docs-assets/${relative.replace(/\\/g, "/")}`;
}

const isRelative = (url: string) => !/^(?:[a-z][a-z\d+.-]*:|\/|#)/i.test(url);

export const remarkDocLinks: Plugin<[], Root> = () => (tree, file) => {
  const source = file.history[0];
  if (!source || !path.isAbsolute(source) || !docRoute(source)) return;

  const walk = (node: LinkNode) => {
    if (!Array.isArray(node.children)) return;
    for (const child of node.children as LinkNode[]) {
      const asset =
        (child.type === "image" || child.type === "link" || child.type === "definition") &&
        typeof child.url === "string" &&
        isRelative(child.url)
          ? assetRoute(path.resolve(path.dirname(source), child.url.split("#")[0] ?? ""))
          : undefined;
      if (asset) {
        child.url = asset;
        walk(child);
        continue;
      }
      if (
        (child.type === "link" || child.type === "definition") &&
        typeof child.url === "string" &&
        !/^(?:[a-z][a-z\d+.-]*:|\/|#)/i.test(child.url)
      ) {
        const [pathname, ...fragment] = child.url.split("#");
        const target = path.resolve(path.dirname(source), pathname ?? "");
        const hash = fragment.length ? `#${fragment.join("#")}` : "";
        const route = docRoute(target);
        if (route) child.url = `${basePrefix}${route}${hash}`;
        else {
          const blob = repoBlob(target);
          if (blob) child.url = `${blob}${hash}`;
        }
      }
      walk(child);
    }
  };
  walk(tree as unknown as LinkNode);
};
