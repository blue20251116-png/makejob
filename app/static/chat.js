/* MAKEJOB conversational agent page. Uses shell/esc/api/state/toast/loader/oppCard/render/refresh/won from app.js. */
const chat = {loaded:false, loading:false, sending:false, pending:'', greeting:null, messages:[], memories:[], llm:true, remaining:null,
              panel:null, briefing:null, todos:[], reacted:{}, posting:false};
const MEMORY_LABEL = {trait:'성향', strength:'강점', dislike:'싫어하는 것', goal:'목표', constraint:'조건', fact:'상황'};
const RUN_LABEL = {recruitment:'채용 일정 확인', application:'기업별 지원서', earnings:'수익 확인', submission:'지원서 제출 요청'};
const RUN_STATUS = {completed:['완료','verified'], draft_ready:['초안 준비 · 검토 대기','demo'], needs_input:['추가 정보 필요','demo'], blocked:['외부 실행 불가','warning']};
const NEXT_LABEL = {applications:'이력서·지원 관리로 →', recruitments:'채용 일정 보기 →', earnings:'수익 관리로 →', profile:'내 역량 입력하기 →', search:'기회 탐색으로 →', agent:'AI 실행 센터로 →'};

async function loadChat(force=false){
  if((chat.loaded && !force) || chat.loading) return;
  chat.loading=true;
  try{
    const [d,b,t]=await Promise.all([api('/agent/messages'),api('/agent/briefing'),api('/agent/todos')]);
    Object.assign(chat,{greeting:d.greeting,messages:d.messages,memories:d.memories,llm:d.llm_available,remaining:d.remaining_today,
                        briefing:b,todos:t.todos,loaded:true});
  }catch(err){toast(err.message,true);}
  finally{chat.loading=false;}
  if(state.page==='chat') render();
}

// Only **bold** is rendered; everything else stays escaped text.
function chatText(v){return esc(v).replace(/\*\*(.+?)\*\*/g,'<strong>$1</strong>').replace(/\n/g,'<br>');}

// Reactions teach the agent this user's taste (app/personalize.py).
function feedbackRow(id){
  const r=chat.reacted[id];
  if(r) return `<div class="chat-feedback done">${r>0?'👍 관심 있다고 기억할게요':'👎 비슷한 건 덜 추천할게요'}</div>`;
  return `<div class="chat-feedback"><button class="pill" data-feedback="1" data-opp="${esc(id)}">👍 관심 있어요</button><button class="pill" data-feedback="-1" data-opp="${esc(id)}">👎 별로예요</button></div>`;
}

// Result of a bounded in-app workflow the agent ran (assistant_api.execute).
function runCard(run){
  const [label,cls]=RUN_STATUS[run.status]||[run.status,''];
  const steps=(run.steps||[]).map(st=>`<div class="agent-step"><span>${st.status==='completed'?'✓':st.status==='blocked'?'✕':'•'}</span><div><b>${esc(st.name)}</b><p>${esc(st.detail)}</p></div></div>`).join('');
  const items=(run.result?.items||[]).map(it=>`<div class="assistant-opportunity"><b>${esc(it.title)}</b><p>${esc(it.notice||'')} · 적합도 ${esc(it.match_score)}</p>${/^https:\/\//.test(it.source_url||'')?`<a href="${esc(it.source_url)}" target="_blank" rel="noopener noreferrer">원본 공고 ↗</a>`:''}</div>`).join('');
  const next=run.result?.next_page&&NEXT_LABEL[run.result.next_page]?`<button class="btn ghost" data-nav="${esc(run.result.next_page)}">${NEXT_LABEL[run.result.next_page]}</button>`:'';
  return `<div class="card chat-run"><div class="list-row"><b>${esc(RUN_LABEL[run.intent]||run.intent)}</b><span class="badge ${cls}">${esc(label)}</span></div><p class="small">${esc(run.summary)}</p><div class="agent-steps">${steps}</div>${items}${next}</div>`;
}

// A post the user pasted in, saved as an opportunity only they can see.
function savedPostCard(p){
  if(p.error) return `<div class="chat-note warn">${esc(p.error)}</div>`;
  const opp=state.opportunities.find(o=>o.id===p.opportunity_id);
  const warn=(p.risk_flags||[]).length?`<div class="chat-note warn">⚠ 위험 신호가 있어 추천 목록에서 뺐어요. 선입금·개인정보 요구에 주의하세요.</div>`:
    !p.matches_conditions?`<div class="chat-note warn">지금 내 조건(시간·지역·자격)과 맞지 않아 추천 목록에는 안 보여요.</div>`:'';
  return `<div class="chat-note">✓ 공고를 정리해 나만 보는 기회로 저장했어요</div>${opp?oppCard(opp,true)+feedbackRow(opp.id):`<div class="card chat-run"><b>${esc(p.title)}</b></div>`}${warn}`;
}

