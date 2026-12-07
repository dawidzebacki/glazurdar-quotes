import assert from "node:assert/strict";
import { test } from "node:test";
import { localModeEnabled, localUserEmail } from "./localmode.ts";

test("off unless LOCAL_MODE is exactly 1", () => {
  assert.equal(localModeEnabled({ AUTH_URL: "http://localhost:8080" }), false);
  assert.equal(localModeEnabled({ LOCAL_MODE: "0", AUTH_URL: "http://localhost:8080" }), false);
  assert.equal(localModeEnabled({ LOCAL_MODE: "true", AUTH_URL: "http://localhost:8080" }), false);
});

test("on only for localhost", () => {
  assert.equal(localModeEnabled({ LOCAL_MODE: "1", AUTH_URL: "http://localhost:8080" }), true);
  assert.equal(localModeEnabled({ LOCAL_MODE: "1", AUTH_URL: "http://127.0.0.1:8080" }), true);
});

test("never on for a real domain, a lookalike host or a missing URL", () => {
  assert.equal(localModeEnabled({ LOCAL_MODE: "1", AUTH_URL: "https://quotes.example.com" }), false);
  assert.equal(localModeEnabled({ LOCAL_MODE: "1", AUTH_URL: "http://localhost.evil.example" }), false);
  assert.equal(localModeEnabled({ LOCAL_MODE: "1", AUTH_URL: "http://evil.example/localhost" }), false);
  assert.equal(localModeEnabled({ LOCAL_MODE: "1" }), false);
  assert.equal(localModeEnabled({ LOCAL_MODE: "1", AUTH_URL: "not a url" }), false);
});

test("local user is the first allowed address", () => {
  assert.equal(localUserEmail(" Dariusz@x.pl , b@y.pl"), "dariusz@x.pl");
  assert.equal(localUserEmail(""), null);
  assert.equal(localUserEmail(undefined), null);
});
