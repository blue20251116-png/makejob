/* MAKEJOB conversational agent page. Uses shell/esc/api/state/toast/loader/oppCard/render/refresh from app.js. */
const chat = {loaded:false, loading:false, sending:false, pending:'', greeting:null, messages:[], memories:[], llm:true, remaining:null, showMemory:false};
const MEMORY_LABEL = {trait:'성향', strength:'강점', dislike:'싫어하는 것', goal:'목표', constraint:'조건', fact:'상황'};
const RUN_LABEL = {recruitment:'채용 일정 확인', application:'기업별 지원서', earnings:'수익 확인', submission:'지원서 제출 요청'};
const RUN_STATUS = {completed:['완료','verified'], draft_ready:['초안 준비 · 검토 대기','demo'], needs_input:['추가 정보 필요','demo'], blocked:['외부 실행 불가','warning']};
const NEXT_LABEL = {applications:'이력서·지원 관리로 →', recruitments:'채용 일정 보기 →', earnings:'수익 관리로 →', profile:'내 역량 입력하기 →', search:'기회 탐색으로 →', agent:'AI 실행 센터로 →'};

// Reactions teach the agent this user's taste (app/personalize.py).
chat.reacted={};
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

async function loadChat(force=false){
  if((chat.loaded && !force) || chat.loading) return;
  chat.loading=true;
  try{
    const d=await api('/agent/messages');
    Object.assign(chat,{greeting:d.greeting,messages:d.messages,memories:d.memories,llm:d.llm_available,remaining:d.remaining_today,loaded:true});
  }catch(err){toast(err.message,true);}
  finally{chat.loading=false;}
  if(state.page==='chat') render();
}

// Only **bold** is rendered; everything else stays escaped text.
function chatText(v){return esc(v).replace(/\*\*(.+?)\*\*/g,'<strong>$1</strong>').replace(/\n/g,'<br>');}

function bubble(m){
  const meta=m.meta||{};
  const extras=[];
  const changes=Object.keys(meta.profile_changes||{});
  if(changes.length) extras.push(`<div class="chat-note">✓ 내 역량 정보를 업데이트했어요</div>`);
  if((meta.memories_added||[]).length) extras.push(`<div class="chat-note">✓ ${meta.memories_added.map(x=>esc(x.text)).join(' · ')} — 기억해 둘게요</div>`);
  const recs=(meta.recommended||[]).map(id=>state.opportunities.find(o=>o.id===id)).filter(Boolean);
  if(recs.length) extras.push(`<div class="chat-cards">${recs.map(o=>`<div>${oppCard(o,true)}${feedbackRow(o.id)}</div>`).join('')}</div>`);
  if(meta.run) extras.push(runCard(meta.run));
  if(meta.task_id) extras.push(`<button class="btn secondary" data-view-task="${esc(meta.task_id)}">만든 초안 확인하기 →</button>`);
  return `<div class="chat-row ${m.role}"><div class="chat-bubble">${chatText(m.content)}</div>${extras.length?`<div class="chat-extras">${extras.join('')}</div>`:''}</div>`;
}

function chatPage(){
  if(!chat.loaded){loadChat();return shell(`<div class="card">${loader('대화를 불러오는 중')}</div>`,'AI 에이전트','');}
  const last=chat.messages[chat.messages.length-1];
  const quick=chat.sending?[]:(last?(last.role==='assistant'?(last.meta?.quick_replies||[]):[]):(chat.greeting?.quick_replies||[]));
  const rows=[chat.greeting?bubble({role:'assistant',content:chat.greeting.content}):'',...chat.messages.map(bubble)];
  if(chat.sending) rows.push(bubble({role:'user',content:chat.pending}),`<div class="chat-row assistant"><div class="chat-bubble typing"><span></span><span></span><span></span></div></div>`);
  const memory=chat.showMemory?`<div class="card chat-memory"><div class="list-row"><h4 style="margin:0">에이전트가 기억하는 나</h4><button class="btn ghost" data-chat-memory>닫기 ×</button></div>${chat.memories.length?chat.memories.map(m=>`<div class="list-row"><span><span class="badge">${esc(MEMORY_LABEL[m.kind]||m.kind)}</span> ${esc(m.text)}</span><button class="btn ghost" data-forget="${esc(m.id)}">잊기</button></div>`).join(''):'<p class="muted small">아직 기억한 내용이 없어요. 대화를 나누면 여기에 쌓여요.</p>'}<p class="muted small">기억은 추천에만 쓰이고, 언제든 지울 수 있어요.</p></div>`:'';
  return shell(`${memory}<div class="chat-wrap">
    <div class="chat-tools"><button class="btn ghost" data-chat-memory>나에 대한 기억 ${chat.memories.length}개</button><button class="btn ghost" data-chat-reset>새 대화</button></div>
    ${chat.llm?'':'<div class="notice">AI 연결이 아직 안 되어 있어요. 서버의 LLM_PROVIDER 설정을 확인해 주세요.</div>'}
    <div class="chat-log" id="chat-log">${rows.join('')}</div>
    ${quick.length?`<div class="chat-quick">${quick.map(q=>`<button class="pill" data-quick="${esc(q)}">${esc(q)}</button>`).join('')}</div>`:''}
    <form id="chat-form" class="chat-input"><textarea name="message" rows="1" maxlength="2000" placeholder="편하게 말해 주세요" ${chat.sending?'disabled':''}></textarea><button class="btn" type="submit" ${chat.sending?'disabled':''}>보내기</button></form>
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
    // Profile changes and new drafts change what the rest of the app shows.
    if(Object.keys(meta.profile_changes||{}).length||meta.task_id||meta.run||(meta.recommended||[]).length) await refresh();
    await loadChat(true);
  }catch(err){toast(err.message,true);}
  finally{chat.sending=false;chat.pending='';render();scrollChat();}
}

document.addEventListener('submit',e=>{
  if(e.target.id!=='chat-form') return;
  e.preventDefault();
  sendChat(e.target.message.value);
});
document.addEventListener('keydown',e=>{
  if(e.target.closest?.('#chat-form') && e.key==='Enter' && !e.shiftKey && !e.isComposing){e.preventDefault();sendChat(e.target.value);}
});
document.addEventListener('click',async e=>{
  const el=e.target.closest('[data-quick],[data-forget],[data-chat-reset],[data-chat-memory],[data-feedback]');
  if(!el) return;
  try{
    if(el.dataset.feedback){const value=Number(el.dataset.feedback);await api('/agent/feedback',{method:'POST',body:JSON.stringify({opportunity_id:el.dataset.opp,value})});chat.reacted[el.dataset.opp]=value;await refresh();return;}
    if(el.dataset.quick!==undefined){sendChat(el.dataset.quick);return;}
    if(el.dataset.chatMemory!==undefined){chat.showMemory=!chat.showMemory;render();return;}
    if(el.dataset.forget){await api('/agent/memories/'+el.dataset.forget,{method:'DELETE'});await loadChat(true);toast('잊었어요.');return;}
    if(el.dataset.chatReset!==undefined){if(!window.confirm('대화 기록을 지우고 새로 시작할까요? 기억한 내용은 남아요.'))return;await api('/agent/messages',{method:'DELETE'});await loadChat(true);}
  }catch(err){toast(err.message,true);}
});
