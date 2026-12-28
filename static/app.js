const {useState,useEffect}=React,{createRoot}=ReactDOM;
const h=htm.bind(React.createElement);
let token="";
async function api(path,method="GET",body){
  const r=await fetch("/api/"+path,{method,headers:{"Content-Type":"application/json",Authorization:"Bearer "+token},body:body&&JSON.stringify(body)});
  const d=await r.json().catch(()=>({})); if(!r.ok) throw Error(d.detail||"Request failed"); return d;
}
function csv(name,rows){
  if(!rows.length) return;
  const cell=v=>'"'+String(v??"").replace(/^[=+\-@]/,"'$&").replace(/"/g,'""')+'"';
  const text=[Object.keys(rows[0]),...rows.map(Object.values)].map(r=>r.map(cell).join(",")).join("\n");
  const a=document.createElement("a");a.href=URL.createObjectURL(new Blob([text]));a.download=name+".csv";a.click();
}
function Form({fields,onSave,label,initial={}}){
  const [v,set]=useState(initial);
  return h`<form onSubmit=${async e=>{e.preventDefault();if(await onSave(v))set({})}}>
    ${fields.map(([k,type])=>Array.isArray(type)
      ?h`<select key=${k} aria-label=${k} required value=${v[k]||""} onChange=${e=>set({...v,[k]:e.target.value})}><option value="">${k}</option>${type.map(o=>{const [val,text]=Array.isArray(o)?o:[o,o];return h`<option key=${val} value=${val}>${text}</option>`})}</select>`
      :h`<input key=${k} aria-label=${k} title=${k} type=${type} placeholder=${k} value=${v[k]??""} onChange=${e=>set({...v,[k]:e.target.value})}/>`)}
    <button class="on">${label}</button></form>`;
}
function Table({rows,actions,name}){
  const [q,setQ]=useState("");
  const shown=rows.filter(r=>Object.values(r).join(" ").toLowerCase().includes(q.toLowerCase()));
  return h`<div class="row"><input placeholder="Search" value=${q} onChange=${e=>setQ(e.target.value)}/><button onClick=${()=>csv(name,shown)}>Download CSV</button></div>
  <div class="scroll">${shown.length?h`<table><thead><tr>${Object.keys(shown[0]).map(k=>h`<th key=${k}>${k.replace("_"," ")}</th>`)}${actions&&h`<th>actions</th>`}</tr></thead>
  <tbody>${shown.map(r=>h`<tr key=${r.id||r.employee_id}>${Object.entries(r).map(([k,x])=>h`<td key=${k}>${String(x??"")}</td>`)}${actions&&h`<td>${actions(r)}</td>`}</tr>`)}</tbody></table>`:h`<p>No records yet.</p>`}</div>`;
}
function App(){
  const [user,setUser]=useState(),[tab,setTab]=useState("dashboard"),[data,setData]=useState(),[people,setPeople]=useState([]),
    [msg,setMsg]=useState(""),[edit,setEdit]=useState(),[dark,setDark]=useState(false),[month,setMonth]=useState(new Date().toISOString().slice(0,7));
  const load=async()=>{try{setData({tab,v:await api(tab=="payroll"?"payroll/"+month:tab)});setPeople(await api("employees"))}catch(e){setMsg(e.message)}};
  useEffect(()=>{document.body.className=dark?"dark":""},[dark]);
  useEffect(()=>{if(!user)return;setMsg("");load();const t=setInterval(load,30000);return()=>clearInterval(t)},[user,tab,month]);
  const act=async(...a)=>{try{await api(...a);setMsg("Saved");await load();return true}catch(e){setMsg(e.message);return false}};
  if(!user) return h`<main><h1>Workforce sign in</h1><${Form} label="Sign in" fields=${[["email","email"],["password","password"]]} onSave=${async v=>{try{const d=await api("login","POST",v);token=d.token;setUser(d.user);setMsg("")}catch(e){setMsg(e.message)}}}/><p>${msg}</p></main>`;
  const hr=["admin","hr"].includes(user.role),lead=hr||user.role=="manager",v=data?.tab==tab?data.v:null;
  let view=h`<p>Loading</p>`;
  if(v&&tab=="dashboard") view=h`<div class="row">${[["Employees",v.total],["Active",v.active],["Present today",v.attendance+"%"],["Tasks done",v.completion+"%"],["Overdue",v.overdue]].map(([k,n])=>h`<div class="kpi" key=${k}>${k}<b>${n}</b></div>`)}</div>
    <h3>Headcount by department</h3>${Object.entries(v.departments).map(([k,n])=>h`<div key=${k}>${k}: ${n}<div class="bar" style=${{width:100*n/v.active+"%"}}/></div>`)}
    <h3>Task completion by employee</h3>${v.ranking.map((r,i)=>h`<div key=${i}>${r.name}: ${r.rate}%<div class="bar" style=${{width:r.rate+"%"}}/></div>`)}`;
  if(v&&tab=="employees") view=h`${hr&&h`<${Form} key=${edit?.id||"new"} initial=${edit} label=${edit?"Save changes":"Add employee"}
      fields=${[["name","text"],["email","email"],["password","password"],["role",["admin","hr","manager","employee"]],["department","text"],["designation","text"],["salary","number"],["status",["Active","Inactive","Resigned"]],["joined","date"]]}
      onSave=${async x=>{const ok=await act(edit?"employees/"+edit.id:"employees",edit?"PUT":"POST",x);if(ok)setEdit();return ok}}/>`}
    <${Table} name="employees" rows=${v} actions=${hr&&(r=>h`<button onClick=${()=>setEdit(r)}>Edit</button>${user.role=="admin"&&r.id!=user.id&&h`<button onClick=${()=>act("employees/"+r.id,"DELETE")}>Deactivate</button>`}`)}/>`;
  if(v&&tab=="attendance") view=h`<div class="row"><button class="on" onClick=${()=>act("clock","POST")}>Check in / out</button></div><${Table} name="attendance" rows=${v}/>`;
  if(v&&tab=="leaves") view=h`<${Form} label="Apply for leave" fields=${[["kind",["sick","casual","annual","unpaid"]],["start","date"],["end","date"]]} onSave=${x=>act("leaves","POST",x)}/>
    <${Table} name="leaves" rows=${v} actions=${lead&&(r=>r.status=="Pending"&&r.employee_id!=user.id&&["Approved","Rejected"].map(s=>h`<button key=${s} onClick=${()=>act("leaves/"+r.id+"/"+s,"PUT")}>${s=="Approved"?"Approve":"Reject"}</button>`))}/>`;
  if(v&&tab=="tasks") view=h`${["admin","manager"].includes(user.role)&&h`<${Form} label="Assign task" fields=${[["employee_id",people.map(p=>[p.id,p.name])],["title","text"],["due","date"],["priority",["Low","Medium","High"]]]} onSave=${x=>act("tasks","POST",x)}/>`}
    <${Table} name="tasks" rows=${v} actions=${r=>["In Progress","Completed"].map(s=>h`<button key=${s} onClick=${()=>act("tasks/"+r.id+"/"+s,"PUT")}>${s}</button>`)}/>`;
  if(v&&tab=="payroll") view=h`<div class="row"><input type="month" value=${month} onChange=${e=>setMonth(e.target.value)}/></div><${Table} name=${"payroll-"+month} rows=${v}/>`;
  return h`<div class="app"><nav><b>${user.name}</b>${["dashboard","employees","attendance","leaves","tasks","payroll"].map(t=>h`<button key=${t} class=${t==tab?"on":""} onClick=${()=>{setTab(t);setEdit()}}>${t[0].toUpperCase()+t.slice(1)}</button>`)}
    <button onClick=${()=>setDark(!dark)}>${dark?"Light":"Dark"} theme</button><button onClick=${()=>{token="";setUser();setData();setTab("dashboard")}}>Sign out</button></nav>
    <main><h2>${tab[0].toUpperCase()+tab.slice(1)}</h2><p role="status">${msg}</p>${view}</main></div>`;
}
createRoot(document.getElementById("root")).render(h`<${App}/>`);
