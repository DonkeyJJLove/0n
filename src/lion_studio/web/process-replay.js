/* Read-only cursor over persisted revisions. It never advances mission execution. */
const copy=value=>value==null?value:structuredClone(value);
const stageKey=row=>Number.isInteger(row?.revision)&&row.revision>0;
export function createProcessReplay({client,onChange=()=>{}}={}){
  let disposed=false,mission=null,liveRun=null,mode='LIVE',items=[],selected=null,loading=false,timelineLoading=false,
    stageError='',timelineError='',hasMore=false,before=null,epoch=0,stageRequest=0,timelineRequest=0,lastRefresh=null;
  function state(){
    const revision=selected?.revision,index=items.findIndex(item=>item.revision===revision);
    return {missionId:mission,mode,items:copy(items),index,selected,liveRun,
      run:mode==='HISTORY'?selected?.run||null:liveRun,basis:mode==='HISTORY'?{...copy(selected?.basis),historical:true,revision,digest:selected?.digest}: {historical:false,revision:liveRun?.revision},
      loading,timelineLoading,error:stageError||timelineError,hasMore,nextBefore:before,outOfPage:mode==='HISTORY'&&selected!==null&&index<0};
  }
  const emit=()=>{if(!disposed)onChange(state());};
  function replacePage(rows){
    const page=new Map();for(const row of rows||[])if(stageKey(row))page.set(row.revision,copy(row));
    // One bounded owner page; older pages replace the window, never the pinned snapshot.
    items=[...page.values()].sort((a,b)=>a.revision-b.revision).slice(-2000);
  }
  async function refresh(older=false){
    if(disposed||!mission||typeof client?.historyTimeline!=='function')return false;
    if(older&&(!hasMore||before===null))return false;
    const ownEpoch=epoch,id=mission,request=++timelineRequest,cursor=older?before:undefined;
    timelineLoading=true;timelineError='';emit();
    try{
      const value=await client.historyTimeline(id,cursor);
      if(disposed||ownEpoch!==epoch||id!==mission||request!==timelineRequest)return false;
      if(!value||!Array.isArray(value.items))throw Error('Niepoprawna lista zapisanych etapów.');
      replacePage(value.items);hasMore=Boolean(value.has_more);before=value.next_before_revision??null;
      timelineError='';return true;
    }catch(failure){if(!disposed&&ownEpoch===epoch&&id===mission&&request===timelineRequest)timelineError=failure?.message||String(failure);return false;}
    finally{if(!disposed&&ownEpoch===epoch&&id===mission&&request===timelineRequest){timelineLoading=false;emit();}}
  }
  function setLive(run){
    if(disposed)return;
    const id=run?.id||null;
    if(id!==mission){epoch++;stageRequest++;timelineRequest++;mission=id;items=[];selected=null;mode='LIVE';loading=false;timelineLoading=false;stageError='';timelineError='';hasMore=false;before=null;lastRefresh=null;}
    liveRun=run||null;
    const refreshKey=id?String(run.revision??run.digest??'initial'):null,shouldRefresh=id&&refreshKey!==lastRefresh;
    if(shouldRefresh)lastRefresh=refreshKey;
    emit();if(shouldRefresh&&mode==='LIVE')void refresh();
  }
  async function choose(index){
    if(disposed||!mission||!items[index]||typeof client?.historySnapshot!=='function')return false;
    const id=mission,stage=items[index],ownEpoch=epoch,request=++stageRequest;
    loading=true;stageError='';emit();
    try{
      const value=await client.historySnapshot(id,stage.revision);
      if(disposed||id!==mission||ownEpoch!==epoch||request!==stageRequest)return false;
      if(value?.run?.id!==id||value.revision!==stage.revision)throw Error('Odczyt nie odpowiada wybranej misji i rewizji.');
      if(stage.digest&&value.digest!==stage.digest)throw Error('Digest zapisu nie odpowiada wybranej rewizji.');
      selected=copy(value);mode='HISTORY';stageError='';return true;
    }catch(failure){if(!disposed&&id===mission&&ownEpoch===epoch&&request===stageRequest)stageError=failure?.message||String(failure);return false;}
    finally{if(!disposed&&id===mission&&ownEpoch===epoch&&request===stageRequest){loading=false;emit();}}
  }
  function live(){if(disposed)return;stageRequest++;loading=false;mode='LIVE';selected=null;stageError='';timelineError='';emit();if(mission)void refresh();}
  function step(delta){const index=mode==='LIVE'?items.length:items.findIndex(row=>row.revision===selected?.revision);return choose(Math.max(0,Math.min(items.length-1,index+delta)));}
  return Object.freeze({setLive,refresh:()=>refresh(),older:async()=>{if(mode==='LIVE'&&!(await choose(0)))return false;return refresh(true);},choose,step,live,getState:state,
    destroy(){disposed=true;epoch++;stageRequest++;timelineRequest++;}});
}
