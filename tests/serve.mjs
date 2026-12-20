#!/usr/bin/env node
/** Lokale Vorschau unter http://127.0.0.1:8765/regensburg-pulse/ */
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "web");
const base = "/regensburg-pulse";
const port = Number(process.env.PORT || 8765);
const mime = {
  ".html": "text/html; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".webmanifest": "application/manifest+json; charset=utf-8",
  ".png": "image/png",
  ".svg": "image/svg+xml",
  ".ico": "image/x-icon",
};

http
  .createServer((req, res) => {
    try {
      const pathname = decodeURIComponent(new URL(req.url || "/", "http://127.0.0.1").pathname);
      if (pathname === "/") {
        res.writeHead(302, { Location: `${base}/` }).end();
        return;
      }
      if (!pathname.startsWith(`${base}/`)) {
        res.writeHead(404).end("Not found");
        return;
      }
      let relative = pathname.slice(base.length).replace(/^\/+/, "");
      if (!relative || relative.endsWith("/")) relative += "index.html";
      const file = path.resolve(root, relative);
      if (!file.startsWith(root + path.sep) || !fs.existsSync(file) || !fs.statSync(file).isFile()) {
        res.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" }).end("Not found");
        return;
      }
      res.writeHead(200, {
        "Content-Type": mime[path.extname(file)] || "application/octet-stream",
        "Cache-Control": "no-cache",
      });
      fs.createReadStream(file).pipe(res);
    } catch (error) {
      res.writeHead(500).end(error instanceof Error ? error.message : "Fehler");
    }
  })
  .listen(port, "127.0.0.1", () => console.log(`Vorschau: http://127.0.0.1:${port}${base}/`));
