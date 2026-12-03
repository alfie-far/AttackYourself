import { resolve } from 'node:path';
import { run } from './fixture.mjs';

if (process.argv.length !== 4 || !['--out', '--resume'].includes(process.argv[2])) {
  console.error('Usage: npm run demo:successor -- --out <new-directory> | --resume <trace-directory>');
  process.exitCode = 2;
} else {
  console.log(JSON.stringify(await run(resolve(process.argv[3]), { resume: process.argv[2] === '--resume' }), null, 2));
}
