'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require('playwright-core');
const root = path.resolve(process.argv[2] || 'win-check/candidate/extension');
const baseline = process.argv.includes('--baseline');
const read = name => fs.readFileSync(path.join(root, name), 'utf8');
const manifest = JSON.parse(read('manifest.json'));
const url = 'https://merchant.voghion.com/merchantBill/waiting';
const g = n => 'G2026121200000' + n;
const fixture = [
  ['已被驳回', '<button data-action="view">查看</button>', true],
  ['待审核', '<a data-action="view">查看申诉内容</a>', false],
  ['未发起申诉', '', true],
  ['已通过审核', '<button data-action="view">查看</button>', false],
  ['已被驳回', '<button disabled data-action="view">查看</button>', false],
  ['已驳回', '<button data-action="view">查看申诉</button>', false],
];
const headings = ['子订单号','类型','订单退款时间','待结算金额','罚款原因','申诉状态','申诉内容','驳回原因','其他','操作'];
const rows = fixture.map(([status,view,appeal],i) => {
  const cells = [g(i),i===5?'罚款':'退款','2026-12-11 06:14:00','-15.00','质量原因或成交不卖',status,view,
    status.includes('驳回')?'驳回说明'+i:'—', '<button data-action="wrong">查看</button>',
    appeal?'<button data-action="appeal">申诉</button>':''];
  return '<tr class="el-table__row">'+cells.map(c=>'<td>'+c+'</td>').join('')+'</tr>';
});
const html = '<!doctype html><meta charset="utf-8"><div class="el-table">'+
   '<div class="el-table__header-wrapper"><table><thead><tr>'+headings.map(text=>'<th>'+text+'</th>').join('')+
   '</tr></thead></table></div><div class="el-table__body-wrapper"><table><tbody>'+rows.join('')+
   '</tbody></table></div></div>';
