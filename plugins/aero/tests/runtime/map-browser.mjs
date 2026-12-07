// Real-browser proof for the map card: needs network access to google.com (not part of the default `npm test`).
import { build } from 'esbuild'
import { chromium } from '@playwright/test'
import { createServer } from 'node:http'
import { mkdirSync } from 'node:fs'
import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import assert from 'node:assert/strict'
// fileURLToPath, not URL.pathname: a checkout path with spaces stays a valid filesystem path.
const dir=fileURLToPath(new URL('.',import.meta.url))
const places=2 // must match the places in map-browser-entry.mjs
const output=process.env.AERO_ARTIFACTS || resolve(dir,'artifacts')
mkdirSync(output,{recursive:true})
const result=await build({entryPoints:[resolve(dir,'map-browser-entry.mjs')],bundle:true,write:false,format:'iife',platform:'browser',nodePaths:[resolve(dir,'node_modules')],alias:{'@hermes/plugin-sdk':resolve(dir,'browser-sdk.mjs')}})
const html='<!doctype html><meta charset="utf-8"><style>body{margin:0;background:#f3f6fa;font-family:Arial,sans-serif}main{max-width:860px;margin:24px auto;padding:0 16px}section{background:white;border-radius:12px;padding:14px 18px}</style><main><div id="root"></div></main><script>'+result.outputFiles[0].text+'</script>'
const server=createServer((req,res)=>{res.setHeader('content-type','text/html');res.end(html)})
await new Promise(r=>server.listen(0,'127.0.0.1',r))
const browser=await chromium.launch({headless:true,executablePath:process.env.CHROME_PATH||undefined,args:['--no-sandbox']})
try {
 const page=await browser.newPage({viewport:{width:900,height:900}})
 const responses=[]
 page.on('response',r=>{if(r.url().startsWith('https://www.google.com/maps'))responses.push({url:r.url(),status:r.status(),type:r.request().resourceType()})})
 await page.goto('http://127.0.0.1:'+server.address().port)
 await page.locator('iframe').first().waitFor()
 assert.equal(await page.locator('iframe').count(),places,'iframe count must equal places')
 await page.waitForTimeout(8000)
 console.log(JSON.stringify(responses.slice(0,6)))
 const frames=page.frames().filter(f=>f.url().includes('google.com'))
 console.log('google frames',frames.length, frames.map(f=>f.url().slice(0,90)))
 const boxes=await page.locator('iframe').evaluateAll(els=>els.map(el=>{const r=el.getBoundingClientRect();return [r.width,r.height]}))
 await page.screenshot({path:output+'/aero-map-embed.png',fullPage:true})
 // Fail loudly on a blank/rejected embed instead of passing on DOM presence alone:
 // the landed embed documents must be HTTP 200, every iframe must have a nonzero
 // box, and at least one child frame must be a Google Maps embed page.
 const embedDocs=responses.filter(r=>r.type==='document'&&r.url.includes('/maps/embed'))
 assert.ok(embedDocs.length>=places,'expected a landed embed document per place, got '+embedDocs.length+': '+JSON.stringify(embedDocs))
 assert.ok(embedDocs.every(r=>r.status===200),'embed documents must be 200: '+JSON.stringify(embedDocs))
 assert.ok(!responses.some(r=>r.type==='document'&&r.status>=400),'google document error: '+JSON.stringify(responses.filter(r=>r.type==='document'&&r.status>=400)))
 assert.equal(boxes.length,places,'iframe box count')
 assert.ok(boxes.every(([w,h])=>w>0&&h>0),'iframe boxes must be nonzero: '+JSON.stringify(boxes))
 assert.ok(page.frames().some(f=>/google\.com\/maps\/embed/.test(f.url())),'no child frame is a Google Maps embed: '+page.frames().map(f=>f.url()).join(', '))
 console.log('map-browser OK: embeds 200, frames rendered, boxes',JSON.stringify(boxes))
} finally {await browser.close();server.close()}
