const { chromium } = require(process.env.BENCH_PLAYWRIGHT || "playwright");
const assert = require("node:assert/strict");
(async () => {
  const b = await chromium.launch({
    executablePath: process.env.BENCH_CHROME || undefined,
    headless: true,
    args: [
      "--disable-background-networking",
      "--no-first-run",
      "--disable-extensions",
      "--no-proxy-server",
    ],
  });
  try {
    const mixed = process.argv[2] === "mixed";
    const order = Array(mixed ? 6 : 5).fill("web");
    let update = 0;
    for (let trial = 1; trial <= order.length; trial++) {
      const mode = order[trial - 1];
      const base = "http://127.0.0.1:" + process.argv[1];
      const context = await b.newContext({
        serviceWorkers: "block",
        viewport: { width: 1120, height: 800 },
      });
      const p = await context.newPage();
      let failures = [];
      p.on("response", (r) => {
        if (!r.ok()) failures.push(r.status());
      });
      p.on("request", (r) => {
        if (!r.url().startsWith(base + "/")) failures.push("unexpected origin");
      });
      p.on("requestfailed", () => failures.push("failed"));
      for (const phase of mixed
        ? [trial % 2 === 1 ? "light" : "loaded"]
        : trial % 2 === 0
          ? ["cold", "repeat"]
          : ["cold"]) {
        const extra =
          phase === "loaded"
            ? context.request
                .get(base + "/bulk", { timeout: 60000 })
                .then(
                  async (res) =>
                    res.ok() && (await res.body()).length === 131072,
                )
                .catch(() => false)
            : true;
        const r = await p.goto(base + "/page/" + phase + "-" + trial, {
          waitUntil: "load",
          timeout: 60000,
        });
        assert.equal(r.status(), 200);
        await p.waitForFunction(
          () => document.body.dataset.complete === "yes",
          null,
          { timeout: 45000 },
        );
        const metrics = await p.evaluate(() => {
          const nav = performance.getEntriesByType("navigation")[0],
            rr = performance
              .getEntriesByType("resource")
              .filter((e) => !e.name.startsWith("data:"));
          return {
            ttfb: Math.round(nav.responseStart),
            load: Math.round(nav.loadEventEnd),
            ready: Math.round(window.readyAt),
            paint: Math.round(
              performance.getEntriesByName("first-contentful-paint")[0]
                ?.startTime || 0,
            ),
            photos: [...document.images].filter(
              (x) => x.complete && x.naturalWidth > 0,
            ).length,
            parallel: Math.max(
              ...rr.map(
                (a) =>
                  rr.filter(
                    (b) =>
                      b.requestStart <= a.requestStart &&
                      b.responseEnd > a.requestStart,
                  ).length,
              ),
            ),
            css: getComputedStyle(document.body).backgroundColor,
            requests: rr.length,
            bytes: rr.reduce((n, r) => n + r.transferSize, nav.transferSize),
            fresh: document.querySelector("#live").textContent,
          };
        });
        assert.equal(await extra, true);
        assert.equal(metrics.photos, 6);
        assert.equal(metrics.css, "rgb(247, 246, 240)");
        assert.equal(metrics.requests, 9);
        assert.equal(metrics.fresh, "Update " + ++update);
        assert.deepEqual(failures, []);
        console.log(JSON.stringify({ mode, trial, phase, ...metrics }));
        await p.waitForTimeout(180);
      }
      await context.close();
    }
  } finally {
    await b.close();
  }
})().catch((e) => {
  console.error(
    "browser error",
    e.name,
    String(e.message).split("\n")[0].slice(0, 150),
  );
  process.exitCode = 1;
});
