// Real-browser proof for the map card: needs network access to google.com (not part of the default `npm test`).
import { build } from 'esbuild'
import { chromium } from '@playwright/test'
import { createServer } from 'node:http'
import { mkdirSync } from 'node:fs'
import { resolve } from 'node:path'
import assert from 'node:assert/strict'
const dir=new URL('.',import.meta.url).pathname
const output=process.env.AERO_ARTIFACTS || resolve(dir,'artifacts')
mkdirSync(output,{recursive:true})
const result=await build({entryPoints:[dir+'map-browser-entry.mjs'],bundle:true,write:false,format:'iife',platform:'browser',nodePaths:[dir+'node_modules'],alias:{'@hermes/plugin-sdk':dir+'browser-sdk.mjs'}})
const html='<!doctype html><meta charset="utf-8"><style>body{margin:0;background:#f3f6fa;font-family:Arial,sans-serif}main{max-width:860px;margin:24px auto;padding:0 16px}section{background:white;border-radius:12px;padding:14px 18px}</style><main><div id="root"></div></main><script>'+result.outputFiles[0].text+'</script>'
const server=createServer((req,res)=>{res.setHeader('content-type','text/html');res.end(html)})
await new Promise(r=>server.listen(0,'127.0.0.1',r))
const browser=await chromium.launch({headless:true,executablePath:process.env.CHROME_PATH||undefined,args:['--no-sandbox']})
try {
 const page=await browser.newPage({viewport:{width:900,height:900}})
 const responses=[]
 page.on('response',r=>{if(r.url().startsWith('https://www.google.com/maps'))responses.push({url:r.url(),status:r.status()})})
 await page.goto('http://127.0.0.1:'+server.address().port)
 await page.locator('iframe').first().waitFor()
 assert.equal(await page.locator('iframe').count(),2)
 await page.waitForTimeout(8000)
 console.log(JSON.stringify(responses.slice(0,6)))
 const frames=page.frames().filter(f=>f.url().includes('google.com'))
 console.log('google frames',frames.length, frames.map(f=>f.url().slice(0,90)))
 await page.screenshot({path:output+'/aero-map-embed.png',fullPage:true})
} finally {await browser.close();server.close()}
