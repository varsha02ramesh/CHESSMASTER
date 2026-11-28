async function newGame(mode){
  const error=document.getElementById('new-error');
  if(error) error.textContent='';
  const opponent=document.getElementById('opponent')?.value || '';
  try{
    const res=await fetch('/api/games',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({mode,opponent})});
    const data=await res.json();
    if(!res.ok) throw new Error(data.error||'Could not create game.');
    location.href='/game/'+data.game.id;
  }catch(e){if(error)error.textContent=e.message;}
}
function showPvp(){document.getElementById('pvp-form')?.classList.toggle('hidden');}
const glyphs={'K':'♔','Q':'♕','R':'♖','B':'♗','N':'♘','P':'♙','k':'♚','q':'♛','r':'♜','b':'♝','n':'♞','p':'♟'};
let game=null, selected=null, refreshTimer=null;
function fenBoard(fen){return fen.split(' ')[0].split('/').map(row=>{let a=[];for(const c of row){if(/[1-8]/.test(c))a.push(...Array(Number(c)).fill(''));else a.push(c)}return a})}
async function loadGame(){
 const root=document.getElementById('game-root'); if(!root)return;
 const id=root.dataset.gameId;
 try{const r=await fetch('/api/games/'+id);const d=await r.json();if(!r.ok)throw new Error(d.error);game=d.game;renderGame();}
 catch(e){root.innerHTML='<div class="panel">'+e.message+'</div>'}
}
function renderGame(){
 const root=document.getElementById('game-root');if(!root||!game)return;
 const rows=fenBoard(game.fen), whiteBottom=game.viewer_color==='white';
 const files='abcdefgh', boardSquares=[];
 for(let displayR=0;displayR<8;displayR++)for(let displayC=0;displayC<8;displayC++){
   const r=whiteBottom?displayR:7-displayR,c=whiteBottom?displayC:7-displayC;
   const piece=rows[r][c], sq=files[c]+(8-r), uciTargets=game.legal_moves.filter(m=>m.slice(0,2)===sq);
   const isSelected=selected===sq, isTarget=game.legal_moves.some(m=>m.slice(2,4)===sq&&m.slice(0,2)===selected);
   const capture=isTarget&&piece!=='';
   boardSquares.push(`<button class="square ${(r+c)%2?'dark':'light'} ${isSelected?'selected':''} ${isTarget?'target':''} ${capture?'capture':''}" data-square="${sq}" aria-label="${sq} ${piece||'empty'}"><span class="coord">${displayC===0?8-r:''}</span><span class="piece">${glyphs[piece]||''}</span></button>`);
 }
 const turnName=game.turn==='white'?game.white:game.black;
 const status=game.status==='finished'?(game.result==='1-0'?`White wins · ${game.white}`:game.result==='0-1'?`Black wins · ${game.black}`:'Draw'):game.check?'Check! '+turnName+' is in check':turnName+"'s turn";
 const san=game.san.map((m,i)=>i%2===0?`<span>${Math.floor(i/2)+1}. ${m}</span>`:`<span>${m}</span>`).join('');
 root.innerHTML=`<div class="game-layout"><div class="board-wrap"><div class="player-bar ${game.turn==='black'?'active':''}"><span class="piece-avatar">♚</span><b>${esc(game.black)}</b><small>${game.mode.toUpperCase()}</small></div><div class="board">${boardSquares.join('')}</div><div class="board-footer"><span>CHESSMASTER ARENA</span><span>GAME #${game.id}</span></div><div class="player-bar ${game.turn==='white'?'active':''}" style="margin-top:10px;margin-bottom:0"><span class="piece-avatar">♔</span><b>${esc(game.white)}</b><small>WHITE</small></div></div><aside class="game-side"><section class="panel"><div class="eyebrow">MATCH STATUS</div><div class="game-message">${esc(status)}</div><div class="turn-status">${game.status==='active'?(game.can_move?'YOUR TURN':'WAITING FOR OPPONENT'):'MATCH COMPLETE'}</div><div class="game-actions"><button class="btn ghost" id="refresh-game">Refresh</button><button class="btn ghost" id="resign-game" ${game.status==='finished'?'disabled':''}>Resign</button></div></section><section class="panel"><div class="eyebrow">MOVE HISTORY</div><div class="move-list">${san||'No moves played yet.'}</div></section><a class="btn gold full" href="/dashboard">Back to dashboard</a></aside></div>`;
 root.querySelectorAll('.square').forEach(el=>el.addEventListener('click',()=>onSquare(el.dataset.square)));
 document.getElementById('refresh-game')?.addEventListener('click',loadGame);
 document.getElementById('resign-game')?.addEventListener('click',doResign);
}
function esc(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
async function onSquare(sq){
 if(!game||game.status!=='active'||!game.can_move)return;
 const fromMoves=game.legal_moves.filter(m=>m.slice(0,2)===selected&&m.slice(2,4)===sq);
 if(fromMoves.length){
   let move=fromMoves[0];
   if(fromMoves.length>1){const choice=prompt('Promote to: queen (q), rook (r), bishop (b), knight (n)','q');if(!choice)return;move=fromMoves.find(m=>m[4]===choice.toLowerCase());if(!move)return;}
   await sendMove(move);return;
 }
 if(game.legal_moves.some(m=>m.slice(0,2)===sq)){selected=sq;renderGame();return;}
 selected=null;renderGame();
}
async function sendMove(uci){
 const r=await fetch(`/api/games/${game.id}/move`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({uci})});
 const d=await r.json();if(!r.ok){alert(d.error||'Move failed');return;}game=d.game;selected=null;renderGame();
}
async function doResign(){
 if(!confirm('Are you sure you want to resign this game?'))return;
 const r=await fetch(`/api/games/${game.id}/resign`,{method:'POST'});const d=await r.json();if(!r.ok){alert(d.error);return;}game=d.game;renderGame();
}
document.addEventListener('DOMContentLoaded',()=>{if(document.getElementById('game-root'))loadGame();});

