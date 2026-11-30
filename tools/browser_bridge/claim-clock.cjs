'use strict';
// A broker lease uses the broker's clock. Never compare its timestamp with a
// different machine's Date.now(). Metadata stays private and is not serialized.
const {performance}=require('node:perf_hooks');
const observations=new WeakMap();
function observeClaimClock(claim,dateHeader,roundtripMs){
 const server=Date.parse(dateHeader||'');
 if(!claim||typeof claim!=='object'||!Number.isFinite(server)||!Number.isFinite(roundtripMs)||roundtripMs<0||roundtripMs>10000)throw Error('EXACT_RELAY_CLAIM_CLOCK_UNAVAILABLE');
 observations.set(claim,{server,roundtripMs,received:performance.now()});
 return claim;
}
function validateClaimLease(claim){
 const expiry=Date.parse(claim?.claim_expires_at||'');
 const sample=observations.get(claim);
 if(!sample)throw Error('EXACT_RELAY_CLAIM_CLOCK_UNAVAILABLE');
 // HTTP Date is rounded to a second. Subtract that entire uncertainty and
 // the full request duration when calculating the conservative remaining time.
 const upper=expiry-sample.server;
 const remaining=upper-1000-sample.roundtripMs-(performance.now()-sample.received);
 if(!Number.isFinite(expiry)||upper>301000||remaining<1000)throw Error('EXACT_RELAY_CLAIM_LEASE_INVALID');
 return {basis:'BROKER_HTTP_DATE_MONOTONIC_V1',remaining_ms:Math.floor(remaining)};
}
module.exports={observeClaimClock,validateClaimLease};
