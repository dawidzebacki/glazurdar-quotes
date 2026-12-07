import assert from "node:assert/strict";
import { test } from "node:test";
import { money, pln, qty } from "./format.ts";

// The same cases as services/core/tests (core.render.format.money / qty).
test("money groups thousands like the PDF", () => {
  assert.equal(money("6300"), "6 300,00");
  assert.equal(money("9650"), "9 650,00");
  assert.equal(money(1234567.5), "1 234 567,50");
  assert.equal(money(950), "950,00");
  assert.equal(money(-500), "-500,00");
  assert.equal(pln("6300"), "6 300,00 zł");
});

test("qty uses a comma and drops trailing zeros", () => {
  assert.equal(qty("4.79"), "4,79");
  assert.equal(qty("2.00"), "2");
  assert.equal(qty("12.50"), "12,5");
});
