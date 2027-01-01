/* Browser tests for the War Room UI, using an isolated mocked backend. No real commands. */
const {chromium,devices}=require("playwright");
const fs=require("fs"), path=require("path");
const HTML=fs.readFileSync(path.join(__dirname,"..","..","index.html"),"utf8");
const API="https://forex-ai-analyzer-3.onrender.com", now=Math.floor(Date.now()/1000);
const OWNER={email:"admin",admin:true,role:"owner",email_verified:true,plan:{plan:"premium",name:"Premium",share:1,expires:"2099-12-31",days_left:9000}};
const AGENTS=[
 ["chief","CHIEF AI","Багийн ахлагч: шийдвэр, нотолгоо"],
 ["chart","CHART ANALYST","5M–4H чиг хандлага ба бүтэц"],
 ["liquidity","LIQUIDITY ANALYST","Үнэ, хөрвөх чадвар, захиалгын мэдээлэл"],
 ["strategy","STRATEGY RESEARCHER","Стратегийн харьцуулалт"],
 ["backtest","BACKTEST SPECIALIST","Win rate, PF, expectancy, drawdown"],
 ["risk","RISK MANAGER","Entry, SL, TP ба эрсдэл"],
 ["auditor","SIGNAL AUDITOR","Бие даасан шалгалт"]
].map(([id,name,role],i)=>({id,name,role,status:id==="liquidity"?"error":"ready",current:null,last_done:{at:now-600,task:"Өгөгдөл ба сигналын чанарыг шалгах"},ms:300+i*70,error:id==="liquidity"?"Level 2 data unavailable":null}));
const REPORTS=Object.fromEntries(AGENTS.filter(a=>a.id!=="chief").map(a=>[a.id,{stance:a.id==="risk"?"caution":a.id==="auditor"?"reject":"neutral",findings:[a.id==="liquidity"?"Баталгаажсан захиалгын урсгал байхгүй.":"Өгөгдлийн чанарыг шалгаж, баталгаагүй таамгаас зайлсхийв.","Нотолгоо хангалтгүй үед сигнал дэвшүүлэхгүй."],ms:a.ms}]));
const MEETING={id:"demo-meeting",status:"done",kind:"scheduled",task:"XAUUSD · Өгөгдөл, хөрвөх чадвар ба эрсдэлийн хяналт",created:now-900,finished:now-600,decision:{decision:"WAIT",reason:"Өгөгдөл дутуу тул баталгаатай BUY/SELL шийдвэр гаргахгүй. Risk Manager ба Auditor нэмэлт шалгалт шаардсан."},snapshot:{price:4001,missing:["Gold Level 2"]},published:false,reports:REPORTS,comments:{liquidity:{comment:"Бодит арилжааны хэмжээ ба хүлээгдэж буй захиалга өөр. Proxy volume-ийг L2 гэж үзэхгүй."}},timeline:[{from:"chief",type:"report",text:"Өгөгдөл, эрсдэл, хөрвөх чадварын нотолгоог шалгаж эхэллээ."},{from:"chart",type:"report",text:"Үнийн бүтэц дээр чиглэлийн баталгаа хангалтгүй."},{from:"liquidity",type:"flag",text:"Gold order flow: DATA UNAVAILABLE. Лаанаас захиалга таамаглаагүй."},{from:"backtest",type:"report",text:"Туршилтын үр дүнг зардал, OOS болон drawdown-аар шалгах шаардлагатай."},{from:"risk",type:"challenge",text:"Entry, SL, TP баталгаажуулах нөхцөл хангаагүй."},{from:"auditor",type:"flag",text:"Сигналыг дэвшүүлэхгүй."},{from:"chief",type:"decision",text:"WAIT · баталгаатай өгөгдөл иртэл хүлээнэ."}],answer:"Нотолгоо хангалтгүй байна. Volume Intelligence-ийн бодит өгөгдлөөр судалгааг үргэлжлүүлэх боловч амьд сигналын дүрэм өөрчлөгдөхгүй.",ai:{status:"done",model:"DEMO",ms:450}};
const STATE={agents:AGENTS,running:null,last:{id:MEETING.id},queued:0,usage:{calls:7,in_tokens:6400,out_tokens:1850,meetings:1,commands:1},ai:{configured:true,provider:"Demo provider",max_calls:50,cost_usd:0},max_commands:5,auto_publish:false,next_meeting:null,schedule:[]};
async function open(b,phone=false,o={}){
  const ctx=await b.newContext(phone?{...devices["iPhone 13"]}:{viewport:{width:1440,height:930}});
  const page=await ctx.newPage(),errors=[];page.on("pageerror",e=>errors.push(e.message));o.calls=0;o.posts=0;
  await page.route("**/*",async route=>{
    const u=new URL(route.request().url()),j=(status,data)=>route.fulfill({status,contentType:"application/json",body:JSON.stringify(data),headers:{"access-control-allow-origin":"*"}});
    if(u.hostname==="app.test")return route.fulfill({contentType:"text/html",body:HTML});
    if(u.origin!==API)return route.fulfill({status:404,body:""});
    if(u.pathname==="/auth/me")return o.anon?j(401,{}):j(200,{user:OWNER});
    if(u.pathname.startsWith("/warroom/")){o.calls++;if(route.request().method()!=="GET"){o.posts++;return j(403,{detail:"test blocks mutation"});}if(o.down)return j(503,{detail:"Demo feed offline"});
      if(u.pathname==="/warroom/state")return j(200,STATE);
      if(u.pathname==="/warroom/meeting")return j(200,MEETING);
      if(u.pathname==="/warroom/meetings")return j(200,{meetings:[MEETING]});
      if(u.pathname==="/warroom/decisions")return j(200,{decisions:[]});
      if(u.pathname==="/warroom/lab")return j(200,{sources:["pb-5m","pb-15m"],experiments:[]});
    }
    if(u.pathname==="/price")return j(200,{symbol:"XAUUSD",price:4001,price_as_of:new Date().toISOString(),age_sec:0,stale:false,market_open:true,source:"DEMO"});
    if(u.pathname==="/analyze")return j(200,{overall_signal:"WAIT",data_status:"ok",timeframes:{}});
    if(u.pathname==="/candles")return j(200,{symbol:"XAUUSD",points:[]});
    return j(200,{});
  });
  if(!o.anon)await page.addInitScript(()=>localStorage.setItem("fxa_token","demo.token"));
  await page.goto("https://app.test/#warroom");await page.waitForTimeout(1600);
  return {ctx,page,errors};
}
async function checks(b){
  const results=[];
  for(const phone of [false,true]){
    const o={}, {ctx,page,errors}=await open(b,phone,o), fail=[];
    const s=await page.evaluate(()=>({view:document.body.dataset.view,agents:document.querySelectorAll(".wr-chief-grid .wr-agent").length,decision:document.querySelector(".wr-dec .big")?.textContent,overflow:document.documentElement.scrollWidth-innerWidth,nav:!$("tab-warroom").hidden,levels:document.querySelectorAll(".wr-lv").length,mode:$("wr-live").textContent}));
    if(s.view!=="warroom"||s.agents!==7||s.decision!=="WAIT"||s.overflow>1||!s.nav||s.levels||!s.mode.includes("ЗӨВХӨН СУДАЛГАА")) fail.push("room "+JSON.stringify(s));
    await page.locator('[data-wr-agent="liquidity"]').click();await page.waitForTimeout(300);
    if(!await page.evaluate(()=>$("wr-rep-liquidity").open))fail.push("agent report did not open");
    await page.evaluate(()=>wrRender());if(!await page.evaluate(()=>$("wr-rep-liquidity").open))fail.push("open report reset on render");
    await page.click('[data-wr="reports"]');await page.waitForTimeout(300);
    if(await page.locator(".wr-record").count()!==1)fail.push("archive missing");
    await page.locator(".wr-record").click();await page.waitForTimeout(400);
    if(!await page.locator('[data-wr-act="latest"]').count())fail.push("return to latest missing");
    await page.click('[data-wr-act="latest"]');await page.waitForTimeout(400);
    if(await page.locator('[data-wr-act="latest"]').count())fail.push("latest did not reset selection");
    await page.click('[data-wr="agents"]');await page.waitForTimeout(300);
    if(await page.locator(".wr-agent-detail").count()!==7)fail.push("full agent roster missing");
    await page.click('[data-wr="command"]');await page.fill("#wr-task","Test command draft, do not send");await page.evaluate(()=>wrRender());
    if(await page.inputValue("#wr-task")!=="Test command draft, do not send")fail.push("draft lost");
    await page.click('[data-wr="lab"]');await page.waitForTimeout(300);await page.fill("#wr-lab-name","Keep name");
    await page.locator('[data-wr-src="pb-5m"]').click();await page.evaluate(()=>wrRender());
    if(await page.inputValue("#wr-lab-name")!=="Keep name"||await page.locator('[data-wr-src="pb-5m"]').getAttribute("aria-pressed")!=="false")fail.push("lab selection lost");
    await page.click('[data-wr="room"]');o.down=true;await page.evaluate(()=>wrPoll());await page.waitForTimeout(300);
    if(!await page.locator(".wr-status-note").count())fail.push("stale error not shown");
    if(o.posts)fail.push("unexpected POST");if(errors.length)fail.push(...errors);
    results.push({name:phone?"warroom_iphone":"warroom_desktop",ok:!fail.length,fail});await ctx.close();
  }
  const o={anon:true},{ctx,page,errors}=await open(b,false,o),fail=[];
  if(await page.evaluate(()=>document.body.dataset.view)==="warroom"||await page.evaluate(()=>!$("tab-warroom").hidden)||o.calls)fail.push("unauthorized access");
  results.push({name:"warroom_anon_guard",ok:!fail.length&&!errors.length,fail:fail.concat(errors)});await ctx.close();
  return results;
}
module.exports={open,checks};
if(require.main===module)(async()=>{const b=await chromium.launch();const results=await checks(b);for(const row of results)console.log(JSON.stringify(row));await b.close();process.exit(results.some(r=>!r.ok)?1:0);})().catch(e=>{console.error(e);process.exit(1)});
