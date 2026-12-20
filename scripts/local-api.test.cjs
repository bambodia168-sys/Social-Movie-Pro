const test = require('node:test');
const assert = require('node:assert/strict');
const {isAllowedLocalRequest} = require('../electron/local-api.cjs');
test('permissions backup route permits only exact GET and PUT requests',()=>{
 for (const m of ['GET','PUT']) assert.equal(isAllowedLocalRequest('/preferences/permissions',m),true);
 for (const m of ['POST','PATCH','DELETE']) assert.equal(isAllowedLocalRequest('/preferences/permissions',m),false);
 for (const p of ['/preferences','/preferences/other','/preferences/permissions/extra','https://example.org/preferences/permissions','//example.org/preferences/permissions']) assert.equal(isAllowedLocalRequest(p,'GET'),false);
 assert.equal(isAllowedLocalRequest('/voices/preview/start','POST'),true);
 assert.equal(isAllowedLocalRequest('/jobs/j/voice-style','PATCH'),true);
});
