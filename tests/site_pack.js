"use strict";
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const filename = path.resolve(__dirname, "../rootfs/usr/local/lib/meshtor/browser/bulletins.js");
const context = vm.createContext({btoa});
vm.runInContext(readFileSync(filename, "utf8"), context);
const {siteFiles} = context;

async function check() {
  const origin = "https://example.org";
  const token = "v1=" + "a".repeat(64);
  const pack = {format:"meshtor-site-1", origin, token, files:["Zg=="],
                action:"anything", public:true, updates:true, title:"from a file"};
  const select = (p, bytes = 200) => siteFiles([{
    name:"site.mtpack", size:bytes, text:async () => JSON.stringify(p)
  }], origin + "/");
  const result = JSON.parse(JSON.stringify(await select(pack)));
  assert.deepEqual(result, {files:pack.files, expectedToken:token});
  await assert.rejects(select({...pack, origin:origin + ".invalid"}), /origin/);
  await assert.rejects(select(pack, 1400001), /too large/);
  for (const p of [null, {}, {...pack, format:"other"}, {...pack, token:"wrong"},
                     {...pack, files:[{}]}, {...pack, files:Array(9).fill("Zg==")}]) {
    await assert.rejects(select(p), /valid MeshTor/);
  }
  const source = {name:"logo.png",size:1,arrayBuffer:async () => new Uint8Array([102]).buffer};
  const plain = await siteFiles([source], origin);
  assert.deepEqual(JSON.parse(JSON.stringify(plain)), {files:["Zg=="]});
  console.log("Site pack import and consent checks passed.");
}

check().catch(error => {console.error(error); process.exitCode = 1;});
