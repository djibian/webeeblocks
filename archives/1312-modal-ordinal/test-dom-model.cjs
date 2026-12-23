const assert=require('node:assert/strict');
class Element {
 constructor(tag){this.tagName=tag;this.children=[];this.style={};this.handlers={};this.disabled=false;this.open=false;this.value='';}
 setAttribute(k,v){this[k]=v;}
 appendChild(el){el.parent=this;this.children.push(el);return el;}
 replaceChildren(){this.children=[];this.value='';}
 addEventListener(type,fn){(this.handlers[type] ||= []).push(fn)}
 fire(type){for(const fn of(this.handlers[type] || []))fn({preventDefault(){}});}
 click(){if(!this.disabled)this.fire('click')}
 showModal(){this.open=true}
 close(){this.open=false;this.fire('close')}
 remove(){if(this.parent)this.parent.children=this.parent.children.filter(x=>x!==this);}
 focus(){document.activeElement=this}
}
global.HTMLDialogElement=Element;global.document={createElement:tag=>new Element(tag),body:new Element('body'),activeElement:null};
const trigger=new Element('button'), project=new Element('input');project.value='programme témoin';document.body.appendChild(trigger);document.body.appendChild(project);
const names=['Parcourir un circuit','Franchir un H ouvert','Répéter un trajet','Observer pour adapter le déplacement','Mémoriser le virage','Discriminer un H ouvert','Mini Grand Prix','Grand Prix autonome'];const raw={names,counts:[1,1,1,3,5,5,7,12]};
  function chooseActivityOrdinal(catalogue) {
    return new Promise(function(resolve, reject) {
      if (typeof HTMLDialogElement === 'undefined') {
        reject(new Error('sélecteur d’activité indisponible dans ce navigateur'));
        return;
      }

      if (!catalogue || !Array.isArray(catalogue.names) || !Array.isArray(catalogue.counts) ||
          Object.keys(catalogue).sort().join(',') !== 'counts,names' ||
          catalogue.names.length !== 8 || catalogue.counts.length !== 8 ||
          catalogue.names.some(function(name) { return typeof name !== 'string' || !name.trim(); }) ||
          new Set(catalogue.names).size !== 8 ||
          catalogue.counts.some(function(count) { return !Number.isInteger(count) || count < 1; }) ||
          catalogue.counts.reduce(function(sum,count) { return sum + count; }, 0) !== 35) {
        reject(new Error('catalogue des activités indisponible'));
        return;
      }
      var names = catalogue.names.slice();
      var counts = catalogue.counts.slice();

      var dialog = document.createElement('dialog');
      dialog.id = 'activityChooser';
      dialog.setAttribute('aria-labelledby', 'activityChooserTitle');
      dialog.style.maxWidth = 'min(560px, calc(100vw - 32px))';
      dialog.style.border = '1px solid #c8d2dd';
      dialog.style.borderRadius = '12px';
      dialog.style.padding = '18px';

      var title = document.createElement('h2');
      title.id = 'activityChooserTitle';
      title.textContent = 'Démarrer une activité';
      title.style.margin = '0 0 8px';
      title.style.fontSize = '19px';
      dialog.appendChild(title);

      var introduction = document.createElement('p');
      introduction.textContent = 'Choisis l’activité et son parcours.';
      introduction.style.marginBottom = '14px';
      dialog.appendChild(introduction);

      function select(labelText, id) {
        var label = document.createElement('label');
        label.htmlFor = id;
        label.textContent = labelText;
        label.style.display = 'block';
        label.style.marginTop = '7px';
        var field = document.createElement('select');
        field.id = id;
        field.style.width = '100%';
        dialog.appendChild(label);
        dialog.appendChild(field);
        return field;
      }
      function addOption(field, label, value) {
        var option = document.createElement('option');
        option.textContent = label;
        option.value = value;
        field.appendChild(option);
      }
      function ordinal(value, max) {
        return /^[1-9][0-9]*$/.test(value) && Number(value) <= max ? Number(value) : 0;
      }
      var activity = select('Activité', 'activityChooserActivity');
      var variant = select('Parcours', 'activityChooserVariant');
      addOption(activity, 'Choisir une activité', '');
      names.forEach(function(name, index) {
        addOption(activity, 'A' + (index + 1) + ' — ' + name, String(index + 1));
      });

      var accept = document.createElement('button');
      accept.type = 'button';
      accept.textContent = 'Choisir';
      accept.style.marginTop = '14px';
      accept.style.marginRight = '7px';
      dialog.appendChild(accept);
      function choice() {
        var a = ordinal(activity.value, names.length);
        var v = a ? ordinal(variant.value, counts[a - 1]) : 0;
        return v && !variant.disabled ? {activity: a, variant: v} : null;
      }
      function updateAccept() { accept.disabled = !choice(); }
      function resetVariant() {
        variant.replaceChildren();
        addOption(variant, 'Choisir un parcours', '');
        var a = ordinal(activity.value, names.length);
        variant.disabled = !a;
        if (a) {
          for (var v = 1; v <= counts[a - 1]; ++v)
            addOption(variant, 'Parcours ' + v, String(v));
        }
        variant.value = '';
        updateAccept();
      }
      activity.addEventListener('change', resetVariant);
      variant.addEventListener('change', updateAccept);
      accept.addEventListener('click', function() {
        var pair = choice();
        if (pair) finish(pair);
      });
      resetVariant();

      var cancel = document.createElement('button');
      cancel.type = 'button';
      cancel.textContent = 'Annuler';
      cancel.style.marginTop = '14px';
      cancel.addEventListener('click', function() { finish(null); });
      dialog.appendChild(cancel);

      var settled = false;
      function finish(pair) {
        if (settled) return;
        settled = true;
        if (dialog.open) dialog.close();
        dialog.remove();
        resolve(pair);
      }
      dialog.addEventListener('cancel', function(event) {
        event.preventDefault();
        finish(null);
      });

      dialog.addEventListener('close', function() { finish(null); });
      document.body.appendChild(dialog);
      dialog.showModal();
      activity.focus();
    });
  }

