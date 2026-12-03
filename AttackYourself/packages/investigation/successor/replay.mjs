import { resolve } from 'node:path';
import { replay } from './trace.mjs';

if (process.argv.length !== 3) {
  console.error('Usage: npm run replay:successor -- <trace-directory>');
  process.exitCode = 2;
} else {
  console.log(JSON.stringify(await replay(resolve(process.argv[2])), null, 2));
}
