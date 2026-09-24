import test from "node:test";
import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { pages, pagesFor, homeFor, safeNext } from "../src/app/navigation.js";
test("every role has a reachable homepage and every menu has a Vue view", () => {
  assert.equal(new Set(pages.map((p) => p.path)).size, pages.length);
  for (const role of ["user", "merchant", "admin"])
    assert.ok(pagesFor(role).some((p) => p.path === homeFor(role)));
  for (const page of pages)
    assert.ok(
      ["account", "commerce", "store"].some((group) =>
        existsSync(new URL(`../src/features/${group}/${page.view}.vue`, import.meta.url)),
      ),
      page.view,
    );
});
test("navigation enforces role boundaries", () => {
  assert.ok(
    pagesFor("user").every(
      (p) => !p.path.startsWith("/manage") && !p.path.startsWith("/system"),
    ),
  );
  assert.ok(pagesFor("merchant").every((p) => !p.path.startsWith("/system")));
  assert.ok(pagesFor("admin").some((p) => p.path === "/system/users"));
});
test("login return location cannot escape app or bypass role", () => {
  assert.equal(safeNext("/shop/orders/SC123", "user"), "/shop/orders/SC123");
  for (const path of [
    "https://evil.invalid",
    "//evil.invalid",
    "/system/users",
    "/unknown",
    "/shop/cart/not-real",
  ])
    assert.equal(safeNext(path, "user"), "/shop/home");
});
