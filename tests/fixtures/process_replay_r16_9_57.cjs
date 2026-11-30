const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../..');
const context=vm.createContext({structuredClone});
vm.runInContext(fs.readFileSync(path.join(root,'src/lion_studio/web/process-replay.js'),'utf8').replace(/^export /gm,''),context);
const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return {promise,resolve,reject};};
const settle=async()=>{for(let i=0;i<30;i++)await Promise.resolve();};
const plain=value=>JSON.parse(JSON.stringify(value));
(async()=>{
 let timelineReads=[],snapshotReads=[],changes=[],timelineQueue=[],snapshotQueue=[],forbidden=0;
 const stage=(revision,mission='A')=>({run:{id:mission,revision,step:revision,state:'REASONING',active_call:'c'+revision,
   calls:[{id:'c'+revision,status:'IN_PROGRESS'}],bound_subject:revision===1?null:{artifact:{id:mission+'-artifact',revision:3}}},revision,digest:'sha:'+mission+':'+revision,basis:{revision,historical:true}});
 const client={historyTimeline(id,before){timelineReads.push([id,before]);return timelineQueue.length?timelineQueue.shift().promise:Promise.resolve({items:[{revision:1,step:1},{revision:2,step:2}],has_more:false});},
   historySnapshot(id,revision){snapshotReads.push([id,revision]);return snapshotQueue.length?snapshotQueue.shift().promise:Promise.resolve(stage(revision,id));},
   startProblem(){forbidden++;},readProblem(){forbidden++;},cancelProblem(){forbidden++;},prepareProblem(){forbidden++;},getProblem(){forbidden++;}};
 const replay=context.createProcessReplay({client,onChange:value=>changes.push(value)});
 replay.setLive({id:'A',revision:2,state:'REASONING'});await settle();
 assert.deepEqual(plain(replay.getState().items.map(row=>row.revision)),[1,2]);assert.equal(timelineReads.length,1);
 await replay.choose(0);assert.equal(replay.getState().mode,'HISTORY');assert.equal(replay.getState().run.revision,1);assert.equal(replay.getState().basis.historical,true);
 assert.equal(replay.getState().run.bound_subject,null); // Never borrow live materialization for an old stage.
 replay.setLive({id:'A',revision:3,state:'OPERATING',bound_subject:{artifact:{id:'A-live'}}});await settle();
 assert.equal(replay.getState().run.revision,1);assert.equal(replay.getState().liveRun.revision,3);assert.equal(replay.getState().run.bound_subject,null);
 const slow=deferred();snapshotQueue.push(slow);const slowRead=replay.choose(1);replay.live();slow.resolve(stage(2));await slowRead;
 assert.equal(replay.getState().mode,'LIVE');assert.equal(replay.getState().run.revision,3);
 const first=deferred(),last=deferred();snapshotQueue.push(first,last);const earlier=replay.choose(0),later=replay.choose(1);
 last.resolve(stage(2));await later;first.resolve(stage(1));await earlier;assert.equal(replay.getState().run.revision,2);
 const crossMission=deferred();snapshotQueue.push(crossMission);const oldMissionRead=replay.choose(0);replay.setLive({id:'B',revision:7,state:'REASONING'});await settle();crossMission.resolve(stage(1));await oldMissionRead;
 assert.equal(replay.getState().missionId,'B');assert.equal(replay.getState().mode,'LIVE');assert.equal(replay.getState().run.id,'B');
 const wrong=deferred();snapshotQueue.push(wrong);const mismatched=replay.choose(0);wrong.resolve(stage(2,'A'));await mismatched;
 assert(replay.getState().error.includes('nie odpowiada'));assert.equal(replay.getState().mode,'LIVE');assert.equal(replay.getState().run.id,'B');
 const paged=deferred();timelineQueue.push(paged);const refreshing=replay.refresh();paged.resolve({items:[{revision:7},{revision:6}],has_more:true,next_before_revision:6});await refreshing;
 await replay.choose(replay.getState().items.findIndex(row=>row.revision===6));
 const page=deferred();timelineQueue.push(page);const oldPage=replay.older();page.resolve({items:[{revision:3},{revision:4},{revision:4}],has_more:false});await oldPage;
 assert.equal(replay.getState().run.revision,6);assert.equal(replay.getState().items.filter(row=>row.revision===4).length,1);assert.equal(replay.getState().hasMore,false);
 const t1=deferred(),t2=deferred();timelineQueue.push(t1,t2);const one=replay.refresh(),two=replay.refresh();t2.resolve({items:[{revision:9}],has_more:false});await two;t1.resolve({items:[{revision:100}],has_more:false});await one;
 assert(!replay.getState().items.some(row=>row.revision===100));assert(replay.getState().items.some(row=>row.revision===9));
 const pending=deferred();snapshotQueue.push(pending);const beforeDestroy=changes.length,dead=replay.choose(0);const beforeEnd=changes.length;replay.destroy();pending.resolve(stage(1,'B'));await dead;assert.equal(changes.length,beforeEnd);
 assert.equal(forbidden,0);assert(snapshotReads.length>=8);assert(timelineReads.length>=6);
 console.log(JSON.stringify({status:'PASS',checks:11,qualification:'PRODUCTION_READ_ONLY_CURSOR;CONTROLLED_ASYNC_OWNER_RESPONSES;NO_EXECUTION_METHODS'}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
