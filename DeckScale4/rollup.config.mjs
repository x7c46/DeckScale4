import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import resolve from "@rollup/plugin-node-resolve";
import typescript from "@rollup/plugin-typescript";
import externalGlobals from "rollup-plugin-external-globals";

const ROOT = path.dirname(fileURLToPath(import.meta.url));
const manifest = JSON.parse(fs.readFileSync(path.join(ROOT, "plugin.json"), "utf-8"));

function deckyManifestPlugin() {
  const virtualId = "\0@decky/manifest";
  return {
    name: "decky-manifest",
    resolveId(id) {
      if (id === "@decky/manifest") return virtualId;
      if (id === "@decky/api") return path.join(ROOT, "third_party", "decky-api", "dist", "index.js");
      return null;
    },
    load(id) {
      if (id === virtualId) {
        return `export default ${JSON.stringify({ name: manifest.name })};`;
      }
      return null;
    },
  };
}

export default {
  input: "src/index.tsx",
  external: ["react", "react/jsx-runtime", "@decky/ui"],
  plugins: [
    deckyManifestPlugin(),
    resolve({ extensions: [".ts", ".tsx", ".js", ".jsx"] }),
    typescript({ tsconfig: "./tsconfig.json", noEmit: false, declaration: false }),
    externalGlobals({
      react: "SP_REACT",
      "react/jsx-runtime": "SP_JSX",
      "@decky/ui": "DFL",
    }),
  ],
  output: {
    file: "dist/index.js",
    format: "es",
    exports: "auto",
    sourcemap: false,
  },
};
