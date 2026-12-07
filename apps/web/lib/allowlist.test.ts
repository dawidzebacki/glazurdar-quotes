import assert from "node:assert/strict";
import { test } from "node:test";
import { isAllowed, parseAllowlist } from "./allowlist.ts";

test("parses commas, spaces, case and empty entries", () => {
  assert.deepEqual(parseAllowlist(" A@x.pl ,b@Y.pl,, ,C@z.pl,"), ["a@x.pl", "b@y.pl", "c@z.pl"]);
  assert.deepEqual(parseAllowlist(""), []);
  assert.deepEqual(parseAllowlist(undefined), []);
});

test("matches regardless of case and surrounding spaces", () => {
  const raw = "Dariusz@Example.pl, dawid@example.pl ,x@example.pl";
  assert.equal(isAllowed("DARIUSZ@example.PL", raw), true);
  assert.equal(isAllowed(" dawid@example.pl ", raw), true);
  assert.equal(isAllowed("other@example.pl", raw), false);
});

test("an empty list or an empty address never matches", () => {
  assert.equal(isAllowed("a@x.pl", ""), false);
  assert.equal(isAllowed("a@x.pl", " , ,"), false);
  assert.equal(isAllowed("", "a@x.pl,"), false);
  assert.equal(isAllowed(undefined, ",a@x.pl"), false);
  assert.equal(isAllowed("a@x.pl.evil.com", "a@x.pl"), false);
});