function open(raw) {let settled=false;let p=chooseActivityOrdinal(raw).then(v=>{settled=true;return v});let d=document.body.children[2];if(!d)return {p};const [a,v]=d.children.filter(x=>x.tagName==='select'),[ok,cancel]=d.children.filter(x=>x.tagName==='button');return {p,d,a,v,ok,cancel,settled:()=>settled}}
function untouched(){assert.equal(project.value,'programme témoin');assert.deepEqual(document.body.children,[trigger,project]);}
(async()=>{
let total=0;for(let i=1;i<=8;i++)for(let j=1;j<=raw.counts[i-1];j++){
 let {p,d,a,v,ok,settled}=open(raw);assert.equal(d.id,'activityChooser');assert.equal(d.children[0].textContent,'Démarrer une activité');assert.equal(document.activeElement,a);assert.equal(a.children.length,9);assert.ok(v.disabled&&ok.disabled);
 a.value=String(i);a.fire('change');assert.equal(v.children.length,raw.counts[i-1]+1);assert.ok(ok.disabled);v.value=String(j);v.fire('change');assert.ok(!ok.disabled);await Promise.resolve();assert.ok(!settled());ok.click();assert.deepEqual(await p,{activity:i,variant:j});untouched();total++;
}
for(const cancelMode of ['click','cancel','close']){
 const {p,d,a,v,ok,cancel,settled}=open(raw);a.value='8';a.fire('change');v.value='12';v.fire('change');a.value='1';a.fire('change');assert.ok(ok.disabled);v.value='999';v.fire('change');assert.ok(ok.disabled);ok.fire('click');await Promise.resolve();assert.ok(!settled());
 if(cancelMode==='click')cancel.click();else if(cancelMode==='cancel')d.fire('cancel');else d.close();assert.equal(await p,null);untouched();
}
for(const invalid of [null,{...raw,unexpected:true},{...raw,names:names.slice(1)},{...raw,counts:[2,...raw.counts.slice(1)]},{...raw,names:[names[0],...names.slice(0,-1)]}]){await assert.rejects(chooseActivityOrdinal(invalid));untouched();}
console.log('PASS 35/35 ordinal pairs, 3 cancellation paths, 5 invalid catalogues, stale choice rejection, explicit confirmation, trigger/document unchanged. DOM model only.');
})().catch(e=>{console.error(e);process.exit(1)})
