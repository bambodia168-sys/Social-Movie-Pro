// Both the renderer transport and regression tests use this route policy.
function isAllowedLocalRequest(endpoint, method) {
  if (typeof endpoint !== 'string') return false;
  if (endpoint === '/preferences/permissions') return ['GET','PUT'].includes(method);
  return /^\/(?:batch|voices|models|projects|system|subtitles|jobs|ai)(?:[/?]|$)/.test(endpoint)
    && ['GET','POST','PATCH','PUT','DELETE'].includes(method);
}
module.exports = {isAllowedLocalRequest};
