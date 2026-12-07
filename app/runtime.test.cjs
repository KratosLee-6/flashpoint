const {test}=require('node:test');
const assert=require('node:assert/strict');
const {createAudio,createCollision}=require('./runtime.js');
function audioFixture(state='running'){
  const sources=[];let resolve,enabled=true,time=1000;
  class Context{
    state=state;sampleRate=44100;destination={};
    resume(){return new Promise(r=>{resolve=()=>{this.state='running';r()}})}
    createBuffer(ch,length,rate){return {length,rate,getChannelData:()=>new Float32Array(length)}}
    createBufferSource(){const s={connect(){},disconnect(){s.disconnected=true},start(){s.started=true},stop(){s.stopped=true}};sources.push(s);return s}
  }
  const audio=createAudio({Context,enabled:()=>enabled,now:()=>time});
  return {audio,sources,resume:()=>resolve(),mute:()=>{enabled=false},advance:()=>{time+=1000}};
}
test('navigation/unknown cues never allocate a source',async()=>{const f=audioFixture();await f.audio.play('select');assert.equal(f.sources.length,0)});
test('finite buffer, no loop, stop disconnects immediately',async()=>{const f=audioFixture();await f.audio.play('collide');assert.equal(f.sources.length,1);const s=f.sources[0];assert.equal(s.loop,false);assert.ok(s.buffer.length<=44100*.17);f.audio.stop();assert.ok(s.stopped&&s.disconnected)});
test('cancelled resume cannot replay the old gesture',async()=>{const f=audioFixture('suspended');const job=f.audio.play('collide');f.audio.stop();f.resume();await job;assert.equal(f.sources.length,0)});
test('late resume drops obsolete sound',async()=>{const f=audioFixture('suspended');const job=f.audio.play('collide');f.advance();f.resume();await job;assert.equal(f.sources.length,0)});
test('mute during resume prevents playback',async()=>{const f=audioFixture('suspended');const job=f.audio.play('collide');f.mute();f.resume();await job;assert.equal(f.sources.length,0)});
test('rapid cues stop the previous source and do not stack',async()=>{const f=audioFixture();await f.audio.play('collide');await f.audio.play('save');assert.equal(f.sources.length,1);assert.ok(f.sources[0].stopped)});
test('navigation invalidates collision callback even if already queued',()=>{let finish;const job=createCollision({setTimer:f=>{finish=f;return 1},clearTimer:()=>{}});job.start({title:'old'},820);job.cancel();finish();assert.deepEqual(job.snapshot(),{phase:'ready',result:null})});
test('collision ignores repeated start and save is idempotent',()=>{let finish,saves=0;const job=createCollision({setTimer:f=>{finish=f;return 1}});assert.ok(job.start({title:'one'},820));assert.equal(job.start({title:'two'},820),false);finish();assert.ok(job.save(()=>saves++));assert.equal(job.save(()=>saves++),false);assert.equal(saves,1)});
test('reduced motion returns immediately and failed save remains retryable',()=>{const job=createCollision();job.start({title:'one'},0);assert.equal(job.snapshot().phase,'result');assert.throws(()=>job.save(()=>{throw Error('quota')}));assert.equal(job.snapshot().phase,'result');assert.ok(job.save(()=>{}));assert.equal(job.snapshot().phase,'saved')});
