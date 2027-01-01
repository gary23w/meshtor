// Run after tools/wireframe.py. The preview has no network or persistent storage.
const assert=require("node:assert/strict");
const path=require("node:path");
const {pathToFileURL}=require("node:url");
const {chromium}=require("playwright-core");

async function test() {
  const browser=await chromium.launch({executablePath:process.env.CHROME,headless:true});
  try {
    const page=await browser.newPage({viewport:{width:1210,height:780}});
    page.setDefaultTimeout(3000);
    const errors=[];
    page.on("pageerror",err=>errors.push(err.message));
    page.on("request",r=>{if(!r.url().startsWith("file:")) errors.push(r.url().slice(0,50));});
    page.on("dialog",d=>d.accept());
    await page.context().setOffline(true);
    await page.goto(pathToFileURL(path.resolve(__dirname,"../out/meshtor-wireframe.html")).href);
    const click=id=>page.click("#"+id);
    const fill=(id,value)=>page.fill("#"+id,value);
    const select=(id,value)=>page.selectOption("#"+id,value);
    for(const [width,height] of [[320,568],[375,667],[640,480],[800,540],[1280,800]]) {
      await page.setViewportSize({width,height});
      await click("openStudio");
      for(const name of ["people","desktop","shelf","front"]) {
        await click(name+"Tab");
        await page.waitForSelector(".workRight");
        if (name==="front") await page.locator(".artEditor summary").first().click();
        const overflow=await page.evaluate(()=>[...document.querySelectorAll("#studio,.workColumns,.workLeft,.workRight,.workFoot")].filter(e=>e.scrollWidth>e.clientWidth+1).map(el=>[el.id||el.className,el.scrollWidth-el.clientWidth]));
        assert.deepEqual(overflow,[],width+" "+name+" "+JSON.stringify(overflow));
      }
      await click("closeStudio");
    }

    await click("openStudio");
    await click("shelfTab");
    await fill("saveName","Ferry ticket");
    await click("keepPrint");
    await page.waitForSelector(".swatch");
    await click("peopleTab");
    await fill("handle","portside");
    await fill("profileStatus","At the boathouse");
    await fill("bio","Mends sails. Collects radio plays.");
    await page.locator(".models button",{hasText:"Finch"}).click();
    await click("saveProfile");
    await page.waitForFunction(()=>document.querySelector("#profileSelect")?.value==="portside");
    await click("desktopTab");
    await select("choosePrint","print1-112001-ffc270");
    await select("deskwall","plate");
    await select("deskclock","12");
    await select("deskedge","top");
    await select("desktitle","center");
    await select("newShortcut","chat");
    await page.getByLabel("Move Chat up").click();
    await page.getByLabel("Move 2 Chat up").click();
    await click("applyDesk");
    await page.waitForSelector("#studio",{state:"hidden"});
    assert.deepEqual(await page.evaluate(()=>desktop.pins),["web","mail","garrett","files","terminal","chat","editor"]);
    assert.equal(await page.evaluate(()=>desktop.home[0]),"chat");
    await select("switcher","local");
    await click("openStudio");
    await click("frontTab");
    await select("frontTemplate","gazette");
    await select("addNav","garden.mesh");
    await select("navStyle","tabs");
    await select("featureStory","garden.mesh");
    await page.locator(".artEditor summary").first().click();
    await page.locator(".artEditor .models button").first().click();
    await page.locator(".artEditor summary").last().click();
    await page.locator(".artEditor .models button").last().click();
    await click("shareFront");
    await page.waitForSelector("#handBanner svg");
    await click("openStudio");
    await click("peopleTab");
    await select("profileSelect","portside");
    await click("shareProfile");
    await page.waitForSelector("#club .hostCard");
    await click("openStudio");
    await click("exchangeTab");
    await click("galleryTab");
    for(const [title,author,code] of [["Low water","Kitt","print1-000110-aa381b"],["Night shift","Jon","print1-112001-ffc270"],["Rain on glass","Mika","print1-220210-d5e87f"]]) {
      await fill("galleryTitle",title);
      await fill("galleryCredit",author);
      await select("choosePrint",code);
      await click("addGallery");
    }
    await click("shareGallery");
    await page.waitForSelector("#club .samplePrint");
    await click("openStudio");
    await click("exchangeTab");
    await click("challengeTab");
    await fill("taskName","Seed swap");
    await fill("taskPrompt","Draw up an invitation for our next Sunday seed swap. Leave room for the tomatoes.");
    await page.locator(".models button",{hasText:"Bloom"}).click();
    await click("shareChallenge");
    await click("visitorPreview");
    await page.waitForSelector("#tryChallenge");

    assert.equal(await page.locator("#club .samplePrint").count(),3);
    assert.match(await page.textContent(".clubStory p"),/Soil moisture/);
    assert.equal(await page.evaluate(()=>!!state.studio.looks.web),false);
    assert.equal(await page.evaluate(()=>document.body.dataset.template),"gazette");
    await click("tryChallenge");
    assert.equal(await page.locator("#claimBadge").count(),0);
    await click("designTab");
    await select("scene","2");
    await click("claimTab");
    await click("claimBadge");
    await page.getByRole("button",{name:"Pin",exact:true}).click();
    await click("closeStudio");
    await page.waitForSelector("#openStudio svg");
    await page.locator(".samplePrint button").nth(1).click();
    assert.equal(await page.inputValue("#scene"),"1");
    await click("frontTab");
    await select("frontTemplate","plain");
    assert.equal(await page.isVisible("#shareFront"),false);
    await click("useFront");
    assert.equal(await page.evaluate(()=>document.body.dataset.template),"plain");
    await click("visitorPreview");
    assert.equal(await page.evaluate(()=>document.body.dataset.template),"gazette");
    await page.locator(".clubNav button").first().click();
    assert.equal(await page.locator("#club").isVisible(),false);
    await select("switcher","global");
    await click("openStudio");
    await click("exchangeTab");
    await click("globalTab");
    await fill("globalName","Blue hour");
    await fill("globalCredit","Kai");
    await click("publishPrint");
    assert.equal(await page.locator("#studio").isVisible(),true);
    await click("globalConsent");
    await click("publishPrint");
    await page.waitForSelector("#receivedPrint button");
    assert.equal(await page.textContent("#publicText"),"MeshTor print 1\nprint1-000110-aa381b\nKai");
    await click("clearGlobal");
    await click("onlyPrints");
    await page.getByRole("button",{name:"Get print"}).click();
    await page.locator("#receivedPrint button").click();
    await click("desktopTab");
    await click("resetDesk");
    assert.equal(await page.evaluate(()=>desktop),null);
    assert.deepEqual(errors,[]);
    console.log("Profiles, front pages, local overrides, collection, challenge, desktop and Global print preview passed offline.");
  } finally {
    await browser.close();
  }
}
test().catch(e=>{console.error(e);process.exitCode=1;});
