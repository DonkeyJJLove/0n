/* One bounded HTTP attempt. A lost reply never authorizes another mutation. */
export class StudioRequestError extends Error {
  constructor(message, code, {status, issues, outcomeUnknown=false}={}) {
    super(message);this.name='StudioRequestError';this.code=code;
    this.status=status;this.issues=issues;this.outcomeUnknown=outcomeUnknown;
  }
}

export function createStudioApi({getToken=()=>'',setToken=()=>{},
  fetchImpl=(...args)=>globalThis.fetch(...args),readTimeoutMs=30000,writeTimeoutMs=360000}={}) {
  let refreshing=null;
  const metaStatus=path=>typeof path==='string' && path.split('?',1)[0]==='/api/meta-sbom/status';
  async function once(path,body,token,metaOperatorKey) {
    const write=body!==undefined,controller=new AbortController();let timer;
    const unavailable=(code)=>new StudioRequestError(write?
      'Brak potwierdzenia operacji Studio. Sprawdź jej stan przed ponowieniem.':
      'Studio nie odpowiada. Uruchom Studio i sprawdź połączenie ponownie.',code,{outcomeUnknown:write});
    try {
      // The deadline includes reading the response body, not only its headers.
      return await Promise.race([(async()=>{
        const headers=write?{'Content-Type':'application/json','X-Lion-Token':token}:{};
        if(!write && metaStatus(path)) headers['X-Lion-Token']=token;
        if(metaOperatorKey!==undefined){
          if(!write||path!=='/api/meta-sbom/control')throw new StudioRequestError(
            'Niewłaściwa trasa dla decyzji operatora.','STUDIO_OPERATOR_ROUTE_REJECTED');
          headers['X-Lion-Meta-Operator']=metaOperatorKey;
        }
        const response=await fetchImpl(path,{method:write?'POST':'GET',signal:controller.signal,
          ...(metaOperatorKey===undefined && !metaStatus(path)?{}:{redirect:'error'}),headers,
          body:write?JSON.stringify(body):undefined});
        let data;
        try{data=await response.json();}
        catch(error){throw unavailable('STUDIO_HTTP_RESPONSE_UNREADABLE');}
        if(!response.ok)throw new StudioRequestError(data.error||`HTTP ${response.status}`,
          'STUDIO_HTTP_REJECTED',{status:response.status,issues:data.issues,
            outcomeUnknown:write&&response.status>=500});
        return data;
      })(),new Promise((resolve,reject)=>{
        timer=setTimeout(()=>{reject(unavailable('STUDIO_HTTP_TIMEOUT'));controller.abort();},
          write?writeTimeoutMs:readTimeoutMs);
      })]);
    }catch(error){
      if(error instanceof StudioRequestError)throw error;
      throw unavailable('STUDIO_HTTP_UNREACHABLE');
    }finally{clearTimeout(timer);}
  }
  async function refreshSession() {
    if(!refreshing)refreshing=(async()=>{
      const session=await once('/api/state',undefined,'');
      if(typeof session.token!=='string'||!session.token)throw new Error('STUDIO_SESSION_UNAVAILABLE');
      setToken(session.token);
    })().finally(()=>{refreshing=null;});
    return refreshing;
  }
  async function api(path,body,{metaOperatorKey}={}) {
    const token=getToken();
    try{return await once(path,body,token,metaOperatorKey);}
    catch(error){
      // This exact 403 is produced before the Studio mutation handler runs.
      // Renew only the session credential; retain the caller's project/draft
      // and require an explicit new action rather than replaying the POST.
      if((body!==undefined||metaStatus(path))&&error.status===403&&error.message==='Brak tokenu sesji. Odśwież Studio.') {
        try{if(getToken()===token)await refreshSession();}
        catch(refreshError){throw new StudioRequestError(
          'Sesja Studio wygasła. Sprawdź połączenie i odśwież stronę po zachowaniu swoich zmian.',
          'STUDIO_SESSION_UNAVAILABLE',{status:403});}
        throw new StudioRequestError(
          'Studio uruchomiono ponownie. Sesja została odnowiona; odczytaj stan przed ponowieniem operacji.',
          'STUDIO_SESSION_RENEWED',{status:403});
      }
      throw error;
    }
  }
  // Acquire only a credential. Never install the project returned by /api/state.
  api.ensureSession = (renew=false) => renew || !getToken() ? refreshSession() : Promise.resolve();
  return api;
}
