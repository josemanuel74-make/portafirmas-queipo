import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const html=readFileSync('templates/inbox.html','utf8');
const src=html.slice(html.indexOf('function signatureParams'),html.indexOf('async function saveSigned'))
    .replace('{{ af_types | tojson }}','["java.lang.Exception"]');
let checked=true, starts=0, calls=[], reports=[];
const api={
    cargarAppAfirma(){starts++}, setServlets(){},setStickySignatory(value){assert.equal(value,false)},
    sign(pdf,alg,fmt,params,ok,fail){
        assert.equal(fmt,'PAdES');
        calls.push(params);
        if(pdf==='error') fail('java.lang.Exception','Error desconocido');
        else ok('signed');
    }
};
const ctx={setTimeout,clearTimeout,AutoScript:api,window:{AutoScript:api,location:{origin:'https://example.invalid'}},
    document:{getElementById:()=>({checked})},stampImage:()=> 'jpeg',csrfToken:'test',
    fetch:async(_,opts)=>reports.push(JSON.parse(opts.body))};
vm.runInNewContext(src,ctx);
const data={pdf_base64:'test',extra_params:'signaturePage=4\nsignaturePositionOnPageLowerLeftX=519\nlayer2Text=\nlayer4Text=\n',
    stamp:{copies:1,height:9,when:'22/12/26  ·  09:00'}};
assert.equal(await ctx.autoSign('a',data,false),'signed');
assert.ok(calls[0].startsWith(data.extra_params.split('layer2Text')[0]));
assert.match(calls[0],/layer2Text=FIRMADO 22\/12\/26 09:00/);
assert.ok(!calls[0].includes('signatureRubricImage'));
await ctx.autoSign('a',data,true);
checked=false;
await ctx.autoSign('a',data,false);
assert.equal(starts,1);
assert.equal(calls[1],calls[2]);
assert.match(calls[1],/signatureRubricImage=jpeg/);
for(const extra of [{copies:2},{signer:'Otro'},{director:true},{height:7}]){
    assert.equal(ctx.signatureParams({...data,stamp:{...data.stamp,...extra}},true),calls[1]);
}
checked=true;
await assert.rejects(ctx.autoSign('a',{...data,pdf_base64:'error'},false));
assert.equal(reports[0].mode,'compatible');
assert.equal(reports[0].reason,'af_unknown');
assert.ok(!JSON.stringify(reports).includes('Error desconocido'));
assert.equal(ctx.classifyAutoFirma('java.lang.Exception','Respuesta no valida'),'af_response');
assert.equal(ctx.classifyAutoFirma('java.lang.Exception','Cancelado'),null);
assert.equal(ctx.autoCode('java.lang.Exception','SAF_09_EXTRA'),'SAF_09');

// La selección ocurre antes de descargar el PDF y solo una vez por intento.
const steps=[];
api.setStickySignatory=value=>steps.push(value);
api.selectCertificate=(_,ok)=>{steps.push('select');ok('private');};
ctx.pendingSigMap={a:{filename:'test.pdf'}};
ctx.document.createElement=()=>({style:{}});
ctx.document.getElementById=()=>({checked,append(){}});
vm.runInNewContext(html.slice(html.indexOf('async function runSignature'),html.indexOf("document.getElementById('btn-open-latest').onclick")),ctx);
ctx.requestJSON=async()=>{steps.push('prepare');return {...data,status:'success'}};
ctx.saveSigned=async()=>{steps.push('save');return {signed_url:'/ok'}};
const initial=starts;
await ctx.runSignature('a',false,true);
assert.equal(starts,initial+1);
assert.deepEqual(steps,[true,false,true,'select','prepare','save',false]);
steps.length=0;
api.selectCertificate=(_,ok,fail)=>{fail('java.io.IOException','private');ok('late')};
await assert.rejects(ctx.runSignature('a',false,true));
assert.deepEqual(steps,[true,false,true,false]);
assert.equal(reports.at(-1).phase,'select');
assert.equal(reports.at(-1).reason,'af_io');
const count=reports.length;
api.selectCertificate=(_,ok,fail)=>fail('AOCancelledOperationException','cancel');
await assert.rejects(ctx.runSignature('a',false,true),e=>e.cancelled);
assert.equal(reports.length,count);
api.selectCertificate=(_,ok)=>ok('private');
ctx.requestJSON=async()=>({...data,status:'success',pdf_base64:'error'});
await assert.rejects(ctx.runSignature('a',false,true));
assert.equal(reports.at(-1).phase,'after_select');
assert.equal(steps.at(-1),false);
assert.ok(!JSON.stringify(reports).includes('private'));
let selectorOptions;
api.selectCertificate=(options,ok)=>{selectorOptions=options;ok('private')};
await ctx.chooseCertificate('a',false);
assert.match(selectorOptions,/^filter=issuer\.rfc2254:\(O=FNMT-RCM\);nonexpired:true$/m);
assert.match(selectorOptions,/^mandatoryCertSelection=true$/m);
