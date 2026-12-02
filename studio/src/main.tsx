import React,{useEffect,useRef,useState} from 'react'
import {createRoot} from 'react-dom/client'
import {AudioLines,AudioWaveform,CassetteTape,Check,ChevronDown,CircleHelp,Clapperboard,Download,Film,Headphones,Mic,Pause,Play,RotateCcw,Square,X} from 'lucide-react'
import '@fontsource-variable/manrope'
import '@fontsource/ibm-plex-mono/400.css'
import {prepareTake,type Take} from './audio'
import './studio.css'

const formats=[{id:'short',time:'8–12s',max:3},{id:'medium',time:'15–20s',max:5},{id:'long',time:'30s',max:7}]
const api=import.meta.env.VITE_API_URL||''
type Cue={take:number;start:number;kind:string;words?:string}
type Job={id:string;state:string;step:string;progress:number;error?:string;frame?:number;total?:number;plan?:{title:string;premise:string;genre:string;cues:Cue[];duration:number;director:string}}
function Wave({bars}:{bars?:number[]}){return <span className={'wave '+(bars?'filled':'')} aria-hidden="true">{bars?bars.map((h,i)=><i key={i} style={{height:Math.max(2,h*26)}}/>):null}</span>}
function App(){
 const [fmt,setFmt]=useState(0),[takes,setTakes]=useState<Record<number,Take>>({}),[genre,setGenre]=useState('Auto'),[custom,setCustom]=useState('')
 const [rec,setRec]=useState<number|null>(null),[busy,setBusy]=useState(false),[elapsed,setElapsed]=useState(0),[playing,setPlaying]=useState<number|null>(null)
 const [job,setJob]=useState<Job|null>(null),[err,setErr]=useState(''),[help,setHelp]=useState(false)
 const [jobId,setJobId]=useState(()=>new URLSearchParams(location.search).get('film')||'')
 const recorder=useRef<MediaRecorder|null>(null),player=useRef<HTMLAudioElement|null>(null),video=useRef<HTMLVideoElement|null>(null)
 const timer=useRef<ReturnType<typeof setInterval>|undefined>(undefined),stopper=useRef<ReturnType<typeof setTimeout>|undefined>(undefined)
 const format=formats[fmt], entries=Object.entries(takes).sort((a,b)=>+a[0]-+b[0]), locked=!!jobId&&job?.state!=='failed', disabled=busy||rec!==null||locked
 function selectJob(id:string){setJobId(id);history.replaceState({},'',id?'?film='+encodeURIComponent(id):location.pathname)}
 useEffect(()=>{if(!jobId)return;let alive=true;let tid:ReturnType<typeof setTimeout>;const poll=async()=>{try{
   const res=await fetch(api+'/api/films/'+jobId);if(!res.ok)throw Error(res.status===404?'This film is unavailable on this studio.':'Cannot reach the render service.')
   const j:Job=await res.json();if(!alive)return;setJob(j);setErr('');if(!['ready','failed'].includes(j.state))tid=setTimeout(poll,1300)
 }catch(e){if(alive){setErr((e as Error).message);tid=setTimeout(poll,4500)}}};poll();return()=>{alive=false;clearTimeout(tid)}},[jobId])
 function stopAudio(){player.current?.pause();setPlaying(null)}
 async function record(index:number){
   if(rec===index){recorder.current?.stop();return}
   if(disabled)return;setErr('');stopAudio();setBusy(true)
   let stream:MediaStream|undefined
   try{
     if(!navigator.mediaDevices?.getUserMedia)throw Error('Open this studio on localhost or HTTPS to enable your microphone.')
     stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:false,noiseSuppression:false,autoGainControl:false}})
     const active=stream,m=new MediaRecorder(active);recorder.current=m;const parts:Blob[]=[]
     m.ondataavailable=e=>{if(e.data.size)parts.push(e.data)}
     m.onstop=async()=>{clearInterval(timer.current);clearTimeout(stopper.current);active.getTracks().forEach(t=>t.stop());setBusy(true);setRec(null)
       try{const take=await prepareTake(new Blob(parts,{type:m.mimeType}));setTakes(prev=>{if(prev[index])URL.revokeObjectURL(prev[index].url);return {...prev,[index]:take}})}
       catch(e){setErr((e as Error).message)}finally{setBusy(false);recorder.current=null}}
     m.start();setRec(index);setElapsed(0);setBusy(false);const start=Date.now();timer.current=setInterval(()=>setElapsed((Date.now()-start)/1000),120);stopper.current=setTimeout(()=>{if(m.state==='recording')m.stop()},30000)
   }catch(e){stream?.getTracks().forEach(t=>t.stop());setBusy(false);setErr((e as Error).name==='NotAllowedError'?'Allow microphone access in your browser, then press Record again.':(e as Error).message)}
 }
 async function listen(index:number){if(playing===index){stopAudio();return}stopAudio();const a=new Audio(takes[index].url);player.current=a;a.onended=()=>setPlaying(null);try{await a.play();setPlaying(index)}catch{setErr('Playback failed. Try your take again.')}}
 async function create(){if(!entries.length||disabled)return;stopAudio();setBusy(true);setErr('')
 try{const data=new FormData();data.append('format',format.id);data.append('genre',genre==='Custom'?custom.trim():genre);entries.forEach(([,take])=>data.append('takes',take.blob,'take.wav'))
 const r=await fetch(api+'/api/films',{method:'POST',body:data});const v=await r.json();if(!r.ok)throw Error(typeof v.detail==='string'?v.detail:'The studio could not accept the recordings.');setJob({id:v.id,state:'queued',progress:0,step:'In the render queue'});selectJob(v.id)
 }catch(e){setErr((e as Error).message)}finally{setBusy(false)}}
 const reset=()=>{selectJob('');setJob(null);setErr('')}
 const ready=job?.state==='ready'
 return <><header><div className="brand"><span className="brandmark"><CassetteTape/></span>Reverse Foley</div><button className="help" onClick={()=>setHelp(true)}><CircleHelp size={16}/>Studio guide</button></header>
 <main><div className="mast"><div className="eyeline"><span/>SOUND-TO-FILM STUDIO</div><h1>Recording studio<span>.</span></h1><p>Record the sounds. Choose a genre. Screen your film.</p></div>
 <div className="desk"><section className="monitor"><div className="sectitle dark"><span><Clapperboard size={17}/>Film monitor</span><em>{ready?'FINAL CUT':job?'IN PRODUCTION':'PREVIEW'}</em></div>
 <div className="screen">{ready?<video ref={video} controls playsInline src={api+'/api/films/'+jobId+'/movie'}/>:<div className="still" style={job?.state==="working"&&job.frame?{backgroundImage:"url("+api+"/api/films/"+job.id+"/preview?frame="+Math.floor(job.frame/12)+")"}:undefined} role="img" aria-label="A brass and teal model railway station under studio lights"><div className="matte"/><div className="inset tl"/><div className="inset br"/><div className="caption"><small>{job?'NOW PRODUCING':'STUDIO MINIATURE'}</small><strong>{job?.plan?.title||'The night platform'}</strong></div></div>}</div>
 <div className="monitorfoot"><span><Film size={14}/>{job?.plan?.genre||'Miniature cinema'}</span><span>{ready?'MP4 MASTER':job?job.step:'REFERENCE STILL'}</span></div>
 {job&&<div className="production" aria-live="polite"><strong>{job.step}</strong>{job.plan&&<p>{job.plan.premise}</p>}{job.state==='working'||job.state==='queued'?<><progress max="100" value={job.progress}/><small>{job.frame!==undefined?'Frame '+job.frame+' / '+job.total:job.progress+'%'}</small></>:null}{job.error&&<p>{job.error}</p>}{ready&&<><div className="cues">{job.plan?.cues.map(c=><button key={c.take} onClick={()=>{if(video.current){video.current.currentTime=c.start;video.current.play().catch(()=>{})}}}>Take {c.take} · {c.start.toFixed(1)}s</button>)}</div><a className="download" href={api+'/api/films/'+jobId+'/movie?download=true'}><Download size={15}/>Download MP4</a></>}{['ready','failed'].includes(job.state)&&<button className="again" onClick={reset}>Return to recording</button>}</div>}</section>
 <section className="settings"><div className="sectitle"><span><Film size={17}/>Film settings</span></div><label>Runtime</label><div className="formats">{formats.map((f,i)=><button disabled={disabled||entries.some(([k])=>+k>=f.max)} aria-pressed={fmt===i} key={f.id} className={fmt===i?'selected':''} onClick={()=>setFmt(i)}>{f.time}<small>{f.max} sounds</small></button>)}</div>
 <label htmlFor="genre">Genre</label><div className="selectwrap"><select id="genre" disabled={disabled} value={genre} onChange={e=>setGenre(e.target.value)}>{['Auto','Mystery','Science fiction','Comedy','Romance','Fable','Custom'].map(g=><option key={g}>{g}</option>)}</select><ChevronDown size={16}/></div>{genre==='Custom'?<input aria-label="Your genre" maxLength={64} value={custom} onChange={e=>setCustom(e.target.value)} disabled={disabled} placeholder="Name your genre"/>:<p className="hint">{genre==='Auto'?'Let the director choose a genre from your sounds.':'The director will score your sounds in this genre.'}</p>}
 <button className="make" disabled={disabled||!entries.length||(genre==='Custom'&&!custom.trim())} onClick={create}><Clapperboard size={18}/>{locked?(ready?'Film complete':'Film in production'):busy?'Please wait':'Create film'}</button></section>
 <section className="tracks"><div className="sectitle"><span><AudioLines size={18}/>Sound takes</span><em>{entries.length} / {format.max} RECORDED</em></div>
 {Array.from({length:format.max},(_,i)=>{const t=takes[i],active=rec===i;return <div className={'track '+(active?'live':'')} key={i}><span className="trackno">{String(i+1).padStart(2,'0')}</span><div className="trackname"><strong>Take {String(i+1).padStart(2,'0')}</strong><small>{active?'Recording…':t?t.seconds.toFixed(1)+' seconds':'Empty track'}</small></div><Wave bars={t?.bars}/>{active&&<span className="elapsed">{elapsed.toFixed(1)}s</span>}{t&&<button aria-label={'Play take '+(i+1)} className="icon" disabled={rec!==null} onClick={()=>listen(i)}>{playing===i?<Pause/>:<Play/>}</button>}<button className={'record '+(active?'hot':'')} disabled={!active&&disabled} onClick={()=>record(i)}>{active?<Square size={14}/>:t?<RotateCcw size={14}/>:<Mic size={14}/>} {active?'Stop':t?'Retake':'Record'}</button>{t&&!disabled&&<button className="icon remove" aria-label={'Remove take '+(i+1)} onClick={()=>{stopAudio();URL.revokeObjectURL(t.url);setTakes(p=>{const n={...p};delete n[i];return n})}}><X/></button>}</div>})}</section></div>
 {err&&<div role="alert" className="error">{err}{jobId&&!job&&<button onClick={reset}>Back to studio</button>}</div>}<footer><span><AudioWaveform size={15}/> Reverse Foley</span><span>Recording studio</span></footer></main>
 {help&&<dialog open className="guide" onKeyDown={e=>{if(e.key==='Escape')setHelp(false)}}><div><h2>Studio guide</h2><button aria-label="Close guide" autoFocus onClick={()=>setHelp(false)}><X/></button></div><p>Choose your film length, then record up to the number of sounds shown. Each take can run up to 30 seconds.</p><p>Play back or retake a sound. Choose a genre or leave it on Auto, then create your film. The studio fits the recordings into the cut.</p><p><Headphones size={16}/> Headphones help keep playback out of the microphone.</p><button onClick={()=>setHelp(false)}><Check size={16}/>Got it</button></dialog>}</>
}
createRoot(document.getElementById('root')!).render(<App/>)

