// Regenerate with python3 tools/wireframe.py. Exercise only the bundled preview.
const assert = require("node:assert/strict");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright-core");

async function test() {
  const browser = await chromium.launch({executablePath:process.env.CHROME, headless:true});
  try {
    const page = await browser.newPage({reducedMotion:"reduce"});
    const errors = [], remote = [];
    page.on("pageerror", err => errors.push(err.message));
    page.on("request", r => { if (!r.url().startsWith("file:")) remote.push(r.url()); });
    page.on("dialog", dialog => dialog.accept());
    await page.context().setOffline(true);
    page.setDefaultTimeout(3500);
    await page.goto(pathToFileURL(path.resolve(__dirname,"../out/meshtor-wireframe.html")).href);
    const click = id => page.click("#"+id);
    const select = (id,value) => page.selectOption("#"+id,String(value));
    const book = () => page.evaluate(() => structuredClone(state.studio));
    const artwork = () => page.locator("#proofArt").evaluate(async img => {
      await img.decode();
      return img.naturalWidth;
    });
    const code = "print1-112001-ffc270";
    const start = await book();
    for (const [width,height] of [[1280,800],[800,540],[680,480],[360,740],[320,568]]) {
      await page.setViewportSize({width,height});
      await click("openStudio");
      assert.equal(await artwork(),600);
      await select("paper",3);
      for (const tab of ["album","exchange","design"]) {
        await click(tab+"Tab");
        const overflow = await page.evaluate(() => ["studio","plateEditor", "proof"].map(id => {
          const el = document.getElementById(id);
          return Math.max(0,el.scrollWidth-el.clientWidth);
        }));
        assert.deepEqual(overflow,[0,0,0],width+" "+tab);
      }
      await page.keyboard.press("Escape");
    }
    assert.deepEqual(await book(),start);
    await page.setViewportSize({width:1100,height:760});
    await click("openStudio");
    await click("albumTab");
    await click("collect");
    await page.waitForFunction(() => state.studio.collect);
    await page.locator("#albumList button").first().click();
    assert.equal(await page.inputValue("#destinationLook"),"web");
    await page.locator("#printSets button").nth(1).click();
    for (const selector of [".pressHead nav", "#printSets"]) {
      const selected = page.locator(selector + " button[aria-pressed=true]");
      assert.deepEqual(await selected.evaluate(button => {
        const s = getComputedStyle(button);
        return [s.borderTopWidth, s.borderBottomWidth, s.fontWeight];
      }), ["0px", "0px", "700"]);
    }
    assert.equal(await artwork(),600);
    await click("saveLook");
    assert.deepEqual((await book()).earned,["web"]);
    assert.equal((await book()).looks.web,code);
    assert.equal(await page.getAttribute("body","data-rows"),"");
    await click("openStudio");
    await click("albumTab");
    await page.locator("#albumList button").first().click();
    await page.waitForFunction(() => state.studio.pin === "web");
    await click("exchangeTab");
    assert.equal(await page.inputValue("#exportCode"),code);
    await page.fill("#importCode","<img src=bad>");
    await click("tryPrint");
    assert.match(await page.textContent("#pressStatus"),/invalid/);
    assert.equal(await page.inputValue("#exportCode"),code);
    await page.fill("#importCode",code);
    await click("tryPrint");
    await select("destinationLook","mail");
    await select("face",0);
    await page.fill("#ink","#111111");
    assert.equal(await page.isDisabled("#saveLook"),true);
    await page.fill("#ink","#efcd8a");
    await click("saveLook");
    const saved = await book();
    assert.equal(saved.looks.web,code);
    assert.equal(saved.looks.mail,"print1-110001-efcd8a");
    assert.deepEqual(saved.earned,["web","mail","remix"]);
    await select("switcher","local");
    await click("openStudio");
    assert.equal(await page.inputValue("#destinationLook"),"local");
    await page.locator("#printSets button").nth(2).click();
    await click("exchangeTab");
    await click("showPostcard");
    const publicCard = await page.textContent("#postcardFace");
    assert.match(publicCard,/print1-220210-d5e87f/);
    assert.doesNotMatch(publicCard,/Orchard|garden|✦/);
    await click("backToPrint");
    await click("designTab");
    await click("saveLook");
    assert.deepEqual(await book(),saved);
    assert.equal(await page.evaluate(() => state.localLook),"print1-220210-d5e87f");
    assert.equal(await page.evaluate(() => state.doc.pages["style.mesh"]),undefined);
    await click("openStudio");
    await click("exchangeTab");
    await click("sharePrint");
    assert.deepEqual(await page.evaluate(() => state.doc.pages["style.mesh"]),
      {label:"Internet style",body:"print1-220210-d5e87f"});
    // A signed page is a suggestion. Never let another Internet auto-style the reader.
    await click("visitorPreview");
    assert.equal(await page.getAttribute("body","data-rows"),"");
    await click("hostPrint");
    assert.equal(await page.inputValue("#scene"),"2");
    await click("closeStudio");
    assert.deepEqual(await book(),saved);
    await click("hostPrint");
    await click("saveLook");
    assert.equal(await page.getAttribute("body","data-rows"),null);
    assert.equal(await page.evaluate(() => state.web),false);
    await click("openStudio");
    await page.fill("#ink","#ffffff");
    await page.evaluate(async () => {demo.peers++; await refresh();});
    assert.equal(await page.inputValue("#ink"),"#ffffff");
    await page.evaluate(async () => {resetPreview();await refresh();});
    assert.equal(await page.isVisible("#studio"),false);
    assert.equal(await page.getAttribute("body","data-rows"),"");
    await page.evaluate(async () => {demo.access=[true,true];await refresh();});
    assert.equal(await page.getAttribute("body","data-print"),null);
    assert.equal(await page.isVisible("#frontPrint"),false);
    await page.evaluate(async () => {demo.access=[false,false];await refresh();});
    await click("openStudio");
    await click("albumTab");
    await click("clearAlbum");
    await page.waitForFunction(() => !state.studio.collect);
    await click("designTab");
    await select("destinationLook","set");
    await click("restoreLook");
    assert.deepEqual(await book(),start);
    assert.equal(await page.getAttribute("body","data-print"),null);
    await page.goto(pathToFileURL(path.resolve(__dirname,"../out/meshtor-studio.html")).href);
    await page.waitForSelector("#studio[open]");
    assert.equal(await artwork(),600);
    assert.deepEqual(errors,[]);
    assert.deepEqual(remote,[]);
    console.log("Studio layouts, stamps, remix, visitor consent, per-Internet styles and reset passed offline.");
  } finally {
    await browser.close();
  }
}
test().catch(error => {console.error(error); process.exitCode=1;});
