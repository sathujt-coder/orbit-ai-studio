/* Typed document editors keep the existing textarea contract and version checks.
   No backend mutations here; only existing action buttons can persist. */
(() => {
'use strict';
const labels={problem:'Vấn đề cần giải quyết',goals:'Mục tiêu',users:'Người sử dụng',scope:'Trong phạm vi',out_of_scope:'Ngoài phạm vi',assumptions:'Giả định',open_questions:'Câu hỏi còn mở',requirements:'Yêu cầu / mã yêu cầu',stories:'User stories',id:'Mã',kind:'Loại',description:'Mô tả',priority:'Ưu tiên',acceptance:'Tiêu chí nghiệm thu',actor:'Vai trò',goal:'Mục tiêu',benefit:'Lợi ích',objective:'Mục tiêu kế hoạch',tasks:'Công việc',title:'Tên công việc',depends_on:'Phụ thuộc (mã công việc)',effort_minutes:'Phút ước tính',rules:'Quy tắc phạm vi',forbidden:'Cụm từ không được phép',matches:'Nhóm cụm từ thay thế',evidence:'Bằng chứng',required:'Bắt buộc',deliverables:'Đầu ra',packages:'Gói công việc',criteria:'Tiêu chí',action:'Hành động',output:'Đầu ra',role:'Vai trò',sprints:'Sprint',assignments:'Phân công',milestones:'Milestone',capacity:'Công suất',start:'Bắt đầu',end:'Kết thúc',sprint:'Mã sprint',requirement:'Mã yêu cầu'};
const names={document:'Tài liệu nghiệp vụ', 'scope-contract':'Hợp đồng phạm vi','wbs-document':'Gói công việc WBS','estimate-document':'Ước lượng nguồn lực','schedule-document':'Lịch sprint và milestone'};
const node=(tag,txt,cls)=>{const e=document.createElement(tag);if(txt!==undefined)e.textContent=txt;if(cls)e.className=cls;return e};
const copy=x=>JSON.parse(JSON.stringify(x));
const button=(txt,fn,disabled)=>{const b=node('button',txt,'btn outline');b.type='button';b.disabled=disabled;b.onclick=fn;return b};
function seed(key,list,context,path){
 if(list.length){let v=copy(list[0]);if(v&&typeof v==='object'&&!Array.isArray(v)){if('id'in v)v.id='';return v}return Array.isArray(v)?['']:typeof v==='number'?0:''}
 if(key==='requirements'&&path==='Chi tiết.requirements'&&context==='document'&&location.pathname.includes('requirements'))return {id:'',kind:'functional',description:'',priority:'must',acceptance:['']};
 if(key==='stories')return {id:'',actor:'',goal:'',benefit:'',requirements:['']};
 if(key==='tasks')return {id:'',title:'',kind:'implement',requirements:[''],depends_on:[],effort_minutes:null};
 if(key==='rules')return location.pathname.includes('requirements')?{id:'',kind:'functional',required:true,evidence:'',matches:[['']]}:{requirement:'',kind:'implement',evidence:'',matches:[['']]};
 if(key==='matches')return [''];
 if(key==='sprints')return {id:'',start:'',end:'',capacity:{}};
 if(key==='assignments')return {id:'',sprint:null};
 if(key==='milestones')return {id:'',title:'',sprint:'',packages:[]};
 return '';
}
function renderValue(parent,key,value,change,refresh,locked,context,path=key){
 const label=labels[key]||key;
 if(Array.isArray(value)){
  const f=node('fieldset');f.append(node('legend',label));parent.append(f);
  value.forEach((item,i)=>{const row=node('div',undefined,'v07-array-row'),content=node('div');row.append(content);renderValue(content,String(i+1),item,v=>{value[i]=v;change(value)},refresh,locked,context,path+'.'+i);row.append(button('Xóa',()=>{value.splice(i,1);change(value);refresh()},locked));f.append(row)});
  f.append(button('+ Thêm',()=>{value.push(seed(key,value,context,path));change(value);refresh()},locked));return;
 }
 if(value!==null&&typeof value==='object'){
  const f=node('fieldset');f.append(node('legend',label));parent.append(f);
  for(const k of Object.keys(value))renderValue(f,k,value[k],v=>{value[k]=v;change(value)},refresh,locked,context,path+'.'+k);
  if(key==='capacity'||key==='assignments'){const role=node('input');role.placeholder='Mã vai trò / gói';role.disabled=locked;f.append(role,button('+ Thêm trường',()=>{const k=role.value.trim();if(k&&!Object.hasOwn(value,k)&&!['__proto__','constructor','prototype'].includes(k)){Object.defineProperty(value,k,{value:key==='capacity'?0:'',writable:true,enumerable:true,configurable:true});change(value);refresh()}},locked))}
  return;
 }
 const l=node('label',label),enumeration=key==='priority'?['must','should','could']:key==='kind'&&['functional','nonfunctional','implement','verify'].includes(value)?(location.pathname.includes('requirements')?['functional','nonfunctional']:['implement','verify']):null;
 let field;
 if(enumeration){field=node('select');for(const option of enumeration)field.append(new Option(option,option));field.value=value}
 else if(typeof value==='boolean'){field=node('select');field.append(new Option('Có','true'),new Option('Không','false'));field.value=String(value)}
 else {field=node(typeof value==='string'&&value.length>100||['problem','description','action','output','evidence'].includes(key)?'textarea':'input');if(typeof value==='number'||key==='effort_minutes'){field.type='number';field.min='0';field.step='1'}field.value=value??''}
 field.disabled=locked;field.setAttribute('aria-label',label);
 field.addEventListener('input',()=>change(typeof value==='boolean'?field.value==='true':typeof value==='number'||key==='effort_minutes'?(field.value===''?null:Number(field.value)):field.value===''&&value===null?null:field.value));
 l.append(field);parent.append(l);
}
function initEditor(t){
 const wrapper=node('section',undefined,'v07-editor');const original=t.closest('label')||t;original.after(wrapper);original.hidden=true;t.hidden=true;
 const native=Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value');let model,last='',scheduled=false;
 const refresh=()=>{wrapper.replaceChildren(node('h3',names[t.id]||'Biểu mẫu'),node('p','Các trường được lưu qua nút xác nhận hiện có. Quyền và kiểm tra phiên bản do máy chủ xác định.','v07-note'));
  if(model===undefined){wrapper.append(node('p','Chưa có dữ liệu nguồn hợp lệ.'));return}
  const save=()=>{if(t.readOnly||t.disabled){schedule();return}last=JSON.stringify(model,null,2);native.set.call(t,last)};
  const content=node('div');wrapper.append(content);renderValue(content,'Chi tiết',model,v=>{model=v;save()},refresh,t.readOnly,t.id);
 };
 const sync=()=>{scheduled=false;let raw=native.get.call(t);last=raw;
  if(!raw&&t.id==='scope-contract'){model=location.pathname.includes('requirements')?{rules:[],forbidden:[],nonblocking_questions:[]}:{forbidden:[],rules:[]}}
  else{try{model=JSON.parse(raw)}catch{model=undefined}}
  refresh();
 };
 const schedule=()=>{if(!scheduled){scheduled=true;queueMicrotask(sync)}};
 Object.defineProperty(t,'value',{configurable:true,get(){return native.get.call(t)},set(v){native.set.call(t,v);schedule()}});
 new MutationObserver(()=>{if(native.get.call(t)!==last)schedule();else refresh()}).observe(t,{attributes:true,attributeFilter:['readonly','disabled']});
 sync();
}
function readout(el){
 const target=node('div',undefined,'v07-readout');el.after(target);el.hidden=true;
 function show(){target.replaceChildren();let data;try{data=JSON.parse(el.textContent)}catch{target.textContent=el.textContent;return}
  function entry(v,p){if(v&&typeof v==='object'){const dl=node('dl');for(const [k,x] of Object.entries(v)){dl.append(node('dt',labels[k]||k));const dd=node('dd');entry(x,dd);dl.append(dd)}p.append(dl)}else p.append(document.createTextNode(v===null?'Chưa xác định':String(v)))}
  entry(data,target)
 }new MutationObserver(show).observe(el,{childList:true,characterData:true,subtree:true});show();
}
function nav(){if(location.pathname==='/'||location.pathname==='/index.html')return;const n=node('nav',undefined,'v07-nav');n.setAttribute('aria-label','Điều hướng ORBIT');n.append(node('strong','ORBIT · Unified Workspace'));for(const [title,url] of [['Tổng quan','/'],['Yêu cầu','/requirements.html'],['Kế hoạch','/planning.html'],['Công việc','/queue.html'],['Nghiệm thu','/access.html'],['Vận hành','/monitoring.html'],['Tài khoản','/account.html']]){const a=node('a',title);a.href=url;if(location.pathname===url)a.setAttribute('aria-current','page');n.append(a)}document.body.prepend(n)}
document.addEventListener('DOMContentLoaded',()=>{nav();if(/\/(requirements|planning)\.html$/.test(location.pathname)){for(const t of document.querySelectorAll('textarea'))if(Object.hasOwn(names,t.id))initEditor(t);for(const el of document.querySelectorAll('pre'))if(el.id!=='scope-idea')readout(el)}if(/\/access\.html$/.test(location.pathname))for(const id of ['members','audit','acceptance']){const e=document.getElementById(id);if(e)readout(e)}});
})();