function bubble(m){
  const meta=m.meta||{};
  const extras=[];
  if(Object.keys(meta.profile_changes||{}).length) extras.push(`<div class="chat-note">✓ 내 역량 정보를 업데이트했어요</div>`);
  if((meta.memories_added||[]).length) extras.push(`<div class="chat-note">✓ ${meta.memories_added.map(x=>esc(x.text)).join(' · ')} — 기억해 둘게요</div>`);
  if((meta.todos_added||[]).length) extras.push(`<div class="chat-note">✓ 할 일에 추가: ${meta.todos_added.map(t=>esc(t.title)+(t.due_label?` (${esc(t.due_label)})`:'')).join(' · ')}</div>`);
  if((meta.todos_done||[]).length) extras.push(`<div class="chat-note">✓ 완료 처리: ${meta.todos_done.map(esc).join(' · ')}</div>`);
  if(meta.saved_post) extras.push(savedPostCard(meta.saved_post));
  const recs=(meta.recommended||[]).map(id=>state.opportunities.find(o=>o.id===id)).filter(Boolean);
  if(recs.length) extras.push(`<div class="chat-cards">${recs.map(o=>`<div>${oppCard(o,true)}${feedbackRow(o.id)}</div>`).join('')}</div>`);
  if(meta.run) extras.push(runCard(meta.run));
  if(meta.task_id) extras.push(`<button class="btn secondary" data-view-task="${esc(meta.task_id)}">만든 초안 확인하기 →</button>`);
  return `<div class="chat-row ${m.role}"><div class="chat-bubble">${chatText(m.content)}</div>${extras.length?`<div class="chat-extras">${extras.join('')}</div>`:''}</div>`;
}

// Daily briefing from the user's own records (app/daily.py); no model call.
function briefingCard(){
  const b=chat.briefing;if(!b) return '';
  const g=b.goal||{};
  const lines=[];
  (b.todos_due||[]).forEach(t=>lines.push(`<li>📌 ${esc(t.title)} <span class="muted">${esc(t.due_label)}</span></li>`));
  (b.closing_soon||[]).forEach(c=>lines.push(`<li>⏰ 관심 공고 마감 ${esc(c.label)}: ${esc(c.title)}</li>`));
  (b.new_matches||[]).forEach(n=>lines.push(`<li>✨ 새로 맞는 기회: ${esc(n.title)}</li>`));
  if(b.pending_approvals) lines.push(`<li>📝 검토를 기다리는 초안 ${b.pending_approvals}개 <button class="btn ghost inline" data-nav="agent">보기 →</button></li>`);
  const goal=g.target_krw?`<div class="goal"><div class="list-row small"><span>${esc(g.month)} 목표 ${won(g.target_krw)}</span><b>순수익 ${won(g.net_krw)} · ${g.percent}%</b></div><div class="goal-bar"><span style="width:${Math.max(0,Math.min(100,g.percent))}%"></span></div></div>`:'';
  return `<div class="card briefing"><div class="list-row"><b>오늘의 브리핑 · ${esc(b.date)}</b><span class="muted small">열린 할 일 ${b.open_todos}개</span></div>${goal}${lines.length?`<ul>${lines.join('')}</ul>`:'<p class="muted small" style="margin:8px 0 0">오늘 챙길 일은 없어요. 에이전트에게 다음 할 일을 물어보세요.</p>'}</div>`;
}

function memoryPanel(){
  return `<div class="card chat-panel"><div class="list-row"><h4 style="margin:0">에이전트가 기억하는 나</h4><button class="btn ghost" data-panel="memory">닫기 ×</button></div>${chat.memories.length?chat.memories.map(m=>`<div class="list-row"><span><span class="badge">${esc(MEMORY_LABEL[m.kind]||m.kind)}</span> ${esc(m.text)}</span><button class="btn ghost" data-forget="${esc(m.id)}">잊기</button></div>`).join(''):'<p class="muted small">아직 기억한 내용이 없어요. 대화를 나누면 여기에 쌓여요.</p>'}<p class="muted small">기억과 👍/👎 반응은 나에게 맞는 추천에만 쓰이고, 언제든 지울 수 있어요.</p></div>`;
}