async function run(){
  const browser = await chromium.launch({
    headless:true, channel:process.platform==='win32'?'msedge':'chrome',
    args:['--use-mock-keychain','--password-store=basic','--disable-background-networking','--disable-component-update',
      '--disable-sync','--no-first-run','--no-default-browser-check','--host-resolver-rules=MAP * ~NOTFOUND'],
  });
  try {
    console.log(process.platform, 'browser', browser.version(), 'extension', manifest.version);
    if (process.env.GITHUB_ACTIONS) assert.equal(process.platform, 'win32');
    const context = await browser.newContext({viewport:{width:1920,height:1280}, offline:true, serviceWorkers:'block'});
    const page = await context.newPage();
    if (process.platform==='win32') console.log('msedge channel',await page.evaluate(()=>navigator.userAgent));
    page.setDefaultTimeout(3500);
    const errors = [],unexpected = [];
    page.on('pageerror',error=>errors.push(error.message));
    await context.route('**/*',route=>{
      if(route.request().url()===url) return route.fulfill({status:200,contentType:'text/html; charset=utf-8',body:html});
      unexpected.push(route.request().url());return route.abort();
    });
    await page.goto(url);
    await page.evaluate(()=>{
      window.steps = {clicks:[],exact:[],patches:[]};
      document.querySelector('.el-table').addEventListener('click',event=>{
        const button=event.target.closest('[data-action]');
        if(button)steps.clicks.push([button.dataset.action,button.closest('tr').cells[0].textContent]);
      });
      Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async()=>{throw Error('clipboard unavailable')}}});
      document.execCommand=()=>false;
      const gif='data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==';
      const image='https://images.voghion.com/mock/photo.jpg';
      window.chrome.runtime={id:'test', onMessage:{addListener(){}}, async sendMessage(msg){
        if(msg.type==='bill-shipping')return {goodsId:'12345678',numbers:['TG123456789100']};
        if(msg.type==='exact-refund'){
          steps.exact.push(msg.g);
          return {items:[{goodsId:12345678}],histories:[{historyId:3,detailGoodsId:103,
            images:[image],imageListKnown:true,videoCount:0,reasonType:'wrong size',passReason:'wrong size'}]};
        }
        if(msg.type!=='refund-cache') throw Error('unexpected mock request '+msg.type);
        if(msg.action==='patchPhotos'){steps.patches.push([JSON.parse(msg.key)[0],msg.value.histories[0].images.length]);return true}
        if(msg.action==='get' && msg.kind==='photo')return gif;
        if(msg.action==='get' && msg.kind==='sku')return {ok:true,value:{skuImages:[image],sizes:['42']}};
        if(msg.action==='get' && msg.kind==='history'){
          const id=JSON.parse(msg.key)[0], index=Number(id.at(-1)),partial=index===2;
          const history={text:'测试原文 '+id, historyId:index+1, detailGoodsId:index+101,videoCount:0,
            source:{reasonType:'wrong size',passReason:'wrong size',detailRefundReason:''},
            images:partial?[]:[image],imageSlots:1,pendingImages:partial,imageListKnown:true,
            imageNote:partial?'图片栏未能完整识别':''};
          return {ok:true,value:{histories:[history],skuImages:[image],sizes:['42'],goodsId:'12345678',evidenceCheckedAt:Date.now()}};
        }
        return msg.checked?{ok:true,value:null}:null;
      }};
    });
    for(const file of manifest.content_scripts[0].css)await page.addStyleTag({content:read(file)});
    for(const file of manifest.content_scripts[0].js)await page.addScriptTag({content:read(file)});
    const table=page.locator('.vog-refund-panel table');
    const row=i=>table.locator('tbody tr').nth(i);
    const view=i=>row(i).locator('.vog-view-appeal');
    const appeal=i=>row(i).getByRole('button',{name:'申诉',exact:true});
    const events=()=>page.evaluate(()=>window.steps);
    await row(4).locator('.vog-refund-text .vog-detail-scroll').waitFor();
    assert.equal(await table.locator('tbody tr').count(),6);
    assert.equal(await table.getByText('重读详情',{exact:true}).count(),0,'complete refund text must not offer reread');
    assert.equal(await row(0).getByText('驳回说明0',{exact:true}).count(),1);
    assert.equal(await row(0).locator('.vog-appeal-rejected').isDisabled(),true);
    assert.equal(await row(1).locator('.vog-appeal-pending').isDisabled(),true);
    assert.equal(await row(0).locator('.vog-refund-chinese').innerText().then(t=>t.includes('尺码不合适')),true);
    const views = await Promise.all(fixture.map((_,i)=>view(i).count()));
    assert.deepEqual(views, baseline?[0,1,0,0,0,0]:[1,1,0,0,0,1],'view eligibility');
    assert.deepEqual(await Promise.all(fixture.map((_,i)=>appeal(i).count())),[1,0,1,0,0,0],'original appeal eligibility');
    const expected=[];
    for(const i of (baseline?[1]:[0,1,5])){
      await view(i).click();
      expected.push(['view',g(i)]);
    }
    for(const i of [0,2]){
      await appeal(i).click();
      expected.push(['appeal',g(i)]);
    }
    assert.deepEqual((await events()).clicks,expected);
    const retry=row(2).locator('.vog-retry-evidence');
    assert.equal(await retry.innerText(),'重新抓取图片');
    assert.equal(await table.locator('.vog-retry-evidence').count(),1);
    assert.deepEqual((await events()).exact,[]);
    await retry.click();
    await retry.waitFor({state:'detached'});
    await row(2).locator('.vog-refund-photos img').waitFor();
    assert.deepEqual((await events()).exact,[g(2)]);
    assert.deepEqual((await events()).patches,[[g(2),1]]);
    assert.equal(await row(2).locator('.vog-refund-text').innerText(),'测试原文 '+g(2));
    const widths = await table.evaluate(t=>({min:t.style.minWidth,columns:Object.fromEntries(Array.from(t.querySelectorAll('th'),th=>[th.textContent,th.style.width]))}));
    assert.equal(widths.min,'1830px');
    assert.equal(widths.columns['子订单号'],'122px');
    assert.equal(widths.columns['物流单号'],'122px');
    assert.equal(widths.columns['申诉操作'],'112px');
    assert.ok('买家举证图片' in widths.columns);
    const number=row(0).locator('button.vog-copy-number').first();
    assert.equal(await number.innerText(),g(0).slice(0,4)+'…'+g(0).slice(-6));
    await number.click();
    const input=row(0).locator('input[readonly]');
    assert.match(await input.getAttribute('title'),/Ctrl\+C/);
    assert.equal(await input.inputValue(),g(0));
    await input.blur();
    // Simulate a native re-sort between compact-grid render and the user's action.
    await page.evaluate(()=>{
      const body=document.querySelector('.el-table__body-wrapper tbody');
      const stale=document.querySelectorAll('.vog-refund-panel tbody tr')[1].querySelector('.vog-view-appeal');
      body.insertBefore(body.rows[1],body.rows[0]);
      stale.click();
    });
    assert.deepEqual((await events()).clicks,expected,'stale row must not dispatch native view');
    assert.equal(await row(0).locator('.vog-appeal-pending').count(),1);
    await view(0).click();
    expected.push(['view',g(1)]);
    assert.deepEqual((await events()).clicks,expected,'refreshed row view');
    await page.evaluate(()=>{
      const native=document.querySelectorAll('.el-table__body-wrapper tbody tr')[1];
      const stale=[...document.querySelectorAll('.vog-refund-panel tbody tr')[1].querySelectorAll('button')].find(b=>b.textContent==='申诉');
      native.cells[0].textContent='G20991212000007';
      stale.click();
    });
    assert.deepEqual((await events()).clicks,expected,'stale row must not dispatch native appeal');
    await page.locator('.vog-mode-toggle').click();
    assert.equal(await page.locator('.el-table').isVisible(),true);
    await page.locator('.vog-mode-toggle').click();
    assert.equal(await table.isVisible(),true);
    if(!baseline){
      // The former appeal cell can become another "查看" column before the next poll.
      await page.evaluate(()=>{
        const header=document.querySelector('.el-table__header-wrapper tr');
        const body=document.querySelector('.el-table__body-wrapper tbody');
        const stale=document.querySelector('.vog-view-appeal');
        header.cells[6].textContent='物流信息';
        header.cells[8].textContent='申诉文案';
        for(const r of body.rows){
          r.cells[6].className='el-table_1_column_28';
          r.cells[6].innerHTML='<button data-action="wrong">查看</button>';
          r.cells[8].innerHTML='<span role="button" data-action="view">查看申诉文案</span>';
        }
        body.rows[1].cells[8].firstChild.setAttribute('aria-disabled','true');
        body.rows[4].cells[8].firstChild.className='is-disabled';
        stale.click();
      });
      assert.deepEqual((await events()).clicks,expected,'renamed and reordered columns must block stale action');
      assert.equal(await view(1).count(),0);
      assert.equal(await view(4).count(),0);
      await view(0).click();
      expected.push(['view',g(1)]);
      await view(5).click();
      expected.push(['view',g(5)]);
      assert.deepEqual((await events()).clicks,expected,'申诉文案 and role=button');
      await page.evaluate(()=>{
        const header=document.querySelector('.el-table__header-wrapper tr');
        const body=document.querySelector('.el-table__body-wrapper tbody');
        const stale=document.querySelector('.vog-view-appeal');
        header.cells[8].textContent='申诉详情';
        body.rows[5].cells[8].innerHTML='<button data-action="view">查看申诉详情</button>';
        stale.click();
      });
      await view(5).click();
      expected.push(['view',g(5)]);
      assert.deepEqual((await events()).clicks,expected,'申诉详情');
      // A partially rendered row must never borrow another column's generic action.
      await page.evaluate(()=>{
        const shortRow=document.querySelector('.el-table__body-wrapper tbody').rows[5];
        shortRow.cells[6].className='el-table_1_column_28';
        while(shortRow.cells.length>8)shortRow.deleteCell(-1);
      });
      await view(5).waitFor({state:'detached'});
      assert.equal(await view(0).count(),1);
      await page.evaluate(()=>{
        const stale=document.querySelector('.vog-view-appeal');
        document.querySelector('.el-table__header-wrapper tr').cells[8].textContent='其他说明';
        stale.click();
      });
      assert.equal(await table.locator('.vog-view-appeal').count(),0,'generic 查看 under an unrelated heading must stay hidden');
      assert.deepEqual((await events()).clicks,expected);
    }
    // Check partial cached refunds separately, including an empty but valid detail field.
    await page.evaluate(()=>{
      const send=chrome.runtime.sendMessage;
      chrome.runtime.sendMessage=async message=>{
        const result=await send(message);
        if(message.kind==='history' && message.action==='get' && JSON.parse(message.key)[0].endsWith('1'))
          delete result.value.histories[0].source.passReason;
        return result;
      };
    });
    await page.locator('.vog-mode-toggle').click();
    await page.locator('.vog-mode-toggle').click();
    await row(0).getByText('重读详情',{exact:true}).waitFor();
    assert.equal(await table.getByText('重读详情',{exact:true}).count(),1);
    assert.deepEqual(errors,[]);
    assert.deepEqual(unexpected,[]);
    console.log(JSON.stringify({version:manifest.version,baseline,views,appeals:[0,2],safeOnRowChange:true,
       completeDetails:true,partialDetailsRetry:true,partialEvidenceRepaired:true,ctrlC:true,minWidth:widths.min,nativeClicks:expected.length,
       errors,unexpected},null,2));
  } finally {await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1});
