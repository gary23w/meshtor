// Run after tools/wireframe.py, without network access.
const assert=require("node:assert/strict");
const path=require("node:path");
const {pathToFileURL}=require("node:url");
const {chromium}=require("playwright-core");

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROME,headless:true});
  try {
    const page=await browser.newPage({viewport:{width:900,height:720}});
    page.setDefaultTimeout(4000);
    const errors=[];
    page.on("pageerror",e=>errors.push(e.message));
    page.on("request",r=>{if(!r.url().startsWith("file:")) errors.push(r.url().slice(0,50));});
    await page.context().setOffline(true);
    await page.goto(pathToFileURL(path.resolve(__dirname,"../out/meshtor-designs.html")).href);
    const pick=index=>page.selectOption("#designStack",{index});
    await page.waitForSelector("#designStack");
    assert.equal(await page.locator("#designStack option").count(),3);
    assert.equal(await page.locator("#designStack").evaluate(e=>e.name),"");
    assert.equal(await page.getByText("Print challenge · First ferry",{exact:true}).count(),1);
    await pick(2);
    await page.waitForFunction(()=>!document.querySelector("#designStack").disabled);
    await page.click("#close");
    await page.click("#openStudio");
    assert.equal(await page.locator("#albumTab").isVisible(),false);
    await page.click("#closeStudio");
    await page.click("#settings");
    await pick(0);
    await page.click("#close");
    await page.click("#create");
    await page.fill('[name="title"]',"Port");
    await page.selectOption("#shareDesign",{index:1});
    await page.click("#apply");
    await page.waitForSelector("#pages .row");
    assert.match(await page.locator("#pages").innerText(),/Harbour Post/);
    await page.click("#visitorPreview");
    await page.locator("#pages button",{hasText:"Settings"}).click();
    assert.equal(await page.inputValue("#designStack"),"");
    await pick(1);
    await page.waitForFunction(()=>document.body.dataset.template==="gazette");
    await page.click("#close");
    await page.click("#openStudio");
    await page.click("#albumTab");
    assert.equal(await page.locator("#albumList button").count(),3);
    assert.deepEqual(errors,[]);
    console.log("Design picker, custom stamps, quiet design, owner and visitor passed");
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
