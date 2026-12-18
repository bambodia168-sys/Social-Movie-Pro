const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const root = path.resolve(__dirname, '..');
const target = process.argv[2];
const platform = process.platform === 'win32' ? 'win' : process.platform === 'darwin' ? 'mac' : '';
const arch = process.arch;
function fail(message) { console.error(message); process.exit(1); }
if (!platform || target !== platform || !['x64','arm64'].includes(arch) || (platform === 'win' && arch !== 'x64'))
  fail('Build on a native Windows x64 or macOS x64/arm64 host; cross-architecture Python engines are unsupported.');
if (process.env.SMP_EXPECTED_ARCH && process.env.SMP_EXPECTED_ARCH !== arch) fail('Runner architecture does not match target.');
const suffix = platform === 'win' ? '.exe' : '';
const dir = path.join(root, 'bin', platform, arch);
for (const file of [path.join(root,'dist-backend','backend-engine'+suffix), path.join(dir,'THIRD_PARTY_NOTICES.txt'), ...['ffmpeg','ffprobe'].map(n=>path.join(dir,n+suffix))])
  if (!fs.existsSync(file) || !fs.statSync(file).isFile() || !fs.statSync(file).size) fail('Missing packaging resource: '+file+'; see docs/DEVELOPMENT.md');
for (const name of ['ffmpeg','ffprobe']) {
  const result=spawnSync(path.join(dir,name+suffix),['-version'],{stdio:'inherit', timeout:15000, windowsHide:true});
  if(result.error || result.status!==0)fail(name+' failed native executable validation.');
}
const builder = require.resolve('electron-builder/cli.js');
const args = [builder,'--'+platform,platform==='win'?'nsis':'dmg','--'+arch,'--publish','never'];
const env = {...process.env};
if (platform === 'mac') {
  const signing = env.SMP_MAC_SIGNING || 'adhoc';
  if (!['adhoc','developer-id'].includes(signing)) fail('Unknown macOS signing mode.');
  env.CSC_IDENTITY_AUTO_DISCOVERY = 'true';
  if (signing === 'adhoc') {
    // An ad-hoc signature seals the bundle but is NOT trusted by Gatekeeper.
    delete env.CSC_LINK;
    delete env.CSC_KEY_PASSWORD;
    delete env.CSC_NAME;
    env.CSC_IDENTITY_AUTO_DISCOVERY = 'false';
    args.push('-c.mac.notarize=false');
  } else {
    for (const key of ['CSC_LINK','CSC_KEY_PASSWORD','APPLE_ID','APPLE_APP_SPECIFIC_PASSWORD','APPLE_TEAM_ID'])
      if (!env[key]) fail('Missing macOS signing credential: '+key);
    args.push('-c.forceCodeSigning=true','-c.mac.notarize=true');
  }
}
const result=spawnSync(process.execPath,args,{cwd:root,stdio:'inherit',windowsHide:true,env});
if(result.error || result.status!==0)fail('electron-builder failed.');
