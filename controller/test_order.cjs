const assert = require('node:assert/strict')
const {execFileSync} = require('node:child_process')
const {readFileSync} = require('node:fs')
const {join} = require('node:path')
const {chromium} = require('playwright')

// Offline fixtures only. No dashboard, login, SSH or external services required.
const hosts = ['ServerPro4000','ServerPro4500','Server5090DV2-ECC-3',
  ...Array.from({length:8},(_,i)=>'Server'+i)]
const now = Date.now()/1000
const task = {name:'driver.py · l0000_s42',step:5000,target:100000,
  pids:['1','2','3','4'], plan:{kind:'driver',val_every:625},
  pending_overhead:'validation', sample_at:now}
const gpus = [144,55,51,49].map((w,i)=>[String(i),'NVIDIA Test',65,100,20000,24000,w,145,80])
const between = {...task,step:3700,pending_overhead:null,log_updated_at:now-90,
  validation_avg_seconds:220,seconds_per_update:1.35}
const data = {hosts, demo:true, updated:now, events:[], nodes:Object.fromEntries(hosts.map((h,i)=>
  [h,{host:h, ssh_port:i<2?2221+i:null, seen:now, tasks:i===0?[task]:i===1?[between]:[],
    source:i===0?'旧版 Monitor':i===1?'Monitor + SSH':'SSH 回退',
    training_status:i<2?'RUNNING':'COMPLETED',degraded:i<2?'':'无法采集 <img src="bad">',
    gpus:i<2?gpus:[['0','Test',null,null,null,null,null,null,null]], history:[[now,null,null]]}]))}
const desktop = readFileSync(join(__dirname,'index.html'),'utf8')
const [mobile,csp] = JSON.parse(execFileSync('python',['-B','-X','utf8','-c',
  "import json,sys; from controller import phone_access as p; print(json.dumps([p.mobile.render(json.load(sys.stdin)).replace('</body>',p.SIGN_OUT),p.PHONE_CSP+'; '+p.mobile.ORDER_CSP]))"],
  {input:JSON.stringify(data),encoding:'utf8',cwd:join(__dirname,'..')}))

async function check(browser,phone) {
  const context = await browser.newContext(phone ?
    {isMobile:true, hasTouch:true, viewport:{width:390,height:680}} : {})
  const page = await context.newPage()
  const errors = []
  page.setDefaultTimeout(3500)
  page.on('pageerror',err=>errors.push(err.message))
  page.on('console',msg=>{if(msg.type()==='error')errors.push(msg.text())})
  await page.route('**/*',route=>{
    const path=new URL(route.request().url()).pathname
    if(!phone && path==='/api')return route.fulfill({json:data})
    if(path!=='/'||route.request().method()!=='GET'){
      errors.push(path)
      return route.abort()
    }
    return route.fulfill({contentType:'text/html; charset=utf-8',body:phone?mobile:desktop,
      headers:{'Content-Security-Policy':phone?csp:
        "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"}})
  })
  const order=()=>page.locator('#grid [data-host]').evaluateAll(els=>els.map(el=>el.dataset.host))
  const draft=()=>page.locator('#orderList li').evaluateAll(els=>els.map(el=>el.dataset.id))
  const ready=()=>page.waitForSelector('#orderOpen:enabled')
  try{
    if(phone)await page.clock.install()
    await page.goto('https://cw.test/')
    await ready()
    assert.deepEqual(await order(),hosts)
    assert.match(await page.locator('body').innerText(),/本机模拟 · 只读/)
    assert.equal(await page.locator('img').count(),0)
    const first=await page.locator('article').first().innerText()
    assert.match(first,/旧版 Monitor · RUNNING/)
    const third=await page.locator('article').nth(2).innerText()
    assert.match(third,/SSH 回退 · COMPLETED/)
    assert.match(third,/无法采集 <img/)
    assert.doesNotMatch(third,/:2223|0°C|0 W|null%|undefined%/)
    if(!phone){
      assert.equal(await page.locator('#bot').isDisabled(),true)
      assert.equal(await page.locator('#stop').isDisabled(),true)
      assert.equal(await page.locator('#panel').isVisible(),false)
      assert.match(await page.locator('#summary').innerText(),/已上报功耗/)
      await page.click('#refresh')
    }
    assert.match(first,/GPU 0 验证/)
    assert.match(first,/功耗 55 W/)
    assert.match(first,/上限 145 W/)
    assert.match(await page.locator('article').nth(1).innerText(),/可能正在验证/)
    await page.click('#orderOpen')
    const grips=page.locator('.grip')
    const a=await grips.first().boundingBox(), b=await grips.nth(2).boundingBox()
    const x=a.x+20,y=a.y+20,end=b.y+25
    if(phone){
      const cdp=await context.newCDPSession(page)
      const touch=(type,y)=>cdp.send('Input.dispatchTouchEvent',{type,touchPoints:y==null?[]:[{x,y}]})
      await touch('touchStart',y)
      for(let j=1;j<=6;j++)await touch('touchMove',y+(end-y)*j/6)
      await touch('touchEnd')
      // The minute refresh must not discard an in-progress draft.
      await page.clock.fastForward(61000)
      assert.ok(await page.locator('#orderDialog').isVisible())
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
    }else{
      await page.mouse.move(x,y)
      await page.mouse.down()
      await page.evaluate(()=>draw())
      await page.mouse.move(x,end,{steps:6})
      await page.mouse.up()
    }
    const expected=[hosts[1],hosts[2],hosts[0],...hosts.slice(3)]
    assert.deepEqual(await draft(),expected)
    await page.click('#orderSave')
    assert.deepEqual(await order(),expected)
    await page.reload()
    await ready()
    assert.deepEqual(await order(),expected)
    if(!phone){
      assert.match(await page.locator('article').first().innerText(),/:2222/)
      await page.click('nav button:nth-child(2)')
      assert.deepEqual(await order(),[hosts[1],hosts[0]])
      await page.click('nav button:first-child')
      assert.deepEqual(await order(),expected)
    }
    await page.click('#orderOpen')
    await page.click('#orderList li:first-child button:last-child')
    assert.equal((await draft())[0],hosts[2])
    await page.click('#orderCancel')
    assert.deepEqual(await order(),expected)
    if(phone){
      // On a small screen the last row starts below the fold.
      await page.click('#orderOpen')
      const box=await page.locator('#orderList').boundingBox()
      const cdp=await context.newCDPSession(page)
      await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x,y}]})
      await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x,y:box.y+box.height-6}]})
      await page.waitForFunction(()=>document.querySelector('#orderList li:last-child').dataset.id==='ServerPro4500')
      await cdp.send('Input.dispatchTouchEvent',{type:'touchCancel',touchPoints:[]})
      assert.deepEqual(await draft(),expected)
      await page.click('#orderCancel')
    }
    await page.click('#orderOpen')
    await page.click('#orderReset')
    await page.click('#orderSave')
    await page.reload()
    await ready()
    assert.deepEqual(await order(),hosts)
    assert.deepEqual(errors,[])
    console.log(phone?'Phone touch + CSP PASS':'Desktop mouse + filters + port labels PASS')
  }finally{
    if(errors.length)console.error(errors)
    await context.close()
  }
}

;(async()=>{
  const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH})
  try{
    await check(browser,false)
    await check(browser,true)
  }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1})
