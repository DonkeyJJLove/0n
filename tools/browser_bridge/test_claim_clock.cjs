'use strict';
const assert=require('node:assert/strict');
const {observeClaimClock,validateClaimLease}=require('./claim-clock.cjs');
const base=Date.parse('2026-10-20T21:11:41.400Z');
const checks=[];
function test(name,run){run();checks.push(name)}
test('old validation rejects an otherwise valid lease when broker is 1ms ahead',()=>{
 const local=base-1,expiry=base+300000;
 assert(expiry-local>300000);
});
for(const skew of [-3600000,-1,0,1,3600000])test('server clock receipt remains valid with local skew '+skew,()=>{
 const claim={claim_expires_at:new Date(base+300000).toISOString()};
 const original=Date.now;Date.now=()=>base+skew;
 try{observeClaimClock(claim,new Date(base).toUTCString(),8);assert(validateClaimLease(claim).remaining_ms>297000)}finally{Date.now=original}
 assert.equal(JSON.stringify(claim),JSON.stringify({claim_expires_at:new Date(base+300000).toISOString()}));
});
test('unknown HTTP clock fails closed',()=>assert.throws(()=>validateClaimLease({claim_expires_at:new Date(base+300000).toISOString()}),/CLOCK_UNAVAILABLE/));
test('oversized lease fails closed',()=>{
 const c={claim_expires_at:new Date(base+302000).toISOString()};observeClaimClock(c,new Date(base).toUTCString(),0);assert.throws(()=>validateClaimLease(c),/LEASE_INVALID/);
});
test('expired and insufficient remaining leases fail closed',()=>{
 for(const ttl of [-1,500,1500]){const c={claim_expires_at:new Date(base+ttl).toISOString()};observeClaimClock(c,new Date(base).toUTCString(),500);assert.throws(()=>validateClaimLease(c),/LEASE_INVALID/)}
});
test('invalid date and oversized HTTP duration cannot attest a lease',()=>{
 assert.throws(()=>observeClaimClock({},'bad',10),/CLOCK_UNAVAILABLE/);assert.throws(()=>observeClaimClock({},new Date(base).toUTCString(),10001),/CLOCK_UNAVAILABLE/);
});
console.log(JSON.stringify({status:'PASS',cases:checks.length,checks,live_saas_roundtrip:'NOT_VERIFIED'}));
