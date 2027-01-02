// Optional offline interaction test. Run tools/wireframe.py first.
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

async function test() {
  const browser = await chromium.launch({executablePath:process.env.CHROME,headless:true});
  try {
    const page = await browser.newPage({reducedMotion:"reduce"});
    const errors = [], requests = [];
    page.on("pageerror",e => errors.push(e.message));
    page.on("request",r => { if (!r.url().startsWith("file:")) requests.push(r.url()); });
    await page.context().setOffline(true);
    const ui = path.resolve(__dirname,"../out/meshtor-wireframe.html");
    await page.goto(pathToFileURL(ui).href);
    page.setDefaultTimeout(2500);
    await page.waitForSelector(".site");
    const globe = page.locator("#home svg");
    await globe.waitFor({state:"visible"});
    assert.equal(await page.locator("body").getAttribute("data-theme"),"Standard");
    for (const [width,height] of [[1280,800],[800,540],[360,740],[320,568]]) {
      await page.setViewportSize({width,height});
      await page.evaluate(()=>document.fonts.ready);
      const overflow = await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
      assert.equal(overflow,0,`Overflow at ${width}`);
      for (const [id, title] of [["publishAssets","Share public site assets"],["publishGlobal","Publish on Global"],["create","Create Internet"]]) {
        await page.click("#"+id);
        assert.equal(await page.textContent("#caption"),title);
        await page.waitForSelector("#popup[open] [name=title]");
        assert.equal(await page.locator("#popup").evaluate(el => el.scrollWidth <= el.clientWidth), true);
        await page.click("#close");
      }
      if (width===1280 || width===360)
        await page.screenshot({path:path.resolve(__dirname,"../out/page-"+width+".png")});
    }
    await page.setViewportSize({width:1100,height:700});
    const names = await page.locator(".site strong").allTextContents();
    for (const name of ["BBC News","Hacker News","Ahmia"]) assert(names.includes(name));
    await page.click(".site:has-text('Hacker News')");
    assert.equal(await page.textContent("#siteType"),"Public HTTPS site over Tor");
    assert.equal(await page.textContent("#full"),"https://news.ycombinator.com/");
    await page.click("#dismiss");
    await page.evaluate(async () => { demo.connected=false; await refresh(); });
    await page.click("#publishGlobal");
    await page.fill("#popup [name=title]","My draft");
    assert(await page.isVisible("#publishWait"));
    assert(await page.isDisabled("#apply"));
    await page.evaluate(async () => { demo.connected=true; await refresh(); });
    assert(await page.isEnabled("#apply"));
    assert.equal(await page.inputValue("#popup [name=title]"),"My draft");
    await page.click("#close");
    await page.keyboard.press("/");
    await page.keyboard.type("duck");
    assert.equal(await page.locator(".site").count(),1);
    await page.click(".site");
    assert.match(await page.textContent("#full"),/^https:\/\/duckduckgo.*\.onion\//);
    await page.click("#visit");
    assert.equal(page.context().pages().length,1);
    await page.fill("#filter","");
    await page.click("#expand");
    assert.equal(await page.locator(".site").count(),23);
    assert.equal(await page.locator(".site strong:text-is('SecureDrop')").count(),1);
    await page.click("#categories button:text-is('News')");
    assert.equal(await page.locator(".site").count(),6);
    await page.hover("#categories button:text-is('Search')");
    const active = page.locator("#categories button[aria-pressed=true]");
    assert.equal(await active.textContent(),"News");
    assert(await page.locator("#categories button").evaluateAll(buttons => buttons.every(button => {
      const s = getComputedStyle(button);
      return s.borderTopWidth === "0px" && s.borderBottomWidth === "0px" && s.boxShadow === "none";
    })));
    assert.equal(await active.evaluate(button => getComputedStyle(button).fontWeight),"700");
    await page.click("#settings");
    assert(await page.locator("#popup").evaluate(dialog => {
      const s = getComputedStyle(dialog);
      return s.borderTop === s.borderBottom;
    }));
    const picker = page.locator("#desktopTheme");
    assert.deepEqual(await picker.locator("option").allTextContents(),["Loom","Agent Garrett","0rcus"]);
    assert.equal(await picker.inputValue(),"Standard");
    await page.fill('[name="alias"]',"Unsaved name");
    for (const theme of ["Agent Garrett","0rcus","Standard"]) {
      await picker.selectOption(theme);
      await page.waitForSelector(`body[data-theme="${theme}"]`);
      assert.equal(await globe.evaluate(svg => {
        const style = getComputedStyle(svg);
        return style.fill === "none" && style.stroke === getComputedStyle(svg.parentElement).color;
      }),true,`Web icon should match the Internets label in ${theme}`);
      assert.equal(await page.inputValue('[name="alias"]'),"Unsaved name");
      assert.equal(await page.evaluate(()=>new FormData(document.getElementById("editor")).has("theme")),false);
      if (theme==="Agent Garrett") {
        assert.deepEqual(await page.evaluate(()=>{
          const body = getComputedStyle(document.body);
          return [body.color,body.backgroundColor];
        }),["rgb(255, 255, 255)","rgb(0, 0, 0)"]);
      }
    }
    await page.click("#close");
    await page.click("#palette");
    await page.waitForSelector('body[data-theme="Agent Garrett"]');
    await page.screenshot({path:path.resolve(__dirname,"../out/page-garrett.png")});
    await page.selectOption("#switcher","local");
    await page.waitForSelector('body[data-page="private"]');
    await page.click(".site >> nth=0");
    assert.equal(await page.isDisabled("#visit"),true);
    await page.click("#dismiss");
    await page.fill("#location","garden.mesh");
    await page.press("#location","Enter");
    assert.match(await page.textContent("#intro"),/Soil/);
    await page.selectOption("#demoMode","offline");
    await page.waitForSelector("#library",{state:"hidden"});
    assert.equal(await page.isVisible("#directory"),false);
    await page.selectOption("#demoMode","private");
    await page.waitForSelector("#library");
    assert.equal(await page.isVisible("#directory"),false);
    await page.click("#create");
    await page.fill('[name="title"]',"Test network");
    await page.click("#apply");
    await page.waitForSelector('body[data-page="private"]');
    assert.equal(await page.textContent("#title"),"Test network");
    assert.deepEqual(requests,[]);
    assert.deepEqual(errors,[]);
    console.log("Desktop, compact layouts, theme switch, library, private pages and LAN controls passed. No external requests.");
  } finally {
    await browser.close();
  }
}
test().catch(error=>{console.error(error);process.exitCode=1;});
