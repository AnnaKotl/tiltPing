import clock from "./clock.mjs";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// Node accepts redirect: "error" even when the Workers compatibility date does not.
const config = readFileSync(new URL("./wrangler.toml", import.meta.url), "utf8");
const date = config.match(/^compatibility_date = "([\d-]+)"$/m)?.[1];
const flags = JSON.parse(config.match(/^compatibility_flags = (\[.*\])$/m)?.[1] ?? "[]");
assert.ok(date && (date >= "2026-12-22" || flags.includes("fetch_redirect_error")));
assert.ok(!flags.includes("no_fetch_redirect_error"));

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

const morning = "0 5,6 * * *";
assert.deepEqual(JSON.parse(config.match(/^crons = (\[.*\])$/m)[1]), ["17,47 * * * *", morning]);
for (const [date, utcHour] of [["2026-12-23", 6], ["2026-07-15", 5],
                               ["2026-03-29", 5], ["2026-10-25", 6]]) {
  const sent = [];
  for (const hour of [5, 6]) {
    globalThis.fetch = async () => {
      sent.push(hour);
      return new Response(null, {status: 202});
    };
    await clock.scheduled({cron: morning, scheduledTime: Date.parse(date + "T0" + hour + ":00Z")}, env);
  }
  assert.deepEqual(sent, [utcHour]);
}
