(function(){
var VERDICTS=[["do","Do it"],["later","Not now"],["discuss","Discuss"]];
var boxes={}, db=null, col=null, timers={}, loaded=false;
function txt(el){return (el.textContent||"").replace(/\s+/g," ").trim().slice(0,90)}
function draftGet(id){try{return localStorage.getItem("note:"+id)}catch(e){return null}}
function draftSet(id,v){try{localStorage.setItem("note:"+id,v)}catch(e){}}
function makeBox(id,tab,section,anchorEl,withVerdict,labelText){
  var d=document.createElement("div");d.className="note";
  var lab=document.createElement("label");lab.htmlFor="n-"+id;lab.textContent=labelText||"Your notes";
  var ta=document.createElement("textarea");ta.id="n-"+id;ta.rows=2;ta.placeholder="Notes, feedback, ideas…";
  var row=document.createElement("div");row.className="row";
  var b={id:id,tab:tab,section:section,el:d,ta:ta,verdict:"",vbtn:{},st:null};
  if(withVerdict){VERDICTS.forEach(function(v){var bt=document.createElement("button");bt.type="button";bt.textContent=v[1];
    bt.addEventListener("click",function(){b.verdict=b.verdict===v[0]?"":v[0];paintVerdict(b);save(b,true)});b.vbtn[v[0]]=bt;row.appendChild(bt)})}
  var cb=document.createElement("button");cb.type="button";cb.textContent="Comment";cb.hidden=true;cb.dataset.anchor="1";
  cb.addEventListener("click",function(){if(window._cm)window._cm.openComposer({element:anchorEl}).catch(function(){})});
  row.appendChild(cb);
  var st=document.createElement("span");st.className="st";row.appendChild(st);b.st=st;
  d.appendChild(lab);d.appendChild(ta);d.appendChild(row);
  var dr=draftGet(id);if(dr){ta.value=dr}
  ta.addEventListener("input",function(){draftSet(id,ta.value);mark(b);clearTimeout(timers[id]);timers[id]=setTimeout(function(){save(b)},900)});
  ta.addEventListener("blur",function(){clearTimeout(timers[id]);save(b)});
  boxes[id]=b;mark(b);return d;
}
function paintVerdict(b){Object.keys(b.vbtn).forEach(function(k){b.vbtn[k].classList.toggle("on",b.verdict===k);b.vbtn[k].setAttribute("aria-pressed",b.verdict===k)});mark(b)}
function mark(b){b.el.classList.toggle("has",!!(b.ta.value.trim()||b.verdict))}
function save(b,force){
  if(!col){b.st.textContent=b.ta.value?"Saved on this device only":"";return}
  var v=b.ta.value;if(!force&&b.last===v+"|"+b.verdict)return;b.last=v+"|"+b.verdict;
  b.st.textContent="Saving…";
  col.doc(b.id).set({tab:b.tab,section:b.section,text:v,verdict:b.verdict,updatedAt:Date.now()})
   .then(function(){b.st.textContent="Saved"}).catch(function(e){b.st.textContent="Not saved ("+((e&&e.code)||"error")+"), kept on this device"});
}
// build the boxes
document.querySelectorAll("section.tab").forEach(function(sec){
  var tab=sec.id.slice(2), art=sec.querySelector("article");if(!art)return;
  art.insertBefore(makeBox(tab+"--general",tab,"General notes on this tab",art,false,"General notes on this tab"),art.firstChild);
  if(tab==="decisions"){
    var n=0;art.querySelectorAll("ol>li").forEach(function(li){n++;li.appendChild(makeBox(tab+"--item-"+n,tab,txt(li),li,true,"Your call"))});
  }
  art.querySelectorAll("h2").forEach(function(h){
    if(tab==="decisions")return;
    var end=h,nx=h.nextElementSibling;while(nx&&nx.tagName!=="H2"){end=nx;nx=nx.nextElementSibling}
    var box=makeBox(tab+"--"+(h.id||txt(h).toLowerCase().replace(/[^a-z0-9]+/g,"-")),tab,txt(h),h,false,"Notes on “"+txt(h)+"”");
    end.parentNode.insertBefore(box,end.nextSibling);
  });
});
if(!window.claude||!window.claude.use){Object.values(boxes).forEach(function(b){if(b.ta.value)b.st.textContent="Saved on this device only"});return}
window.claude.use("comments").then(function(c){if(!c)return;window._cm=c;document.querySelectorAll("button[data-anchor]").forEach(function(b){b.hidden=false})}).catch(function(){});
var tmo=setTimeout(function(){if(!loaded)Object.values(boxes).forEach(function(b){b.st.textContent="Notes store not reached; typing is kept on this device"})},10000);
window.claude.use("db").then(function(d){
  if(!d){clearTimeout(tmo);Object.values(boxes).forEach(function(b){b.st.textContent="Saved on this device only"});return}
  db=d;col=db.collection("notes");
  col.onSnapshot(function(snap){
    loaded=true;clearTimeout(tmo);
    snap.docs.forEach(function(s){var b=boxes[s.id];if(!b)return;var x=s.data()||{};
      if(document.activeElement!==b.ta&&typeof x.text==="string"){b.ta.value=x.text;draftSet(b.id,x.text)}
      b.verdict=x.verdict||"";paintVerdict(b);b.last=b.ta.value+"|"+b.verdict;if(!b.st.textContent||b.st.textContent.indexOf("device")>=0)b.st.textContent="Saved"});
    if(!snap.metadata||!snap.metadata.fromCache){Object.values(boxes).forEach(function(b){if(b.ta.value&&b.last!==b.ta.value+"|"+b.verdict)save(b)})}
  },function(e){clearTimeout(tmo);Object.values(boxes).forEach(function(b){b.st.textContent="Notes store error ("+((e&&e.code)||"error")+"); kept on this device"})});
}).catch(function(){});
})();
