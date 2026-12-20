import fs from "node:fs";
import path from "node:path";

const target = path.resolve(
  "node_modules/@evidence-dev/core-components/dist/atoms/inputs/dropdown/Dropdown.svelte",
);
const source = fs.readFileSync(target, "utf8");
const next = source
  .replace("const DISPLAYED_OPTIONS = 5;", "const DISPLAYED_OPTIONS = 30;")
  .replace("const DISPLAYED_OPTIONS = 12;", "const DISPLAYED_OPTIONS = 30;");
if (next === source && !source.includes("const DISPLAYED_OPTIONS = 30;")) {
  throw new Error("Dropdown option cap was not found");
}
fs.writeFileSync(target, next);
