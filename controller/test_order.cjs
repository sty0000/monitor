const assert = require('node:assert/strict')
const {execFileSync} = require('node:child_process')
const {readFileSync} = require('node:fs')
const {join} = require('node:path')
const {chromium} = require('playwright')

// Offline fixtures only. No dashboard, login, SSH or external services required.
const hosts = ['ServerPro4000','ServerPro4500','Server5090DV2-ECC-3',
  ...Array.from({length:8},(_,i)=>'Server'+i),'ServerPro4000-2']
const now = Date.now()/1000
const task = {name:'driver.py · l0000_s42',step:5000,target:100000,
  pids:['1','2','3','4'], plan:{kind:'driver',val_every:625},
  pending_overhead:'validation', sample_at:now}
const gpus = [144,55,51,49].map((w,i)=>[String(i),'NVIDIA Test',65,100,20000,24000,w,145,80])
const between = {...task,step:3700,pending_overhead:null,log_updated_at:now-90,
  validation_avg_seconds:220,seconds_per_update:1.35}
const data = {hosts, demo:true, updated:now, events:[], nodes:Object.fromEntries(hosts.map((h,i)=>
  [h,{host:h, ssh_port:i<2?2221+i:(i===hosts.length-1?2232:null), seen:now, tasks:i===0?[task]:i===1?[between]:[],
    source:i===0?'旧版 Monitor':i===1?'Monitor + SSH':'SSH 回退',
    training_status:i<2?'RUNNING':'COMPLETED',degraded:i<2?'':'无法采集 <img src="bad">',
    gpus:i<2?gpus:[['0','Test',null,null,null,null,null,null,null]], history:[[now,null,null]]}]))}
for(const [i,host] of hosts.slice(0,5).entries()){
  const node=data.nodes[host]
  const jobs=[42,48,73].map((seed,j)=>({
    tag:'l'+String(i*100).padStart(4,'0')+'_s'+seed,
    done:i>=2||j<i, updates:100000, validations:160}))
  node.queue={jobs,launcher:true}
  if(i<2)Object.assign(node.tasks[0],{queue_tag:jobs[i].tag,seconds_per_update:1,
    validation_avg_seconds:100,wall_eta_seconds:3600,compute_eta_seconds:3200})
}
data.nodes[hosts[1]].queue.jobs.push(data.nodes[hosts[0]].queue.jobs.pop())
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
    const summary=page.locator('#queueSummary')
    assert.match(await summary.innerText(),/已完成 10 \/ 15 组/)
    assert.match(await summary.innerText(),/进行中 2 · 排队 3/)
    assert.match(await summary.innerText(),/预计全部完成/)
    assert.match(first,/当前第 1 \/ 2 组/)
    assert.match(first,/本组墙钟 ETA/)
    assert.match(first,/整机队列 ETA/)
    assert.match(await page.locator('article').nth(1).innerText(),/当前第 2 \/ 4 组/)
    await summary.locator('summary').click()
    assert.equal(await summary.locator('tbody tr').count(),5)
    if(!phone)await page.evaluate(()=>draw())
    assert.ok(await summary.locator('table').isVisible())
    await summary.locator('summary').click()
    const forecasts=await page.evaluate(({node,now})=>{
      const project=(task={},extra={})=>zeroQueues.project({...node,tasks:[{...node.tasks[0],...task}],...extra},now)
      const allDone={...node.queue,jobs:node.queue.jobs.map(j=>({...j,done:true}))}
      const final=project({step:100000,pending_overhead:null})
      return {
        wall:project().finish-now, single:project().currentFinish-now,
        blocked:[project({stopped:true}),project({timing_stale:true}),project({}, {error:'SSH'}),
          project({}, {seen:now-181}),project({sample_at:now-180}),project({eta_incomplete:['validation']}),
          project({validation_avg_seconds:null}),project({}, {tasks:[]}),
          project({queue_tag:'l9999_s73'}),project({}, {queue:{...node.queue,launcher:false}}),final]
          .every(m=>m.finish===undefined&&!m.complete),
        final:final.rows[0][1], complete:project({}, {queue:allDone,tasks:[]}).complete
      }
    },{node:data.nodes[hosts[0]],now})
    assert.deepEqual(forecasts,{wall:3600+100000+160*100,single:3600,blocked:true,
      final:'待验收',complete:true})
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
