import { readdir, readFile, writeFile } from "node:fs/promises";
import { join, extname } from "node:path";
import { gzipSync, brotliCompressSync, constants } from "node:zlib";

const compressible = new Set([".html", ".js", ".css", ".svg", ".json"]);

async function compress(directory) {
  for (const item of await readdir(directory, { withFileTypes: true })) {
    const path = join(directory, item.name);
    if (item.isDirectory()) {
      await compress(path);
    } else if (compressible.has(extname(item.name))) {
      const data = await readFile(path);
      await Promise.all([
        writeFile(`${path}.gz`, gzipSync(data, { level: 9 })),
        writeFile(`${path}.br`, brotliCompressSync(data, {
          params: { [constants.BROTLI_PARAM_QUALITY]: 9 },
        })),
      ]);
    }
  }
}

await compress("dist");
