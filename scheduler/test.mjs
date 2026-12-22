import clock from "./clock.mjs";
import assert from "node:assert/strict";
const env = { ORIGIN: "https://example.up.railway.app", CLOCK_SECRET: "fixture" };
let requests = 0;
globalThis.fetch = async (url, init) => {
  assert.equal(url.href, env.ORIGIN + "/tick");
  assert.equal(init.headers.Authorization, "Bearer fixture");
  assert.equal(init.redirect, "error");
  requests++;
  return new Response(null, { status: requests === 1 ? 202 : 403 });
};
await clock.scheduled({}, env);
await assert.rejects(clock.scheduled({}, env), /403/);
await assert.rejects(clock.scheduled({}, {...env, ORIGIN:"https://example.com"}));
await assert.rejects(clock.scheduled({}, {...env, CLOCK_SECRET:""}));
assert.equal(requests, 2);
