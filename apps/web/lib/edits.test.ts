import assert from "node:assert/strict";
import { test } from "node:test";
import { editErrors, lineEditsBody, parseNum, qtyError, rateError } from "./edits.ts";

test("parses comma and dot, rejects garbage", () => {
  assert.equal(parseNum("1,5"), 1.5);
  assert.equal(parseNum(" 2.25 "), 2.25);
  assert.equal(parseNum(""), null);
  assert.equal(parseNum("abc"), null);
  assert.equal(parseNum("-3"), null);
});

test("quantity must be above 0, rate may be 0", () => {
  assert.ok(qtyError("0"));
  assert.ok(qtyError("-1"));
  assert.ok(qtyError(""));
  assert.equal(qtyError("0,5"), null);
  assert.equal(rateError("0"), null);
  assert.ok(rateError("x"));
});

test("the body holds only valid edits that differ from the shown line", () => {
  const lines = [
    { code: "a", qty: "2.00", unit_rate: "100.00" },
    { code: "b", qty: "1.00", unit_rate: "50.00" },
  ];
  const body = lineEditsBody(
    { a: { qty: "2", unit_rate: "120,5" }, b: { qty: "0", unit_rate: "50" }, gone: { qty: "3" } },
    lines,
  );
  assert.deepEqual(body, [{ code: "a", unit_rate: "120.5" }]);
  assert.deepEqual(editErrors({ b: { qty: "0" } }), ["Ilość musi być większa od 0."]);
  assert.deepEqual(editErrors({ a: { qty: "1" } }), []);
});
