export type Take = {blob:Blob; url:string; seconds:number; bars:number[]}

export async function prepareTake(blob:Blob):Promise<Take>{
  const ctx=new AudioContext({sampleRate:24000})
  try{
    const sound=await ctx.decodeAudioData(await blob.arrayBuffer())
    const samples=sound.getChannelData(0).slice(0,ctx.sampleRate*30)
    if(samples.length<ctx.sampleRate*.12) throw new Error('That take was too short. Hold the sound a little longer.')
    const buf=new ArrayBuffer(44+samples.length*2), dv=new DataView(buf)
    const word=(offset:number,s:string)=>{for(let i=0;i<s.length;i++)dv.setUint8(offset+i,s.charCodeAt(i))}
    word(0,'RIFF');dv.setUint32(4,buf.byteLength-8,true);word(8,'WAVE');word(12,'fmt ')
    dv.setUint32(16,16,true);dv.setUint16(20,1,true);dv.setUint16(22,1,true);dv.setUint32(24,ctx.sampleRate,true)
    dv.setUint32(28,ctx.sampleRate*2,true);dv.setUint16(32,2,true);dv.setUint16(34,16,true);word(36,'data');dv.setUint32(40,samples.length*2,true)
    for(let i=0;i<samples.length;i++)dv.setInt16(44+i*2,Math.max(-1,Math.min(1,samples[i]))*32767,true)
    const bars=Array.from({length:64},(_,i)=>{
      const left=Math.floor(i*samples.length/64),end=Math.floor((i+1)*samples.length/64)
      let max=0;for(let j=left;j<end;j++)max=Math.max(max,Math.abs(samples[j]))
      return max
    })
    const peak=Math.max(.02,...bars)
    const wav=new Blob([buf],{type:'audio/wav'})
    return {blob:wav,url:URL.createObjectURL(wav),seconds:samples.length/ctx.sampleRate,bars:bars.map(v=>v/peak)}
  }finally{await ctx.close()}
}

