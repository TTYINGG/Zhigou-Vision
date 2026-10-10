import test, { before, after } from "node:test";
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { requestJson } from "../src/shared/request-json.js";

let server, base;
before(async () => {
  server = createServer((req, res) => {
    if (req.url === "/html") { res.setHeader("content-type", "text/html"); res.end("<html>proxy</html>"); return; }
    if (req.url === "/empty") { res.writeHead(204); res.end(); return; }
    res.setHeader("content-type", "application/json");
    if (req.url === "/bad") { res.end("{broken"); return; }
    if (req.url === "/conflict") {
      res.writeHead(409); res.end(JSON.stringify({ error: "库存不足", error_code: "STOCK_INSUFFICIENT" })); return;
    }
    if (req.url === "/slow") { setTimeout(() => res.end('{"ok":true}'), 150); return; }
    if (req.url === "/slow-body") {
      res.writeHead(200); res.write('{"ok":'); setTimeout(() => res.end("true}"), 150); return;
    }
    if (req.url === "/upload") {
      const chunks = [];
      req.on("data", data => chunks.push(data));
      req.on("end", () => res.end(JSON.stringify({ contentType: req.headers["content-type"], body: Buffer.concat(chunks).toString() })));
      return;
    }
    res.end('{"ok":true}');
  });
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(async () => { server.closeAllConnections(); await new Promise(resolve => server.close(resolve)); });

test("valid JSON and explicit 204 response", async () => {
  assert.deepEqual(await requestJson(`${base}/ok`), { ok: true });
  assert.equal(await requestJson(`${base}/empty`), null);
});
test("HTML and malformed JSON are errors even with HTTP 200", async () => {
  for (const path of ["/html", "/bad"]) {
    await assert.rejects(requestJson(base + path), error => error.code === "INVALID_RESPONSE" && error.status === 200);
  }
});
test("business errors retain status, code and data", async () => {
  await assert.rejects(requestJson(`${base}/conflict`), error => error.status === 409 &&
    error.code === "STOCK_INSUFFICIENT" && error.message === "库存不足" && error.data.error === "库存不足");
});
test("timeout covers response headers and response body", async () => {
  for (const path of ["/slow", "/slow-body"]) {
    await assert.rejects(requestJson(base + path, { timeoutMs: 30 }), error => error.code === "TIMEOUT");
  }
});
test("caller abort is preserved", async () => {
  const controller = new AbortController();
  const pending = requestJson(`${base}/slow`, { signal: controller.signal });
  controller.abort();
  await assert.rejects(pending, error => error.name === "AbortError");
});
test("multipart body retains browser-generated boundary", async () => {
  const body = new FormData();
  body.append("file", new Blob(["real-image-bytes"], { type: "image/png" }), "test.png");
  const result = await requestJson(`${base}/upload`, { method: "POST", body });
  assert.match(result.contentType, /^multipart\/form-data; boundary=/);
  assert.match(result.body, /real-image-bytes/);
});
