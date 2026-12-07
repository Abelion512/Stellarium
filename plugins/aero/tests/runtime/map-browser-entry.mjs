import React from 'react'
import { createRoot } from 'react-dom/client'
import plugin from '../../desktop/plugin.js'
import { segmentTranscriptDirectives } from '../../fixtures/transcript-directives.ts'
let render
plugin.register({storage:{get:key=>JSON.parse(localStorage.getItem(key)||'null'),set:(key,value)=>localStorage.setItem(key,JSON.stringify(value))},register:c=>{if(c.data.name==='ui')render=c.data.render}})
const text='::ui{version="1" id="m" kind="map" title="Tempat di Jakarta" places="Monas;-6.1754;106.8272;Ikon|Kota Tua;-6.1352;106.8133;Kota lama"}'
const parsed=segmentTranscriptDirectives(text).find(p=>p.kind==='directive').directive
createRoot(document.getElementById('root')).render(React.createElement('section',{'data-kind':'map'},render({attrs:parsed.attrs,source:parsed.source,streaming:false,sessionId:'o'})))