function todoPanel(){
  const rows=chat.todos.map(t=>`<div class="list-row todo"><label><input type="checkbox" data-todo-done="${esc(t.id)}"> ${esc(t.title)}${t.due_label?` <span class="muted small">${esc(t.due_label)}</span>`:''}${t.source==='agent'?' <span class="badge">AI</span>':''}</label><button class="btn ghost" data-todo-delete="${esc(t.id)}">삭제</button></div>`).join('');
  return `<div class="card chat-panel"><div class="list-row"><h4 style="margin:0">할 일</h4><span><button class="btn ghost" data-calendar>캘린더로 내보내기</button><button class="btn ghost" data-panel="todos">닫기 ×</button></span></div>
    <form id="todo-form" class="todo-form"><input name="title" maxlength="200" placeholder="할 일 (예: 크몽 포트폴리오 올리기)" required><input name="due" type="date"><button class="btn" type="submit">추가</button></form>
    ${rows||'<p class="muted small">할 일이 없어요. "금요일까지 포트폴리오 끝내기 기억해줘"처럼 에이전트에게 말해도 돼요.</p>'}
    <p class="muted small">내보낸 .ics 파일은 구글 캘린더·아이폰 캘린더에서 가져오기 할 수 있어요. 마감 1시간 전 알림이 들어 있어요.</p></div>`;
}

function postPanel(){
  return `<div class="card chat-panel"><div class="list-row"><h4 style="margin:0">다른 곳에서 본 공고 등록</h4><button class="btn ghost" data-panel="post">닫기 ×</button></div>
    <p class="muted small">알바몬·사람인·크몽·당근 등에서 본 공고 글을 그대로 붙여넣으면 AI가 정리해서 나만 보는 기회로 저장해요. 추천·초안 만들기에 바로 쓸 수 있어요.</p>
    <form id="post-form" class="stack"><textarea name="text" rows="6" minlength="30" maxlength="8000" placeholder="공고 내용을 붙여넣으세요" required></textarea><input name="source_url" maxlength="1000" placeholder="원본 링크 (선택, https://...)"><button class="btn" type="submit" ${chat.posting?'disabled':''}>${chat.posting?loader('정리하는 중'):'정리해서 저장'}</button></form></div>`;
}

function chatPage(){
  if(!chat.loaded){loadChat();return shell(`<div class="card">${loader('대화를 불러오는 중')}</div>`,'AI 에이전트','');}
  const last=chat.messages[chat.messages.length-1];
  const quick=chat.sending?[]:(last?(last.role==='assistant'?(last.meta?.quick_replies||[]):[]):(chat.greeting?.quick_replies||[]));
  const rows=[chat.greeting?bubble({role:'assistant',content:chat.greeting.content}):'',...chat.messages.map(bubble)];
  if(chat.sending) rows.push(bubble({role:'user',content:chat.pending}),`<div class="chat-row assistant"><div class="chat-bubble typing"><span></span><span></span><span></span></div></div>`);
  const panel={memory:memoryPanel,todos:todoPanel,post:postPanel}[chat.panel];
  return shell(`<div class="chat-wrap">
    ${briefingCard()}
    <div class="chat-tools"><button class="btn ghost" data-panel="todos">할 일 ${chat.todos.length}개</button><button class="btn ghost" data-panel="post">공고 붙여넣기</button><button class="btn ghost" data-panel="memory">나에 대한 기억 ${chat.memories.length}개</button><button class="btn ghost" data-chat-reset>새 대화</button></div>
    ${panel?panel():''}
    ${chat.llm?'':'<div class="notice">AI 연결이 아직 안 되어 있어요. 서버의 LLM_PROVIDER 설정을 확인해 주세요.</div>'}
    <div class="chat-log" id="chat-log">${rows.join('')}</div>
    ${quick.length?`<div class="chat-quick">${quick.map(q=>`<button class="pill" data-quick="${esc(q)}">${esc(q)}</button>`).join('')}</div>`:''}
    <form id="chat-form" class="chat-input"><textarea name="message" rows="1" maxlength="2000" placeholder="편하게 말해 주세요 (공고 글을 붙여넣어도 돼요)" ${chat.sending?'disabled':''}></textarea><button class="btn" type="submit" ${chat.sending?'disabled':''}>보내기</button></form>
    ${chat.remaining!==null?`<p class="muted small" style="text-align:right;margin:6px 2px 0">오늘 남은 대화 ${chat.remaining}회</p>`:''}
  </div>`,'AI 에이전트','대화하면서 나를 알아가고, 나에게 맞는 일을 찾아 준비까지 돕습니다.');
}

