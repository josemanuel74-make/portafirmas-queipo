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