// On phones the log is not its own scroll box, so the page itself scrolls to the input.
function scrollChat(){const log=document.getElementById('chat-log');if(!log)return;log.scrollTop=log.scrollHeight;if(window.matchMedia('(max-width:720px)').matches)document.getElementById('chat-form')?.scrollIntoView({block:'end'});}

async function sendChat(text){
  text=(text||'').trim();
  if(!text||chat.sending) return;
  chat.sending=true;chat.pending=text;render();scrollChat();
  try{
    const reply=await api('/agent/messages',{method:'POST',body:JSON.stringify({message:text})});
    const meta=reply.meta||{};
    // Profile changes, saved posts and new drafts change what the rest of the app shows.
    if(Object.keys(meta.profile_changes||{}).length||meta.task_id||meta.run||meta.saved_post||(meta.recommended||[]).length) await refresh();
    await loadChat(true);
  }catch(err){toast(err.message,true);}
  finally{chat.sending=false;chat.pending='';render();scrollChat();}
}

async function downloadCalendar(){
  const res=await fetch('/api/agent/calendar.ics',{headers:{Authorization:'Bearer '+token()}});
  if(!res.ok) throw Error('캘린더 파일을 만들지 못했어요.');
  const url=URL.createObjectURL(await res.blob());
  const a=document.createElement('a');a.href=url;a.download='makejob.ics';document.body.appendChild(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}

document.addEventListener('submit',async e=>{
  const form=e.target;
  if(form.id==='chat-form'){e.preventDefault();sendChat(form.message.value);return;}
  if(form.id==='todo-form'){
    e.preventDefault();
    try{await api('/agent/todos',{method:'POST',body:JSON.stringify({title:form.title.value,due:form.due.value||null})});await loadChat(true);toast('할 일을 추가했어요.');}
    catch(err){toast(err.message,true);}
    return;
  }
  if(form.id==='post-form'){
    e.preventDefault();
    if(chat.posting) return;
    const body={text:form.text.value,source_url:form.source_url.value.trim()};
    chat.posting=true;render();
    try{const p=await api('/agent/posts',{method:'POST',body:JSON.stringify(body)});chat.panel=null;await refresh();
        toast(p.matches_conditions?`"${p.title}" 저장했어요. 추천 목록에서 볼 수 있어요.`:`"${p.title}" 저장했어요. 지금 조건과는 맞지 않아요.`);}
    catch(err){toast(err.message,true);}
    finally{chat.posting=false;render();}
  }
});
document.addEventListener('keydown',e=>{
  if(e.target.closest?.('#chat-form') && e.key==='Enter' && !e.shiftKey && !e.isComposing){e.preventDefault();sendChat(e.target.value);}
});
document.addEventListener('change',async e=>{
  const id=e.target.dataset?.todoDone;if(!id) return;
  try{await api('/agent/todos/'+id+'/done',{method:'POST'});await loadChat(true);toast('완료했어요. 수고했어요!');}catch(err){toast(err.message,true);}
});
document.addEventListener('click',async e=>{
  const el=e.target.closest('[data-quick],[data-forget],[data-chat-reset],[data-panel],[data-feedback],[data-todo-delete],[data-calendar]');
  if(!el) return;
  try{
    if(el.dataset.feedback){const value=Number(el.dataset.feedback);await api('/agent/feedback',{method:'POST',body:JSON.stringify({opportunity_id:el.dataset.opp,value})});chat.reacted[el.dataset.opp]=value;await refresh();return;}
    if(el.dataset.quick!==undefined){sendChat(el.dataset.quick);return;}
    if(el.dataset.panel){chat.panel=chat.panel===el.dataset.panel?null:el.dataset.panel;render();return;}
    if(el.dataset.forget){await api('/agent/memories/'+el.dataset.forget,{method:'DELETE'});await loadChat(true);toast('잊었어요.');return;}
    if(el.dataset.todoDelete){await api('/agent/todos/'+el.dataset.todoDelete,{method:'DELETE'});await loadChat(true);return;}
    if(el.dataset.calendar!==undefined){await downloadCalendar();return;}
    if(el.dataset.chatReset!==undefined){if(!window.confirm('대화 기록을 지우고 새로 시작할까요? 기억한 내용은 남아요.'))return;await api('/agent/messages',{method:'DELETE'});await loadChat(true);}
  }catch(err){toast(err.message,true);}
});
